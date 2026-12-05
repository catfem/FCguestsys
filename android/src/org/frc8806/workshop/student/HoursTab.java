package org.frc8806.workshop.student;

import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.StudentActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;

/**
 * The student's hours this season (today, this week, by week), their points (by day and from the
 * mentors) and their visits, a page at a time.
 */
public final class HoursTab extends Screen<HoursTab.Data> {
    private static final int WEEKS = 10;
    private static final int POINT_DAYS = 10;

    static final class Data {
        JSONObject hours;
        JSONObject points;
        JSONObject visits;
    }

    /** Visits loaded with "Show more", after the first page of {@link #current}. */
    private final List<JSONObject> older = new ArrayList<>();
    private Data current;
    private boolean more;
    private boolean loadingMore;

    public HoursTab(StudentActivity activity) {
        super(activity);
    }

    @Override
    public CharSequence title() {
        return str(R.string.student_tab_hours);
    }

    @Override
    protected Data fetch(Api api) throws Exception {
        Data data = new Data();
        data.hours = api.studentHours();
        data.points = api.studentPoints();
        data.visits = api.studentVisits(null);
        return data;
    }

    @Override
    protected void render(Data data) {
        if (data != current) { // a new answer starts again from the newest visits; a redraw keeps them
            current = data;
            older.clear();
            more = data.visits.optBoolean("more");
        }
        hours(data.hours);
        points(data.points);
        visits(data.visits);
    }

    private void hours(JSONObject hours) {
        add(Ui.eyebrow(activity, str(R.string.student_since, Format.day(activity, LocalDate.parse(Json.str(hours, "season_start", Format.today().toString())), true))), 4);
        add(Views.pairs(activity,
                Ui.stat(activity, str(R.string.student_today), Views.hours(activity, hours.optLong("today")), null, false),
                Ui.stat(activity, str(R.string.student_week), Views.hours(activity, hours.optLong("week")), null, false),
                Ui.stat(activity, str(R.string.student_season), Views.hours(activity, hours.optLong("season")), null, false),
                Ui.stat(activity, str(R.string.student_days_in), Integer.toString(hours.optInt("days")), null, false)), 12);

        // The latest weeks, newest first, as bars.
        List<JSONObject> weeks = Json.objects(hours, "weeks");
        add(Ui.section(activity, str(R.string.student_by_week), null), 28);
        long most = 1;
        for (JSONObject week : weeks) most = Math.max(most, week.optLong("seconds"));
        for (int i = weeks.size() - 1, shown = 0; i >= 0 && shown < WEEKS; i--, shown++) {
            JSONObject week = weeks.get(i);
            add(weekBar(LocalDate.parse(Json.str(week, "week")), week.optLong("seconds"), most), shown == 0 ? 12 : 8);
        }
    }

    private View weekBar(LocalDate monday, long seconds, long most) {
        LinearLayout row = Ui.row(activity);
        row.setGravity(Gravity.CENTER_VERTICAL);
        TextView label = Ui.oneLine(Ui.mono(activity, Format.day(activity, monday, false), Ui.MUTED));
        row.addView(label, new LinearLayout.LayoutParams(Ui.dp(activity, 64), LinearLayout.LayoutParams.WRAP_CONTENT));
        FrameLayout track = new FrameLayout(activity);
        track.setBackgroundColor(Ui.RULE);
        View fill = new View(activity);
        fill.setBackgroundColor(Ui.ACCENT);
        float share = seconds / (float) most;
        FrameLayout.LayoutParams fillParams = new FrameLayout.LayoutParams(0, FrameLayout.LayoutParams.MATCH_PARENT);
        track.addView(fill, fillParams);
        track.post(() -> {
            fillParams.width = seconds > 0 ? Math.max(Ui.dp(activity, 3), Math.round(track.getWidth() * share)) : 0;
            fill.setLayoutParams(fillParams);
        });
        LinearLayout.LayoutParams trackParams = new LinearLayout.LayoutParams(0, Ui.dp(activity, 10), 1);
        trackParams.leftMargin = Ui.dp(activity, 8);
        row.addView(track, trackParams);
        TextView value = Ui.mono(activity, Views.hours(activity, seconds), seconds > 0 ? Ui.FG : Ui.DIM);
        value.setGravity(Gravity.END);
        LinearLayout.LayoutParams valueParams = new LinearLayout.LayoutParams(Ui.dp(activity, 72), LinearLayout.LayoutParams.WRAP_CONTENT);
        valueParams.leftMargin = Ui.dp(activity, 8);
        row.addView(value, valueParams);
        row.setContentDescription(str(R.string.student_week_of, Format.day(activity, monday, false), Format.duration(activity, seconds)));
        return row;
    }

    private void points(JSONObject points) {
        add(Ui.section(activity, str(R.string.student_points_title), null), 32);
        add(Ui.stat(activity, str(R.string.student_points), Integer.toString(points.optInt("total")), null, false), 12);
        add(line(str(R.string.student_points_attendance), points.optInt("attendance")), 12);
        add(line(str(R.string.student_points_team_days), points.optInt("team_days")), 6);
        add(line(str(R.string.student_points_penalties), points.optInt("penalties")), 6);
        add(line(str(R.string.student_points_mentors), points.optInt("adjustments")), 6);
        JSONObject rules = points.optJSONObject("rules");
        if (rules != null) {
            add(Ui.small(activity, str(R.string.student_points_rules, rules.optInt("min_minutes"), rules.optInt("day"), rules.optInt("hour"),
                    rules.optInt("team_day"), Math.abs(rules.optInt("no_sign_out")))), 10);
        }

        List<JSONObject> awards = Json.objects(points, "awards");
        if (!awards.isEmpty()) {
            add(Ui.eyebrow(activity, str(R.string.student_points_awards)), 20);
            for (JSONObject award : awards) {
                String by = Json.str(award, "awarded_by");
                String meta = Format.when(activity, Json.instant(award, "created_at")) + (by == null ? "" : " · " + by);
                add(pointRow(Json.str(award, "reason", ""), meta, award.optInt("points")), 8);
            }
        }
        List<JSONObject> days = Json.objects(points, "days");
        if (!days.isEmpty()) {
            add(Ui.eyebrow(activity, str(R.string.student_points_days)), 20);
            for (int i = 0; i < Math.min(POINT_DAYS, days.size()); i++) {
                JSONObject day = days.get(i);
                String title = Format.longDay(activity, LocalDate.parse(Json.str(day, "day")));
                List<String> parts = new ArrayList<>();
                if (day.optLong("seconds") > 0) parts.add(Format.duration(activity, day.optLong("seconds")));
                if (day.optInt("team_day") > 0) parts.add(str(R.string.student_points_team_day));
                if (day.optInt("penalty") < 0) parts.add(str(R.string.student_points_no_sign_out));
                add(pointRow(title, String.join(" · ", parts), day.optInt("total")), 8);
            }
        }
    }

    private View line(String label, int value) {
        LinearLayout row = Ui.row(activity);
        row.addView(Ui.body(activity, label), Ui.fill());
        row.addView(Ui.mono(activity, signed(value), value < 0 ? Ui.DANGER_FG : Ui.FG));
        return row;
    }

    private View pointRow(String title, String meta, int value) {
        LinearLayout row = Ui.row(activity);
        row.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout text = Ui.column(activity);
        text.addView(Ui.body(activity, title));
        if (!meta.isEmpty()) text.addView(Ui.mono(activity, meta, Ui.DIM), Ui.top(activity, 2));
        row.addView(text, Ui.fill());
        TextView chip = Ui.badge(activity, signed(value), value < 0 ? Ui.Tone.DANGER : Ui.Tone.NEUTRAL);
        row.addView(chip, Ui.left(activity, 8));
        return row;
    }

    private static String signed(int value) {
        return value > 0 ? "+" + value : Integer.toString(value);
    }

    private void visits(JSONObject page) {
        List<JSONObject> items = new ArrayList<>(Json.objects(page, "items"));
        items.addAll(older);
        add(Ui.section(activity, str(R.string.student_visits), null), 32);
        if (items.isEmpty()) add(Ui.empty(activity, str(R.string.student_no_visits)), 0);
        for (JSONObject visit : items) add(visit(visit), 10);
        if (more) {
            TextView button = Ui.button(activity, str(R.string.student_more_visits), Ui.Tone.NEUTRAL);
            button.setOnClickListener(v -> loadMore(items.get(items.size() - 1)));
            body.addView(button, Ui.wrapTop(activity, 14));
        }
    }

    private View visit(JSONObject visit) {
        LinearLayout row = Ui.column(activity);
        row.setPadding(0, 0, 0, Ui.dp(activity, 10));
        LocalDate day = LocalDate.parse(Json.str(visit, "day"));
        row.addView(Ui.text(activity, Format.longDay(activity, day), 15, Ui.FG, Ui.MEDIUM));
        Instant start = Json.instant(visit, "start");
        Instant end = Json.instant(visit, "end");
        String times = end == null ? str(R.string.class_in_since, Format.time(activity, start))
                : str(R.string.time_range, Format.time(activity, start), Format.time(activity, end));
        row.addView(Ui.mono(activity, times + " · " + Format.duration(activity, visit.optLong("seconds")), Ui.MUTED), Ui.top(activity, 2));
        List<String> doors = new ArrayList<>();
        String in = Json.str(visit, "camera_in");
        String out = Json.str(visit, "camera_out");
        if (in != null) doors.add(str(R.string.student_door_in, in));
        if (out != null) doors.add(str(R.string.student_door_out, out));
        if (!doors.isEmpty()) row.addView(Ui.small(activity, String.join(" · ", doors)), Ui.top(activity, 2));
        if (visit.optBoolean("auto_signed_out") || visit.optBoolean("signed_out_by_mentor")) {
            boolean auto = visit.optBoolean("auto_signed_out");
            row.addView(Ui.badge(activity, str(auto ? R.string.student_visit_auto : R.string.student_visit_mentor),
                    auto ? Ui.Tone.DANGER : Ui.Tone.NEUTRAL), Ui.wrapTop(activity, 6));
        }
        row.addView(Ui.rule(activity), Ui.top(activity, 10));
        return row;
    }

    private void loadMore(JSONObject oldest) {
        if (loadingMore) return;
        loadingMore = true;
        String before = Json.str(oldest, "start");
        Async.run(activity, () -> activity.api().studentVisits(before), page -> {
            loadingMore = false;
            older.addAll(Json.objects(page, "items"));
            more = page.optBoolean("more");
            redraw();
        }, error -> {
            loadingMore = false;
            activity.showError(error);
        });
    }
}
