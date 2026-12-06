package org.frc8806.workshop;

import android.content.Intent;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Switch;
import android.widget.TextView;

import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Http;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.ui.Errors;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;

/**
 * First screen, and Settings: which workshop server to use (trusting a self-signed certificate
 * when the server has one), the account signed in on this phone, notifications, and app updates.
 */
public class SetupActivity extends BaseActivity {
    private EditText address;
    private TextView status;
    private TextView connect;
    private boolean busy;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        LinearLayout column = Ui.column(this);
        int pad = Ui.dp(this, 24);
        column.setPadding(pad, pad, pad, pad);
        String current = Server.url(this);

        LinearLayout top = Ui.row(this);
        ImageView crest = new ImageView(this);
        crest.setImageResource(R.drawable.crest);
        crest.setContentDescription(getString(R.string.app_name));
        top.addView(crest, new LinearLayout.LayoutParams(Ui.dp(this, 64), Ui.dp(this, 64)));
        Ui.addSpacer(top);
        if (current != null) {
            TextView close = Ui.button(this, getString(R.string.done), Ui.Tone.QUIET);
            close.setOnClickListener(v -> finish());
            top.addView(close);
        }
        column.addView(top, Ui.matchWrap());

        column.addView(Ui.eyebrow(this, getString(current == null ? R.string.setup_kicker : R.string.settings)), Ui.top(this, 24));
        column.addView(Ui.title(this, getString(R.string.setup_title), 30), Ui.top(this, 8));
        column.addView(Ui.body(this, getString(R.string.setup_lede)), Ui.top(this, 12));

        column.addView(Ui.eyebrow(this, getString(R.string.setup_label)), Ui.top(this, 28));
        address = new EditText(this);
        address.setSingleLine(true);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setImeOptions(EditorInfo.IME_ACTION_GO);
        address.setHint(R.string.setup_hint);
        address.setHintTextColor(Ui.DIM);
        address.setTextColor(Ui.FG);
        address.setTypeface(Ui.MONO);
        address.setTextSize(17);
        address.setBackgroundTintList(android.content.res.ColorStateList.valueOf(Ui.RULE_3));
        address.setOnEditorActionListener((view, action, event) -> {
            if (action == EditorInfo.IME_ACTION_GO) {
                startCheck();
                return true;
            }
            return false;
        });
        if (current != null) address.setText(current);
        column.addView(address, Ui.top(this, 4));

        status = Ui.small(this, current != null ? getString(R.string.setup_current, current) : "");
        column.addView(status, Ui.top(this, 8));
        connect = Ui.button(this, getString(current == null ? R.string.setup_connect : R.string.setup_change), Ui.Tone.ACCENT);
        connect.setOnClickListener(view -> startCheck());
        column.addView(connect, Ui.wrapTop(this, 16));

        // The easy way: the admin panel's QR code has the address, certificate and sign-in.
        column.addView(Ui.small(this, getString(R.string.scan_setup_hint)), Ui.top(this, 24));
        TextView scan = Ui.button(this, getString(R.string.scan_qr), Ui.Tone.NEUTRAL);
        scan.setOnClickListener(v -> startActivity(new Intent(this, ScanActivity.class)));
        column.addView(scan, Ui.wrapTop(this, 10));

        if (current != null) account(column);
        alerts(column);

        Ui.addRule(column, 32);
        UpdatePanel updates = new UpdatePanel(this);
        column.addView(updates.view, Ui.top(this, 20));
        // From the "ready to install" notification: install now (Android asks to confirm).
        if (savedInstanceState == null && getIntent().getBooleanExtra(EXTRA_INSTALL, false)) updates.install();
        Ui.addRule(column, 28);
        column.addView(PrivacyPanel.view(this), Ui.top(this, 20));

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(Ui.BG);
        scroll.addView(column);
        Ui.padForSystemBars(scroll, true, true);
        setContentView(scroll);
    }

    /* ------------------------------------------------------------------- account */

    private void account(LinearLayout column) {
        Ui.addRule(column, 32);
        column.addView(Ui.eyebrow(this, getString(R.string.setup_account)), Ui.top(this, 20));
        TextView who = Ui.body(this, getString(R.string.loading));
        column.addView(who, Ui.top(this, 6));
        LinearLayout buttons = Ui.row(this);
        TextView password = Ui.button(this, getString(R.string.password_change), Ui.Tone.NEUTRAL);
        password.setOnClickListener(v -> changePassword());
        buttons.addView(password);
        TextView signOut = Ui.button(this, getString(R.string.sign_out), Ui.Tone.QUIET);
        signOut.setOnClickListener(v -> signOut());
        buttons.addView(signOut, Ui.left(this, 12));
        buttons.setVisibility(View.GONE);
        column.addView(buttons, Ui.top(this, 14));

        Async.run(this, () -> {
            Api.Session session = api().session();
            return session != null ? session : api().checkSession();
        }, session -> {
            if (session == null) {
                who.setText(R.string.setup_signed_out);
                return;
            }
            String name = session.displayName.isEmpty() ? session.username : session.displayName;
            who.setText(getString(R.string.setup_signed_in, name, Format.accountRole(this, session.role)));
            buttons.setVisibility(View.VISIBLE);
        }, error -> who.setText(Errors.message(this, error)));
    }

    private void changePassword() {
        PasswordForm form = new PasswordForm(this, false);
        android.app.AlertDialog[] dialog = new android.app.AlertDialog[1];
        dialog[0] = form(getString(R.string.password_change), form.view, getString(R.string.password_save), () -> {
            if (!form.valid()) return false;
            Async.run(this, () -> api().changePassword(form.current(), form.next()), session -> {
                dialog[0].dismiss();
                toast(R.string.password_changed);
            }, failure -> {
                if (!signedOutBy(failure)) form.showError(Errors.message(this, failure));
            });
            return false;
        });
    }

    private void signOut() {
        confirm(getString(R.string.sign_out_confirm), null, getString(R.string.sign_out), () -> Async.run(this, () -> {
            api().logout();
            return true;
        }, done -> signIn(0), failure -> signIn(0)));
    }

    /* -------------------------------------------------------------------- alerts */

    private void alerts(LinearLayout column) {
        Ui.addRule(column, 32);
        LinearLayout row = Ui.row(this);
        row.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout text = Ui.column(this);
        text.addView(Ui.text(this, getString(R.string.setup_alerts), 17, Ui.FG, Ui.MEDIUM));
        text.addView(Ui.small(this, getString(R.string.setup_alerts_text)), Ui.top(this, 4));
        row.addView(text, Ui.fill());
        Switch alerts = new Switch(this);
        alerts.setChecked(Server.alerts(this));
        alerts.setContentDescription(getString(R.string.setup_alerts));
        alerts.setOnCheckedChangeListener((button, on) -> {
            Server.setAlerts(this, on);
            LateNightJob.schedule(this);
        });
        row.addView(alerts);
        column.addView(row, Ui.top(this, 20));
    }

    /* ------------------------------------------------------------------ checking */

    private void startCheck() {
        if (busy) return;
        String cleaned = Server.clean(address.getText().toString());
        if (cleaned == null) {
            showStatus(getString(R.string.setup_empty), true);
            return;
        }
        // Without a scheme, try HTTPS first, then plain HTTP (common on a school network).
        List<String> candidates = new ArrayList<>();
        if (cleaned.startsWith("http://") || cleaned.startsWith("https://")) {
            candidates.add(cleaned);
        } else {
            candidates.add("https://" + cleaned);
            candidates.add("http://" + cleaned);
        }
        check(candidates, 0, Server.pin(this));
    }

    private void check(List<String> candidates, int index, String pin) {
        String base = candidates.get(index);
        setBusy(true);
        showStatus(getString(R.string.setup_checking, base), false);
        Async.run(this, () -> {
            Http.Response health = Http.send("GET", base + "/api/health", null, null, null, pin, 10000);
            JSONObject body = health.code == 200 ? new JSONObject(health.text()) : null;
            if (body == null || !"ok".equals(body.optString("status"))) return null;
            Http.Response config = Http.send("GET", base + "/api/kiosk/config", null, null, null, pin, 10000);
            JSONObject team = config.code == 200 ? new JSONObject(config.text()) : new JSONObject();
            return new String[] {(team.optString("team_number", "") + " " + team.optString("team_name", "")).trim(), body.optString("version", "?")};
        }, found -> {
            if (found == null) fail(getString(R.string.setup_not_server, base));
            else connected(base, pin, found[0], found[1]);
        }, error -> {
            if (error instanceof Http.UntrustedServer) askToTrust(candidates, index, (Http.UntrustedServer) error);
            else if (error instanceof IOException && index + 1 < candidates.size()) check(candidates, index + 1, pin);
            else if (error instanceof IOException) fail(getString(R.string.setup_unreachable, base));
            else fail(getString(R.string.setup_not_server, base));
        });
    }

    private void askToTrust(List<String> candidates, int index, Http.UntrustedServer error) {
        setBusy(false);
        String fingerprint = Server.fingerprint(error.certificate);
        LinearLayout box = Ui.column(this);
        box.addView(Ui.body(this, getString(R.string.cert_message, candidates.get(index))));
        TextView print = Ui.mono(this, fingerprint, Ui.ACCENT_FG);
        print.setTextIsSelectable(true);
        box.addView(print, Ui.top(this, 12));
        int pad = Ui.dp(this, 22);
        box.setPadding(pad, Ui.dp(this, 8), pad, 0);
        dialog().setTitle(R.string.cert_title)
                .setView(box)
                .setPositiveButton(R.string.cert_trust, (d, which) -> check(candidates, index, fingerprint))
                .setNegativeButton(R.string.cancel, (d, which) -> showStatus("", false))
                .show();
    }

    private void connected(String base, String pin, String team, String version) {
        setBusy(false);
        boolean changed = !base.equals(Server.url(this));
        Server.save(this, base, pin); // a different server forgets the sign-in
        showStatus(getString(R.string.setup_connected, team, version), false);
        LateNightJob.schedule(this);
        if (!changed && getIntent().getBooleanExtra(EXTRA_FROM_APP, false)) {
            finish();
            return;
        }
        startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
        finish();
    }

    /** Set when Settings is opened from inside the app (not on first start). */
    public static final String EXTRA_FROM_APP = "from_app";
    /** Set by the notification that an update is ready: install it. */
    public static final String EXTRA_INSTALL = "install";

    private void fail(String message) {
        setBusy(false);
        showStatus(message, true);
    }

    private void setBusy(boolean on) {
        busy = on;
        Ui.enable(connect, !on);
    }

    private void showStatus(String message, boolean error) {
        status.setText(message);
        status.setTextColor(error ? Ui.DANGER_FG : Ui.MUTED);
        status.setVisibility(message.isEmpty() ? View.GONE : View.VISIBLE);
    }
}
