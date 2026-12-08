package org.frc8806.workshop.ui;

import android.content.Context;
import android.text.format.DateFormat;

import org.frc8806.workshop.R;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.FormatStyle;
import java.util.Locale;

/**
 * Times in the workshop's time zone (the server's FC_TIMEZONE, e.g. Asia/Taipei), durations,
 * and the names of roles, subteams and other codes the server sends.
 */
public final class Format {
    private static volatile ZoneId zone = ZoneId.systemDefault();

    private Format() {}

    /** The workshop's time zone, from the server; the phone's own until then. */
    public static void setZone(String id) {
        try {
            if (id != null && !id.isEmpty()) zone = ZoneId.of(id);
        } catch (Exception ignored) {
            // keep the previous zone
        }
    }

    public static ZoneId zone() {
        return zone;
    }

    public static Locale locale(Context context) {
        return context.getResources().getConfiguration().getLocales().get(0);
    }

    public static LocalDate today() {
        return LocalDate.now(zone);
    }

    /** 7:05 PM, 下午7:05. */
    public static String time(Context context, Instant at) {
        if (at == null) return "—";
        return DateTimeFormatter.ofLocalizedTime(FormatStyle.SHORT).withLocale(locale(context)).withZone(zone).format(at);
    }

    /** Today, 7:05 PM · Yesterday, 7:05 PM · Dec 1, 7:05 PM. */
    public static String when(Context context, Instant at) {
        if (at == null) return context.getString(R.string.time_never);
        ZonedDateTime local = at.atZone(zone);
        LocalDate day = local.toLocalDate();
        String time = time(context, at);
        if (day.equals(today())) return context.getString(R.string.time_today, time);
        if (day.equals(today().minusDays(1))) return context.getString(R.string.time_yesterday, time);
        return day(context, day, day.getYear() != today().getYear()) + ", " + time;
    }

    /** Dec 1 or 12月1日 (with the year when asked). */
    public static String day(Context context, LocalDate day, boolean withYear) {
        Locale locale = locale(context);
        String pattern = DateFormat.getBestDateTimePattern(locale, withYear ? "yMMMd" : "MMMd");
        return DateTimeFormatter.ofPattern(pattern, locale).format(day);
    }

    /** Thursday, December 3 · 12月3日星期四. */
    public static String longDay(Context context, LocalDate day) {
        Locale locale = locale(context);
        String pattern = DateFormat.getBestDateTimePattern(locale, "EEEEMMMMd");
        return DateTimeFormatter.ofPattern(pattern, locale).format(day);
    }

    /** December 2026 · 2026年12月. */
    public static String month(Context context, LocalDate month) {
        Locale locale = locale(context);
        String pattern = DateFormat.getBestDateTimePattern(locale, "yMMMM");
        return DateTimeFormatter.ofPattern(pattern, locale).format(month);
    }

    public static LocalDate localDay(Instant at) {
        return at.atZone(zone).toLocalDate();
    }

    /** 2 h 15 min, 45 min, 3 h. */
    public static String duration(Context context, long seconds) {
        long minutes = Math.max(0, seconds) / 60;
        long h = minutes / 60;
        long m = minutes % 60;
        if (h == 0) return context.getString(R.string.duration_m, m);
        if (m == 0) return context.getString(R.string.duration_h, h);
        return context.getString(R.string.duration_hm, h, m);
    }

    /** Hours with one decimal, for tables: 12.5. */
    public static String hours(long seconds) {
        return String.format(Locale.ROOT, "%.1f", seconds / 3600.0);
    }

    public static String percent(double similarity) {
        return Math.round(similarity * 100) + "%";
    }

    /* ----------------------------------------------------------------- names */

    public static String role(Context context, String role) {
        if (role == null) return "";
        switch (role) {
            case "student": return context.getString(R.string.role_student);
            case "mentor": return context.getString(R.string.role_mentor);
            case "visiting_team": return context.getString(R.string.role_visiting_team);
            case "sponsor": return context.getString(R.string.role_sponsor);
            case "parent": return context.getString(R.string.role_parent);
            case "alumni": return context.getString(R.string.role_alumni);
            case "visitor": return context.getString(R.string.role_visitor);
            default: return role;
        }
    }

    /** "Programming, Engineering", or "Every team" for none. */
    public static String teams(Context context, org.json.JSONArray subteams) {
        if (subteams == null || subteams.length() == 0) return context.getString(R.string.student_every_team);
        java.util.List<String> names = new java.util.ArrayList<>();
        for (int i = 0; i < subteams.length(); i++) names.add(subteam(context, subteams.optString(i)));
        return String.join(context.getString(R.string.name_separator), names);
    }

    public static String subteam(Context context, String subteam) {
        if (subteam == null) return "";
        switch (subteam) {
            case "marketing": return context.getString(R.string.subteam_marketing);
            case "engineering": return context.getString(R.string.subteam_engineering);
            case "programming": return context.getString(R.string.subteam_programming);
            default: return subteam;
        }
    }

    public static String status(Context context, String status) {
        if (status == null) return "";
        switch (status) {
            case "active": return context.getString(R.string.status_active);
            case "pending": return context.getString(R.string.status_pending);
            case "disabled": return context.getString(R.string.status_disabled);
            case "expired": return context.getString(R.string.status_expired);
            default: return status;
        }
    }

    public static String type(Context context, String type) {
        return "guest".equals(type) ? context.getString(R.string.type_guest) : context.getString(R.string.type_user);
    }

    public static String accountRole(Context context, String role) {
        if ("admin".equals(role)) return context.getString(R.string.account_role_admin);
        if ("mentor".equals(role)) return context.getString(R.string.account_role_mentor);
        return context.getString(R.string.account_role_viewer);
    }

    /** Why the kiosk refused someone, or why an exit was recorded for them. */
    public static String reason(Context context, String code, String fallback) {
        if (code == null) return fallback == null ? "" : fallback;
        switch (code) {
            case "disabled": return context.getString(R.string.reason_disabled);
            case "pending": return context.getString(R.string.reason_pending);
            case "expired": return context.getString(R.string.reason_expired);
            case "closing": return context.getString(R.string.reason_closing);
            case "unregistered": return context.getString(R.string.reason_unregistered);
            case "admin_sign_out": return context.getString(R.string.reason_admin_sign_out);
            case "spoof": return context.getString(R.string.reason_spoof);
            case "wrong_person": return context.getString(R.string.reason_wrong_person);
            default: return fallback == null ? code : fallback;
        }
    }

    /** "Student · Engineering", "Mentor", "Sponsor · Zebra Technologies". */
    public static String roleLine(Context context, String role, String subteam, String extra) {
        StringBuilder out = new StringBuilder(role(context, role));
        String second = subteam != null ? subteam(context, subteam) : extra;
        if (second != null && !second.isEmpty()) {
            if (out.length() > 0) out.append(" · ");
            out.append(second);
        }
        return out.toString();
    }
}
