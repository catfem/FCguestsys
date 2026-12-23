package org.frc8806.workshop.student;

import android.view.Gravity;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.PrivacyPanel;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.StudentActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.ApiException;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.time.LocalDate;
import java.util.List;

/**
 * The student's home: in or out (and since when), how many are in the workshop now, their hours
 * and points, their next classes, the newest announcements and the days they said they can't come.
 * At the bottom, their member card, their own login (both for the team website) and this phone.
 */
public final class HomeTab extends Screen<JSONObject> {
    private final StudentActivity student;
    /** Their own login, loaded once and again after a change; NONE on a server without logins. */
    private volatile JSONObject login;
    private static final JSONObject NONE = new JSONObject();

    public HomeTab(StudentActivity activity) {
        super(activity);
        student = activity;
    }

    @Override
    public CharSequence title() {
        return str(R.string.student_tab_home);
    }

    @Override
    protected int refreshSeconds() {
        return 30; // how many are in changes
    }

    @Override
    protected JSONObject fetch(Api api) throws Exception {
        JSONObject home = api.studentHome();
        JSONObject own = login;
        if (own == null) {
            try {
                own = api.studentLogin();
            } catch (ApiException e) {
                if (e.status != 404) throw e;
                own = NONE; // an older server: no logins of their own
            }
            login = own;
        }
        if (own != NONE) home.put("login", own);
        return home;
    }

    @Override
    protected void render(JSONObject home) {
        Format.setZone(Json.str(home, "timezone"));
        JSONObject me = home.optJSONObject("me");
        if (me == null) me = new JSONObject();
        Server.setStudent(activity, me);
        JSONObject passage = me.optJSONObject("last_passage");
        // Seen here: no notification for it. Notifications are only for what comes after.
        Server.setLastPassage(activity, Math.max(Server.lastPassage(activity), passage == null ? 0 : passage.optInt("id")));
        JSONObject latest = me.optJSONObject("latest_announcement");
        Server.setLastAnnouncement(activity, Math.max(Server.lastAnnouncement(activity), latest == null ? 0 : latest.optInt("id")));

        // Who and where.
        add(Ui.eyebrow(activity, str(R.string.student_kicker)), 4);
        add(Ui.title(activity, Json.str(me, "full_name", "?"), 30), 6);
        String memberId = Json.str(me, "member_id");
        String subteam = Json.str(me, "subteam");
        StringBuilder line = new StringBuilder();
        if (memberId != null) line.append(memberId);
        if (subteam != null) line.append(line.length() > 0 ? " · " : "").append(Format.subteam(activity, subteam));
        if (line.length() > 0) add(Ui.mono(activity, line, Ui.MUTED), 6);
        boolean inside = me.optBoolean("is_inside");
        LinearLayout state = Ui.row(activity);
        state.setGravity(Gravity.CENTER_VERTICAL);
        state.addView(Ui.badge(activity, str(inside ? R.string.student_inside : R.string.student_outside), inside ? Ui.Tone.ACCENT : Ui.Tone.NEUTRAL));
        add(state, 14);
        String last = Views.passage(activity, passage);
        if (last != null) {
            TextView lastView = Ui.small(activity, last);
            if (passage.optBoolean("auto")) lastView.setTextColor(Ui.DANGER_FG);
            add(lastView, 8);
        }

        // How many are in.
        JSONObject workshop = home.optJSONObject("workshop");
        if (workshop == null) workshop = new JSONObject();
        add(Ui.section(activity, str(R.string.student_now_title), null), 28);
        LinearLayout counts = Ui.row(activity);
        int[] values = {workshop.optInt("students_inside"), workshop.optInt("mentors_inside"), workshop.optInt("guests_inside")};
        int[] labels = {R.string.student_now_students, R.string.student_now_mentors, R.string.student_now_guests};
        for (int i = 0; i < values.length; i++) {
            LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1);
            if (i > 0) params.leftMargin = Ui.dp(activity, 10);
            counts.addView(Ui.stat(activity, str(labels[i]), Integer.toString(values[i]), null, false), params);
        }
        add(counts, 14);

        // Hours and points.
        JSONObject hours = home.optJSONObject("hours");
        if (hours == null) hours = new JSONObject();
        add(Ui.section(activity, str(R.string.student_hours_title), null), 28);
        LinearLayout tiles = Views.pairs(activity,
                Ui.stat(activity, str(R.string.student_today), Views.hours(activity, hours.optLong("today")), null, false),
                Ui.stat(activity, str(R.string.student_week), Views.hours(activity, hours.optLong("week")), null, false),
                Ui.stat(activity, str(R.string.student_season), Views.hours(activity, hours.optLong("season")), null, false),
                Ui.stat(activity, str(R.string.student_points), Integer.toString(home.optInt("points")), null, false));
        tiles.setClickable(true);
        tiles.setOnClickListener(v -> student.select(StudentActivity.TAB_HOURS));
        add(tiles, 14);

        // Next classes.
        add(Ui.section(activity, str(R.string.student_next_classes), null), 28);
        List<JSONObject> classes = Json.objects(home, "next_classes");
        if (classes.isEmpty()) add(Ui.empty(activity, str(R.string.student_no_classes_soon)), 0);
        for (JSONObject item : classes) {
            LocalDate day = LocalDate.parse(Json.str(item, "day"));
            add(Views.classRow(activity, item, true, false, v -> student.showDay(day)), 10);
        }

        // Days they can't come.
        List<JSONObject> absences = Json.objects(home, "absences");
        if (!absences.isEmpty()) {
            add(Ui.section(activity, str(R.string.student_cant_come_title), null), 28);
            for (JSONObject absence : absences) {
                LocalDate day = LocalDate.parse(Json.str(absence, "day"));
                String reason = Json.str(absence, "reason");
                String text = Format.longDay(activity, day) + (reason == null || reason.isEmpty() ? "" : " · " + reason);
                TextView row = Ui.body(activity, text);
                row.setBackground(Ui.pressable());
                int pad = Ui.dp(activity, 6);
                row.setPadding(0, pad, 0, pad);
                row.setOnClickListener(v -> student.showDay(day));
                add(row, 4);
            }
        }

        // Announcements.
        List<JSONObject> news = Json.objects(home, "announcements");
        add(Ui.section(activity, str(R.string.student_announcements), null), 28);
        if (news.isEmpty()) add(Ui.empty(activity, str(R.string.student_no_announcements)), 0);
        for (JSONObject item : news) add(Views.announcement(activity, item), 10);
        if (!news.isEmpty()) {
            TextView all = Ui.button(activity, str(R.string.student_all_messages), Ui.Tone.QUIET);
            all.setOnClickListener(v -> student.select(StudentActivity.TAB_MESSAGES));
            body.addView(all, Ui.wrapTop(activity, 6));
        }
        student.markMessages(me.optInt("unread_messages") > 0);

        // Their member card, when the server is linked to the team website.
        JSONObject card = home.optJSONObject("member_card");
        if (card != null) {
            Ui.addRule(body, 32);
            add(CardSection.view(student, card), 20);
        }

        // Their own login.
        JSONObject own = home.optJSONObject("login");
        if (own != null) {
            Ui.addRule(body, 32);
            add(LoginSection.view(student, own, () -> {
                login = null;
                reload();
            }), 20);
        }

        // This phone.
        Ui.addRule(body, 32);
        add(student.updates().detached(), 20);
        Ui.addRule(body, 28);
        add(PrivacyPanel.view(activity), 20);
        Ui.addRule(body, 28);
        TextView unlink = Ui.button(activity, str(R.string.student_unlink), Ui.Tone.NEUTRAL);
        unlink.setOnClickListener(v -> student.unlink());
        body.addView(unlink, Ui.wrapTop(activity, 20));
        add(Ui.mono(activity, Server.url(activity), Ui.DIM), 28);
    }
}
