package org.frc8806.workshop.student;

import android.content.Context;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.R;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;

/** What the student tabs share: a class, an announcement, the last sign-in, tiles in pairs. */
final class Views {
    private Views() {}

    /** Came, Missed, Can't come, Coming up or Cancelled, as a badge. */
    static TextView status(Context context, JSONObject item) {
        if (item.optBoolean("skipped")) return Ui.badge(context, context.getString(R.string.class_cancelled), Ui.Tone.NEUTRAL);
        switch (Json.str(item, "status", "pending")) {
            case "came": return Ui.badge(context, context.getString(R.string.class_came), Ui.Tone.ACCENT);
            case "missed": return Ui.badge(context, context.getString(R.string.class_missed), Ui.Tone.DANGER);
            case "excused": return Ui.badge(context, context.getString(R.string.class_excused), Ui.Tone.NEUTRAL);
            default: return Ui.badge(context, context.getString(R.string.class_pending), Ui.Tone.NEUTRAL);
        }
    }

    /**
     * One class: its name, when and where, and whether the student came. {@code withDay} adds the
     * date (lists of several days); {@code full} adds late, left early and the mentors' note.
     */
    static LinearLayout classRow(Context context, JSONObject item, boolean withDay, boolean full, View.OnClickListener onClick) {
        LinearLayout box = Ui.column(context);
        int pad = Ui.dp(context, 12);
        box.setPadding(pad, pad, pad, pad);
        boolean skipped = item.optBoolean("skipped");
        box.setBackground(onClick == null ? Ui.box(Ui.SURFACE, Ui.RULE, Ui.dp(context, 1))
                : Ui.ripple(Ui.box(Ui.SURFACE, Ui.RULE, Ui.dp(context, 1))));

        LinearLayout top = Ui.row(context);
        top.setGravity(Gravity.CENTER_VERTICAL);
        View stripe = Ui.mark(context, skipped ? Ui.RULE_3 : Ui.ACCENT, 4);
        stripe.setLayoutParams(new LinearLayout.LayoutParams(Ui.dp(context, 3), Ui.dp(context, 36)));
        top.addView(stripe);
        LinearLayout text = Ui.column(context);
        TextView title = Ui.text(context, Json.str(item, "title", ""), 16, skipped ? Ui.MUTED : Ui.FG, Ui.BOLD);
        if (skipped) title.setPaintFlags(title.getPaintFlags() | android.graphics.Paint.STRIKE_THRU_TEXT_FLAG);
        text.addView(title);
        StringBuilder when = new StringBuilder();
        if (withDay) when.append(Format.day(context, LocalDate.parse(Json.str(item, "day")), false)).append(" · ");
        when.append(context.getString(R.string.time_range, Json.str(item, "start_time", ""), Json.str(item, "end_time", "")));
        String place = Json.str(item, "place");
        if (place != null) when.append(" · ").append(place);
        text.addView(Ui.mono(context, when, Ui.MUTED), Ui.top(context, 2));
        LinearLayout.LayoutParams textParams = Ui.fill();
        textParams.leftMargin = Ui.dp(context, 10);
        top.addView(text, textParams);
        top.addView(status(context, item), Ui.left(context, 8));
        box.addView(top);

        if (full) {
            List<String> flags = new ArrayList<>();
            if (item.optBoolean("late")) flags.add(context.getString(R.string.class_late));
            if (item.optBoolean("left_early")) flags.add(context.getString(R.string.class_left_early));
            Instant arrived = Json.instant(item, "arrived");
            if (arrived != null) {
                Instant left = Json.instant(item, "left");
                flags.add(0, left == null ? context.getString(R.string.class_in_since, Format.time(context, arrived))
                        : context.getString(R.string.time_range, Format.time(context, arrived), Format.time(context, left)));
            }
            if (!flags.isEmpty()) box.addView(Ui.small(context, String.join(" · ", flags)), Ui.top(context, 8));
            String note = Json.str(item, "note");
            if (note != null && !skipped) {
                TextView noteView = Ui.small(context, note);
                noteView.setTextColor(Ui.FG_2);
                box.addView(noteView, Ui.top(context, 6));
            }
        }
        if (onClick != null) {
            box.setClickable(true);
            box.setFocusable(true);
            box.setOnClickListener(onClick);
        }
        return box;
    }

    static LinearLayout announcement(Context context, JSONObject item) {
        LinearLayout box = Ui.column(context);
        int pad = Ui.dp(context, 12);
        box.setPadding(pad, pad, pad, pad);
        box.setBackground(Ui.box(Ui.SURFACE, Ui.RULE, Ui.dp(context, 1)));
        box.addView(Ui.body(context, Json.str(item, "body", "")));
        String meta = Format.teams(context, item.optJSONArray("subteams")) + " · " + Json.str(item, "author_name", "")
                + " · " + Format.when(context, Json.instant(item, "created_at"));
        box.addView(Ui.mono(context, meta, Ui.DIM), Ui.top(context, 8));
        return box;
    }

    /** "Signed in today, 6:02 PM · Front door", or how the last visit ended. Null before any. */
    static String passage(Context context, JSONObject passage) {
        if (passage == null) return null;
        String when = Format.when(context, Json.instant(passage, "at"));
        String camera = Json.str(passage, "camera");
        if ("in".equals(Json.str(passage, "direction"))) {
            String line = context.getString(R.string.student_signed_in, when);
            return camera == null ? line : line + " · " + camera;
        }
        if (passage.optBoolean("auto")) return context.getString(R.string.student_signed_out_auto, when);
        if (passage.optBoolean("by_mentor")) return context.getString(R.string.student_signed_out_mentor, when);
        String line = context.getString(R.string.student_signed_out, when);
        return camera == null ? line : line + " · " + camera;
    }

    /** Tiles two to a row. */
    static LinearLayout pairs(Context context, View... tiles) {
        LinearLayout grid = Ui.column(context);
        for (int i = 0; i < tiles.length; i += 2) {
            LinearLayout row = Ui.row(context);
            row.addView(tiles[i], new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1));
            if (i + 1 < tiles.length) {
                LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.MATCH_PARENT, 1);
                params.leftMargin = Ui.dp(context, 10);
                row.addView(tiles[i + 1], params);
            } else {
                row.addView(new View(context), new LinearLayout.LayoutParams(0, 1, 1));
            }
            grid.addView(row, i == 0 ? Ui.matchWrap() : Ui.top(context, 10));
        }
        return grid;
    }

    /** "12.5 h". */
    static String hours(Context context, long seconds) {
        return context.getString(R.string.student_hours_value, Format.hours(seconds));
    }
}
