package org.frc8806.workshop.screens;

import android.text.InputType;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Every entry, exit and refusal, newest first, with filters; or one person's. */
public final class LogScreen extends Screen<JSONObject> {
    private static final int PAGE = 50;

    private final int personId;
    private final LinearLayout header;
    private final EditText search;
    private final Ui.Chips chips;
    private final List<JSONObject> events = new ArrayList<>();
    private int total;
    private boolean more;

    /** @param personId only this person's scans, or 0 for everyone */
    public LogScreen(BaseActivity activity, int personId) {
        super(activity);
        this.personId = personId;
        header = Ui.column(activity);
        search = new EditText(activity);
        search.setSingleLine(true);
        search.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        search.setImeOptions(EditorInfo.IME_ACTION_SEARCH);
        search.setHint(R.string.log_search);
        search.setHintTextColor(Ui.DIM);
        search.setTextColor(Ui.FG);
        search.setTextSize(16);
        search.setBackgroundTintList(android.content.res.ColorStateList.valueOf(Ui.RULE_3));
        search.setOnEditorActionListener((v, action, event) -> {
            if (action != EditorInfo.IME_ACTION_SEARCH) return false;
            reload();
            return true;
        });
        if (personId == 0) header.addView(search, Ui.matchWrap());
        chips = new Ui.Chips(activity, Arrays.asList(str(R.string.log_all), str(R.string.log_in), str(R.string.log_out), str(R.string.log_refused)),
                0, index -> reload());
        header.addView(chips.view, Ui.top(activity, personId == 0 ? 12 : 0));
    }

    @Override
    public CharSequence title() {
        return str(personId == 0 ? R.string.log_title : R.string.log_person_title);
    }

    @Override
    protected JSONObject fetch(Api api) throws Exception {
        return page(api, 0);
    }

    private JSONObject page(Api api, int offset) throws Exception {
        int filter = Math.max(0, chips.selected());
        String direction = filter == 1 ? "in" : filter == 2 ? "out" : null;
        String granted = filter == 3 ? "false" : filter == 1 || filter == 2 ? "true" : null;
        String q = search.getText().toString().trim();
        return api.events(PAGE, offset, direction, granted, q.isEmpty() ? null : q, personId == 0 ? null : personId);
    }

    @Override
    protected void render(JSONObject page) {
        events.clear();
        events.addAll(Json.objects(page, "items"));
        total = page.optInt("total", events.size());
        paint();
    }

    private void paint() {
        body.removeAllViews();
        if (header.getParent() != null) ((LinearLayout) header.getParent()).removeView(header);
        add(header, 0);
        add(Ui.mono(activity, plural(R.plurals.events_count, total), Ui.DIM), 12);
        if (events.isEmpty()) body.addView(Ui.empty(activity, str(R.string.log_empty)));
        for (JSONObject event : events) {
            Integer person = Json.optInteger(event, "person_id");
            body.addView(Rows.event(activity, event, person == null || personId != 0 ? null : v -> PeopleScreen.openPerson(activity, person)));
        }
        if (events.size() < total) {
            TextView next = Rows.action(activity, str(R.string.log_more), Ui.Tone.NEUTRAL, v -> loadMore());
            add(next, 14);
        }
    }

    private void loadMore() {
        if (more) return;
        more = true;
        int offset = events.size();
        activity.act(() -> page(activity.api(), offset), page -> {
            more = false;
            events.addAll(Json.objects(page, "items"));
            total = page.optInt("total", total);
            paint();
        });
    }
}
