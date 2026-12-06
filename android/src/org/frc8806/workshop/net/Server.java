package org.frc8806.workshop.net;

import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;

import java.security.MessageDigest;
import java.security.cert.X509Certificate;
import java.util.Locale;

/** The server this phone uses, the certificate it trusts, and the alert settings. */
public final class Server {
    private static final String PREFS = "server";
    private static final String KEY_URL = "url";
    private static final String KEY_PIN = "pin";
    private static final String KEY_ALERTS = "alerts";
    private static final String KEY_LAST_ALERT = "last_alert";
    private static final String KEY_LAST_MESSAGE = "last_message";
    private static final String KEY_LAST_PASSAGE = "last_passage";
    private static final String KEY_LAST_ANNOUNCEMENT = "last_announcement";
    private static final String KEY_ASKED_NOTIFICATIONS = "asked_notifications";
    private static final String KEY_USERNAME = "username";
    private static final String KEY_STUDENT = "student";

    private Server() {}

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /** Base address such as https://192.168.1.20:8000, or null before setup. */
    public static String url(Context context) {
        return prefs(context).getString(KEY_URL, null);
    }

    /** SHA-256 fingerprint of the self-signed certificate this phone trusts, or null. */
    public static String pin(Context context) {
        return prefs(context).getString(KEY_PIN, null);
    }

    /** Use another server (or the same one with a new certificate). */
    public static void save(Context context, String url, String pin) {
        String old = url(context);
        SharedPreferences.Editor edit = prefs(context).edit().putString(KEY_URL, url).putString(KEY_PIN, pin);
        // Sign-ins and a student link belong to the old server.
        if (old != null && !old.equals(url)) {
            Cookies.get(context).clearAll();
            edit.remove(KEY_STUDENT).remove(KEY_LAST_PASSAGE).remove(KEY_LAST_ANNOUNCEMENT);
        }
        edit.apply();
        Api.get(context).reset();
    }

    /**
     * The student this phone is linked to (student mode: name, member ID, subteam, as last seen),
     * or null when the app is used with an account.
     */
    public static org.json.JSONObject student(Context context) {
        String saved = prefs(context).getString(KEY_STUDENT, null);
        if (saved == null) return null;
        try {
            return new org.json.JSONObject(saved);
        } catch (org.json.JSONException e) {
            return null;
        }
    }

    /** Student mode for this student (null leaves it). */
    public static void setStudent(Context context, org.json.JSONObject student) {
        SharedPreferences.Editor edit = prefs(context).edit();
        if (student == null) edit.remove(KEY_STUDENT).remove(KEY_LAST_PASSAGE).remove(KEY_LAST_ANNOUNCEMENT);
        else edit.putString(KEY_STUDENT, student.toString());
        edit.apply();
    }

    /**
     * A QR code's certificate pin (SHA-256 of the certificate, base64url without padding) as the
     * fingerprint this app keeps ("AB:CD:..."); null when it is not one.
     */
    public static String pinFromQr(String pin) {
        if (pin == null || pin.isEmpty()) return null;
        byte[] digest;
        try {
            digest = android.util.Base64.decode(pin, android.util.Base64.URL_SAFE | android.util.Base64.NO_PADDING | android.util.Base64.NO_WRAP);
        } catch (IllegalArgumentException e) {
            return null;
        }
        if (digest.length != 32) return null;
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < digest.length; i++) {
            if (i > 0) out.append(':');
            out.append(String.format(Locale.ROOT, "%02X", digest[i]));
        }
        return out.toString();
    }

    public static boolean alerts(Context context) {
        return prefs(context).getBoolean(KEY_ALERTS, true);
    }

    public static void setAlerts(Context context, boolean on) {
        prefs(context).edit().putBoolean(KEY_ALERTS, on).apply();
    }

    public static String lastAlert(Context context) {
        return prefs(context).getString(KEY_LAST_ALERT, "");
    }

    public static void setLastAlert(Context context, String key) {
        prefs(context).edit().putString(KEY_LAST_ALERT, key).apply();
    }

    /** The last message notified about ("msg:12" on a mentor's phone, "reply:12" on a student's). */
    public static String lastMessage(Context context) {
        return prefs(context).getString(KEY_LAST_MESSAGE, "");
    }

    public static void setLastMessage(Context context, String key) {
        prefs(context).edit().putString(KEY_LAST_MESSAGE, key).apply();
    }

    /**
     * A student's phone: the newest sign-in or sign-out already shown or told about (its id); 0
     * when there was none, -1 before the phone first looked.
     */
    public static int lastPassage(Context context) {
        return prefs(context).getInt(KEY_LAST_PASSAGE, -1);
    }

    public static void setLastPassage(Context context, int id) {
        prefs(context).edit().putInt(KEY_LAST_PASSAGE, id).apply();
    }

    /** A student's phone: the newest announcement already shown or told about, as {@link #lastPassage}. */
    public static int lastAnnouncement(Context context) {
        return prefs(context).getInt(KEY_LAST_ANNOUNCEMENT, -1);
    }

    public static void setLastAnnouncement(Context context, int id) {
        prefs(context).edit().putInt(KEY_LAST_ANNOUNCEMENT, id).apply();
    }

    /** The last username that signed in here, to fill in the sign-in form. */
    public static String lastUsername(Context context) {
        return prefs(context).getString(KEY_USERNAME, "");
    }

    public static void setLastUsername(Context context, String username) {
        prefs(context).edit().putString(KEY_USERNAME, username).apply();
    }

    /** True the first time only: ask for notification permission once, not on every start. */
    public static boolean firstNotificationAsk(Context context) {
        boolean first = !prefs(context).getBoolean(KEY_ASKED_NOTIFICATIONS, false);
        prefs(context).edit().putBoolean(KEY_ASKED_NOTIFICATIONS, true).apply();
        return first;
    }

    /**
     * Clean up what someone typed: trims, drops a trailing slash and anything after the host
     * and port. Returns null when it is not an address at all.
     */
    public static String clean(String input) {
        String text = input == null ? "" : input.trim();
        if (text.isEmpty()) return null;
        boolean hasScheme = text.startsWith("http://") || text.startsWith("https://");
        Uri uri = Uri.parse(hasScheme ? text : "https://" + text);
        if (uri.getHost() == null || uri.getHost().isEmpty()) return null;
        String base = uri.getScheme() + "://" + uri.getHost() + (uri.getPort() > 0 ? ":" + uri.getPort() : "");
        return hasScheme ? base : base.substring("https://".length());
    }

    public static String fingerprint(X509Certificate certificate) {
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
}
