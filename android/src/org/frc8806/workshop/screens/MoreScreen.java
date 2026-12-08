package org.frc8806.workshop.screens;

import android.content.Intent;
import android.widget.TextView;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.ScanActivity;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.ScreenActivity;
import org.frc8806.workshop.SetupActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

/**
 * Everything that is not a tab: students' messages, reports, the log, saved faces, accounts,
 * the server, settings.
 */
public final class MoreScreen extends Screen<MoreScreen.Data> {
    static final class Data {
        Api.Session session;
        int unread; // students' messages no mentor has read
    }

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
    protected Data fetch(Api api) {
        Data data = new Data();
        data.session = api.session();
        if (data.session != null && data.session.canEdit()) {
            try {
                JSONObject messages = api.alerts().optJSONObject("messages");
                data.unread = messages == null ? 0 : messages.optInt("unread");
            } catch (Exception ignored) {
                // an older server, or offline: the list still works
            }
        }
        return data;
    }

    @Override
    protected void render(Data data) {
        Api.Session session = data.session;
        if (session != null) {
            String name = session.displayName.isEmpty() ? session.username : session.displayName;
            add(Ui.eyebrow(activity, activity.api().base()), 0);
            add(Ui.title(activity, name, 26), 6);
            add(Ui.small(activity, str(R.string.more_signed_in_as, Format.accountRole(activity, session.role))), 4);
        }

        if (activity.canEdit()) {
            add(Ui.section(activity, str(R.string.messages_title), null), 28);
            TextView badge = data.unread > 0 ? Ui.badge(activity, Integer.toString(data.unread), Ui.Tone.ACCENT) : null;
            body.addView(Rows.item(activity, null, str(R.string.messages_title), MessagesScreen.summary(activity, data.unread),
                    badge != null ? badge : Rows.chevron(activity), v -> ScreenActivity.open(activity, ScreenActivity.MESSAGES)));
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
        if (activity.canEdit()) { // mentors and admins sign the admin panel in by scanning its code
            body.addView(Rows.item(activity, null, str(R.string.signin_computer), str(R.string.signin_computer_help), Rows.chevron(activity),
                    v -> activity.startActivity(new Intent(activity, ScanActivity.class))));
        }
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
