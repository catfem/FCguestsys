package org.frc8806.workshop;

import android.Manifest;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.screens.MoreScreen;
import org.frc8806.workshop.screens.OverviewScreen;
import org.frc8806.workshop.screens.PeopleScreen;
import org.frc8806.workshop.screens.PresenceScreen;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;

/**
 * The app's home: Overview, In &amp; out, People and More as tabs. Opens the setup screen when
 * no server is set, and the sign-in screen when nobody is signed in.
 */
public class MainActivity extends BaseActivity {
    public static final String EXTRA_TAB = "tab";
    public static final int TAB_OVERVIEW = 0;
    public static final int TAB_PRESENCE = 1;
    public static final int TAB_PEOPLE = 2;
    public static final int TAB_MORE = 3;

    private static final int REQ_NOTIFICATIONS = 3;
    private static final int[] ICONS = {R.drawable.ic_overview, R.drawable.ic_presence, R.drawable.ic_people, R.drawable.ic_more};
    private static final int[] LABELS = {R.string.tab_overview, R.string.tab_presence, R.string.tab_people, R.string.tab_more};

    private final Screen<?>[] tabs = new Screen<?>[4];
    private final View[] tabButtons = new View[4];
    private FrameLayout content;
    private TopBar bar;
    private int current = -1;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (Server.url(this) == null) {
            startActivity(new Intent(this, SetupActivity.class));
            finish();
            return;
        }
        if (Server.student(this) != null) { // a student's phone never opens the admin screens
            startActivity(new Intent(this, StudentActivity.class));
            finish();
            return;
        }
        int tab = savedInstanceState != null ? savedInstanceState.getInt(EXTRA_TAB, 0) : getIntent().getIntExtra(EXTRA_TAB, 0);
        whenSignedIn(() -> build(tab));
    }

    private void build(int tab) {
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
            tabButtons[i] = tabButton(ICONS[i], getString(LABELS[i]), v -> select(index));
            tabBar.addView(tabButtons[i], new LinearLayout.LayoutParams(0, Ui.dp(this, 64), 1));
        }
        root.addView(tabBar, Ui.matchWrap());
        Ui.padForSystemBars(root, true, true);
        setContentView(root);

        LateNightJob.schedule(this);
        askForNotifications();
        select(tab);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (content != null && intent.hasExtra(EXTRA_TAB)) select(intent.getIntExtra(EXTRA_TAB, 0));
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        outState.putInt(EXTRA_TAB, Math.max(current, 0));
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (current >= 0) tabs[current].show();
    }

    @Override
    protected void onPause() {
        if (current >= 0) tabs[current].hide();
        super.onPause();
    }

    private Screen<?> tab(int index) {
        if (tabs[index] == null) {
            switch (index) {
                case TAB_OVERVIEW: tabs[index] = new OverviewScreen(this); break;
                case TAB_PRESENCE: tabs[index] = new PresenceScreen(this); break;
                case TAB_PEOPLE: tabs[index] = new PeopleScreen(this); break;
                default: tabs[index] = new MoreScreen(this); break;
            }
        }
        return tabs[index];
    }

    /** Show a tab (also used by screens: "See who" on the overview opens In &amp; out). */
    public void select(int index) {
        if (index < 0 || index >= tabs.length) index = 0;
        if (current == index) return;
        if (current >= 0) tabs[current].hide();
        current = index;
        Screen<?> screen = tab(index);
        content.removeAllViews();
        content.addView(screen.view(), new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        bar.setTitle(screen.title());
        bar.clearActions();
        screen.addActions(bar);
        for (int i = 0; i < tabButtons.length; i++) {
            boolean on = i == index;
            View button = tabButtons[i];
            ((ImageView) button.findViewWithTag("icon")).setImageTintList(android.content.res.ColorStateList.valueOf(on ? Ui.FG : Ui.DIM));
            ((TextView) button.findViewWithTag("label")).setTextColor(on ? Ui.FG : Ui.DIM);
            button.findViewWithTag("mark").setVisibility(on ? View.VISIBLE : View.INVISIBLE);
            button.setSelected(on);
        }
        if (inFront()) screen.show();
    }

    private View tabButton(int icon, String label, View.OnClickListener onClick) {
        LinearLayout cell = Ui.column(this);
        cell.setGravity(Gravity.CENTER_HORIZONTAL);
        cell.setBackground(Ui.pressable());
        cell.setClickable(true);
        cell.setFocusable(true);
        cell.setContentDescription(label);
        cell.setOnClickListener(onClick);
        View mark = new View(this);
        mark.setTag("mark");
        mark.setBackgroundColor(Ui.ACCENT);
        cell.addView(mark, new LinearLayout.LayoutParams(Ui.dp(this, 32), Ui.dp(this, 2)));
        ImageView image = Ui.icon(this, icon, Ui.DIM, 24);
        image.setTag("icon");
        LinearLayout.LayoutParams imageParams = (LinearLayout.LayoutParams) image.getLayoutParams();
        imageParams.topMargin = Ui.dp(this, 8);
        cell.addView(image, imageParams);
        TextView text = Ui.oneLine(Ui.text(this, label, 12, Ui.DIM, Ui.MEDIUM));
        text.setTag("label");
        cell.addView(text, Ui.wrapTop(this, 2));
        return cell;
    }

    private void askForNotifications() {
        if (Build.VERSION.SDK_INT < 33 || !Server.alerts(this)) return;
        if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return;
        if (Server.firstNotificationAsk(this)) {
            requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFICATIONS);
        }
    }
}
