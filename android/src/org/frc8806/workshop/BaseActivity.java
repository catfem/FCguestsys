package org.frc8806.workshop;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.ApiException;
import org.frc8806.workshop.net.Cookies;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.ui.Errors;
import org.frc8806.workshop.ui.Ui;

/** What every screen of the app shares: the API, error handling, dialogs and messages. */
public abstract class BaseActivity extends Activity {
    /** Shown on the sign-in screen when a session ended. */
    static final String EXTRA_NOTICE = "notice";

    public Api api() {
        return Api.get(this);
    }

    /** The signed-in account; null on screens that do not need one (setup). */
    public Api.Session session() {
        return api().session();
    }

    public boolean canEdit() {
        Api.Session session = session();
        return session != null && session.canEdit();
    }

    public boolean isAdmin() {
        Api.Session session = session();
        return session != null && session.isAdmin();
    }

    private boolean resumed;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().getDecorView().setBackgroundColor(Ui.BG);
        UpdateJob.schedule(this);
    }

    @Override
    protected void onStart() {
        super.onStart();
        Updater.screenStarted(this);
    }

    @Override
    protected void onResume() {
        super.onResume();
        resumed = true;
        Updater.offer(this);
    }

    @Override
    protected void onStop() {
        Updater.screenStopped(this);
        super.onStop();
    }

    @Override
    protected void onPause() {
        resumed = false;
        super.onPause();
    }

    /** Whether this screen is in front ({@code Activity.isResumed} is not public). */
    public boolean inFront() {
        return resumed;
    }

    /**
     * Run {@code build} once we know who is signed in. After Android restarts the app in the
     * background, the sign-in is checked with the server first.
     */
    public void whenSignedIn(Runnable build) {
        Api.Session session = session();
        if (session != null && !session.mustChangePassword) {
            build.run();
            return;
        }
        setContentView(Ui.loading(this));
        // "Signed out" only when there was a sign-in to lose; the first start just asks.
        boolean hadSession = Cookies.get(this).has(Cookies.SESSION);
        Async.run(this, () -> api().checkSession(), checked -> {
            if (checked == null || checked.mustChangePassword) signIn(checked == null && hadSession ? R.string.notice_expired : 0);
            else build.run();
        }, error -> {
            if (!signedOutBy(error)) showOffline(Errors.message(this, error), () -> whenSignedIn(build));
        });
    }

    /** The whole screen says the server cannot be reached, with Try again and Settings. */
    public void showOffline(CharSequence message, Runnable retry) {
        LinearLayout box = Ui.column(this);
        int pad = Ui.dp(this, 28);
        box.setPadding(pad, pad, pad, pad);
        box.setGravity(android.view.Gravity.CENTER_VERTICAL);
        box.addView(Ui.eyebrow(this, getString(R.string.app_name)));
        box.addView(Ui.title(this, getString(R.string.offline_title), 28), Ui.top(this, 8));
        box.addView(Ui.body(this, message), Ui.top(this, 12));
        LinearLayout buttons = Ui.row(this);
        TextView again = Ui.button(this, getString(R.string.try_again), Ui.Tone.ACCENT);
        again.setOnClickListener(v -> retry.run());
        buttons.addView(again);
        TextView settings = Ui.button(this, getString(R.string.settings), Ui.Tone.NEUTRAL);
        settings.setOnClickListener(v -> startActivity(new Intent(this, SetupActivity.class)));
        buttons.addView(settings, Ui.left(this, 12));
        box.addView(buttons, Ui.top(this, 24));
        Ui.padForSystemBars(box, true, true);
        setContentView(box);
    }

    /* --------------------------------------------------------------- permissions */

    private static final int REQ_PERMISSION = 77;
    private static final int REQ_NOTIFICATIONS = 78;
    private Runnable onGranted;
    private Runnable onDenied;

    /** Run {@code granted} with {@code permission}, asking for it first if needed; else {@code denied}. */
    public void withPermission(String permission, Runnable granted, Runnable denied) {
        if (checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED) {
            granted.run();
            return;
        }
        onGranted = granted;
        onDenied = denied;
        requestPermissions(new String[] {permission}, REQ_PERMISSION);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        if (requestCode != REQ_PERMISSION) return;
        Runnable next = results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED ? onGranted : onDenied;
        onGranted = null;
        onDenied = null;
        if (next != null) next.run();
    }

    /* --------------------------------------------------------------- server work */

    /**
     * Do something on the server (save, delete, sign out...). Failures are shown as a message;
     * an ended session goes back to the sign-in screen.
     */
    public <T> void act(Async.Work<T> work, Async.Done<T> done) {
        Async.run(this, work, done, this::showError);
    }

    /** True when the error was handled by going back to the sign-in screen. */
    public boolean signedOutBy(Exception error) {
        if (error instanceof ApiException && ((ApiException) error).signedOut() && !(this instanceof LoginActivity)) {
            signIn(R.string.notice_expired);
            return true;
        }
        return false;
    }

    public void showError(Exception error) {
        if (signedOutBy(error)) return;
        toast(Errors.message(this, error));
    }

    /**
     * Photos added to {@code person} that the server took for someone else on file (409
     * face_registered): ask whether they really are {@code person}, and if so run {@code again}
     * (the same request with "anyway"). Someone the kiosk keeps calling by another name needs
     * exactly such photos of their own. Any other error shows as usual.
     */
    public void lookAlike(Exception error, String person, Runnable again) {
        if (!(error instanceof ApiException) || !"face_registered".equals(((ApiException) error).code)) {
            showError(error);
            return;
        }
        String name = ((ApiException) error).params.optString("name");
        confirm(getString(R.string.look_alike_title, name), getString(R.string.look_alike_text, name, person),
                getString(R.string.look_alike_confirm), again);
    }

    /** Back to the sign-in screen, closing everything else. */
    public void signIn(int notice) {
        Intent intent = new Intent(this, LoginActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        if (notice != 0) intent.putExtra(EXTRA_NOTICE, notice);
        startActivity(intent);
        finish();
    }

    /** What the admin panel lists this phone as: the name its owner gave it, else the model. */
    public String deviceName() {
        String name = null;
        try {
            name = Settings.Global.getString(getContentResolver(), Settings.Global.DEVICE_NAME);
        } catch (RuntimeException ignored) {
            // some phones do not let apps read it
        }
        if (name == null || name.trim().isEmpty()) {
            String model = Build.MODEL == null ? "" : Build.MODEL;
            String maker = Build.MANUFACTURER == null ? "" : Build.MANUFACTURER;
            name = model.toLowerCase(java.util.Locale.ROOT).startsWith(maker.toLowerCase(java.util.Locale.ROOT)) ? model : maker + " " + model;
        }
        name = name.trim();
        return name.length() > 80 ? name.substring(0, 80) : name;
    }

    /* ------------------------------------------------------------------- dialogs */

    public void toast(CharSequence message) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    public void toast(int message) {
        Toast.makeText(this, message, Toast.LENGTH_LONG).show();
    }

    public AlertDialog.Builder dialog() {
        return new AlertDialog.Builder(this, R.style.Theme_Workshop_Dialog);
    }

    /** Ask before doing something that cannot be undone. */
    public void confirm(CharSequence title, CharSequence message, CharSequence yes, Runnable onYes) {
        AlertDialog.Builder builder = dialog().setTitle(title)
                .setPositiveButton(yes, (d, w) -> onYes.run())
                .setNegativeButton(R.string.cancel, null);
        if (message != null) builder.setMessage(message);
        builder.show();
    }

    /** A dialog with form fields; {@code onSave} returns false to keep it open (invalid input). */
    public interface Save {
        boolean save();
    }

    public AlertDialog form(CharSequence title, View content, CharSequence saveLabel, Save onSave) {
        LinearLayout frame = Ui.column(this);
        int pad = Ui.dp(this, 22);
        frame.setPadding(pad, Ui.dp(this, 8), pad, 0);
        frame.addView(content);
        AlertDialog dialog = dialog().setTitle(title).setView(frame)
                .setPositiveButton(saveLabel, null)
                .setNegativeButton(R.string.cancel, null)
                .create();
        dialog.setOnShowListener(d -> dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> {
            if (onSave.save()) dialog.dismiss();
        }));
        dialog.show();
        return dialog;
    }

    /** A red line under a form, for what is wrong with the input. */
    public TextView formError() {
        TextView error = Ui.small(this, "");
        error.setTextColor(Ui.DANGER_FG);
        error.setVisibility(View.GONE);
        return error;
    }

    public static void showFormError(TextView view, CharSequence message) {
        view.setText(message);
        view.setVisibility(message == null ? View.GONE : View.VISIBLE);
    }

    /** Android 13 and later: ask once for permission to notify (closing time, messages). */
    protected void askForNotifications() {
        if (Build.VERSION.SDK_INT < 33 || !Server.alerts(this)) return;
        if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return;
        if (Server.firstNotificationAsk(this)) {
            requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFICATIONS);
        }
    }
}
