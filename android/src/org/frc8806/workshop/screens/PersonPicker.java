package org.frc8806.workshop.screens;

import android.app.AlertDialog;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.View;
import android.view.ViewGroup;
import android.widget.BaseAdapter;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.TextView;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** Choose a registered person, with a search box: members first, the suggested one on top. */
final class PersonPicker {
    interface Picked {
        void picked(JSONObject person);
    }

    private PersonPicker() {
    }

    /** {@code type}: "user" for team members only, or null for everyone. */
    static void show(BaseActivity activity, CharSequence title, String type, int suggestedId, Picked onPick) {
        activity.act(() -> Json.objects(activity.api().people(null, type, null, null)),
                people -> open(activity, title, sorted(people, suggestedId), suggestedId, onPick));
    }

    private static List<JSONObject> sorted(List<JSONObject> people, int suggestedId) {
        List<JSONObject> sorted = new ArrayList<>(people);
        sorted.sort((a, b) -> {
            int first = Boolean.compare(a.optInt("id") != suggestedId, b.optInt("id") != suggestedId);
            if (first != 0) return first;
            int guest = Boolean.compare("guest".equals(Json.str(a, "person_type")), "guest".equals(Json.str(b, "person_type")));
            return guest != 0 ? guest : Json.str(a, "full_name", "").compareToIgnoreCase(Json.str(b, "full_name", ""));
        });
        return sorted;
    }

    private static String detail(BaseActivity activity, JSONObject person, int suggestedId) {
        List<String> parts = new ArrayList<>();
        if (person.optInt("id") == suggestedId) parts.add(activity.getString(R.string.pick_looks_like));
        String memberId = Json.str(person, "member_id");
        if (memberId != null) parts.add(memberId);
        String subteam = Json.str(person, "subteam");
        String role = Json.str(person, "role");
        if ("guest".equals(Json.str(person, "person_type")) && role != null) parts.add(Format.role(activity, role));
        else if (subteam != null) parts.add(Format.subteam(activity, subteam));
        return String.join(" · ", parts);
    }

    private static void open(BaseActivity activity, CharSequence title, List<JSONObject> people, int suggestedId, Picked onPick) {
        LinearLayout box = Ui.column(activity);
        int pad = Ui.dp(activity, 22);
        box.setPadding(pad, Ui.dp(activity, 8), pad, 0);
        Ui.Field search = new Ui.Field(activity, activity.getString(R.string.pick_find), "",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PERSON_NAME);
        box.addView(search.view);
        TextView empty = Ui.small(activity, activity.getString(R.string.pick_none));
        empty.setVisibility(View.GONE);
        box.addView(empty, Ui.top(activity, 12));

        List<JSONObject> shown = new ArrayList<>(people);
        BaseAdapter adapter = new BaseAdapter() {
            @Override
            public int getCount() {
                return shown.size();
            }

            @Override
            public Object getItem(int position) {
                return shown.get(position);
            }

            @Override
            public long getItemId(int position) {
                return shown.get(position).optInt("id");
            }

            @Override
            public View getView(int position, View convertView, ViewGroup parent) {
                JSONObject person = shown.get(position);
                LinearLayout row = Ui.column(activity);
                row.setPadding(0, Ui.dp(activity, 10), 0, Ui.dp(activity, 10));
                row.addView(Ui.oneLine(Ui.text(activity, Json.str(person, "full_name", "?"), 16, Ui.FG, Ui.MEDIUM)));
                String line = detail(activity, person, suggestedId);
                if (!line.isEmpty()) {
                    TextView under = Ui.small(activity, line);
                    if (person.optInt("id") == suggestedId) under.setTextColor(Ui.ACCENT_FG);
                    row.addView(under, Ui.top(activity, 2));
                }
                return row;
            }
        };
        ListView list = new ListView(activity);
        list.setDivider(null);
        list.setAdapter(adapter);
        box.addView(list, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, Ui.dp(activity, 320)));

        AlertDialog dialog = activity.dialog().setTitle(title).setView(box).setNegativeButton(R.string.cancel, null).create();
        list.setOnItemClickListener((parent, view, position, id) -> {
            dialog.dismiss();
            onPick.picked(shown.get(position));
        });
        search.edit.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
            }

            @Override
            public void afterTextChanged(Editable text) {
                String q = text.toString().trim().toLowerCase(Locale.ROOT);
                shown.clear();
                for (JSONObject person : people) {
                    if (q.isEmpty() || Json.str(person, "full_name", "").toLowerCase(Locale.ROOT).contains(q)
                            || Json.str(person, "member_id", "").toLowerCase(Locale.ROOT).contains(q)) shown.add(person);
                }
                adapter.notifyDataSetChanged();
                empty.setVisibility(shown.isEmpty() ? View.VISIBLE : View.GONE);
            }
        });
        dialog.show();
    }
}
