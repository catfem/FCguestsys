package org.frc8806.workshop;

import android.content.Context;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.content.res.ColorStateList;
import android.os.Build;
import android.util.TypedValue;
import android.view.View;
import android.view.WindowInsets;
import android.widget.TextView;

/** Views in the same style as the web pages: dark, square corners, 1px rules, one blue. */
final class Ui {
    static final int BG = 0xFF121316;
    static final int SURFACE = 0xFF17191D;
    static final int RULE = 0xFF2C2E33;
    static final int RULE_2 = 0xFF3A3D44;
    static final int FG = 0xFFF2F2F3;
    static final int MUTED = 0xFFA8AAB1;
    static final int DIM = 0xFF868991;
    static final int ACCENT = 0xFF2A6DF4;
    static final int ACCENT_FG = 0xFF6AA5FF;
    static final int DANGER_FG = 0xFFFF8A80;

    static final Typeface DISPLAY = Typeface.create("sans-serif-black", Typeface.NORMAL);
    static final Typeface MEDIUM = Typeface.create("sans-serif-medium", Typeface.NORMAL);
    static final Typeface MONO = Typeface.MONOSPACE;

    private Ui() {}

    static int dp(Context context, float value) {
        return Math.round(TypedValue.applyDimension(
                TypedValue.COMPLEX_UNIT_DIP, value, context.getResources().getDisplayMetrics()));
    }

    static TextView text(Context context, CharSequence value, float sp, int color, Typeface face) {
        TextView view = new TextView(context);
        view.setText(value);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        view.setTextColor(color);
        view.setTypeface(face);
        return view;
    }

    /** Small upper-case mono label, like the web pages' eyebrows. */
    static TextView eyebrow(Context context, CharSequence value) {
        TextView view = text(context, value, 11, MUTED, MONO);
        view.setAllCaps(true);
        view.setLetterSpacing(0.12f);
        return view;
    }

    static TextView button(Context context, CharSequence label, boolean primary) {
        TextView view = text(context, label, 15, primary ? 0xFFFFFFFF : FG, MEDIUM);
        int padH = dp(context, 20);
        int padV = dp(context, 12);
        view.setPadding(padH, padV, padH, padV);
        view.setGravity(android.view.Gravity.CENTER);
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(primary ? ACCENT : 0x00000000);
        if (!primary) shape.setStroke(dp(context, 1), RULE_2);
        view.setBackground(new RippleDrawable(ColorStateList.valueOf(0x33FFFFFF), shape, new ColorDrawable(0xFFFFFFFF)));
        view.setClickable(true);
        view.setFocusable(true);
        return view;
    }

    static View rule(Context context) {
        View view = new View(context);
        view.setBackgroundColor(RULE);
        view.setMinimumHeight(1);
        return view;
    }

    /**
     * Keep content clear of the status bar, navigation bar, notch and keyboard. Android 15 draws
     * apps edge to edge, so every screen pads its root by these insets.
     */
    static void padForSystemBars(View root) {
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            int left;
            int top;
            int right;
            int bottom;
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars()
                        | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                left = bars.left;
                top = bars.top;
                right = bars.right;
                bottom = bars.bottom;
            } else {
                left = insets.getSystemWindowInsetLeft();
                top = insets.getSystemWindowInsetTop();
                right = insets.getSystemWindowInsetRight();
                bottom = insets.getSystemWindowInsetBottom();
            }
            view.setPadding(left, top, right, bottom);
            return insets;
        });
        root.requestApplyInsets();
    }
}
