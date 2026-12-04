package org.frc8806.workshop.net;

import android.content.Context;
import android.content.SharedPreferences;

import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.TreeMap;

/**
 * The cookies the server sets, kept across restarts (in practice the admin session,
 * {@code fc_admin}, or a student's phone link, {@code fc_student}). There is only ever one
 * server, so cookies are kept by name alone.
 */
public final class Cookies {
    public static final String SESSION = "fc_admin";
    /** A student's phone (student mode): which student it is linked to. */
    public static final String STUDENT = "fc_student";
    private static final String PREFS = "cookies";
    private static final String SEPARATOR = "\n";

    private static Cookies instance;

    private final SharedPreferences prefs;
    /** name -> value and expiry (epoch millis, or 0 for "until the server says otherwise"). */
    private final Map<String, String[]> jar = new TreeMap<>();

    private Cookies(Context context) {
        prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        for (Map.Entry<String, ?> entry : prefs.getAll().entrySet()) {
            String[] parts = String.valueOf(entry.getValue()).split(SEPARATOR, 2);
            if (parts.length == 2) jar.put(entry.getKey(), parts);
        }
    }

    public static synchronized Cookies get(Context context) {
        if (instance == null) instance = new Cookies(context.getApplicationContext());
        return instance;
    }

    /** The Cookie request header, or null when there is nothing to send. */
    public synchronized String header() {
        long now = System.currentTimeMillis();
        StringBuilder out = new StringBuilder();
        for (Map.Entry<String, String[]> entry : jar.entrySet()) {
            long expires = parseLong(entry.getValue()[1]);
            if (expires != 0 && expires < now) continue;
            if (out.length() > 0) out.append("; ");
            out.append(entry.getKey()).append('=').append(entry.getValue()[0]);
        }
        return out.length() == 0 ? null : out.toString();
    }

    public synchronized boolean has(String name) {
        String[] cookie = jar.get(name);
        if (cookie == null) return false;
        long expires = parseLong(cookie[1]);
        return expires == 0 || expires >= System.currentTimeMillis();
    }

    /** Take in the Set-Cookie headers of a response. */
    public synchronized void store(List<String> setCookies) {
        if (setCookies.isEmpty()) return;
        SharedPreferences.Editor edit = prefs.edit();
        for (String header : setCookies) {
            String[] attributes = header.split(";");
            int eq = attributes[0].indexOf('=');
            if (eq <= 0) continue;
            String name = attributes[0].substring(0, eq).trim();
            String value = attributes[0].substring(eq + 1).trim();
            long expires = 0;
            boolean delete = value.isEmpty() || "null".equals(value);
            for (int i = 1; i < attributes.length; i++) {
                String attribute = attributes[i].trim();
                String lower = attribute.toLowerCase(Locale.ROOT);
                if (lower.startsWith("max-age=")) {
                    long seconds = parseLong(attribute.substring(8).trim());
                    if (seconds <= 0) delete = true;
                    else expires = System.currentTimeMillis() + seconds * 1000;
                } else if (lower.startsWith("expires=") && expires == 0) {
                    long at = parseDate(attribute.substring(8).trim());
                    if (at > 0 && at <= System.currentTimeMillis()) delete = true;
                    else if (at > 0) expires = at;
                }
            }
            if (delete) {
                jar.remove(name);
                edit.remove(name);
            } else {
                jar.put(name, new String[] {value, Long.toString(expires)});
                edit.putString(name, value + SEPARATOR + expires);
            }
        }
        edit.apply();
    }

    /** Sign out of the admin panel. */
    public synchronized void clearSession() {
        jar.remove(SESSION);
        prefs.edit().remove(SESSION).apply();
    }

    public synchronized void clear(String name) {
        jar.remove(name);
        prefs.edit().remove(name).apply();
    }

    public synchronized void clearAll() {
        jar.clear();
        prefs.edit().clear().apply();
    }

    private static long parseLong(String text) {
        try {
            return Long.parseLong(text);
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    private static long parseDate(String text) {
        try {
            return ZonedDateTime.parse(text, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant().toEpochMilli();
        } catch (Exception e) {
            return 0;
        }
    }
}
