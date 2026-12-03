package org.frc8806.workshop.ui;

import android.content.Context;
import android.view.Gravity;
import android.view.View;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.R;

/** The bar at the top of a screen: back, the title, and a few icon actions. */
public final class TopBar extends LinearLayout {
    private final TextView title;
    private final LinearLayout actions;
    private final ImageView back;

    public TopBar(Context context) {
        super(context);
        setOrientation(VERTICAL);
        setBackgroundColor(Ui.BG);
        LinearLayout line = Ui.row(context);
        line.setMinimumHeight(Ui.dp(context, 56));
        line.setPadding(Ui.dp(context, 4), 0, Ui.dp(context, 4), 0);

        back = iconButton(context, R.drawable.ic_back, context.getString(R.string.back));
        back.setVisibility(GONE);
        line.addView(back);

        title = Ui.oneLine(Ui.text(context, "", 20, Ui.FG, Ui.BOLD));
        LayoutParams titleParams = Ui.fill();
        titleParams.leftMargin = Ui.dp(context, 12);
        line.addView(title, titleParams);

        actions = Ui.row(context);
        line.addView(actions);
        addView(line, Ui.matchWrap());
        addView(Ui.rule(context));
    }

    public void setTitle(CharSequence text) {
        title.setText(text);
    }

    public void showBack(View.OnClickListener onBack) {
        back.setVisibility(VISIBLE);
        back.setOnClickListener(onBack);
        ((LayoutParams) title.getLayoutParams()).leftMargin = Ui.dp(getContext(), 4);
    }

    public void clearActions() {
        actions.removeAllViews();
    }

    public View addAction(int icon, CharSequence label, View.OnClickListener onClick) {
        ImageView button = iconButton(getContext(), icon, label);
        button.setOnClickListener(onClick);
        actions.addView(button);
        return button;
    }

    /** A text action, for things without an obvious icon. */
    public View addTextAction(CharSequence label, View.OnClickListener onClick) {
        TextView button = Ui.button(getContext(), label, Ui.Tone.QUIET);
        button.setPadding(Ui.dp(getContext(), 12), 0, Ui.dp(getContext(), 12), 0);
        button.setOnClickListener(onClick);
        actions.addView(button);
        return button;
    }

    private static ImageView iconButton(Context context, int icon, CharSequence label) {
        ImageView button = Ui.icon(context, icon, Ui.FG, 48);
        int pad = Ui.dp(context, 12);
        button.setPadding(pad, pad, pad, pad);
        button.setScaleType(ImageView.ScaleType.FIT_CENTER);
        button.setContentDescription(label);
        button.setTooltipText(label);
        button.setBackground(Ui.ripple(new android.graphics.drawable.ColorDrawable(0)));
        button.setClickable(true);
        button.setFocusable(true);
        LayoutParams params = new LayoutParams(Ui.dp(context, 48), Ui.dp(context, 48));
        params.gravity = Gravity.CENTER_VERTICAL;
        button.setLayoutParams(params);
        return button;
    }
}
