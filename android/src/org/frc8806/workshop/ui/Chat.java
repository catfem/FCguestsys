package org.frc8806.workshop.ui;

import android.content.Context;
import android.text.InputFilter;
import android.text.InputType;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.R;
import org.frc8806.workshop.net.Json;
import org.json.JSONObject;

/**
 * A conversation between a student and the mentors: message bubbles (this side's on the
 * right) and a box to write in. Used by the mentors' thread screen and by student mode.
 */
public final class Chat {
    public static final int MAX_LENGTH = 1000;

    private Chat() {
    }

    /**
     * One message: who and when above, the text in a box. {@code mine} puts it on the right with
     * "Seen" or "Sent" under it.
     */
    public static View bubble(Context context, JSONObject message, boolean mine, String name) {
        LinearLayout box = Ui.column(context);
        box.setGravity(mine ? Gravity.END : Gravity.START);
        String when = Format.when(context, Json.instant(message, "created_at"));
        TextView meta = Ui.small(context, name + " · " + when);
        meta.setTextColor(Ui.MUTED);
        box.addView(meta, Ui.wrap());

        TextView text = Ui.text(context, Json.str(message, "body", ""), 15, Ui.FG, Ui.TEXT);
        text.setTextIsSelectable(true);
        text.setLineSpacing(0, 1.15f);
        int padH = Ui.dp(context, 14);
        int padV = Ui.dp(context, 10);
        text.setPadding(padH, padV, padH, padV);
        text.setBackground(mine ? Ui.box(Ui.ACCENT_WASH, 0, 0) : Ui.box(Ui.SURFACE, Ui.RULE, Ui.dp(context, 1)));
        LinearLayout.LayoutParams textParams = Ui.wrapTop(context, 4);
        int screen = context.getResources().getDisplayMetrics().widthPixels;
        text.setMaxWidth((int) (screen * 0.8f));
        box.addView(text, textParams);

        if (mine) {
            boolean seen = Json.str(message, "read_at") != null;
            TextView state = Ui.small(context, context.getString(seen ? R.string.chat_seen : R.string.chat_sent));
            state.setTextColor(seen ? Ui.ACCENT_FG : Ui.DIM);
            box.addView(state, Ui.wrapTop(context, 3));
        }
        return box;
    }

    /** The box to write in, with Send. Keep one and add it again after each redraw: what was typed stays. */
    public static final class Compose {
        public final LinearLayout view;
        public final EditText field;
        public final TextView send;

        public Compose(Context context, CharSequence hint, View.OnClickListener onSend) {
            view = Ui.column(context);
            field = new EditText(context);
            field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
            field.setMinLines(2);
            field.setMaxLines(6);
            field.setGravity(Gravity.TOP | Gravity.START);
            field.setFilters(new InputFilter[] {new InputFilter.LengthFilter(MAX_LENGTH)});
            field.setHint(hint);
            field.setHintTextColor(Ui.DIM);
            field.setTextColor(Ui.FG);
            field.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
            int pad = Ui.dp(context, 12);
            field.setPadding(pad, pad, pad, pad);
            field.setBackground(Ui.box(Ui.WELL, Ui.RULE, Ui.dp(context, 1)));
            view.addView(field, Ui.matchWrap());
            send = Ui.button(context, context.getString(R.string.chat_send), Ui.Tone.ACCENT);
            send.setOnClickListener(onSend);
            LinearLayout.LayoutParams sendParams = Ui.wrapTop(context, 10);
            sendParams.gravity = Gravity.END;
            view.addView(send, sendParams);
        }

        public String text() {
            return field.getText().toString().trim();
        }

        /** Take the box off the page it was on, to put it on the new one. */
        public LinearLayout detached() {
            if (view.getParent() instanceof ViewGroup) ((ViewGroup) view.getParent()).removeView(view);
            return view;
        }
    }
}
