package org.frc8806.workshop.ui;

import android.app.Activity;
import android.content.Context;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.R;
import org.frc8806.workshop.net.Json;
import org.json.JSONObject;

import java.time.Instant;

/** List rows: a photo or mark, a name, a line under it, and something on the right. */
public final class Rows {
    private Rows() {}

    /** A row with a bottom rule. Any of {@code lead}, {@code subtitle}, {@code trailing} may be null. */
    public static LinearLayout item(Context context, View lead, CharSequence title, CharSequence subtitle,
                                    View trailing, View.OnClickListener onClick) {
        LinearLayout outer = Ui.column(context);
        LinearLayout line = Ui.row(context);
        int pad = Ui.dp(context, 12);
        line.setPadding(0, pad, 0, pad);
        line.setMinimumHeight(Ui.dp(context, 56));
        if (lead != null) {
            LinearLayout.LayoutParams params = lead.getLayoutParams() instanceof LinearLayout.LayoutParams
                    ? (LinearLayout.LayoutParams) lead.getLayoutParams() : Ui.wrap();
            params.rightMargin = Ui.dp(context, 14);
            line.addView(lead, params);
        }
        LinearLayout texts = Ui.column(context);
        TextView name = Ui.oneLine(Ui.text(context, title, 16, Ui.FG, Ui.MEDIUM));
        name.setTag("title");
        texts.addView(name);
        if (subtitle != null && subtitle.length() > 0) {
            TextView under = Ui.small(context, subtitle);
            under.setMaxLines(3);
            under.setTag("subtitle");
            texts.addView(under, Ui.top(context, 2));
        }
        line.addView(texts, Ui.fill());
        if (trailing != null) {
            LinearLayout.LayoutParams params = Ui.wrap();
            params.leftMargin = Ui.dp(context, 12);
            params.gravity = Gravity.CENTER_VERTICAL;
            line.addView(trailing, params);
        }
        if (onClick != null) {
            line.setBackground(Ui.pressable());
            line.setOnClickListener(onClick);
        }
        outer.addView(line, Ui.matchWrap());
        outer.addView(Ui.rule(context));
        return outer;
    }

    /** A person from any list the server sends (name, photo_sample_id, role, subteam...). */
    public static Avatar avatar(Activity activity, JSONObject person, int sizeDp) {
        Avatar avatar = new Avatar(activity, sizeDp);
        Integer photo = Json.optInteger(person, "photo_sample_id");
        avatar.show(activity, Json.str(person, "full_name", "?"), photo == null ? null : Photos.sampleKey(photo));
        return avatar;
    }

    /** The name for a scan: the server logs unregistered faces as "Unregistered #12", in English
     *  (also a face an admin said the kiosk named wrongly, "wrong_person"). */
    public static String eventName(Context context, JSONObject event) {
        String name = Json.str(event, "person_name", "?");
        String code = Json.str(event, "reason_code");
        if (("unregistered".equals(code) || "wrong_person".equals(code)) && event.isNull("person_id")) {
            java.util.regex.Matcher number = java.util.regex.Pattern.compile("#(\\d+)").matcher(name);
            if (number.find()) return context.getString(R.string.unregistered_n, Integer.parseInt(number.group(1)));
        }
        return name;
    }

    public static String roleLine(Context context, JSONObject person) {
        String extra = "guest".equals(Json.str(person, "person_type")) ? Json.str(person, "job_title") : null;
        return Format.roleLine(context, Json.str(person, "role"), Json.str(person, "subteam"), extra);
    }

    /** A row of the access log: entry, exit or refusal, with the match. */
    public static LinearLayout event(Activity activity, JSONObject event, View.OnClickListener onClick) {
        boolean granted = event.optBoolean("granted");
        boolean in = "in".equals(Json.str(event, "direction"));
        int color = !granted ? Ui.DANGER : in ? Ui.ACCENT : Ui.RULE_3;
        View mark = Ui.mark(activity, color, 10);
        String kind = activity.getString(!granted ? R.string.event_refused : in ? R.string.event_in : R.string.event_out);
        Instant at = Json.instant(event, "created_at");
        StringBuilder under = new StringBuilder(kind).append(" · ").append(Format.when(activity, at));
        String camera = Json.str(event, "camera"); // which kiosk camera, when the kiosk names them
        if (camera != null) under.append(" · ").append(camera);
        String reason = Json.str(event, "reason_code");
        if (!granted || reason != null) {
            String text = Format.reason(activity, reason, Json.str(event, "reason"));
            if (!text.isEmpty()) under.append('\n').append(text);
        }
        if ("admin".equals(Json.str(event, "source"))) under.append(" · ").append(activity.getString(R.string.source_admin));
        Double similarity = Json.optDouble(event, "similarity");
        TextView match = similarity == null ? null : Ui.mono(activity, Format.percent(similarity), Ui.DIM);
        LinearLayout row = item(activity, mark, eventName(activity, event), under, match, onClick);
        if (!granted) ((TextView) row.findViewWithTag("subtitle")).setTextColor(Ui.MUTED);
        return row;
    }

    /** "›" on the right of a row that opens something. */
    public static View chevron(Context context) {
        return Ui.icon(context, R.drawable.ic_chevron, Ui.DIM, 20);
    }

    /** A small button on the right of a row. */
    public static TextView action(Context context, CharSequence label, Ui.Tone tone, View.OnClickListener onClick) {
        TextView button = Ui.button(context, label, tone);
        button.setTextSize(14);
        int padH = Ui.dp(context, tone == Ui.Tone.QUIET ? 4 : 12);
        button.setPadding(padH, Ui.dp(context, 6), padH, Ui.dp(context, 6));
        button.setMinHeight(Ui.dp(context, 36));
        button.setOnClickListener(onClick);
        return button;
    }

    /** A notice across the page: red for warnings, framed for information. */
    public static LinearLayout banner(Context context, CharSequence title, CharSequence text, boolean danger,
                                      CharSequence actionLabel, View.OnClickListener onAction) {
        LinearLayout box = Ui.column(context);
        int pad = Ui.dp(context, 14);
        box.setPadding(pad, pad, pad, pad);
        box.setBackground(Ui.box(danger ? Ui.DANGER_WASH : Ui.SURFACE, danger ? Ui.DANGER : Ui.RULE_2, Ui.dp(context, 1)));
        TextView head = Ui.text(context, title, 15, danger ? Ui.DANGER_FG : Ui.FG, Ui.BOLD);
        box.addView(head);
        if (text != null) box.addView(Ui.small(context, text), Ui.top(context, 4));
        if (actionLabel != null) {
            TextView action = action(context, actionLabel, danger ? Ui.Tone.DANGER : Ui.Tone.NEUTRAL, onAction);
            box.addView(action, Ui.wrapTop(context, 10));
        }
        return box;
    }
}
