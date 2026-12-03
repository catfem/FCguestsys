package org.frc8806.workshop;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;

import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLException;
import javax.net.ssl.TrustManager;
import javax.net.ssl.TrustManagerFactory;
import javax.net.ssl.X509TrustManager;

/**
 * Small GET client for the setup check and the late-night job. A server with a self-signed
 * certificate is accepted only when its fingerprint matches the one the person trusted.
 */
final class Http {
    static final class Response {
        final int code;
        final String body;

        Response(int code, String body) {
            this.code = code;
            this.body = body;
        }
    }

    /** The server presented a certificate the phone does not (yet) trust. */
    static final class UntrustedServer extends IOException {
        private static final long serialVersionUID = 1L;
        final X509Certificate certificate;

        UntrustedServer(X509Certificate certificate) {
            super("Untrusted certificate");
            this.certificate = certificate;
        }
    }

    private Http() {}

    static Response get(String url, String cookie, String pin) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        connection.setConnectTimeout(8000);
        connection.setReadTimeout(8000);
        connection.setInstanceFollowRedirects(false);
        connection.setRequestProperty("Accept", "application/json");
        if (cookie != null) connection.setRequestProperty("Cookie", cookie);
        if (connection instanceof HttpsURLConnection) pinTo((HttpsURLConnection) connection, pin);
        try {
            int code = connection.getResponseCode();
            InputStream stream = code >= 400 ? connection.getErrorStream() : connection.getInputStream();
            return new Response(code, stream == null ? "" : read(stream));
        } catch (SSLException e) {
            for (Throwable cause = e; cause != null; cause = cause.getCause()) {
                if (cause instanceof Rejected) throw new UntrustedServer(((Rejected) cause).certificate);
            }
            throw e;
        } finally {
            connection.disconnect();
        }
    }

    private static String read(InputStream stream) throws IOException {
        try (InputStream in = stream; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[8192];
            int n;
            while ((n = in.read(buffer)) > 0) {
                out.write(buffer, 0, n);
                if (out.size() > 4 * 1024 * 1024) break; // never more than a few MB
            }
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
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
        final X509Certificate certificate;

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
