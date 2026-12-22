package org.frc8806.workshop.student;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.R;
import org.frc8806.workshop.StudentActivity;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

/**
 * The student's member card on the team website, on the home tab: open it, or make or edit it in
 * the website's card maker (they sign in there with their own login), and how far the physical
 * card they asked for has got.
 */
final class CardSection {
    private CardSection() {}

    /** {@code card}: the server's StudentCard ("url" is null until they make one). */
    static View view(StudentActivity activity, JSONObject card) {
        LinearLayout column = Ui.column(activity);
        column.addView(Ui.section(activity, activity.getString(R.string.student_card_title), null));
        String make = Json.str(card, "make_url");
        String url = Json.str(card, "url");
        if (url == null) {
            column.addView(Ui.body(activity, activity.getString(R.string.student_card_none)), Ui.top(activity, 12));
            column.addView(open(activity, R.string.student_card_make, make, Ui.Tone.ACCENT), Ui.wrapTop(activity, 14));
            return column;
        }
        column.addView(Ui.text(activity, Json.str(card, "nickname", ""), 17, Ui.FG, Ui.MEDIUM), Ui.top(activity, 12));
        boolean hidden = card.optBoolean("hidden");
        TextView state = Ui.body(activity, activity.getString(hidden ? R.string.student_card_hidden : R.string.student_card_live));
        if (hidden) state.setTextColor(Ui.DANGER_FG);
        column.addView(state, Ui.top(activity, 6));
        JSONObject physical = card.optJSONObject("physical");
        if (physical != null) column.addView(Ui.body(activity, physicalText(activity, physical)), Ui.top(activity, 6));
        if (!hidden) column.addView(open(activity, R.string.student_card_open, url, Ui.Tone.NEUTRAL), Ui.wrapTop(activity, 14));
        column.addView(open(activity, R.string.student_card_edit, make, Ui.Tone.NEUTRAL), Ui.wrapTop(activity, 10));
        return column;
    }

    /** "NFC pin (NT$ 150): the team is making it." */
    private static String physicalText(StudentActivity activity, JSONObject physical) {
        String kind = Json.str(physical, chinese(activity) ? "name_zh" : "name_en", "");
        int text;
        switch (Json.str(physical, "state", "")) {
            case "made": text = R.string.student_card_made; break;
            case "handed_over": text = R.string.student_card_handed_over; break;
            default: text = R.string.student_card_wanted;
        }
        return activity.getString(text, kind, String.format(Format.locale(activity), "%,d", physical.optInt("fee")));
    }

    /** A button that opens a page of the team website in the browser, in the app's language. */
    private static TextView open(StudentActivity activity, int label, String url, Ui.Tone tone) {
        TextView button = Ui.button(activity, activity.getString(label), tone);
        button.setOnClickListener(v -> {
            Uri page = Uri.parse(url).buildUpon().appendQueryParameter("lang", chinese(activity) ? "zh" : "en").build();
            try {
                activity.startActivity(new Intent(Intent.ACTION_VIEW, page));
            } catch (ActivityNotFoundException e) {
                activity.toast(url);
            }
        });
        return button;
    }

    private static boolean chinese(StudentActivity activity) {
        return "zh".equals(Format.locale(activity).getLanguage());
    }
}
