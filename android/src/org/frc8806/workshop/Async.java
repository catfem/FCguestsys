package org.frc8806.workshop;

import android.app.Activity;
import android.os.Handler;
import android.os.Looper;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Runs server calls off the main thread and hands the answer back on it, unless the screen that
 * asked has gone away in the meantime.
 */
public final class Async {
    public interface Work<T> {
        T run() throws Exception;
    }

    public interface Done<T> {
        void done(T result);
    }

    public interface Failed {
        void failed(Exception error);
    }

    private static final AtomicInteger COUNT = new AtomicInteger();
    private static final ExecutorService POOL = Executors.newFixedThreadPool(4, task -> {
        Thread thread = new Thread(task, "server-" + COUNT.incrementAndGet());
        thread.setDaemon(true);
        return thread;
    });
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private Async() {}

    public static <T> Future<?> run(Activity owner, Work<T> work, Done<T> done, Failed failed) {
        return POOL.submit(() -> {
            try {
                T result = work.run();
                post(owner, () -> done.done(result));
            } catch (Exception error) {
                post(owner, () -> failed.failed(error));
            }
        });
    }

    public static void post(Activity owner, Runnable action) {
        MAIN.post(() -> {
            if (owner == null || !owner.isDestroyed()) action.run();
        });
    }

    public static void later(Runnable action, long delayMs) {
        MAIN.postDelayed(action, delayMs);
    }

    public static void cancel(Runnable action) {
        MAIN.removeCallbacks(action);
    }
}
