package org.frc8806.workshop;

import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.net.ApiException;
import org.frc8806.workshop.net.Cookies;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.student.CalendarTab;
import org.frc8806.workshop.student.HomeTab;
import org.frc8806.workshop.student.HoursTab;
import org.frc8806.workshop.student.MessagesTab;
import org.frc8806.workshop.ui.Tabs;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;

import java.time.LocalDate;

/**
 * Student mode: the app on a student's own phone, linked by a mentor's QR code or by the student
 * signing in with their own login. Four tabs: home
 * (in or out, how many are in, hours, points, next classes, announcements), the calendar with
 * their classes and "I can't come", hours with visits and points, and messages (announcements and
 * their conversation with the mentors). It never opens the admin screens, and only ever shows the
 * student's own records.
 */
public class StudentActivity extends BaseActivity {
    public static final String EXTRA_TAB = "tab";
    public static final int TAB_HOME = 0;
    public static final int TAB_CALENDAR = 1;
    public static final int TAB_HOURS = 2;
    public static final int TAB_MESSAGES = 3;

    private static final int[] ICONS = {R.drawable.ic_overview, R.drawable.ic_calendar, R.drawable.ic_clock, R.drawable.ic_chat};
    private static final int[] LABELS = {R.string.student_tab_home, R.string.student_tab_calendar, R.string.student_tab_hours, R.string.student_tab_messages};

    private final Screen<?>[] tabs = new Screen<?>[4];
    private final View[] tabButtons = new View[4];
    private FrameLayout content;
    private TopBar bar;
    private UpdatePanel updates;
    private int current = -1;
    private boolean unlinked;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (Server.student(this) == null) {
            startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
            finish();
            return;
        }
        updates = new UpdatePanel(this);
        LinearLayout root = Ui.column(this);
        root.setBackgroundColor(Ui.BG);
        bar = new TopBar(this);
        root.addView(bar, Ui.matchWrap());
        content = new FrameLayout(this);
        root.addView(content, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1));
        root.addView(Ui.rule(this));
        LinearLayout tabBar = Ui.row(this);
        for (int i = 0; i < tabs.length; i++) {
            int index = i;
            tabButtons[i] = Tabs.button(this, ICONS[i], getString(LABELS[i]), v -> select(index));
            tabBar.addView(tabButtons[i], new LinearLayout.LayoutParams(0, Ui.dp(this, 64), 1));
        }
        root.addView(tabBar, Ui.matchWrap());
        Ui.padForSystemBars(root, true, true);
        setContentView(root);

        LateNightJob.schedule(this); // sign-ins, announcements and the mentors' answers arrive as notifications
        askForNotifications();
        int tab = savedInstanceState != null ? savedInstanceState.getInt(EXTRA_TAB, 0) : getIntent().getIntExtra(EXTRA_TAB, 0);
        select(tab);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (content != null && !unlinked && intent.hasExtra(EXTRA_TAB)) select(intent.getIntExtra(EXTRA_TAB, 0));
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        outState.putInt(EXTRA_TAB, Math.max(current, 0));
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (current >= 0 && !unlinked) tabs[current].show();
    }

    @Override
    protected void onPause() {
        if (current >= 0) tabs[current].hide();
        super.onPause();
    }

    private Screen<?> tab(int index) {
        if (tabs[index] == null) {
            switch (index) {
                case TAB_CALENDAR: tabs[index] = new CalendarTab(this); break;
                case TAB_HOURS: tabs[index] = new HoursTab(this); break;
                case TAB_MESSAGES: tabs[index] = new MessagesTab(this); break;
                default: tabs[index] = new HomeTab(this); break;
            }
        }
        return tabs[index];
    }

    /** Show a tab (also from the home tab: a class opens the calendar on its day). */
    public void select(int index) {
        if (index < 0 || index >= tabs.length) index = 0;
        if (current == index || unlinked) return;
        if (current >= 0) tabs[current].hide();
        current = index;
        Screen<?> screen = tab(index);
        content.removeAllViews();
        content.addView(screen.view(), new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        bar.setTitle(screen.title());
        bar.clearActions();
        screen.addActions(bar);
        for (int i = 0; i < tabButtons.length; i++) Tabs.select(tabButtons[i], i == index);
        if (index == TAB_MESSAGES) Tabs.dot(tabButtons[TAB_MESSAGES], false);
        if (inFront()) screen.show();
    }

    /** The calendar, on one day. */
    public void showDay(LocalDate day) {
        ((CalendarTab) tab(TAB_CALENDAR)).pick(day);
        select(TAB_CALENDAR);
    }

    /** Something new for the student in Messages: a mentor's answer or an announcement. */
    public void markMessages(boolean news) {
        if (current != TAB_MESSAGES) Tabs.dot(tabButtons[TAB_MESSAGES], news);
    }

    public UpdatePanel updates() {
        return updates;
    }

    /** A mentor unlinked this phone, or the student was deleted: no screen can load any more. */
    @Override
    public boolean signedOutBy(Exception error) {
        if (error instanceof ApiException && "phone_not_linked".equals(((ApiException) error).code)) {
            gone();
            return true;
        }
        return false;
    }

    public void unlink() {
        confirm(getString(R.string.student_unlink_title), getString(R.string.student_unlink_text), getString(R.string.student_unlink),
                () -> act(() -> {
                    api().studentUnlink();
                    return true;
                }, done -> {
                    forget();
                    toast(R.string.student_unlinked);
                    startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
                    finish();
                }));
    }

    private void gone() {
        if (unlinked) return;
        unlinked = true;
        if (current >= 0) tabs[current].hide();
        forget();
        LinearLayout column = Ui.column(this);
        int pad = Ui.dp(this, 24);
        column.setPadding(pad, pad, pad, pad);
        column.setBackgroundColor(Ui.BG);
        ImageView crest = new ImageView(this);
        crest.setImageResource(R.drawable.crest);
        crest.setContentDescription(getString(R.string.app_name));
        column.addView(crest, new LinearLayout.LayoutParams(Ui.dp(this, 64), Ui.dp(this, 64)));
        column.addView(Ui.eyebrow(this, getString(R.string.student_kicker)), Ui.top(this, 24));
        column.addView(Ui.title(this, getString(R.string.student_gone_title), 30), Ui.top(this, 8));
        column.addView(Ui.body(this, getString(R.string.student_gone)), Ui.top(this, 12));
        LinearLayout buttons = Ui.row(this);
        TextView signIn = Ui.button(this, getString(R.string.login_sign_in), Ui.Tone.ACCENT);
        signIn.setOnClickListener(v -> signIn(0));
        buttons.addView(signIn);
        TextView scan = Ui.button(this, getString(R.string.scan_qr), Ui.Tone.NEUTRAL);
        scan.setOnClickListener(v -> startActivity(new Intent(this, ScanActivity.class)));
        buttons.addView(scan, Ui.left(this, 12));
        column.addView(buttons, Ui.top(this, 24));
        TextView settings = Ui.button(this, getString(R.string.settings), Ui.Tone.QUIET);
        settings.setOnClickListener(v -> startActivity(new Intent(this, SetupActivity.class)));
        column.addView(settings, Ui.wrapTop(this, 12));
        Ui.padForSystemBars(column, true, true);
        setContentView(column);
    }

    private void forget() {
        Server.setStudent(this, null);
        Cookies.get(this).clear(Cookies.STUDENT);
        LateNightJob.schedule(this);
    }
}
