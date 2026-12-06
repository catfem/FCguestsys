package org.frc8806.workshop.screens;

import android.text.InputType;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;

/** One day: its classes, who can't come, who came (from when to when, their points) and who did not. */
public final class DayScreen extends Screen<JSONObject> {
    private final LocalDate date;

    public DayScreen(BaseActivity activity, String date) {
        super(activity);
        this.date = date == null ? Format.today() : LocalDate.parse(date);
    }

    @Override
    public CharSequence title() {
        return Format.day(activity, date, true);
    }

    @Override
    protected JSONObject fetch(Api api) throws Exception {
        return api.calendarDay(date.toString());
    }

    @Override
    protected void render(JSONObject day) {
        add(Ui.title(activity, Format.longDay(activity, date), 26), 0);
        String teamDay = Json.str(day, "team_day");
        boolean future = day.optBoolean("is_future");
        if (teamDay != null) {
            add(Rows.banner(activity, str(R.string.team_day_title, teamDay), str(R.string.team_day_text), false,
                    activity.canEdit() ? str(R.string.team_day_clear) : null, v -> clearTeamDay()), 16);
        } else if (activity.canEdit()) {
            add(Rows.action(activity, str(R.string.team_day_set), Ui.Tone.NEUTRAL, v -> setTeamDay()), 16);
        }

        classes(Json.objects(day, "classes"), future);
        cantCome(Json.objects(day, "absences"));

        List<JSONObject> present = Json.objects(day, "present");
        int guests = day.optInt("guests");
        String note = guests > 0 ? plural(R.plurals.people_count, present.size()) + " · " + plural(R.plurals.guests, guests)
                : plural(R.plurals.people_count, present.size());
        add(Ui.section(activity, str(R.string.day_present), note), 28);
        if (present.isEmpty()) body.addView(Ui.empty(activity, str(future ? R.string.day_future : R.string.day_nobody)));
        for (JSONObject member : present) body.addView(presentRow(member));

        List<JSONObject> absent = Json.objects(day, "absent");
        if (!future) {
            add(Ui.section(activity, str(R.string.day_absent), plural(R.plurals.people_count, absent.size())), 32);
            if (absent.isEmpty()) body.addView(Ui.empty(activity, str(R.string.day_everyone)));
            for (JSONObject member : absent) {
                Instant last = Json.instant(member, "last_seen_at");
                body.addView(Rows.item(activity, Rows.avatar(activity, member, 36), Json.str(member, "full_name"), Rows.roleLine(activity, member),
                        Ui.mono(activity, last == null ? str(R.string.never_in) : str(R.string.last_in, Format.when(activity, last)), Ui.DIM),
                        v -> PeopleScreen.openPerson(activity, member.optInt("id"))));
            }
        }
    }

    /** The day's classes: who of their teams came, who can't come, who was late (or, ahead, how many are expected). */
    private void classes(List<JSONObject> classes, boolean future) {
        if (classes.isEmpty()) return;
        add(Ui.section(activity, str(R.string.day_classes), plural(R.plurals.classes_count, classes.size())), 28);
        for (JSONObject item : classes) {
            boolean skipped = item.optBoolean("skipped");
            View stripe = Ui.mark(activity, skipped ? Ui.RULE_3 : Ui.ACCENT, 4);
            stripe.setLayoutParams(new LinearLayout.LayoutParams(Ui.dp(activity, 3), Ui.dp(activity, 40)));
            StringBuilder under = new StringBuilder(str(R.string.time_range, Json.str(item, "start_time", ""), Json.str(item, "end_time", "")));
            String place = Json.str(item, "place");
            if (place != null) under.append(" · ").append(place);
            under.append('\n').append(Format.teams(activity, item.optJSONArray("subteams")));
            List<String> counts = new ArrayList<>();
            if (!skipped) {
                if (item.optInt("excused") > 0) counts.add(str(R.string.day_class_excused, item.optInt("excused")));
                if (item.optInt("late") > 0) counts.add(str(R.string.day_class_late, item.optInt("late")));
                if (item.optInt("others") > 0) counts.add(str(R.string.day_class_others, item.optInt("others")));
            }
            if (!counts.isEmpty()) under.append('\n').append(String.join(" · ", counts));
            TextView trailing = skipped ? Ui.badge(activity, str(R.string.class_cancelled), Ui.Tone.NEUTRAL)
                    : future ? Ui.mono(activity, plural(R.plurals.people_count, item.optInt("expected")), Ui.DIM)
                    : Ui.text(activity, str(R.string.day_class_came, item.optInt("came"), item.optInt("expected")), 15, Ui.ACCENT_FG, Ui.BOLD);
            body.addView(Rows.item(activity, stripe, Json.str(item, "title", ""), under, trailing, null));
        }
    }

    /** Students who said they can't come this day, and why. */
    private void cantCome(List<JSONObject> absences) {
        if (absences.isEmpty()) return;
        add(Ui.section(activity, str(R.string.day_cant_come), plural(R.plurals.people_count, absences.size())), 28);
        for (JSONObject absence : absences) {
            String reason = Json.str(absence, "reason");
            String under = Format.subteam(activity, Json.str(absence, "subteam"));
            if (reason != null && !reason.isEmpty()) under = under.isEmpty() ? reason : under + " · " + reason;
            body.addView(Rows.item(activity, null, Json.str(absence, "full_name", "?"), under, null,
                    v -> PeopleScreen.openPerson(activity, absence.optInt("person_id"))));
        }
    }

    private LinearLayout presentRow(JSONObject member) {
        Instant in = Json.instant(member, "first_in");
        Instant out = Json.instant(member, "last_out");
        String span = (in == null ? "—" : Format.time(activity, in)) + " – " + (out == null ? str(R.string.still_in) : Format.time(activity, out));
        String under = span + " · " + Format.duration(activity, member.optLong("seconds"));
        String role = Rows.roleLine(activity, member);
        if (!role.isEmpty()) under = role + "\n" + under;
        LinearLayout row = Rows.item(activity, Rows.avatar(activity, member, 40), Json.str(member, "full_name"), under,
                Ui.text(activity, str(R.string.points_short, member.optInt("points")), 15, Ui.ACCENT_FG, Ui.BOLD),
                v -> PeopleScreen.openPerson(activity, member.optInt("id")));
        LinearLayout texts = (LinearLayout) row.findViewWithTag("title").getParent();
        if (member.optBoolean("late_night")) texts.addView(Ui.badge(activity, str(R.string.flag_late), Ui.Tone.DANGER), Ui.wrapTop(activity, 6));
        if (member.optBoolean("auto_signed_out")) texts.addView(Ui.badge(activity, str(R.string.flag_auto_out), Ui.Tone.NEUTRAL), Ui.wrapTop(activity, 6));
        return row;
    }

    private void setTeamDay() {
        Ui.Field title = new Ui.Field(activity, str(R.string.team_day_name), str(R.string.team_day_hint),
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        LinearLayout content = Ui.column(activity);
        content.addView(Ui.small(activity, str(R.string.team_day_text)));
        content.addView(title.view, Ui.top(activity, 16));
        android.widget.TextView error = activity.formError();
        content.addView(error, Ui.top(activity, 6));
        activity.form(str(R.string.team_day_set), content, str(R.string.save), () -> {
            if (title.value().isEmpty()) {
                BaseActivity.showFormError(error, str(R.string.team_day_missing));
                return false;
            }
            activity.act(() -> activity.api().setTeamDay(date.toString(), title.value()), done -> reload());
            return true;
        });
    }

    private void clearTeamDay() {
        activity.confirm(str(R.string.team_day_clear_title), null, str(R.string.team_day_clear),
                () -> activity.act(() -> activity.api().clearTeamDay(date.toString()), done -> reload()));
    }
}
