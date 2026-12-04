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

import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.ApiException;
import org.frc8806.workshop.net.Cookies;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Every 15 minutes (the shortest Android allows), asks the server what to tell this account
 * ({@code GET /api/auth/alerts}): past closing time the workshop stays open, and the mentors
 * still in (or every mentor, when none of the linked ones is) get a notification. Uses the
 * app's sign-in, so it works while that is valid. An older server without alerts: notifies
 * when anyone is still signed in after midnight, as before.
 */
public class LateNightJob extends JobService {
    private static final int JOB_ID = 8806;
    private static final String CHANNEL = "late_night";
    private static final int NOTIFICATION_ID = 1;
    /** Stands for this account's own person in the list of who was already notified about. */
    private static final String YOU = "\u0001you";

    public static void schedule(Context context) {
        JobScheduler scheduler = context.getSystemService(JobScheduler.class);
        if (scheduler == null) return;
        // The alerts read the admin pages: not for a student's phone.
        if (!Server.alerts(context) || Server.url(context) == null || Server.student(context) != null) {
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
        NotificationManager notifications = context.getSystemService(NotificationManager.class);
        if (Server.url(context) == null || notifications == null || !notifications.areNotificationsEnabled()) return;
        if (!Cookies.get(context).has(Cookies.SESSION)) return;

        JSONObject alerts;
        try {
            alerts = Api.get(context).alerts();
        } catch (ApiException e) {
            if (e.status != 404) throw e;
            checkOldServer(context, notifications);
            return;
        }
        JSONObject closing = alerts.optJSONObject("closing");
        if (closing == null) {
            Server.setLastAlert(context, "");
            return;
        }
        boolean you = closing.optBoolean("you_are_inside");
        List<String> others = new ArrayList<>();
        JSONArray names = closing.optJSONArray("others");
        for (int i = 0; names != null && i < names.length(); i++) others.add(names.optString(i));
        // Once a night; again only when someone new comes in (or you come back).
        String day = closing.optString("day", "");
        List<String> now = new ArrayList<>(others);
        if (you) now.add(YOU);
        String told = Server.lastAlert(context);
        List<String> before = new ArrayList<>();
        if (told.startsWith(day + "|")) before.addAll(Arrays.asList(told.substring(day.length() + 1).split("\n", -1)));
        if (before.containsAll(now)) return;
        before.removeAll(now);
        now.addAll(before);
        Server.setLastAlert(context, day + "|" + String.join("\n", now));

        String who = String.join(context.getString(R.string.name_separator), others);
        String text = !you ? context.getString(R.string.closing_others, who)
                : others.isEmpty() ? context.getString(R.string.closing_you_last)
                : context.getString(R.string.closing_you_and, who);
        show(context, notifications, context.getString(R.string.closing_title, closing.optString("closing_time")), text);
    }

    /** A server from before alerts: anyone still signed in after midnight. */
    private static void checkOldServer(Context context, NotificationManager notifications) throws Exception {
        JSONObject report = Api.get(context).presence();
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
        String who = String.join(context.getString(R.string.name_separator), names);
        show(context, notifications, context.getResources().getQuantityString(R.plurals.late_title, names.size(), names.size()),
                context.getString(R.string.late_text, who));
    }

    private static void show(Context context, NotificationManager notifications, String title, String text) {
        NotificationChannel channel = new NotificationChannel(
                CHANNEL, context.getString(R.string.channel_name), NotificationManager.IMPORTANCE_HIGH);
        channel.setDescription(context.getString(R.string.channel_text));
        notifications.createNotificationChannel(channel);

        Intent open = new Intent(context, MainActivity.class)
                .putExtra(MainActivity.EXTRA_TAB, MainActivity.TAB_PRESENCE)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent tap = PendingIntent.getActivity(
                context, 0, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification notification = new Notification.Builder(context, CHANNEL)
                .setSmallIcon(R.drawable.ic_notification)
                .setColor(Ui.ACCENT)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setCategory(Notification.CATEGORY_STATUS)
                .setContentIntent(tap)
                .setAutoCancel(true)
                .build();
        notifications.notify(NOTIFICATION_ID, notification);
    }
}
