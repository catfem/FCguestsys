package org.frc8806.workshop.net;

import org.json.JSONArray;
import org.json.JSONObject;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;

/** Null-safe reading of the server's JSON (Android's optString turns null into "null"). */
public final class Json {
    private Json() {}

    /** The string at {@code key}, or null when it is missing, null or empty. */
    public static String str(JSONObject json, String key) {
        if (json == null || json.isNull(key)) return null;
        String value = json.optString(key, "");
        return value.isEmpty() ? null : value;
    }

    public static String str(JSONObject json, String key, String fallback) {
        String value = str(json, key);
        return value == null ? fallback : value;
    }

    public static int integer(JSONObject json, String key, int fallback) {
        if (json == null || json.isNull(key)) return fallback;
        return json.optInt(key, fallback);
    }

    /** An int, or null when missing or null. */
    public static Integer optInteger(JSONObject json, String key) {
        if (json == null || json.isNull(key) || !json.has(key)) return null;
        return json.optInt(key);
    }

    public static Double optDouble(JSONObject json, String key) {
        if (json == null || json.isNull(key) || !json.has(key)) return null;
        return json.optDouble(key);
    }

    /** A UTC timestamp such as 2026-12-03T07:39:00.123456Z, or null. */
    public static Instant instant(JSONObject json, String key) {
        String value = str(json, key);
        if (value == null) return null;
        try {
            return Instant.parse(value);
        } catch (Exception e) {
            return null;
        }
    }

    public static List<JSONObject> objects(JSONArray array) {
        List<JSONObject> out = new ArrayList<>();
        if (array == null) return out;
        for (int i = 0; i < array.length(); i++) {
            JSONObject item = array.optJSONObject(i);
            if (item != null) out.add(item);
        }
        return out;
    }

    public static List<JSONObject> objects(JSONObject json, String key) {
        return objects(json == null ? null : json.optJSONArray(key));
    }

    public static List<String> strings(JSONArray array) {
        List<String> out = new ArrayList<>();
        if (array == null) return out;
        for (int i = 0; i < array.length(); i++) {
            if (!array.isNull(i)) out.add(array.optString(i));
        }
        return out;
    }
}
