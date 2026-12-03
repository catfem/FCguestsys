package org.frc8806.workshop.ui;

import android.app.Activity;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.util.LruCache;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.net.Api;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Face photos from the server (people's samples and unregistered faces), loaded once and kept
 * in memory while the app runs. They need the admin sign-in, so they are fetched through the
 * API rather than by URL.
 */
public final class Photos {
    public interface Loaded {
        void loaded(Bitmap bitmap);
    }

    private static final LruCache<String, Bitmap> CACHE = new LruCache<String, Bitmap>(12 * 1024 * 1024) {
        @Override
        protected int sizeOf(String key, Bitmap value) {
            return value.getByteCount();
        }
    };
    private static final Map<String, List<Loaded>> WAITING = new HashMap<>();

    private Photos() {}

    public static String sampleKey(int sampleId) {
        return "sample:" + sampleId;
    }

    public static String captureKey(int captureId) {
        return "capture:" + captureId;
    }

    /** The cached photo, or null. */
    public static Bitmap cached(String key) {
        return CACHE.get(key);
    }

    /** Drop a photo that changed or was deleted. */
    public static void forget(String key) {
        CACHE.remove(key);
    }

    /** Calls back on the main thread with the photo, or with null when there is none. */
    public static void load(Activity owner, String key, Loaded callback) {
        Bitmap hit = CACHE.get(key);
        if (hit != null) {
            callback.loaded(hit);
            return;
        }
        synchronized (WAITING) {
            List<Loaded> queue = WAITING.get(key);
            if (queue != null) {
                queue.add(callback);
                return;
            }
            queue = new ArrayList<>();
            queue.add(callback);
            WAITING.put(key, queue);
        }
        Api api = Api.get(owner);
        Async.run(owner, () -> {
            byte[] data = fetch(api, key);
            Bitmap bitmap = BitmapFactory.decodeByteArray(data, 0, data.length);
            if (bitmap == null) throw new java.io.IOException("Not an image");
            return bitmap;
        }, bitmap -> {
            CACHE.put(key, bitmap);
            deliver(key, bitmap);
        }, error -> deliver(key, null));
    }

    private static void deliver(String key, Bitmap bitmap) {
        List<Loaded> queue;
        synchronized (WAITING) {
            queue = WAITING.remove(key);
        }
        if (queue == null) return;
        for (Loaded callback : queue) callback.loaded(bitmap);
    }

    private static byte[] fetch(Api api, String key) throws java.io.IOException {
        String[] parts = key.split(":", 2);
        switch (parts[0]) {
            case "sample": return api.sampleImage(Integer.parseInt(parts[1]));
            case "capture": return api.capturePhoto(Integer.parseInt(parts[1]));
            default: throw new IllegalArgumentException(key);
        }
    }
}
