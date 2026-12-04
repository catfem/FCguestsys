package org.frc8806.workshop.screens;

import android.view.View;
import android.widget.LinearLayout;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.ScreenActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONArray;
import org.json.JSONObject;

import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Who is here right now, who is not, unregistered faces today, and late nights. */
public final class PresenceScreen extends Screen<JSONObject> {
    public PresenceScreen(BaseActivity activity) {
        super(activity);
    }

    @Override
    public CharSequence title() {
        return str(R.string.presence_title);
    }

    @Override
    protected int refreshSeconds() {
        return 15;
    }

    @Override
    protected JSONObject fetch(Api api) throws Exception {
        JSONObject report = api.presence();
        Format.setZone(Json.str(report, "timezone"));
        // Today's faces from the captures list, which says who each one may be.
        Set<Integer> today = new HashSet<>();
        for (JSONObject face : Json.objects(report, "unregistered_today")) today.add(face.optInt("id"));
        JSONArray faces = new JSONArray();
        if (!today.isEmpty()) {
            for (JSONObject face : Json.objects(api.captures())) if (today.contains(face.optInt("id"))) faces.put(face);
            report.put("unregistered_today", faces);
        }
        return report;
    }

    @Override
    protected void render(JSONObject report) {
        List<JSONObject> inside = Json.objects(report, "inside");
        Instant now = Json.instant(report, "now");
        if (now == null) now = Instant.now();
        notice(report, inside);

        add(Ui.section(activity, str(R.string.presence_inside), plural(R.plurals.people_count, inside.size())), body.getChildCount() == 0 ? 0 : 24);
        if (inside.isEmpty()) body.addView(Ui.empty(activity, str(R.string.nobody_signed_in)));
        for (JSONObject person : inside) body.addView(insideRow(person, now));

        List<JSONObject> out = Json.objects(report, "members_out");
        add(Ui.section(activity, str(R.string.presence_out), plural(R.plurals.people_count, out.size())), 32);
        if (out.isEmpty()) body.addView(Ui.empty(activity, str(R.string.everyone_in)));
        for (JSONObject person : out) {
            Instant last = Json.instant(person, "last_seen_at");
            String when = last == null ? str(R.string.never_in) : str(R.string.last_in, Format.when(activity, last));
            // The time goes under the role: on a phone, a column on the right squeezes the role.
            String role = Rows.roleLine(activity, person);
            String under = role == null || role.isEmpty() ? when : role + "\n" + when;
            body.addView(Rows.item(activity, Rows.avatar(activity, person, 40), Json.str(person, "full_name"), under, null,
                    v -> PeopleScreen.openPerson(activity, person.optInt("id"))));
        }

        List<JSONObject> faces = Json.objects(report, "unregistered_today");
        add(Ui.section(activity, str(R.string.unregistered_faces), str(R.string.seen_today)), 32);
        if (faces.isEmpty()) body.addView(Ui.empty(activity, str(R.string.no_unregistered_today)));
        for (JSONObject face : faces) body.addView(CapturesScreen.row(activity, face, this::reload));
        add(Rows.action(activity, str(R.string.all_saved_faces), Ui.Tone.QUIET,
                v -> ScreenActivity.open(activity, ScreenActivity.CAPTURES)), 10);

        List<JSONObject> nights = Json.objects(report, "late_nights");
        add(Ui.section(activity, str(R.string.late_nights), str(R.string.late_nights_note)), 32);
        if (nights.isEmpty()) body.addView(Ui.empty(activity, str(R.string.no_late_nights)));
        for (JSONObject night : nights) {
            String date = Json.str(night, "night");
            String day = date == null ? "" : Format.day(activity, LocalDate.parse(date), false);
            Instant entered = Json.instant(night, "entered_at");
            String under = str(R.string.late_night_line, entered == null ? "—" : Format.time(activity, entered),
                    Format.time(activity, Json.instant(night, "noted_at")));
            body.addView(Rows.item(activity, Ui.mark(activity, Ui.DANGER, 10), Json.str(night, "person_name"), under,
                    Ui.mono(activity, day, Ui.DIM), null));
        }
    }

    private void notice(JSONObject report, List<JSONObject> inside) {
        if (inside.isEmpty()) return;
        if (report.optBoolean("is_night")) {
            int late = 0;
            for (JSONObject person : inside) if (person.optBoolean("late_night")) late++;
            add(Rows.banner(activity, plural(R.plurals.late_title, Math.max(late, inside.size())), str(R.string.late_check_text), true, null, null), 0);
        } else if (report.optBoolean("after_closing")) {
            add(Rows.banner(activity, activity.getResources().getQuantityString(R.plurals.after_closing_title, inside.size(),
                    Json.str(report, "closing_time", ""), inside.size()), str(R.string.after_closing_text), false, null, null), 0);
        }
    }

    private View insideRow(JSONObject person, Instant now) {
        Instant since = Json.instant(person, "since");
        String under = since == null ? Rows.roleLine(activity, person)
                : str(R.string.in_since, Format.time(activity, since), Format.duration(activity, Duration.between(since, now).getSeconds()));
        View trailing = activity.canEdit()
                ? Rows.action(activity, str(R.string.sign_out_person), Ui.Tone.NEUTRAL, v -> signOut(person))
                : null;
        LinearLayout row = Rows.item(activity, Rows.avatar(activity, person, 44), Json.str(person, "full_name"), under, trailing,
                v -> PeopleScreen.openPerson(activity, person.optInt("id")));
        if (person.optBoolean("late_night") || person.optBoolean("after_closing")) {
            LinearLayout texts = (LinearLayout) row.findViewWithTag("title").getParent();
            boolean late = person.optBoolean("late_night");
            texts.addView(Ui.badge(activity, str(late ? R.string.flag_late : R.string.flag_after_closing),
                    late ? Ui.Tone.DANGER : Ui.Tone.NEUTRAL), Ui.wrapTop(activity, 6));
        }
        return row;
    }

    private void signOut(JSONObject person) {
        String name = Json.str(person, "full_name");
        activity.confirm(str(R.string.sign_out_title, name), str(R.string.sign_out_text), str(R.string.sign_out_person), () -> {
            JSONObject changes = new JSONObject();
            try {
                changes.put("is_inside", false);
            } catch (Exception ignored) {
                return;
            }
            activity.act(() -> activity.api().updatePerson(person.optInt("id"), changes), done -> {
                activity.toast(str(R.string.signed_out_person, name));
                reload();
            });
        });
    }
}
