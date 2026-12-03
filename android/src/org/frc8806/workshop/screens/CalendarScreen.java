package org.frc8806.workshop.screens;

import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.ScreenActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.time.DayOfWeek;
import java.time.LocalDate;
import java.time.YearMonth;
import java.time.format.TextStyle;
import java.util.HashMap;
import java.util.Map;

/** A month at a glance: how many came each day, team days and late nights. Tap a day for who. */
public final class CalendarScreen extends Screen<JSONObject> {
    private YearMonth month;

    public CalendarScreen(BaseActivity activity) {
        super(activity);
    }

    @Override
    public CharSequence title() {
        return str(R.string.calendar_title);
    }

    @Override
    protected JSONObject fetch(Api api) throws Exception {
        if (month == null) month = YearMonth.from(Format.today());
        return api.calendar(month.toString());
    }

    @Override
    protected void render(JSONObject data) {
        LocalDate today = LocalDate.parse(Json.str(data, "today", Format.today().toString()));
        int members = Math.max(1, data.optInt("members"));
        Map<LocalDate, JSONObject> days = new HashMap<>();
        for (JSONObject day : Json.objects(data, "days")) days.put(LocalDate.parse(Json.str(day, "date")), day);

        // Month and arrows.
        LinearLayout head = Ui.row(activity);
        head.setGravity(Gravity.CENTER_VERTICAL);
        head.addView(arrow("‹", str(R.string.previous_month), -1));
        TextView name = Ui.title(activity, Format.month(activity, month.atDay(1)), 24);
        name.setGravity(Gravity.CENTER);
        head.addView(name, Ui.fill());
        head.addView(arrow("›", str(R.string.next_month), 1));
        add(head, 0);

        // Weekday names, Monday first.
        LinearLayout names = Ui.row(activity);
        for (int i = 0; i < 7; i++) {
            TextView label = Ui.eyebrow(activity, DayOfWeek.MONDAY.plus(i).getDisplayName(TextStyle.SHORT, Format.locale(activity)));
            label.setGravity(Gravity.CENTER);
            names.addView(label, Ui.fill());
        }
        add(names, 16);

        LocalDate first = month.atDay(1);
        int lead = first.getDayOfWeek().getValue() - 1;
        int cells = (int) Math.ceil((lead + month.lengthOfMonth()) / 7.0) * 7;
        LinearLayout week = null;
        int teamDays = 0;
        int lateNights = 0;
        for (int i = 0; i < cells; i++) {
            if (i % 7 == 0) {
                week = Ui.row(activity);
                add(week, 4);
            }
            LocalDate date = first.plusDays(i - lead);
            boolean inMonth = date.getMonthValue() == month.getMonthValue();
            JSONObject day = inMonth ? days.get(date) : null;
            if (day != null && Json.str(day, "team_day") != null) teamDays++;
            if (day != null) lateNights += day.optInt("late_nights");
            week.addView(inMonth ? cell(date, day, members, today) : new View(activity),
                    new LinearLayout.LayoutParams(0, Ui.dp(activity, 64), 1));
        }

        // The legend.
        LinearLayout legend = Ui.column(activity);
        legend.addView(legendLine(Ui.ACCENT, str(R.string.calendar_legend_bar)));
        legend.addView(legendLine(Ui.FG, str(R.string.calendar_legend_team_day)), Ui.top(activity, 6));
        legend.addView(legendLine(Ui.DANGER, str(R.string.calendar_legend_late)), Ui.top(activity, 6));
        add(legend, 16);
        add(Ui.small(activity, str(R.string.calendar_summary, plural(R.plurals.team_days, teamDays), plural(R.plurals.late_nights_count, lateNights))), 12);
    }

    private TextView arrow(String glyph, String label, int step) {
        TextView button = Ui.button(activity, glyph, Ui.Tone.QUIET);
        button.setTextSize(26);
        button.setContentDescription(label);
        button.setOnClickListener(v -> {
            month = month.plusMonths(step);
            reload();
        });
        return button;
    }

    private View cell(LocalDate date, JSONObject day, int members, LocalDate today) {
        FrameLayout frame = new FrameLayout(activity);
        boolean isToday = date.equals(today);
        String teamDay = day == null ? null : Json.str(day, "team_day");
        int present = day == null ? 0 : day.optInt("present");
        frame.setBackground(Ui.ripple(Ui.box(teamDay != null ? Ui.SURFACE_2 : Ui.SURFACE, isToday ? Ui.ACCENT : Ui.RULE, Ui.dp(activity, 1))));
        int pad = Ui.dp(activity, 4);
        frame.setPadding(pad, pad, pad, pad);

        LinearLayout column = Ui.column(activity);
        TextView number = Ui.text(activity, Integer.toString(date.getDayOfMonth()), 13, isToday ? Ui.ACCENT_FG : date.isAfter(today) ? Ui.DIM : Ui.FG,
                isToday ? Ui.BOLD : Ui.MEDIUM);
        column.addView(number);
        if (present > 0) column.addView(Ui.text(activity, Integer.toString(present), 15, Ui.FG, Ui.BOLD), Ui.top(activity, 2));
        frame.addView(column);

        if (present > 0) {
            View bar = new View(activity);
            bar.setBackgroundColor(Ui.ACCENT);
            float share = Math.min(1f, present / (float) members);
            FrameLayout.LayoutParams params = new FrameLayout.LayoutParams(0, Ui.dp(activity, 3), Gravity.BOTTOM | Gravity.START);
            frame.post(() -> {
                params.width = Math.max(Ui.dp(activity, 3), Math.round((frame.getWidth() - 2 * pad) * share));
                bar.setLayoutParams(params);
            });
            frame.addView(bar, params);
        }
        if (day != null && day.optInt("late_nights") > 0) {
            frame.addView(Ui.mark(activity, Ui.DANGER, 7), new FrameLayout.LayoutParams(Ui.dp(activity, 7), Ui.dp(activity, 7), Gravity.TOP | Gravity.END));
        }
        if (teamDay != null) {
            View flag = Ui.mark(activity, Ui.FG, 7);
            frame.addView(flag, new FrameLayout.LayoutParams(Ui.dp(activity, 7), Ui.dp(activity, 7), Gravity.BOTTOM | Gravity.END));
        }
        StringBuilder description = new StringBuilder(Format.longDay(activity, date));
        if (present > 0) description.append(", ").append(plural(R.plurals.people_count, present));
        if (teamDay != null) description.append(", ").append(teamDay);
        frame.setContentDescription(description);
        frame.setOnClickListener(v -> activity.startActivity(ScreenActivity.intent(activity, ScreenActivity.DAY)
                .putExtra(ScreenActivity.EXTRA_DATE, date.toString())));
        LinearLayout wrapper = new LinearLayout(activity);
        int gap = Ui.dp(activity, 2);
        wrapper.setPadding(gap, 0, gap, 0);
        wrapper.addView(frame, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.MATCH_PARENT));
        return wrapper;
    }

    private View legendLine(int color, String text) {
        LinearLayout line = Ui.row(activity);
        line.setGravity(Gravity.CENTER_VERTICAL);
        line.addView(Ui.mark(activity, color, 8));
        line.addView(Ui.small(activity, text), Ui.left(activity, 8));
        return line;
    }
}
