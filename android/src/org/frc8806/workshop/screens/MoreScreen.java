package org.frc8806.workshop.screens;

import android.content.Intent;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.ScreenActivity;
import org.frc8806.workshop.SetupActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;

/** Everything that is not a tab: reports, the log, saved faces, accounts, the server, settings. */
public final class MoreScreen extends Screen<Api.Session> {
    public MoreScreen(BaseActivity activity) {
        super(activity);
    }

    @Override
    public CharSequence title() {
        return str(R.string.tab_more);
    }

    @Override
    public void addActions(TopBar bar) {}

    @Override
    protected Api.Session fetch(Api api) {
        return api.session();
    }

    @Override
    protected void render(Api.Session session) {
        if (session != null) {
            String name = session.displayName.isEmpty() ? session.username : session.displayName;
            add(Ui.eyebrow(activity, activity.api().base()), 0);
            add(Ui.title(activity, name, 26), 6);
            add(Ui.small(activity, str(R.string.more_signed_in_as, Format.accountRole(activity, session.role))), 4);
        }

        add(Ui.section(activity, str(R.string.more_reports), null), 28);
        link(R.string.hours_title, R.string.more_hours, ScreenActivity.HOURS);
        link(R.string.calendar_title, R.string.more_calendar, ScreenActivity.CALENDAR);
        link(R.string.points_title, R.string.more_points, ScreenActivity.POINTS);
        link(R.string.log_title, R.string.more_log, ScreenActivity.LOG);
        link(R.string.captures_title, R.string.more_captures, ScreenActivity.CAPTURES);

        add(Ui.section(activity, str(R.string.more_admin), null), 28);
        if (activity.isAdmin()) link(R.string.accounts_title, R.string.more_accounts, ScreenActivity.ACCOUNTS);
        link(R.string.kiosks_title, R.string.more_kiosks, ScreenActivity.KIOSKS);
        link(R.string.system_title, R.string.more_system, ScreenActivity.SYSTEM);

        add(Ui.section(activity, str(R.string.more_this_phone), null), 28);
        body.addView(Rows.item(activity, null, str(R.string.settings), str(R.string.more_settings), Rows.chevron(activity),
                v -> activity.startActivity(new Intent(activity, SetupActivity.class).putExtra(SetupActivity.EXTRA_FROM_APP, true))));
        body.addView(Rows.item(activity, null, str(R.string.sign_out), str(R.string.more_sign_out), null, v -> signOut()));
    }

    private void link(int title, int text, String screen) {
        body.addView(Rows.item(activity, null, str(title), str(text), Rows.chevron(activity), v -> ScreenActivity.open(activity, screen)));
    }

    private void signOut() {
        activity.confirm(str(R.string.sign_out_confirm), null, str(R.string.sign_out), () -> Async.run(activity, () -> {
            activity.api().logout();
            return true;
        }, done -> activity.signIn(0), failure -> activity.signIn(0)));
    }
}
