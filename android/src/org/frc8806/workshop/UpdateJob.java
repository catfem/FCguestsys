package org.frc8806.workshop;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;

/**
 * Looks for a new version of the app every 6 hours (and soon after the app is opened when it has
 * not looked for a while), and installs it while nobody is using the app. See {@link Updater}.
 */
public class UpdateJob extends JobService {
    private static final int EVERY_ID = 8807;
    private static final int SOON_ID = 8808;
    static final long EVERY_MS = 6 * 60 * 60 * 1000L;

    /** Keeps the job scheduled while automatic updates are on; does not move a schedule already set. */
    public static void schedule(Context context) {
        JobScheduler scheduler = context.getSystemService(JobScheduler.class);
        if (scheduler == null) return;
        if (!Updater.enabled() || !Updater.automatic(context)) {
            scheduler.cancel(EVERY_ID);
            scheduler.cancel(SOON_ID);
            return;
        }
        JobInfo pending = scheduler.getPendingJob(EVERY_ID);
        if (pending == null || pending.getIntervalMillis() != EVERY_MS) {
            scheduler.schedule(new JobInfo.Builder(EVERY_ID, new ComponentName(context, UpdateJob.class))
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setPeriodic(EVERY_MS)
                    .setPersisted(true)
                    .build());
        }
        // Not looked for a while (a new phone, or one that was off): now, not in up to 6 hours.
        if (System.currentTimeMillis() - Updater.checkedAt(context) > EVERY_MS && scheduler.getPendingJob(SOON_ID) == null) {
            soon(context, 0);
        }
    }

    /** Look (and install) once, after {@code delayMs}. */
    static void soon(Context context, long delayMs) {
        JobScheduler scheduler = context.getSystemService(JobScheduler.class);
        if (scheduler == null || !Updater.enabled() || !Updater.automatic(context)) return;
        scheduler.schedule(new JobInfo.Builder(SOON_ID, new ComponentName(context, UpdateJob.class))
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setMinimumLatency(delayMs)
                .setPersisted(true)
                .build());
    }

    @Override
    public boolean onStartJob(JobParameters params) {
        new Thread(() -> {
            Updater.inBackground(getApplicationContext());
            jobFinished(params, false);
        }, "update-check").start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return true;
    }
}
