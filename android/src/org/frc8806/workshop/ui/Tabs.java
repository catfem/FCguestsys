package org.frc8806.workshop.ui;

import android.content.Context;
import android.content.res.ColorStateList;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/** The row of tabs at the bottom of the app: an icon and a label each, the chosen one marked. */
public final class Tabs {
    private Tabs() {}

    /** One tab. {@link #select} marks it; {@link #dot} shows that something new is in it. */
    public static View button(Context context, int icon, String label, View.OnClickListener onClick) {
        LinearLayout cell = Ui.column(context);
        cell.setGravity(Gravity.CENTER_HORIZONTAL);
        cell.setBackground(Ui.pressable());
        cell.setClickable(true);
        cell.setFocusable(true);
        cell.setContentDescription(label);
        cell.setOnClickListener(onClick);
        View mark = new View(context);
        mark.setTag("mark");
        mark.setBackgroundColor(Ui.ACCENT);
        cell.addView(mark, new LinearLayout.LayoutParams(Ui.dp(context, 32), Ui.dp(context, 2)));

        FrameLayout iconBox = new FrameLayout(context);
        ImageView image = Ui.icon(context, icon, Ui.DIM, 24);
        image.setTag("icon");
        iconBox.addView(image, new FrameLayout.LayoutParams(Ui.dp(context, 24), Ui.dp(context, 24), Gravity.CENTER));
        View dot = Ui.mark(context, Ui.DANGER, 8);
        dot.setTag("dot");
        dot.setVisibility(View.GONE);
        iconBox.addView(dot, new FrameLayout.LayoutParams(Ui.dp(context, 8), Ui.dp(context, 8), Gravity.TOP | Gravity.END));
        LinearLayout.LayoutParams boxParams = new LinearLayout.LayoutParams(Ui.dp(context, 32), Ui.dp(context, 24));
        boxParams.topMargin = Ui.dp(context, 8);
        cell.addView(iconBox, boxParams);

        TextView text = Ui.oneLine(Ui.text(context, label, 12, Ui.DIM, Ui.MEDIUM));
        text.setTag("label");
        cell.addView(text, Ui.wrapTop(context, 2));
        return cell;
    }

    public static void select(View button, boolean on) {
        ((ImageView) button.findViewWithTag("icon")).setImageTintList(ColorStateList.valueOf(on ? Ui.FG : Ui.DIM));
        ((TextView) button.findViewWithTag("label")).setTextColor(on ? Ui.FG : Ui.DIM);
        button.findViewWithTag("mark").setVisibility(on ? View.VISIBLE : View.INVISIBLE);
        button.setSelected(on);
    }

    public static void dot(View button, boolean on) {
        button.findViewWithTag("dot").setVisibility(on ? View.VISIBLE : View.GONE);
    }
}
