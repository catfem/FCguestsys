package org.frc8806.workshop;

import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.text.format.DateUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.LinearLayout;
import android.widget.Switch;
import android.widget.TextView;

import org.frc8806.workshop.ui.Ui;

/**
 * "App updates", in Settings and on a student's phone: this version, whether a newer one is out,
 * Check for updates or Install, and the switch for installing updates by themselves.
 */
public final class UpdatePanel {
    final LinearLayout view;
    private final BaseActivity activity;
    private final Context app;
    private final Switch automatic;
    private final TextView state;
    private final TextView check;
    private final TextView install;
    private final TextView page;
    private String failure; // what went wrong with the last Check or Install tapped here
    private final Runnable listener = this::render;

    public UpdatePanel(BaseActivity activity) {
        this.activity = activity;
        app = activity.getApplicationContext();
        view = Ui.column(activity);

        LinearLayout row = Ui.row(activity);
        row.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout text = Ui.column(activity);
        text.addView(Ui.text(activity, activity.getString(R.string.update_title), 17, Ui.FG, Ui.MEDIUM));
        text.addView(Ui.small(activity, activity.getString(Updater.enabled() ? R.string.update_auto_text : R.string.update_off_text)),
                Ui.top(activity, 4));
        row.addView(text, Ui.fill());
        automatic = new Switch(activity);
        automatic.setChecked(Updater.automatic(activity));
        automatic.setContentDescription(activity.getString(R.string.update_auto));
        automatic.setOnCheckedChangeListener((button, on) -> Updater.setAutomatic(app, on));
        automatic.setVisibility(Updater.enabled() ? View.VISIBLE : View.GONE);
        row.addView(automatic);
        view.addView(row, Ui.matchWrap());

        state = Ui.small(activity, "");
        view.addView(state, Ui.top(activity, 14));
        LinearLayout buttons = Ui.row(activity);
        install = Ui.button(activity, "", Ui.Tone.ACCENT);
        install.setOnClickListener(v -> install());
        buttons.addView(install);
        check = Ui.button(activity, activity.getString(R.string.update_check), Ui.Tone.NEUTRAL);
        check.setOnClickListener(v -> check());
        buttons.addView(check, Ui.left(activity, 12));
        page = Ui.button(activity, activity.getString(R.string.update_page), Ui.Tone.QUIET);
        page.setOnClickListener(v -> openPage());
        buttons.addView(page, Ui.left(activity, 12));
        buttons.setVisibility(Updater.enabled() ? View.VISIBLE : View.GONE);
        view.addView(buttons, Ui.top(activity, 12));

        view.addOnAttachStateChangeListener(new View.OnAttachStateChangeListener() {
            @Override
            public void onViewAttachedToWindow(View v) {
                Updater.listen(listener);
                render();
            }

            @Override
            public void onViewDetachedFromWindow(View v) {
                Updater.unlisten(listener);
            }
        });
        render();
    }

    /** The panel, out of the layout it was in (a screen that redraws adds it again). */
    public View detached() {
        if (view.getParent() instanceof ViewGroup) ((ViewGroup) view.getParent()).removeView(view);
        return view;
    }

    private void render() {
        String installed = Updater.installedVersion(activity);
        Updater.Release release = Updater.available(activity);
        Updater.Step step = Updater.step();
        String text;
        boolean error = false;
        boolean offer = release != null; // Install, rather than only Check
        if (!Updater.enabled()) {
            text = activity.getString(R.string.update_version, installed);
        } else if (step == Updater.Step.CHECKING) {
            text = activity.getString(R.string.update_checking);
        } else if (step == Updater.Step.DOWNLOADING) {
            text = activity.getString(R.string.update_downloading, Updater.working(), Updater.percent());
            offer = true;
        } else if (step == Updater.Step.INSTALLING) {
            text = activity.getString(Build.VERSION.SDK_INT >= 31 ? R.string.update_installing : R.string.update_installing_tap, Updater.working());
            offer = true;
        } else if (release != null && Updater.otherKey(activity, release.version)) {
            text = activity.getString(R.string.update_other_key, release.version);
            error = true;
            offer = false;
        } else if (failure != null) {
            text = failure;
            error = true;
        } else if (Updater.installError(activity) != null) {
            text = activity.getString(R.string.update_failed, Updater.installError(activity));
            error = true;
        } else if (release != null) {
            text = activity.getString(R.string.update_available, release.version, installed);
        } else if (Updater.checkedAt(activity) > 0) {
            text = activity.getString(R.string.update_latest, installed, when(Updater.checkedAt(activity)));
        } else {
            text = activity.getString(R.string.update_version, installed);
        }
        state.setText(text);
        state.setTextColor(error ? Ui.DANGER_FG : Ui.MUTED);
        String version = step == Updater.Step.IDLE ? (release != null ? release.version : "") : Updater.working();
        install.setText(activity.getString(R.string.update_install, version));
        install.setVisibility(offer ? View.VISIBLE : View.GONE);
        check.setVisibility(offer ? View.GONE : View.VISIBLE);
        page.setVisibility(release != null && Updater.otherKey(activity, release.version) ? View.VISIBLE : View.GONE);
        Ui.enable(install, step == Updater.Step.IDLE);
        Ui.enable(check, step == Updater.Step.IDLE);
    }

    private String when(long time) {
        int flags = DateUtils.FORMAT_SHOW_TIME;
        if (!DateUtils.isToday(time)) flags |= DateUtils.FORMAT_SHOW_DATE | DateUtils.FORMAT_ABBREV_MONTH;
        return DateUtils.formatDateTime(activity, time, flags);
    }

    private void check() {
        failure = null;
        Async.run(activity, () -> Updater.checkNow(app), found -> render(), error -> {
            failure = activity.getString(R.string.update_failed_check, Updater.describe(activity, error));
            render();
        });
    }

    /** Download if need be, and install now (also from the "ready to install" notification). */
    void install() {
        failure = null;
        Async.run(activity, () -> {
            Updater.installNow(app);
            return true;
        }, done -> render(), error -> {
            failure = activity.getString(R.string.update_failed, Updater.describe(activity, error));
            render();
        });
    }

    private void openPage() {
        try {
            activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(Updater.releasePage())));
        } catch (ActivityNotFoundException e) {
            activity.toast(Updater.releasePage());
        }
    }
}
