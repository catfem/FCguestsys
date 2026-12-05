package org.frc8806.workshop.student;

import android.graphics.drawable.GradientDrawable;
import android.text.InputFilter;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.StudentActivity;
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
import java.util.List;
import java.util.Map;

/**
 * The student's month: the days they were in, their classes (came, missed, can't come, coming
 * up) and the days they said they can't come. A day shows its classes and "I can't come"; under
 * the month, how they did at their classes this season.
 */
public final class CalendarTab extends Screen<CalendarTab.Data> {
    /** As far ahead as the server takes "I can't come". */
    private static final int AHEAD_DAYS = 90;
    private static final int RECENT = 8;

    static final class Data {
        JSONObject month;
        JSONObject classes;
    }

    private final StudentActivity student;
    private YearMonth month;
    private LocalDate picked;

    public CalendarTab(StudentActivity activity) {
        super(activity);
        student = activity;
    }

    @Override
    public CharSequence title() {
        return str(R.string.student_tab_calendar);
    }

    /** Show this day (from the home tab), loading its month if needed. */
    public void pick(LocalDate day) {
        picked = day;
        YearMonth wanted = YearMonth.from(day);
        if (!wanted.equals(month)) {
            month = wanted;
            reload();
        } else {
            redraw();
        }
    }

    @Override
    protected Data fetch(Api api) throws Exception {
        if (month == null) month = YearMonth.from(Format.today());
        Data data = new Data();
        data.month = api.studentCalendar(month.toString());
        data.classes = api.studentClasses();
        return data;
    }

    @Override
    protected void render(Data data) {
        YearMonth shown = YearMonth.parse(Json.str(data.month, "month", month.toString()));
        LocalDate today = LocalDate.parse(Json.str(data.month, "today", Format.today().toString()));
        Map<LocalDate, JSONObject> days = new HashMap<>();
        for (JSONObject day : Json.objects(data.month, "days")) days.put(LocalDate.parse(Json.str(day, "date")), day);
        if (picked == null || !YearMonth.from(picked).equals(shown)) {
            picked = YearMonth.from(today).equals(shown) ? today : shown.atDay(1);
        }

        // Month and arrows.
        LinearLayout head = Ui.row(activity);
        head.setGravity(Gravity.CENTER_VERTICAL);
        head.addView(arrow("‹", str(R.string.previous_month), -1));
        TextView name = Ui.title(activity, Format.month(activity, shown.atDay(1)), 24);
        name.setGravity(Gravity.CENTER);
        head.addView(name, Ui.fill());
        head.addView(arrow("›", str(R.string.next_month), 1));
        add(head, 0);

        LinearLayout names = Ui.row(activity);
        for (int i = 0; i < 7; i++) {
            TextView label = Ui.eyebrow(activity, DayOfWeek.MONDAY.plus(i).getDisplayName(TextStyle.SHORT, Format.locale(activity)));
            label.setGravity(Gravity.CENTER);
            names.addView(label, Ui.fill());
        }
        add(names, 16);

        LocalDate first = shown.atDay(1);
        int lead = first.getDayOfWeek().getValue() - 1;
        int cells = (int) Math.ceil((lead + shown.lengthOfMonth()) / 7.0) * 7;
        LinearLayout week = null;
        for (int i = 0; i < cells; i++) {
            if (i % 7 == 0) {
                week = Ui.row(activity);
                add(week, 4);
            }
            LocalDate date = first.plusDays(i - lead);
            boolean inMonth = date.getMonthValue() == shown.getMonthValue();
            week.addView(inMonth ? cell(date, days.get(date), today) : new View(activity),
                    new LinearLayout.LayoutParams(0, Ui.dp(activity, 56), 1));
        }

        LinearLayout legend = Ui.column(activity);
        legend.addView(legendLine(Ui.ACCENT, str(R.string.student_legend_came)));
        legend.addView(legendLine(Ui.DANGER, str(R.string.student_legend_missed)), Ui.top(activity, 6));
        legend.addView(legendLine(Ui.FG_2, str(R.string.student_legend_class)), Ui.top(activity, 6));
        legend.addView(legendLine(Ui.RULE_3, str(R.string.student_legend_cant_come)), Ui.top(activity, 6));
        LinearLayout teamDays = legendLine(Ui.SURFACE_2, str(R.string.student_legend_team_day));
        teamDays.getChildAt(0).setBackground(Ui.box(Ui.SURFACE_2, Ui.RULE_3, Ui.dp(activity, 1)));
        legend.addView(teamDays, Ui.top(activity, 6));
        add(legend, 14);

        JSONObject day = days.get(picked);
        if (day != null) add(dayPanel(day, today), 20);

        classes(data.classes);
    }

    private TextView arrow(String glyph, String label, int step) {
        TextView button = Ui.button(activity, glyph, Ui.Tone.QUIET);
        button.setTextSize(26);
        button.setContentDescription(label);
        button.setOnClickListener(v -> {
            month = month.plusMonths(step);
            picked = null;
            reload();
        });
        return button;
    }

    private static int classColour(JSONObject item) {
        if (item.optBoolean("skipped")) return Ui.RULE_3;
        switch (Json.str(item, "status", "pending")) {
            case "came": return Ui.ACCENT;
            case "missed": return Ui.DANGER;
            case "excused": return Ui.RULE_3;
            default: return Ui.FG_2;
        }
    }

    private View cell(LocalDate date, JSONObject day, LocalDate today) {
        FrameLayout frame = new FrameLayout(activity);
        boolean isToday = date.equals(today);
        boolean isPicked = date.equals(picked);
        boolean away = day != null && day.optJSONObject("absence") != null;
        String teamDay = day == null ? null : Json.str(day, "team_day");
        GradientDrawable box = Ui.box(teamDay != null ? Ui.SURFACE_2 : Ui.SURFACE, Ui.RULE, Ui.dp(activity, 1));
        if (away) box.setStroke(Ui.dp(activity, 1), Ui.RULE_3, Ui.dp(activity, 4), Ui.dp(activity, 3));
        if (isPicked) box.setStroke(Ui.dp(activity, 2), Ui.FG);
        else if (isToday) box.setStroke(Ui.dp(activity, 1), Ui.ACCENT);
        frame.setBackground(Ui.ripple(box));
        int pad = Ui.dp(activity, 4);
        frame.setPadding(pad, pad, pad, pad);

        TextView number = Ui.text(activity, Integer.toString(date.getDayOfMonth()), 13,
                isToday ? Ui.ACCENT_FG : date.isAfter(today) ? Ui.DIM : Ui.FG, isToday ? Ui.BOLD : Ui.MEDIUM);
        frame.addView(number);

        // A square per class, coloured by whether they came.
        List<JSONObject> classes = day == null ? java.util.Collections.emptyList() : Json.objects(day, "classes");
        if (!classes.isEmpty()) {
            LinearLayout marks = Ui.row(activity);
            for (int i = 0; i < Math.min(3, classes.size()); i++) {
                View mark = Ui.mark(activity, classColour(classes.get(i)), 7);
                LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(Ui.dp(activity, 7), Ui.dp(activity, 7));
                if (i > 0) params.leftMargin = Ui.dp(activity, 3);
                marks.addView(mark, params);
            }
            frame.addView(marks, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP | Gravity.END));
        }
        // A bar when they were in.
        long seconds = day == null ? 0 : day.optLong("seconds");
        if (seconds > 0) {
            View bar = new View(activity);
            bar.setBackgroundColor(Ui.ACCENT);
            frame.addView(bar, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, Ui.dp(activity, 3), Gravity.BOTTOM));
        }

        StringBuilder description = new StringBuilder(Format.longDay(activity, date));
        if (seconds > 0) description.append(", ").append(Format.duration(activity, seconds));
        if (!classes.isEmpty()) description.append(", ").append(plural(R.plurals.classes_count, classes.size()));
        if (away) description.append(", ").append(str(R.string.student_cant_come_short));
        if (teamDay != null) description.append(", ").append(teamDay);
        frame.setContentDescription(description);
        frame.setOnClickListener(v -> {
            picked = date;
            redraw();
        });
        LinearLayout wrapper = new LinearLayout(activity);
        int gap = Ui.dp(activity, 2);
        wrapper.setPadding(gap, 0, gap, 0);
        wrapper.addView(frame, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.MATCH_PARENT));
        return wrapper;
    }

    private LinearLayout legendLine(int color, String text) {
        LinearLayout line = Ui.row(activity);
        line.setGravity(Gravity.CENTER_VERTICAL);
        line.addView(Ui.mark(activity, color, 8));
        line.addView(Ui.small(activity, text), Ui.left(activity, 8));
        return line;
    }

    /** The picked day: when they were in, its classes, and "I can't come". */
    private View dayPanel(JSONObject day, LocalDate today) {
        LocalDate date = LocalDate.parse(Json.str(day, "date"));
        LinearLayout panel = Ui.panel(activity, 14);
        panel.addView(Ui.eyebrow(activity, Format.longDay(activity, date)));
        String teamDay = Json.str(day, "team_day");
        if (teamDay != null) panel.addView(Ui.badge(activity, teamDay, Ui.Tone.ACCENT), Ui.wrapTop(activity, 8));
        long seconds = day.optLong("seconds");
        if (seconds > 0) panel.addView(Ui.body(activity, str(R.string.student_day_in, Format.duration(activity, seconds))), Ui.top(activity, 8));
        else if (!date.isAfter(today)) panel.addView(Ui.small(activity, str(R.string.student_day_not_in)), Ui.top(activity, 8));

        List<JSONObject> classes = Json.objects(day, "classes");
        for (JSONObject item : classes) panel.addView(Views.classRow(activity, item, false, true, null), Ui.top(activity, 10));
        if (classes.isEmpty()) panel.addView(Ui.small(activity, str(R.string.student_day_no_classes)), Ui.top(activity, 6));

        JSONObject absence = day.optJSONObject("absence");
        boolean open = !date.isBefore(today) && !date.isAfter(today.plusDays(AHEAD_DAYS));
        if (absence != null) {
            String reason = Json.str(absence, "reason");
            TextView said = Ui.body(activity, reason == null || reason.isEmpty() ? str(R.string.student_you_cant_come)
                    : str(R.string.student_you_cant_come_because, reason));
            said.setTextColor(Ui.FG_2);
            panel.addView(said, Ui.top(activity, 14));
            if (open) {
                TextView undo = Ui.button(activity, str(R.string.student_can_come), Ui.Tone.NEUTRAL);
                undo.setOnClickListener(v -> activity.act(() -> {
                    activity.api().studentRemoveAbsence(absence.optInt("id"));
                    return true;
                }, done -> {
                    activity.toast(R.string.student_can_come_done);
                    reload();
                }));
                panel.addView(undo, Ui.wrapTop(activity, 10));
            }
        } else if (open) {
            TextView cant = Ui.button(activity, str(R.string.student_cant_come), Ui.Tone.NEUTRAL);
            cant.setOnClickListener(v -> cantCome(date));
            panel.addView(cant, Ui.wrapTop(activity, 14));
        }
        return panel;
    }

    /** "I can't come" on a day, with a reason the mentors see. */
    private void cantCome(LocalDate date) {
        LinearLayout form = Ui.column(activity);
        form.addView(Ui.small(activity, str(R.string.student_cant_come_text, Format.longDay(activity, date))));
        Ui.Field reason = new Ui.Field(activity, str(R.string.student_reason), str(R.string.student_reason_hint),
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        reason.edit.setFilters(new InputFilter[] {new InputFilter.LengthFilter(200)});
        form.addView(reason.view, Ui.top(activity, 14));
        activity.form(str(R.string.student_cant_come), form, str(R.string.student_cant_come_save), () -> {
            activity.act(() -> activity.api().studentAddAbsence(date.toString(), reason.value()), done -> {
                activity.toast(R.string.student_cant_come_done);
                reload();
            });
            return true;
        });
    }

    /** How they did at their classes this season, and the latest ones. */
    private void classes(JSONObject data) {
        add(Ui.section(activity, str(R.string.student_my_classes), null), 28);
        add(Views.pairs(activity,
                Ui.stat(activity, str(R.string.student_classes_came), Integer.toString(data.optInt("came")), null, false),
                Ui.stat(activity, str(R.string.student_classes_missed), Integer.toString(data.optInt("missed")), null, data.optInt("missed") > 0),
                Ui.stat(activity, str(R.string.student_classes_excused), Integer.toString(data.optInt("excused")), null, false),
                Ui.stat(activity, str(R.string.student_classes_late), Integer.toString(data.optInt("late")), null, false)), 14);
        List<JSONObject> past = Json.objects(data, "past");
        if (past.isEmpty()) {
            add(Ui.empty(activity, str(R.string.student_no_past_classes)), 4);
            return;
        }
        add(Ui.eyebrow(activity, str(R.string.student_recent_classes)), 20);
        for (int i = 0; i < Math.min(RECENT, past.size()); i++) {
            JSONObject item = past.get(i);
            LocalDate day = LocalDate.parse(Json.str(item, "day"));
            add(Views.classRow(activity, item, true, false, v -> pick(day)), 10);
        }
    }
}
