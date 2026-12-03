package org.frc8806.workshop.screens;

import android.widget.LinearLayout;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.time.LocalDate;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Time in the workshop per team member: today, this week and this season. */
public final class HoursScreen extends Screen<JSONObject> {
    private static final String[] ORDER = {"season", "week", "today"};

    private final Ui.Chips chips;
    private final LinearLayout list;
    private List<JSONObject> items = new ArrayList<>();

    public HoursScreen(BaseActivity activity) {
        super(activity);
        chips = new Ui.Chips(activity, Arrays.asList(str(R.string.hours_season), str(R.string.hours_week), str(R.string.hours_today)),
                0, index -> paint());
        list = Ui.column(activity);
    }

    @Override
    public CharSequence title() {
        return str(R.string.hours_title);
    }

    @Override
    protected JSONObject fetch(Api api) throws Exception {
        JSONObject report = api.hours();
        Format.setZone(Json.str(report, "timezone"));
        return report;
    }

    @Override
    protected void render(JSONObject report) {
        items = Json.objects(report, "items");
        String start = Json.str(report, "season_start");
        long total = 0;
        for (JSONObject row : items) total += row.optLong("season");
        add(Ui.body(activity, start == null ? str(R.string.hours_lede_plain)
                : str(R.string.hours_lede, Format.day(activity, LocalDate.parse(start), true))), 0);
        add(Ui.stat(activity, str(R.string.hours_team_season), Format.hours(total) + " h",
                plural(R.plurals.members_count, items.size()), false), 16);
        if (chips.view.getParent() != null) ((LinearLayout) chips.view.getParent()).removeView(chips.view);
        if (list.getParent() != null) ((LinearLayout) list.getParent()).removeView(list);
        add(chips.view, 24);
        add(list, 8);
        paint();
    }

    private void paint() {
        String key = ORDER[Math.max(0, chips.selected())];
        List<JSONObject> sorted = new ArrayList<>(items);
        sorted.sort((a, b) -> Long.compare(b.optLong(key), a.optLong(key)));
        list.removeAllViews();
        if (sorted.isEmpty()) list.addView(Ui.empty(activity, str(R.string.hours_empty)));
        for (JSONObject row : sorted) {
            String under = Rows.roleLine(activity, row);
            String line = str(R.string.hours_line, Format.duration(activity, row.optLong("today")),
                    Format.duration(activity, row.optLong("week")), plural(R.plurals.days_count, row.optInt("days")));
            under = under.isEmpty() ? line : under + "\n" + line;
            String value = "today".equals(key) || "week".equals(key) ? Format.duration(activity, row.optLong(key))
                    : Format.hours(row.optLong(key)) + " h";
            LinearLayout item = Rows.item(activity, Rows.avatar(activity, row, 40), Json.str(row, "full_name"), under,
                    Ui.text(activity, value, 16, Ui.FG, Ui.BOLD), v -> PeopleScreen.openPerson(activity, row.optInt("id")));
            if (row.optBoolean("is_inside")) {
                LinearLayout texts = (LinearLayout) item.findViewWithTag("title").getParent();
                texts.addView(Ui.badge(activity, str(R.string.inside), Ui.Tone.ACCENT), Ui.wrapTop(activity, 6));
            }
            list.addView(item);
        }
    }
}
