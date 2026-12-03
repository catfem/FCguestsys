package org.frc8806.workshop;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.webkit.CookieManager;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;

/**
 * Every 15 minutes (the shortest Android allows), asks the server who is in the workshop and
 * notifies when someone is still signed in after midnight. Uses the admin session from the
 * app's web view, so it works while that sign-in is valid.
 */
public class LateNightJob extends JobService {
    private static final int JOB_ID = 8806;
    private static final String CHANNEL = "late_night";
    private static final int NOTIFICATION_ID = 1;

    static void schedule(Context context) {
        JobScheduler scheduler = context.getSystemService(JobScheduler.class);
        if (scheduler == null) return;
        if (!Server.alerts(context) || Server.url(context) == null) {
            scheduler.cancel(JOB_ID);
            return;
        }
        JobInfo job = new JobInfo.Builder(JOB_ID, new ComponentName(context, LateNightJob.class))
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPeriodic(15 * 60 * 1000L)
                .setPersisted(true)
                .build();
        scheduler.schedule(job);
    }

    @Override
    public boolean onStartJob(JobParameters params) {
        new Thread(() -> {
            try {
                check(getApplicationContext());
            } catch (Exception ignored) {
                // Off the workshop network, signed out, or the server is down: try next time.
            }
            jobFinished(params, false);
        }, "late-night-check").start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        return true;
    }

    static void check(Context context) throws Exception {
        String base = Server.url(context);
        NotificationManager notifications = context.getSystemService(NotificationManager.class);
        if (base == null || notifications == null || !notifications.areNotificationsEnabled()) return;
        String cookie = CookieManager.getInstance().getCookie(base + "/admin");
        if (cookie == null || cookie.isEmpty()) return;

        Http.Response response = Http.get(base + "/api/admin/presence", cookie, Server.pin(context));
        if (response.code != 200) return;
        JSONObject report = new JSONObject(response.body);
        JSONArray inside = report.optJSONArray("inside");
        if (!report.optBoolean("is_night") || inside == null || inside.length() == 0) {
            Server.setLastAlert(context, "");
            return;
        }
        List<String> names = new ArrayList<>();
        for (int i = 0; i < inside.length(); i++) names.add(inside.getJSONObject(i).optString("full_name"));
        // Once per night and set of people: a new name notifies again, the same list does not.
        String night = report.optString("now", "");
        String key = (night.length() >= 10 ? night.substring(0, 10) : night) + "|" + String.join(",", names);
        if (key.equals(Server.lastAlert(context))) return;
        Server.setLastAlert(context, key);
        notify(context, notifications, names);
    }

    private static void notify(Context context, NotificationManager notifications, List<String> names) {
        NotificationChannel channel = new NotificationChannel(
                CHANNEL, context.getString(R.string.channel_name), NotificationManager.IMPORTANCE_HIGH);
        channel.setDescription(context.getString(R.string.channel_text));
        notifications.createNotificationChannel(channel);

        Intent open = new Intent(context, MainActivity.class)
                .putExtra(MainActivity.EXTRA_TAB, MainActivity.TAB_PRESENCE)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent tap = PendingIntent.getActivity(
                context, 0, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        String who = String.join(context.getString(R.string.name_separator), names);
        Notification notification = new Notification.Builder(context, CHANNEL)
                .setSmallIcon(R.drawable.ic_notification)
                .setColor(Ui.ACCENT)
                .setContentTitle(context.getResources().getQuantityString(R.plurals.late_title, names.size(), names.size()))
                .setContentText(context.getString(R.string.late_text, who))
                .setStyle(new Notification.BigTextStyle().bigText(context.getString(R.string.late_text, who)))
                .setCategory(Notification.CATEGORY_STATUS)
                .setContentIntent(tap)
                .setAutoCancel(true)
                .build();
        notifications.notify(NOTIFICATION_ID, notification);
    }
}
