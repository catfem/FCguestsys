package org.frc8806.workshop;

import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.net.Uri;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.ui.Ui;

/**
 * "Privacy policy", in Settings and on a student's Home: what the app and the server keep, and
 * a button that opens PRIVACY.md (app stores ask for the policy to be easy to find in the app).
 */
public final class PrivacyPanel {
    /** The policy, in English and Chinese. The iOS app opens the same page. */
    public static final String URL = "https://github.com/catfem/FCguestsys/blob/main/PRIVACY.md";

    private PrivacyPanel() {}

    public static LinearLayout view(BaseActivity activity) {
        LinearLayout view = Ui.column(activity);
        view.addView(Ui.text(activity, activity.getString(R.string.privacy_title), 17, Ui.FG, Ui.MEDIUM));
        view.addView(Ui.small(activity, activity.getString(R.string.privacy_text)), Ui.top(activity, 4));
        TextView read = Ui.button(activity, activity.getString(R.string.privacy_read), Ui.Tone.QUIET);
        read.setOnClickListener(v -> {
            try {
                activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(URL)));
            } catch (ActivityNotFoundException e) {
                activity.toast(URL);
            }
        });
        view.addView(read, Ui.wrapTop(activity, 12));
        return view;
    }
}
