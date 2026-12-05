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
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONArray;
import org.json.JSONObject;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Every 15 minutes (the shortest Android allows), asks the server whether there is anything to
 * tell this phone, and shows it as a notification.
 * <ul>
 * <li>A mentor's or admin's app ({@code GET /api/auth/alerts}): past closing time the workshop
 * stays open, and the mentors still in (or every mentor, when none of the linked ones is) are
 * told; and a student wrote to the mentors. An older server without alerts: notifies when
 * anyone is still signed in after midnight, as before.
 * <li>A student's phone ({@code GET /api/student/me}): a mentor answered, a new announcement,
 * and each time the kiosk signed them in or out (or the workshop did, at closing time).
 * </ul>
 * Uses the app's sign-in or the phone's link, so it works while that is valid.
 */
public class LateNightJob extends JobService {
    private static final int JOB_ID = 8806;
    private static final String CHANNEL = "late_night";
    private static final String CHANNEL_MESSAGES = "messages";
    private static final String CHANNEL_PASSAGES = "passages";
    private static final String CHANNEL_ANNOUNCEMENTS = "announcements";
    private static final int NOTIFICATION_ID = 1;
    private static final int MESSAGE_ID = 2;
    private static final int PASSAGE_ID = 3;
    private static final int ANNOUNCEMENT_ID = 4;
    /** A sign-in older than this when the phone hears of it is not news any more. */
    private static final long PASSAGE_FRESH_MS = 2 * 60 * 60 * 1000L;
    /** Stands for this account's own person in the list of who was already notified about. */
    private static final String YOU = "\u0001you";

    public static void schedule(Context context) {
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
        NotificationManager notifications = context.getSystemService(NotificationManager.class);
        if (Server.url(context) == null || notifications == null || !notifications.areNotificationsEnabled()) return;
        if (Server.student(context) != null) {
            checkStudent(context, notifications);
            return;
        }
        if (!Cookies.get(context).has(Cookies.SESSION)) return;

        JSONObject alerts;
        try {
            alerts = Api.get(context).alerts();
        } catch (ApiException e) {
            if (e.status != 404) throw e;
            checkOldServer(context, notifications);
            return;
        }
        closing(context, notifications, alerts.optJSONObject("closing"));
        message(context, notifications, alerts.optJSONObject("messages"));
    }

    /** A student wrote and no mentor has read it yet: once per newest message. */
    private static void message(Context context, NotificationManager notifications, JSONObject message) {
        if (message == null) return;
        String key = "msg:" + message.optInt("latest_id");
        if (key.equals(Server.lastMessage(context))) return;
        Server.setLastMessage(context, key);
        int unread = message.optInt("unread", 1);
        String text = message.optString("body", "");
        if (unread > 1) text = context.getResources().getQuantityString(R.plurals.messages_unread, unread, unread) + " · " + text;
        Intent open = ScreenActivity.intent(context, ScreenActivity.THREAD)
                .putExtra(ScreenActivity.EXTRA_ID, message.optInt("person_id"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        showMessage(context, notifications, context.getString(R.string.notify_message_title, message.optString("full_name", "?")), text, open);
    }

    /** A student's phone: a sign-in or sign-out, an announcement, a mentor's answer. */
    private static void checkStudent(Context context, NotificationManager notifications) throws Exception {
        if (!Cookies.get(context).has(Cookies.STUDENT)) return;
        JSONObject me = Api.get(context).studentMe();
        passage(context, notifications, me.optJSONObject("last_passage"));
        announcement(context, notifications, me.optJSONObject("latest_announcement"));
        JSONObject reply = me.optJSONObject("latest_reply");
        if (me.optInt("unread_messages") == 0 || reply == null) return;
        String key = "reply:" + reply.optInt("id");
        if (key.equals(Server.lastMessage(context))) return;
        Server.setLastMessage(context, key);
        Intent open = new Intent(context, StudentActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        showMessage(context, notifications, context.getString(R.string.notify_reply_title, reply.optString("author_name", "?")),
                reply.optString("body", ""), open);
    }

    /**
     * "Signed in at 6:02 PM · Front door", once per sign-in or sign-out, while it is fresh. The
     * first look after linking (-1: never looked) only takes note of what is there.
     */
    private static void passage(Context context, NotificationManager notifications, JSONObject passage) {
        int told = Server.lastPassage(context);
        int id = passage == null ? 0 : passage.optInt("id");
        if (id <= told) return;
        Server.setLastPassage(context, id);
        Instant at = Json.instant(passage, "at");
        if (told < 0 || at == null || System.currentTimeMillis() - at.toEpochMilli() > PASSAGE_FRESH_MS) return;
        String time = Format.time(context, at);
        String camera = Json.str(passage, "camera");
        String title;
        String text;
        if ("in".equals(Json.str(passage, "direction"))) {
            title = context.getString(R.string.notify_signed_in, time);
            text = camera != null ? camera : context.getString(R.string.notify_signed_in_text);
        } else if (passage.optBoolean("auto")) {
            title = context.getString(R.string.notify_auto_out_title);
            text = context.getString(R.string.notify_auto_out_text, time);
        } else {
            title = context.getString(R.string.notify_signed_out, time);
            text = passage.optBoolean("by_mentor") ? context.getString(R.string.notify_signed_out_mentor)
                    : camera != null ? camera : context.getString(R.string.notify_signed_out_text);
        }
        Intent open = new Intent(context, StudentActivity.class)
                .putExtra(StudentActivity.EXTRA_TAB, StudentActivity.TAB_HOME)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        notify(context, notifications, CHANNEL_PASSAGES, R.string.channel_passages_name, R.string.channel_passages_text,
                NotificationManager.IMPORTANCE_DEFAULT, PASSAGE_ID, title, text, open, Notification.CATEGORY_STATUS);
    }

    /** A new announcement for this student, once. The first check after linking only takes note. */
    private static void announcement(Context context, NotificationManager notifications, JSONObject announcement) {
        int told = Server.lastAnnouncement(context);
        int id = announcement == null ? 0 : announcement.optInt("id");
        if (id <= told) return;
        Server.setLastAnnouncement(context, id);
        if (told < 0) return;
        Intent open = new Intent(context, StudentActivity.class)
                .putExtra(StudentActivity.EXTRA_TAB, StudentActivity.TAB_MESSAGES)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        notify(context, notifications, CHANNEL_ANNOUNCEMENTS, R.string.channel_announcements_name, R.string.channel_announcements_text,
                NotificationManager.IMPORTANCE_HIGH, ANNOUNCEMENT_ID,
                context.getString(R.string.notify_announcement_title, announcement.optString("author_name", "?")),
                announcement.optString("body", ""), open, Notification.CATEGORY_MESSAGE);
    }

    private static void notify(Context context, NotificationManager notifications, String channelId, int name, int description,
            int importance, int id, String title, String text, Intent open, String category) {
        NotificationChannel channel = new NotificationChannel(channelId, context.getString(name), importance);
        channel.setDescription(context.getString(description));
        notifications.createNotificationChannel(channel);
        PendingIntent tap = PendingIntent.getActivity(context, id, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification notification = new Notification.Builder(context, channelId)
                .setSmallIcon(R.drawable.ic_notification)
                .setColor(Ui.ACCENT)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setCategory(category)
                .setContentIntent(tap)
                .setAutoCancel(true)
                .build();
        notifications.notify(id, notification);
    }

    /** The student has the conversation open: what is on screen needs no notification. */
    public static void sawReply(Context context, JSONObject me) {
        JSONObject reply = me.optJSONObject("latest_reply");
        if (reply != null) Server.setLastMessage(context, "reply:" + reply.optInt("id"));
        NotificationManager notifications = context.getSystemService(NotificationManager.class);
        if (notifications != null) notifications.cancel(MESSAGE_ID);
    }

    private static void closing(Context context, NotificationManager notifications, JSONObject closing) {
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

    private static void showMessage(Context context, NotificationManager notifications, String title, String text, Intent open) {
        NotificationChannel channel = new NotificationChannel(
                CHANNEL_MESSAGES, context.getString(R.string.channel_messages_name), NotificationManager.IMPORTANCE_HIGH);
        channel.setDescription(context.getString(R.string.channel_messages_text));
        notifications.createNotificationChannel(channel);
        PendingIntent tap = PendingIntent.getActivity(
                context, MESSAGE_ID, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification notification = new Notification.Builder(context, CHANNEL_MESSAGES)
                .setSmallIcon(R.drawable.ic_notification)
                .setColor(Ui.ACCENT)
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setCategory(Notification.CATEGORY_MESSAGE)
                .setContentIntent(tap)
                .setAutoCancel(true)
                .build();
        notifications.notify(MESSAGE_ID, notification);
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
