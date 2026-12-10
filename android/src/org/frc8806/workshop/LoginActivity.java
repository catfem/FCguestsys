package org.frc8806.workshop;

import android.content.Intent;
import android.os.Bundle;
import android.text.InputType;
import android.view.inputmethod.EditorInfo;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.ui.Errors;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

/**
 * Sign in with your own account. Someone with a temporary password chooses their own here
 * before anything else. A student's own login puts the app in student mode on this phone, as a
 * mentor's QR code would.
 */
public class LoginActivity extends BaseActivity {
    private LinearLayout column;
    private boolean busy;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (Server.url(this) == null) {
            startActivity(new Intent(this, SetupActivity.class));
            finish();
            return;
        }
        column = Ui.column(this);
        int pad = Ui.dp(this, 24);
        column.setPadding(pad, pad, pad, pad);
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(Ui.BG);
        scroll.addView(column);
        Ui.padForSystemBars(scroll, true, true);
        setContentView(scroll);

        Api.Session session = api().session();
        if (session != null && session.mustChangePassword) showPasswordForm(true);
        else showSignIn(getIntent().getIntExtra(EXTRA_NOTICE, 0));
    }

    private void header(String kicker, String title, String lede) {
        column.removeAllViews();
        ImageView crest = new ImageView(this);
        crest.setImageResource(R.drawable.crest);
        crest.setContentDescription(getString(R.string.app_name));
        column.addView(crest, new LinearLayout.LayoutParams(Ui.dp(this, 64), Ui.dp(this, 64)));
        column.addView(Ui.eyebrow(this, kicker), Ui.top(this, 24));
        column.addView(Ui.title(this, title, 32), Ui.top(this, 8));
        if (lede != null) column.addView(Ui.body(this, lede), Ui.top(this, 12));
    }

    /* ------------------------------------------------------------------- sign in */

    private void showSignIn(int notice) {
        header(Server.url(this), getString(R.string.login_title), getString(R.string.login_lede));
        TextView noticeView = Ui.body(this, notice == 0 ? "" : getString(notice));
        noticeView.setTextColor(Ui.ACCENT_FG);
        if (notice != 0) column.addView(noticeView, Ui.top(this, 16));

        Ui.Field username = new Ui.Field(this, getString(R.string.login_username), "",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        username.set(Server.lastUsername(this));
        column.addView(username.view, Ui.top(this, 28));
        Ui.Field password = new Ui.Field(this, getString(R.string.login_password), "",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        password.edit.setImeOptions(EditorInfo.IME_ACTION_GO);
        column.addView(password.view, Ui.top(this, 16));
        TextView error = formError();
        column.addView(error, Ui.top(this, 8));

        TextView signIn = Ui.button(this, getString(R.string.login_sign_in), Ui.Tone.ACCENT);
        Runnable submit = () -> signIn(username.value(), password.edit.getText().toString(), signIn, error);
        signIn.setOnClickListener(v -> submit.run());
        password.edit.setOnEditorActionListener((v, action, event) -> {
            if (action == EditorInfo.IME_ACTION_GO) {
                submit.run();
                return true;
            }
            return false;
        });
        column.addView(signIn, Ui.top(this, 20));
        if (username.value().isEmpty()) username.edit.requestFocus();
        else password.edit.requestFocus();

        Ui.addRule(column, 36);
        column.addView(Ui.small(this, getString(R.string.scan_setup_hint)), Ui.top(this, 20));
        TextView scan = Ui.button(this, getString(R.string.scan_qr), Ui.Tone.NEUTRAL);
        scan.setOnClickListener(v -> startActivity(new Intent(this, ScanActivity.class)));
        column.addView(scan, Ui.wrapTop(this, 12));
        column.addView(Ui.small(this, getString(R.string.login_other_server)), Ui.top(this, 28));
        TextView settings = Ui.button(this, getString(R.string.settings), Ui.Tone.NEUTRAL);
        settings.setOnClickListener(v -> startActivity(new Intent(this, SetupActivity.class)));
        column.addView(settings, Ui.wrapTop(this, 12));
    }

    private void signIn(String username, String password, TextView button, TextView error) {
        if (busy) return;
        if (username.isEmpty() || password.isEmpty()) {
            showFormError(error, getString(R.string.login_missing));
            return;
        }
        busy = true;
        Ui.enable(button, false);
        showFormError(error, null);
        String device = deviceName();
        Async.run(this, () -> api().login(username, password, device), session -> {
            busy = false;
            Ui.enable(button, true);
            Server.setLastUsername(this, username);
            if (session.student != null) openStudentMode(session.student);
            else if (session.mustChangePassword) showPasswordForm(true);
            else openApp();
        }, failure -> {
            busy = false;
            Ui.enable(button, true);
            showFormError(error, Errors.message(this, failure));
        });
    }

    /** A student's own login: this phone is now linked to them. */
    private void openStudentMode(JSONObject student) {
        Server.setStudent(this, student);
        LateNightJob.schedule(this); // their sign-ins, announcements and the mentors' answers
        startActivity(new Intent(this, StudentActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
        finish();
    }

    private void openApp() {
        startActivity(new Intent(this, MainActivity.class)
                .putExtra(MainActivity.EXTRA_TAB, MainActivity.TAB_OVERVIEW)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
        finish();
    }

    /* ---------------------------------------------------------- choose a password */

    private void showPasswordForm(boolean forced) {
        header(getString(R.string.app_name), getString(R.string.password_forced_title), getString(R.string.password_forced_text));
        PasswordForm form = new PasswordForm(this, true);
        column.addView(form.view, Ui.top(this, 24));
        TextView save = Ui.button(this, getString(R.string.password_save), Ui.Tone.ACCENT);
        save.setOnClickListener(v -> {
            if (busy || !form.valid()) return;
            busy = true;
            Ui.enable(save, false);
            String device = deviceName();
            Async.run(this, () -> api().changePassword(form.current(), form.next(), device), session -> {
                busy = false;
                toast(R.string.password_changed);
                if (session.student != null) openStudentMode(session.student);
                else openApp();
            }, failure -> {
                busy = false;
                Ui.enable(save, true);
                if (!signedOutBy(failure)) form.showError(Errors.message(this, failure));
            });
        });
        column.addView(save, Ui.top(this, 20));
        TextView cancel = Ui.button(this, getString(R.string.sign_out), Ui.Tone.QUIET);
        cancel.setOnClickListener(v -> Async.run(this, () -> {
            api().logout();
            return true;
        }, done -> showSignIn(0), failure -> showSignIn(0)));
        column.addView(cancel, Ui.wrapTop(this, 12));
    }
}
