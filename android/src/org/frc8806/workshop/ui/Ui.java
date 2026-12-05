package org.frc8806.workshop.ui;

import android.content.Context;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.os.Build;
import android.text.InputType;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import java.util.ArrayList;
import java.util.List;

/**
 * Views in the same style as the web pages (web/assets/css/base.css): charcoal, square corners,
 * 1px rules instead of cards, mono labels, one blue for actions and one red for warnings.
 */
public final class Ui {
    public static final int BG = 0xFF121316;
    public static final int SURFACE = 0xFF17191D;
    public static final int SURFACE_2 = 0xFF1D2025;
    public static final int WELL = 0xFF0B0C0E;
    public static final int RULE = 0xFF2C2E33;
    public static final int RULE_2 = 0xFF3A3D44;
    public static final int RULE_3 = 0xFF5C5F67;
    public static final int FG = 0xFFF2F2F3;
    public static final int FG_2 = 0xFFC9CBD1;
    public static final int MUTED = 0xFFA8AAB1;
    public static final int DIM = 0xFF868991;
    public static final int ACCENT = 0xFF2A6DF4;
    public static final int ACCENT_FG = 0xFF6AA5FF;
    public static final int ACCENT_WASH = 0x242A6DF4;
    public static final int DANGER = 0xFFE5534B;
    public static final int DANGER_FG = 0xFFFF8A80;
    public static final int DANGER_WASH = 0x1FE5534B;
    public static final int NAVY = 0xFF1F2C5C;

    public static final Typeface DISPLAY = Typeface.create("sans-serif-black", Typeface.NORMAL);
    public static final Typeface BOLD = Typeface.create("sans-serif", Typeface.BOLD);
    public static final Typeface MEDIUM = Typeface.create("sans-serif-medium", Typeface.NORMAL);
    public static final Typeface TEXT = Typeface.create("sans-serif", Typeface.NORMAL);
    public static final Typeface MONO = Typeface.MONOSPACE;

    /** How a button or badge looks. */
    public enum Tone { ACCENT, NEUTRAL, DANGER, QUIET }

    private Ui() {}

    public static int dp(Context context, float value) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, value, context.getResources().getDisplayMetrics()));
    }

    /* ------------------------------------------------------------------- text */

    public static TextView text(Context context, CharSequence value, float sp, int color, Typeface face) {
        TextView view = new TextView(context);
        view.setText(value);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        view.setTextColor(color);
        view.setTypeface(face);
        view.setIncludeFontPadding(true);
        return view;
    }

    /** Small upper-case mono label, like the web pages' eyebrows. */
    public static TextView eyebrow(Context context, CharSequence value) {
        TextView view = text(context, value, 11, MUTED, MONO);
        view.setAllCaps(true);
        view.setLetterSpacing(0.12f);
        // Long labels wrap in narrow columns; the mono font's lines sit too close otherwise.
        view.setLineSpacing(dp(context, 3), 1f);
        return view;
    }

    /** Page and person names: heavy and large. */
    public static TextView title(Context context, CharSequence value, float sp) {
        TextView view = text(context, value, sp, FG, DISPLAY);
        view.setLineSpacing(0, 1.02f);
        view.setLetterSpacing(-0.01f);
        return view;
    }

    public static TextView heading(Context context, CharSequence value) {
        return text(context, value, 18, FG, BOLD);
    }

    public static TextView body(Context context, CharSequence value) {
        TextView view = text(context, value, 15, FG_2, TEXT);
        view.setLineSpacing(0, 1.3f);
        return view;
    }

    public static TextView small(Context context, CharSequence value) {
        TextView view = text(context, value, 13, MUTED, TEXT);
        view.setLineSpacing(0, 1.25f);
        return view;
    }

    public static TextView mono(Context context, CharSequence value, int color) {
        TextView view = text(context, value, 12, color, MONO);
        view.setLetterSpacing(0.04f);
        return view;
    }

    public static TextView oneLine(TextView view) {
        view.setSingleLine(true);
        view.setEllipsize(TextUtils.TruncateAt.END);
        return view;
    }

    /* ---------------------------------------------------------------- buttons */

    public static TextView button(Context context, CharSequence label, Tone tone) {
        int fg = tone == Tone.ACCENT ? 0xFFFFFFFF : tone == Tone.DANGER ? DANGER_FG : tone == Tone.QUIET ? ACCENT_FG : FG;
        TextView view = text(context, label, 15, fg, MEDIUM);
        int padH = dp(context, tone == Tone.QUIET ? 4 : 18);
        int padV = dp(context, 11);
        view.setPadding(padH, padV, padH, padV);
        view.setGravity(Gravity.CENTER);
        view.setMinHeight(dp(context, 44));
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(tone == Tone.ACCENT ? ACCENT : 0x00000000);
        if (tone == Tone.NEUTRAL) shape.setStroke(dp(context, 1), RULE_3);
        if (tone == Tone.DANGER) shape.setStroke(dp(context, 1), DANGER);
        view.setBackground(ripple(shape));
        view.setClickable(true);
        view.setFocusable(true);
        return view;
    }

    /** Dims a button while it cannot be used. */
    public static void enable(View view, boolean on) {
        view.setEnabled(on);
        view.setAlpha(on ? 1f : 0.45f);
    }

    public static Drawable ripple(Drawable content) {
        return new RippleDrawable(ColorStateList.valueOf(0x22FFFFFF), content, new ColorDrawable(0xFFFFFFFF));
    }

    /** A plain pressable background for list rows. */
    public static Drawable pressable() {
        return ripple(new ColorDrawable(0x00000000));
    }

    public static GradientDrawable box(int fill, int stroke, int strokePx) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(fill);
        if (strokePx > 0) shape.setStroke(strokePx, stroke);
        return shape;
    }

    /* ----------------------------------------------------------------- badges */

    /** A small square label: Pending, Inside, Admin... */
    public static TextView badge(Context context, CharSequence label, Tone tone) {
        int fg = tone == Tone.ACCENT ? 0xFFFFFFFF : tone == Tone.DANGER ? DANGER_FG : MUTED;
        TextView view = text(context, label, 10, fg, MONO);
        view.setAllCaps(true);
        view.setLetterSpacing(0.1f);
        int padH = dp(context, 6);
        int padV = dp(context, 2);
        view.setPadding(padH, padV, padH, padV);
        int fill = tone == Tone.ACCENT ? ACCENT : tone == Tone.DANGER ? DANGER_WASH : 0x00000000;
        int stroke = tone == Tone.DANGER ? DANGER : RULE_3;
        view.setBackground(box(fill, stroke, tone == Tone.ACCENT ? 0 : dp(context, 1)));
        view.setSingleLine(true);
        return view;
    }

    /** A filled square in a tone colour, like the web's state marks. */
    public static View mark(Context context, int color, int sizeDp) {
        View view = new View(context);
        view.setBackgroundColor(color);
        view.setLayoutParams(new LinearLayout.LayoutParams(dp(context, sizeDp), dp(context, sizeDp)));
        return view;
    }

    /* ------------------------------------------------------------------ chips */

    /** A row of single-choice chips (tabs inside a page). */
    public static final class Chips {
        public interface OnPick {
            void picked(int index);
        }

        public final HorizontalScrollView view;
        private final List<TextView> chips = new ArrayList<>();
        private int selected = -1;

        public Chips(Context context, List<? extends CharSequence> labels, int initial, OnPick onPick) {
            LinearLayout row = new LinearLayout(context);
            row.setOrientation(LinearLayout.HORIZONTAL);
            for (int i = 0; i < labels.size(); i++) {
                TextView chip = text(context, labels.get(i), 14, MUTED, MEDIUM);
                int padH = dp(context, 14);
                chip.setPadding(padH, dp(context, 8), padH, dp(context, 8));
                chip.setSingleLine(true);
                int index = i;
                chip.setOnClickListener(v -> {
                    select(index);
                    onPick.picked(index);
                });
                LinearLayout.LayoutParams params = wrap();
                params.rightMargin = dp(context, 8);
                row.addView(chip, params);
                chips.add(chip);
            }
            view = new HorizontalScrollView(context);
            view.setHorizontalScrollBarEnabled(false);
            view.setFillViewport(true);
            view.addView(row);
            select(initial);
        }

        public void select(int index) {
            selected = index;
            Context context = view.getContext();
            for (int i = 0; i < chips.size(); i++) {
                boolean on = i == index;
                TextView chip = chips.get(i);
                chip.setTextColor(on ? FG : MUTED);
                chip.setBackground(ripple(box(on ? ACCENT_WASH : 0x00000000, on ? ACCENT : RULE_2, dp(context, 1))));
            }
        }

        public int selected() {
            return selected;
        }

        public void setLabel(int index, CharSequence label) {
            chips.get(index).setText(label);
        }
    }

    /* ---------------------------------------------------------------- layout */

    public static LinearLayout column(Context context) {
        LinearLayout view = new LinearLayout(context);
        view.setOrientation(LinearLayout.VERTICAL);
        return view;
    }

    public static LinearLayout row(Context context) {
        LinearLayout view = new LinearLayout(context);
        view.setOrientation(LinearLayout.HORIZONTAL);
        view.setGravity(Gravity.CENTER_VERTICAL);
        return view;
    }

    public static LinearLayout.LayoutParams matchWrap() {
        return new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
    }

    public static LinearLayout.LayoutParams wrap() {
        return new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
    }

    /** Takes the rest of a row. */
    public static LinearLayout.LayoutParams fill() {
        return new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1);
    }

    /**
     * Empty space that pushes what follows to the end of a row. Zero height on purpose: a plain
     * View asked to wrap its content takes all the height it is offered, which stretches the row
     * to the whole screen when a short page is laid out to fill the window.
     */
    public static void addSpacer(LinearLayout row) {
        row.addView(new View(row.getContext()), new LinearLayout.LayoutParams(0, 0, 1));
    }

    public static LinearLayout.LayoutParams top(Context context, int dp) {
        LinearLayout.LayoutParams params = matchWrap();
        params.topMargin = dp(context, dp);
        return params;
    }

    public static LinearLayout.LayoutParams wrapTop(Context context, int dp) {
        LinearLayout.LayoutParams params = wrap();
        params.topMargin = dp(context, dp);
        return params;
    }

    public static LinearLayout.LayoutParams left(Context context, int dp) {
        LinearLayout.LayoutParams params = wrap();
        params.leftMargin = dp(context, dp);
        return params;
    }

    public static View rule(Context context) {
        View view = new View(context);
        view.setBackgroundColor(RULE);
        view.setLayoutParams(new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(context, 1) / 2 + 1)));
        return view;
    }

    public static void addRule(LinearLayout parent, int topDp) {
        View rule = rule(parent.getContext());
        LinearLayout.LayoutParams params = (LinearLayout.LayoutParams) rule.getLayoutParams();
        params.topMargin = dp(parent.getContext(), topDp);
        parent.addView(rule, params);
    }

    /** Eyebrow, a rule, and an optional note on the right: starts a block of a page. */
    public static View section(Context context, CharSequence title, CharSequence note) {
        LinearLayout block = column(context);
        LinearLayout line = row(context);
        View square = mark(context, ACCENT, 7);
        line.addView(square);
        TextView label = eyebrow(context, title);
        line.addView(label, left(context, 8));
        addSpacer(line);
        if (note != null) line.addView(oneLine(mono(context, note, DIM)));
        block.addView(line);
        addRule(block, 10);
        return block;
    }

    /** A block with a 1px frame. */
    public static LinearLayout panel(Context context, int padDp) {
        LinearLayout view = column(context);
        int pad = dp(context, padDp);
        view.setPadding(pad, pad, pad, pad);
        view.setBackground(box(SURFACE, RULE, dp(context, 1)));
        return view;
    }

    /** A figure: a big number, a label, and a note under it. */
    public static LinearLayout stat(Context context, CharSequence label, CharSequence value, CharSequence note, boolean warn) {
        LinearLayout tile = column(context);
        int pad = dp(context, 14);
        tile.setPadding(pad, pad, pad, pad);
        tile.setBackground(box(warn ? DANGER_WASH : SURFACE, warn ? DANGER : RULE, dp(context, 1)));
        tile.addView(eyebrow(context, label));
        TextView number = title(context, value, 30);
        if (warn) number.setTextColor(DANGER_FG);
        tile.addView(number, top(context, 6));
        if (note != null) tile.addView(small(context, note), top(context, 2));
        return tile;
    }

    public static ImageView icon(Context context, int drawable, int tint, int sizeDp) {
        ImageView view = new ImageView(context);
        view.setImageResource(drawable);
        view.setImageTintList(ColorStateList.valueOf(tint));
        view.setLayoutParams(new LinearLayout.LayoutParams(dp(context, sizeDp), dp(context, sizeDp)));
        return view;
    }

    /* ------------------------------------------------------------------ input */

    /** A labelled one-line text field. */
    public static final class Field {
        public final LinearLayout view;
        public final EditText edit;
        private final TextView label;

        public Field(Context context, CharSequence labelText, CharSequence hint, int inputType) {
            view = column(context);
            label = eyebrow(context, labelText);
            view.addView(label);
            edit = new EditText(context);
            edit.setSingleLine((inputType & InputType.TYPE_TEXT_FLAG_MULTI_LINE) == 0);
            edit.setInputType(inputType);
            edit.setHint(hint);
            edit.setHintTextColor(DIM);
            edit.setTextColor(FG);
            edit.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
            edit.setBackgroundTintList(ColorStateList.valueOf(RULE_3));
            view.addView(edit, top(context, 2));
        }

        public String value() {
            return edit.getText().toString().trim();
        }

        public Field set(CharSequence value) {
            edit.setText(value == null ? "" : value);
            return this;
        }

        public void setLabel(CharSequence text) {
            label.setText(text);
        }
    }

    /* ------------------------------------------------------------------ states */

    public static View loading(Context context) {
        LinearLayout box = column(context);
        box.setGravity(Gravity.CENTER);
        int pad = dp(context, 48);
        box.setPadding(pad, pad, pad, pad);
        ProgressBar spinner = new ProgressBar(context);
        spinner.setIndeterminateTintList(ColorStateList.valueOf(ACCENT));
        box.addView(spinner, new LinearLayout.LayoutParams(dp(context, 36), dp(context, 36)));
        return box;
    }

    /** A quiet line for an empty list. */
    public static TextView empty(Context context, CharSequence message) {
        TextView view = small(context, message);
        int pad = dp(context, 4);
        view.setPadding(0, dp(context, 14), 0, pad);
        return view;
    }

    /**
     * Keep content clear of the status bar, navigation bar, notch and keyboard. Android 15 draws
     * apps edge to edge, so every screen pads its root by these insets, on top of the padding the
     * root already has (the "Can't reach the server" page lost its margins when they replaced it).
     */
    public static void padForSystemBars(View root, boolean top, boolean bottom) {
        int baseLeft = root.getPaddingLeft();
        int baseTop = root.getPaddingTop();
        int baseRight = root.getPaddingRight();
        int baseBottom = root.getPaddingBottom();
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            int l;
            int t;
            int r;
            int b;
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                l = bars.left;
                t = bars.top;
                r = bars.right;
                b = bars.bottom;
            } else {
                l = insets.getSystemWindowInsetLeft();
                t = insets.getSystemWindowInsetTop();
                r = insets.getSystemWindowInsetRight();
                b = insets.getSystemWindowInsetBottom();
            }
            view.setPadding(baseLeft + l, baseTop + (top ? t : 0), baseRight + r, baseBottom + (bottom ? b : 0));
            return insets;
        });
        root.requestApplyInsets();
    }
}
