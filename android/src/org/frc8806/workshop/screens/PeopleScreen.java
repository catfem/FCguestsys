package org.frc8806.workshop.screens;

import android.content.Context;
import android.content.Intent;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.widget.EditText;
import android.widget.LinearLayout;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.ScreenActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.time.Instant;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;

/** Everyone on file, in tabs, with a search. */
public final class PeopleScreen extends Screen<List<JSONObject>> {
    private static final String[] VIEWS = {"all", "students", "mentors", "guests", "inside", "pending", "attention"};

    private final LinearLayout header;
    private final LinearLayout list;
    private final EditText search;
    private final Ui.Chips chips;
    private List<JSONObject> people;

    public PeopleScreen(BaseActivity activity) {
        super(activity);
        header = Ui.column(activity);
        search = new EditText(activity);
        search.setSingleLine(true);
        search.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        search.setHint(R.string.people_search);
        search.setHintTextColor(Ui.DIM);
        search.setTextColor(Ui.FG);
        search.setTextSize(16);
        search.setBackgroundTintList(android.content.res.ColorStateList.valueOf(Ui.RULE_3));
        search.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {}

            @Override
            public void afterTextChanged(Editable s) {
                paint();
            }
        });
        header.addView(search, Ui.matchWrap());
        chips = new Ui.Chips(activity, Arrays.asList(str(R.string.people_all), str(R.string.people_students), str(R.string.people_mentors),
                str(R.string.people_guests), str(R.string.people_inside), str(R.string.people_pending), str(R.string.people_attention)),
                0, index -> paint());
        header.addView(chips.view, Ui.top(activity, 12));
        list = Ui.column(activity);
    }

    /** Open someone's page. */
    public static void openPerson(Context context, int id) {
        context.startActivity(ScreenActivity.intent(context, ScreenActivity.PERSON).putExtra(ScreenActivity.EXTRA_ID, id));
    }

    /** The form for a new person: type "user" or "guest". */
    public static void addPerson(Context context, String type) {
        context.startActivity(ScreenActivity.intent(context, ScreenActivity.PERSON_EDIT).putExtra(ScreenActivity.EXTRA_TYPE, type));
    }

    @Override
    public CharSequence title() {
        return str(R.string.people_title);
    }

    @Override
    public void addActions(TopBar bar) {
        if (activity.isAdmin()) bar.addAction(R.drawable.ic_add, str(R.string.add_person), v -> addPerson(activity, "user"));
        super.addActions(bar);
    }

    @Override
    protected List<JSONObject> fetch(Api api) throws Exception {
        return Json.objects(api.people(null, null, null, null));
    }

    @Override
    protected void render(List<JSONObject> data) {
        people = data;
        if (header.getParent() != null) ((LinearLayout) header.getParent()).removeView(header);
        if (list.getParent() != null) ((LinearLayout) list.getParent()).removeView(list);
        body.addView(header, Ui.matchWrap());
        body.addView(list, Ui.top(activity, 8));
        paint();
    }

    private boolean matches(JSONObject p, String view, String q) {
        boolean guest = "guest".equals(Json.str(p, "person_type"));
        boolean mentor = "mentor".equals(Json.str(p, "role"));
        boolean ok;
        switch (view) {
            case "students": ok = !guest && !mentor; break;
            case "mentors": ok = !guest && mentor; break;
            case "guests": ok = guest; break;
            case "inside": ok = p.optBoolean("is_inside"); break;
            case "pending": ok = "pending".equals(Json.str(p, "status")); break;
            case "attention": ok = "pending".equals(Json.str(p, "status")) || expired(p) || p.optInt("sample_count") == 0; break;
            default: ok = true;
        }
        if (!ok || q.isEmpty()) return ok;
        for (String key : new String[] {"full_name", "member_id", "job_title", "department", "host_name"}) {
            String value = Json.str(p, key);
            if (value != null && value.toLowerCase(Locale.ROOT).contains(q)) return true;
        }
        return false;
    }

    static boolean expired(JSONObject person) {
        Instant until = Json.instant(person, "valid_until");
        return until != null && until.isBefore(Instant.now());
    }

    private void paint() {
        if (people == null) return;
        String view = VIEWS[Math.max(0, chips.selected())];
        String q = search.getText().toString().trim().toLowerCase(Locale.ROOT);
        list.removeAllViews();
        int shown = 0;
        for (JSONObject person : people) {
            if (!matches(person, view, q)) continue;
            shown++;
            list.addView(row(person));
        }
        if (shown == 0) {
            String message = people.isEmpty() ? str(R.string.people_empty)
                    : !q.isEmpty() ? str(R.string.people_no_match, search.getText().toString().trim()) : str(R.string.people_empty_view);
            list.addView(Ui.empty(activity, message));
        } else {
            list.addView(Ui.mono(activity, plural(R.plurals.showing_people, shown), Ui.DIM), Ui.top(activity, 12));
        }
    }

    private LinearLayout row(JSONObject person) {
        boolean guest = "guest".equals(Json.str(person, "person_type"));
        StringBuilder under = new StringBuilder();
        String id = Json.str(person, "member_id");
        if (id != null) under.append(id).append(" · ");
        under.append(Rows.roleLine(activity, person));
        if (guest) {
            String org = Json.str(person, "department");
            if (org != null) under.append(" · ").append(org);
            String host = Json.str(person, "host_name");
            if (host != null) under.append('\n').append(str(R.string.visiting_host, host));
        }
        LinearLayout tags = Ui.column(activity);
        tags.setGravity(android.view.Gravity.END);
        String status = Json.str(person, "status", "active");
        if (!"active".equals(status)) tags.addView(Ui.badge(activity, Format.status(activity, status),
                "disabled".equals(status) ? Ui.Tone.DANGER : Ui.Tone.NEUTRAL), Ui.wrap());
        else if (guest && expired(person)) tags.addView(Ui.badge(activity, str(R.string.status_expired), Ui.Tone.DANGER), Ui.wrap());
        if (person.optBoolean("is_inside")) tags.addView(Ui.badge(activity, str(R.string.inside), Ui.Tone.ACCENT), Ui.wrapTop(activity, 4));
        if (person.optInt("sample_count") == 0) tags.addView(Ui.badge(activity, str(R.string.no_photos), Ui.Tone.DANGER), Ui.wrapTop(activity, 4));
        return Rows.item(activity, Rows.avatar(activity, person, 44), Json.str(person, "full_name"), under,
                tags.getChildCount() == 0 ? null : tags, v -> openPerson(activity, person.optInt("id")));
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {}
}
