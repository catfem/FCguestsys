package org.frc8806.workshop.net;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.Collections;
import java.util.List;
import java.util.Map;

import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLException;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

/**
 * One HTTP request to the workshop server. A server with a self-signed certificate is accepted
 * only when its SHA-256 fingerprint matches the one the person trusted (the "pin").
 */
public final class Http {
    /** Answers larger than this are cut off; the data export ZIP is the largest by far. */
    private static final int MAX_BODY = 64 * 1024 * 1024;

    public static final class Response {
        public final int code;
        public final String contentType;
        public final byte[] body;
        public final Map<String, List<String>> headers;
        /** The host that answered, such as "wise-otter.trycloudflare.com". */
        public final String host;

        Response(int code, String contentType, byte[] body, Map<String, List<String>> headers, String host) {
            this.code = code;
            this.contentType = contentType == null ? "" : contentType;
            this.body = body;
            this.headers = headers == null ? Collections.emptyMap() : headers;
            this.host = host == null ? "" : host;
        }

        public String text() {
            return new String(body, StandardCharsets.UTF_8);
        }

        /** Header values by case-insensitive name (HttpURLConnection keeps the server's case). */
        public List<String> header(String name) {
            for (Map.Entry<String, List<String>> entry : headers.entrySet()) {
                if (entry.getKey() != null && entry.getKey().equalsIgnoreCase(name)) return entry.getValue();
            }
            return Collections.emptyList();
        }
    }

    /** The server presented a certificate the phone does not (yet) trust. */
    public static final class UntrustedServer extends IOException {
        private static final long serialVersionUID = 1L;
        public final transient X509Certificate certificate;

        UntrustedServer(X509Certificate certificate) {
            super("Untrusted certificate");
            this.certificate = certificate;
        }
    }

    private Http() {}

    /**
     * @param body        request body, or null
     * @param contentType its type, e.g. application/json
     * @param cookie      the Cookie header, or null
     * @param pin         fingerprint of a trusted self-signed certificate, or null
     */
    public static Response send(String method, String url, byte[] body, String contentType,
                                String cookie, String pin, int timeoutMs) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        connection.setConnectTimeout(Math.min(timeoutMs, 10000));
        connection.setReadTimeout(timeoutMs);
        connection.setInstanceFollowRedirects(false);
        connection.setUseCaches(false);
        connection.setRequestMethod(method);
        connection.setRequestProperty("Accept", "application/json");
        connection.setRequestProperty("User-Agent", "FCguestsysApp/2 (Android)");
        if (cookie != null && !cookie.isEmpty()) connection.setRequestProperty("Cookie", cookie);
        if (connection instanceof HttpsURLConnection) pinTo((HttpsURLConnection) connection, pin);
        try {
            if (body != null) {
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", contentType);
                // No fixed-length streaming: in that mode some HttpURLConnections drop the body
                // of a 401 answer, and with it the reason ("wrong password"). Bodies are small.
                try (OutputStream out = connection.getOutputStream()) {
                    out.write(body);
                }
            }
            int code = connection.getResponseCode();
            InputStream stream = code >= 400 ? connection.getErrorStream() : connection.getInputStream();
            byte[] data = stream == null ? new byte[0] : read(stream);
            return new Response(code, connection.getContentType(), data, connection.getHeaderFields(),
                    connection.getURL().getHost());
        } catch (SSLException e) {
            for (Throwable cause = e; cause != null; cause = cause.getCause()) {
                if (cause instanceof Rejected) throw new UntrustedServer(((Rejected) cause).certificate);
            }
            throw e;
        } finally {
            connection.disconnect();
        }
    }

    private static byte[] read(InputStream stream) throws IOException {
        try (InputStream in = stream; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[16384];
            int n;
            while ((n = in.read(buffer)) > 0) {
                out.write(buffer, 0, n);
                if (out.size() > MAX_BODY) throw new IOException("Answer too large");
            }
            return out.toByteArray();
        }
    }

    private static void pinTo(HttpsURLConnection connection, String pin) throws IOException {
        try {
            X509TrustManager system = systemTrust();
            TrustManager pinned = new PinnedTrust(system, pin);
            SSLContext context = SSLContext.getInstance("TLS");
            context.init(null, new TrustManager[] {pinned}, null);
            connection.setSSLSocketFactory(context.getSocketFactory());
            HostnameVerifier fallback = HttpsURLConnection.getDefaultHostnameVerifier();
            connection.setHostnameVerifier((hostname, session) -> {
                // A pinned self-signed certificate is accepted for whatever address the
                // person typed (often a bare IP address the certificate does not list).
                try {
                    X509Certificate peer = (X509Certificate) session.getPeerCertificates()[0];
                    if (pin != null && pin.equals(Server.fingerprint(peer))) return true;
                } catch (Exception ignored) {
                    // fall through to the normal check
                }
                return fallback.verify(hostname, session);
            });
        } catch (Exception e) {
            throw new IOException("TLS setup failed", e);
        }
    }

    private static X509TrustManager systemTrust() throws Exception {
        TrustManagerFactory factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());
        factory.init((KeyStore) null);
        for (TrustManager manager : factory.getTrustManagers()) {
            if (manager instanceof X509TrustManager) return (X509TrustManager) manager;
        }
        throw new IllegalStateException("No system trust manager");
    }

    /** Raised inside the TLS handshake so the caller can offer to trust the certificate. */
    static final class Rejected extends CertificateException {
        private static final long serialVersionUID = 1L;
        final transient X509Certificate certificate;

        Rejected(X509Certificate certificate, Throwable cause) {
            super("Certificate not trusted", cause);
            this.certificate = certificate;
        }
    }

    private static final class PinnedTrust implements X509TrustManager {
        private final X509TrustManager system;
        private final String pin;

        PinnedTrust(X509TrustManager system, String pin) {
            this.system = system;
            this.pin = pin;
        }

        @Override
        public void checkServerTrusted(X509Certificate[] chain, String authType) throws CertificateException {
            if (chain == null || chain.length == 0) throw new CertificateException("No certificate");
            if (pin != null && pin.equals(Server.fingerprint(chain[0]))) return;
            try {
                system.checkServerTrusted(chain, authType);
            } catch (CertificateException e) {
                throw new Rejected(chain[0], e);
            }
        }

        @Override
        public void checkClientTrusted(X509Certificate[] chain, String authType) throws CertificateException {
            system.checkClientTrusted(chain, authType);
        }

        @Override
        public X509Certificate[] getAcceptedIssuers() {
            return system.getAcceptedIssuers();
        }
    }
}
