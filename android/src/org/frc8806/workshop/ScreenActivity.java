package org.frc8806.workshop;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.widget.LinearLayout;

import org.frc8806.workshop.screens.AccountsScreen;
import org.frc8806.workshop.screens.CalendarScreen;
import org.frc8806.workshop.screens.CapturesScreen;
import org.frc8806.workshop.screens.DayScreen;
import org.frc8806.workshop.screens.HoursScreen;
import org.frc8806.workshop.screens.KioskScreensScreen;
import org.frc8806.workshop.screens.LogScreen;
import org.frc8806.workshop.screens.MessagesScreen;
import org.frc8806.workshop.screens.PersonEditScreen;
import org.frc8806.workshop.screens.PersonScreen;
import org.frc8806.workshop.screens.PointsScreen;
import org.frc8806.workshop.screens.SystemScreen;
import org.frc8806.workshop.screens.ThreadScreen;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;

/** One {@link Screen} on its own, with a back button: a person, the hours, the calendar... */
public class ScreenActivity extends BaseActivity {
    public static final String EXTRA_SCREEN = "screen";
    public static final String EXTRA_ID = "id";
    public static final String EXTRA_DATE = "date";
    public static final String EXTRA_TYPE = "type";
    public static final String EXTRA_CAPTURE = "capture";

    public static final String PERSON = "person";
    public static final String PERSON_EDIT = "person_edit";
    public static final String HOURS = "hours";
    public static final String CALENDAR = "calendar";
    public static final String DAY = "day";
    public static final String POINTS = "points";
    public static final String LOG = "log";
    public static final String CAPTURES = "captures";
    public static final String ACCOUNTS = "accounts";
    public static final String KIOSKS = "kiosks";
    public static final String SYSTEM = "system";
    public static final String MESSAGES = "messages";
    public static final String THREAD = "thread";

    private Screen<?> screen;

    public static Intent intent(Context context, String screen) {
        return new Intent(context, ScreenActivity.class).putExtra(EXTRA_SCREEN, screen);
    }

    public static void open(Context context, String screen) {
        context.startActivity(intent(context, screen));
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        whenSignedIn(this::build);
    }

    private void build() {
        screen = create(getIntent().getStringExtra(EXTRA_SCREEN));
        if (screen == null) {
            finish();
            return;
        }
        LinearLayout root = Ui.column(this);
        root.setBackgroundColor(Ui.BG);
        TopBar bar = new TopBar(this);
        bar.setTitle(screen.title());
        bar.showBack(v -> onBackPressed());
        screen.addActions(bar);
        root.addView(bar, Ui.matchWrap());
        root.addView(screen.view(), new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1));
        Ui.padForSystemBars(root, true, true);
        setContentView(root);
        if (inFront()) screen.show();
    }

    private Screen<?> create(String kind) {
        if (kind == null) return null;
        Intent intent = getIntent();
        int id = intent.getIntExtra(EXTRA_ID, 0);
        switch (kind) {
            case PERSON: return new PersonScreen(this, id);
            case PERSON_EDIT: return new PersonEditScreen(this, id, intent.getStringExtra(EXTRA_TYPE), intent.getIntExtra(EXTRA_CAPTURE, 0));
            case HOURS: return new HoursScreen(this);
            case CALENDAR: return new CalendarScreen(this);
            case DAY: return new DayScreen(this, intent.getStringExtra(EXTRA_DATE));
            case POINTS: return new PointsScreen(this);
            case LOG: return new LogScreen(this, id);
            case CAPTURES: return new CapturesScreen(this);
            case ACCOUNTS: return new AccountsScreen(this);
            case KIOSKS: return new KioskScreensScreen(this);
            case SYSTEM: return new SystemScreen(this);
            case MESSAGES: return new MessagesScreen(this);
            case THREAD: return new ThreadScreen(this, id);
            default: return null;
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (screen != null) screen.show();
    }

    @Override
    protected void onPause() {
        if (screen != null) screen.hide();
        super.onPause();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (screen != null) screen.onActivityResult(requestCode, resultCode, data);
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (screen instanceof BackHandler && ((BackHandler) screen).handleBack()) return;
        super.onBackPressed();
    }

    /** A screen that wants a say when Back is pressed (unsaved changes). */
    public interface BackHandler {
        boolean handleBack();
    }
}
