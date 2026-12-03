package org.frc8806.workshop;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import android.net.http.SslCertificate;
import android.os.Build;
import android.os.Bundle;

import java.io.ByteArrayInputStream;
import java.security.MessageDigest;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.Locale;

/** The server this phone uses, the certificate it trusts, and the alert settings. */
final class Server {
    private static final String PREFS = "server";
    private static final String KEY_URL = "url";
    private static final String KEY_PIN = "pin";
    private static final String KEY_ALERTS = "alerts";
    private static final String KEY_LAST_ALERT = "last_alert";
    private static final String KEY_ASKED_NOTIFICATIONS = "asked_notifications";

    private Server() {}

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /** Base address such as https://192.168.1.20:8000, or null before setup. */
    static String url(Context context) {
        return prefs(context).getString(KEY_URL, null);
    }

    /** SHA-256 fingerprint of the self-signed certificate this phone trusts, or null. */
    static String pin(Context context) {
        return prefs(context).getString(KEY_PIN, null);
    }

    static void save(Context context, String url, String pin) {
        prefs(context).edit().putString(KEY_URL, url).putString(KEY_PIN, pin).apply();
    }

    static boolean alerts(Context context) {
        return prefs(context).getBoolean(KEY_ALERTS, true);
    }

    static void setAlerts(Context context, boolean on) {
        prefs(context).edit().putBoolean(KEY_ALERTS, on).apply();
    }

    static String lastAlert(Context context) {
        return prefs(context).getString(KEY_LAST_ALERT, "");
    }

    static void setLastAlert(Context context, String key) {
        prefs(context).edit().putString(KEY_LAST_ALERT, key).apply();
    }

    /** True the first time only: ask for notification permission once, not on every start. */
    static boolean firstNotificationAsk(Context context) {
        boolean first = !prefs(context).getBoolean(KEY_ASKED_NOTIFICATIONS, false);
        prefs(context).edit().putBoolean(KEY_ASKED_NOTIFICATIONS, true).apply();
        return first;
    }

    /**
     * Clean up what someone typed: trims, drops a trailing slash and anything after the host
     * and port. Returns null when it is not an address at all.
     */
    static String clean(String input) {
        String text = input == null ? "" : input.trim();
        if (text.isEmpty()) return null;
        boolean hasScheme = text.startsWith("http://") || text.startsWith("https://");
        Uri uri = Uri.parse(hasScheme ? text : "https://" + text);
        if (uri.getHost() == null || uri.getHost().isEmpty()) return null;
        String base = uri.getScheme() + "://" + uri.getHost() + (uri.getPort() > 0 ? ":" + uri.getPort() : "");
        return hasScheme ? base : base.substring("https://".length());
    }

    /** Same scheme, host and port as the saved server. */
    static boolean sameOrigin(Context context, String other) {
        String base = url(context);
        if (base == null || other == null) return false;
        Uri a = Uri.parse(base);
        Uri b = Uri.parse(other);
        return a.getScheme() != null && a.getScheme().equalsIgnoreCase(b.getScheme())
                && a.getHost() != null && a.getHost().equalsIgnoreCase(b.getHost())
                && port(a) == port(b);
    }

    private static int port(Uri uri) {
        if (uri.getPort() > 0) return uri.getPort();
        return "https".equalsIgnoreCase(uri.getScheme()) ? 443 : 80;
    }

    static String fingerprint(X509Certificate certificate) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(certificate.getEncoded());
            StringBuilder out = new StringBuilder();
            for (int i = 0; i < digest.length; i++) {
                if (i > 0) out.append(':');
                out.append(String.format(Locale.ROOT, "%02X", digest[i]));
            }
            return out.toString();
        } catch (Exception e) {
            return "";
        }
    }

    /** The X.509 certificate inside a WebView SSL error, on every Android version we support. */
    static X509Certificate certificate(SslCertificate certificate) {
        if (certificate == null) return null;
        if (Build.VERSION.SDK_INT >= 29) return certificate.getX509Certificate();
        try {
            Bundle state = SslCertificate.saveState(certificate);
            byte[] bytes = state.getByteArray("x509-certificate");
            if (bytes == null) return null;
            return (X509Certificate) CertificateFactory.getInstance("X.509")
                    .generateCertificate(new ByteArrayInputStream(bytes));
        } catch (Exception e) {
            return null;
        }
    }
}
