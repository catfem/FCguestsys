package org.frc8806.workshop.screens;

import android.text.InputType;
import android.view.Gravity;
import android.widget.ArrayAdapter;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.TextView;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** The points leaderboard for the season, month or week, its rules, and points given by hand. */
public final class PointsScreen extends Screen<JSONObject> {
    private static final String[] PERIODS = {"season", "month", "week"};

    private final Ui.Chips chips;
    private List<JSONObject> rows = new ArrayList<>();

    public PointsScreen(BaseActivity activity) {
        super(activity);
        chips = new Ui.Chips(activity, Arrays.asList(str(R.string.period_season), str(R.string.period_month), str(R.string.period_week)),
                0, index -> reload());
    }

    @Override
    public CharSequence title() {
        return str(R.string.points_title);
    }

    @Override
    public void addActions(TopBar bar) {
        if (activity.canEdit()) bar.addAction(R.drawable.ic_add, str(R.string.points_give), v -> give());
        super.addActions(bar);
    }

    @Override
    protected JSONObject fetch(Api api) throws Exception {
        return api.points(PERIODS[Math.max(0, chips.selected())]);
    }

    @Override
    protected void render(JSONObject report) {
        if (chips.view.getParent() != null) ((LinearLayout) chips.view.getParent()).removeView(chips.view);
        add(chips.view, 0);
        String since = Json.str(report, "since");
        if (since != null) add(Ui.small(activity, str(R.string.points_since, Format.day(activity, java.time.LocalDate.parse(since), true))), 10);

        rows = Json.objects(report, "items");
        add(Ui.section(activity, str(R.string.points_board), plural(R.plurals.members_count, rows.size())), 24);
        if (rows.isEmpty()) body.addView(Ui.empty(activity, str(R.string.points_empty)));
        for (JSONObject row : rows) body.addView(row(row));

        JSONObject rules = report.optJSONObject("rules");
        if (rules != null) {
            add(Ui.section(activity, str(R.string.points_rules), null), 32);
            add(Ui.small(activity, str(R.string.points_rules_text, rules.optInt("day"), rules.optInt("min_minutes"), rules.optInt("hour"),
                    rules.optInt("team_day"), Math.abs(rules.optInt("no_sign_out")))), 0);
        }

        List<JSONObject> adjustments = Json.objects(report, "adjustments");
        add(Ui.section(activity, str(R.string.points_adjustments), null), 32);
        if (adjustments.isEmpty()) body.addView(Ui.empty(activity, str(R.string.points_no_adjustments)));
        for (JSONObject adjustment : adjustments) {
            int points = adjustment.optInt("points");
            String under = Json.str(adjustment, "reason", "") + "\n" + Format.when(activity, Json.instant(adjustment, "created_at"));
            String by = Json.str(adjustment, "awarded_by");
            if (by != null) under += " · " + by;
            TextView value = Ui.text(activity, (points > 0 ? "+" : "") + points, 16, points < 0 ? Ui.DANGER_FG : Ui.ACCENT_FG, Ui.BOLD);
            body.addView(Rows.item(activity, null, Json.str(adjustment, "person_name"), under, value,
                    activity.canEdit() ? v -> removeAdjustment(adjustment) : null));
        }
    }

    private LinearLayout row(JSONObject row) {
        TextView rank = Ui.text(activity, Integer.toString(row.optInt("rank")), 18, row.optInt("rank") <= 3 ? Ui.ACCENT_FG : Ui.DIM, Ui.DISPLAY);
        rank.setGravity(Gravity.CENTER);
        rank.setMinWidth(Ui.dp(activity, 28));
        LinearLayout lead = Ui.row(activity);
        lead.setGravity(Gravity.CENTER_VERTICAL);
        lead.addView(rank);
        lead.addView(Rows.avatar(activity, row, 36), Ui.left(activity, 8));
        String under = str(R.string.points_breakdown, plural(R.plurals.days_count, row.optInt("days")), row.optInt("hours"),
                row.optInt("attendance"), row.optInt("team_days"));
        if (row.optInt("penalties") != 0) under += " · " + str(R.string.points_penalties, row.optInt("penalties"));
        if (row.optInt("adjustments") != 0) under += " · " + str(R.string.points_by_hand, signed(row.optInt("adjustments")));
        return Rows.item(activity, lead, Json.str(row, "full_name"), under,
                Ui.text(activity, Integer.toString(row.optInt("total")), 20, Ui.FG, Ui.DISPLAY),
                v -> PeopleScreen.openPerson(activity, row.optInt("id")));
    }

    private static String signed(int value) {
        return (value > 0 ? "+" : "") + value;
    }

    private void give() {
        if (rows.isEmpty()) {
            activity.toast(R.string.points_empty);
            return;
        }
        LinearLayout content = Ui.column(activity);
        content.addView(Ui.eyebrow(activity, str(R.string.points_who)));
        List<String> names = new ArrayList<>();
        for (JSONObject row : rows) names.add(Json.str(row, "full_name", "?"));
        Spinner who = new Spinner(activity);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(activity, android.R.layout.simple_spinner_item, names);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        who.setAdapter(adapter);
        content.addView(who, Ui.top(activity, 4));
        Ui.Field points = new Ui.Field(activity, str(R.string.points_amount), "5",
                InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_FLAG_SIGNED);
        content.addView(points.view, Ui.top(activity, 16));
        Ui.Field reason = new Ui.Field(activity, str(R.string.points_reason), str(R.string.points_reason_hint),
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        content.addView(reason.view, Ui.top(activity, 16));
        content.addView(Ui.small(activity, str(R.string.points_give_help)), Ui.top(activity, 8));
        TextView error = activity.formError();
        content.addView(error, Ui.top(activity, 6));
        activity.form(str(R.string.points_give), content, str(R.string.save), () -> {
            int amount;
            try {
                amount = Integer.parseInt(points.value());
            } catch (NumberFormatException e) {
                amount = 0;
            }
            if (amount == 0 || Math.abs(amount) > 500) {
                BaseActivity.showFormError(error, str(R.string.points_amount_invalid));
                return false;
            }
            if (reason.value().isEmpty()) {
                BaseActivity.showFormError(error, str(R.string.points_reason_missing));
                return false;
            }
            int personId = rows.get(Math.max(0, who.getSelectedItemPosition())).optInt("id");
            int value = amount;
            activity.act(() -> activity.api().addAdjustment(personId, value, reason.value()), done -> {
                activity.toast(R.string.points_given);
                reload();
            });
            return true;
        });
    }

    private void removeAdjustment(JSONObject adjustment) {
        activity.confirm(str(R.string.points_remove_title), str(R.string.points_remove_text, signed(adjustment.optInt("points")),
                Json.str(adjustment, "person_name")), str(R.string.remove), () -> activity.act(() -> {
                    activity.api().deleteAdjustment(adjustment.optInt("id"));
                    return true;
                }, done -> reload()));
    }
}
