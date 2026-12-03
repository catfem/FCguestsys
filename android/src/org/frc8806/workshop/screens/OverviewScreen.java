package org.frc8806.workshop.screens;

import android.widget.LinearLayout;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.MainActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.ScreenActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONArray;
import org.json.JSONObject;

import java.util.List;

/** Today in the workshop: who is in, the figures, approvals waiting, the latest scans. */
public final class OverviewScreen extends Screen<OverviewScreen.Data> {
    static final class Data {
        JSONObject stats;
        JSONObject system;
        List<JSONObject> inside;
        List<JSONObject> pending;
        List<JSONObject> events;
    }

    public OverviewScreen(BaseActivity activity) {
        super(activity);
    }

    @Override
    public CharSequence title() {
        return str(R.string.overview_title);
    }

    @Override
    public void addActions(TopBar bar) {
        if (activity.canEdit()) {
            bar.addAction(R.drawable.ic_add, str(R.string.add_person), v -> PeopleScreen.addPerson(activity, "user"));
        }
        super.addActions(bar);
    }

    @Override
    protected int refreshSeconds() {
        return 15;
    }

    @Override
    protected Data fetch(Api api) throws Exception {
        Data data = new Data();
        data.stats = api.stats();
        data.system = api.system();
        Format.setZone(Json.str(data.system, "timezone"));
        data.inside = Json.objects(api.people(null, null, null, "true"));
        data.pending = Json.objects(api.people(null, null, "pending", null));
        data.events = Json.objects(api.events(8, 0, null, null, null, null), "items");
        return data;
    }

    @Override
    protected void render(Data data) {
        JSONObject stats = data.stats;
        JSONObject site = stats.optJSONObject("site");
        notices(data, site);

        // Figures, two by two.
        int inside = stats.optInt("inside");
        boolean mentorNeeded = site != null && site.optBoolean("mentor_needed");
        LinearLayout grid = Ui.column(activity);
        grid.addView(pair(
                Ui.stat(activity, str(R.string.overview_in_workshop), Integer.toString(inside),
                        site == null ? null : teamCounts(site), mentorNeeded),
                Ui.stat(activity, str(R.string.overview_members), Integer.toString(stats.optInt("users")),
                        stats.optInt("pending") > 0
                                ? str(R.string.overview_awaiting, stats.optInt("pending"))
                                : str(R.string.overview_members_note, plural(R.plurals.students, stats.optInt("students")),
                                plural(R.plurals.mentors, stats.optInt("mentors"))),
                        false)));
        grid.addView(pair(
                Ui.stat(activity, str(R.string.overview_guests), Integer.toString(stats.optInt("guests")),
                        stats.optInt("expired_guests") > 0 ? plural(R.plurals.passes_expired, stats.optInt("expired_guests"))
                                : str(R.string.overview_all_valid), false),
                Ui.stat(activity, str(R.string.overview_team_hours), Format.hours(stats.optLong("team_hours_week")) + " h",
                        str(R.string.overview_team_hours_note), false)), Ui.top(activity, 10));
        add(grid, 16);

        if (!data.pending.isEmpty()) pendingSection(data.pending);
        insideSection(data.inside);
        latestSection(data.events);
    }

    private String teamCounts(JSONObject site) {
        return plural(R.plurals.students, site.optInt("students_inside")) + " · "
                + plural(R.plurals.mentors, site.optInt("mentors_inside")) + " · "
                + plural(R.plurals.guests, site.optInt("guests_inside"));
    }

    private LinearLayout pair(LinearLayout left, LinearLayout right) {
        LinearLayout row = new LinearLayout(activity);
        row.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams l = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1);
        LinearLayout.LayoutParams r = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1);
        r.leftMargin = Ui.dp(activity, 10);
        row.addView(left, l);
        row.addView(right, r);
        return row;
    }

    private void notices(Data data, JSONObject site) {
        JSONArray late = data.stats.optJSONArray("late_night_names");
        int top = 0;
        if (late != null && late.length() > 0) {
            String names = String.join(str(R.string.list_separator), Json.strings(late));
            add(Rows.banner(activity, plural(R.plurals.late_title, late.length()), names + ". " + str(R.string.late_text_short), true,
                    str(R.string.see_who), v -> ((MainActivity) activity).select(MainActivity.TAB_PRESENCE)), top);
            top = 10;
        }
        if (site != null && site.optBoolean("mentor_needed")) {
            add(Rows.banner(activity, str(R.string.no_mentor_title),
                    plural(R.plurals.no_mentor_text, site.optInt("students_inside")), true, null, null), top);
            top = 10;
        }
        int unregistered = data.stats.optInt("unregistered_today");
        if (unregistered > 0) {
            add(Rows.banner(activity, plural(R.plurals.unregistered_today, unregistered), str(R.string.unregistered_today_text), false,
                    str(R.string.review), v -> ScreenActivity.open(activity, ScreenActivity.CAPTURES)), top);
            top = 10;
        }
        if (activity.isAdmin() && data.system.optBoolean("default_admin_password")) {
            add(Rows.banner(activity, str(R.string.default_password_title), str(R.string.default_password_text), true,
                    str(R.string.accounts_title), v -> ScreenActivity.open(activity, ScreenActivity.ACCOUNTS)), top);
        }
    }

    private void pendingSection(List<JSONObject> pending) {
        add(Ui.section(activity, str(R.string.overview_waiting), plural(R.plurals.profiles, pending.size())), 32);
        for (JSONObject person : pending) {
            int id = person.optInt("id");
            String under = Rows.roleLine(activity, person);
            under += (under.isEmpty() ? "" : " · ") + str(R.string.registered_when, Format.when(activity, Json.instant(person, "created_at")));
            android.view.View approve = !activity.canEdit() ? Rows.chevron(activity)
                    : Rows.action(activity, str(R.string.approve), Ui.Tone.ACCENT, v -> approve(person));
            body.addView(Rows.item(activity, Rows.avatar(activity, person, 44), Json.str(person, "full_name"), under, approve,
                    v -> PeopleScreen.openPerson(activity, id)));
        }
    }

    private void approve(JSONObject person) {
        JSONObject changes = new JSONObject();
        try {
            changes.put("status", "active");
        } catch (Exception ignored) {
            return;
        }
        activity.act(() -> activity.api().updatePerson(person.optInt("id"), changes), done -> {
            activity.toast(str(R.string.approved, Json.str(person, "full_name")));
            reload();
        });
    }

    private void insideSection(List<JSONObject> inside) {
        add(Ui.section(activity, str(R.string.overview_inside_now), plural(R.plurals.people_count, inside.size())), 32);
        if (inside.isEmpty()) {
            body.addView(Ui.empty(activity, str(R.string.nobody_inside)));
            return;
        }
        for (JSONObject person : inside) {
            String under = Rows.roleLine(activity, person);
            String since = str(R.string.since_time, Format.time(activity, Json.instant(person, "last_seen_at")));
            body.addView(Rows.item(activity, Rows.avatar(activity, person, 40), Json.str(person, "full_name"), under,
                    Ui.mono(activity, since, Ui.DIM), v -> PeopleScreen.openPerson(activity, person.optInt("id"))));
        }
        if (activity.canEdit()) {
            add(Rows.action(activity, str(R.string.sign_out_all), Ui.Tone.NEUTRAL, v -> signOutAll()), 14);
        }
    }

    private void signOutAll() {
        activity.confirm(str(R.string.sign_out_all_title), str(R.string.sign_out_all_text), str(R.string.sign_out_all), () ->
                activity.act(() -> activity.api().signOutEveryone(), result -> {
                    activity.toast(plural(R.plurals.signed_out_people, result.optInt("count")));
                    reload();
                }));
    }

    private void latestSection(List<JSONObject> events) {
        add(Ui.section(activity, str(R.string.overview_latest), null), 32);
        if (events.isEmpty()) {
            body.addView(Ui.empty(activity, str(R.string.no_scans)));
        } else {
            for (JSONObject event : events) body.addView(Rows.event(activity, event, null));
        }
        add(Rows.action(activity, str(R.string.full_log), Ui.Tone.QUIET, v -> ScreenActivity.open(activity, ScreenActivity.LOG)), 10);
    }
}
