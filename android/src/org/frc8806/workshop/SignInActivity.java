package org.frc8806.workshop;

import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.ui.Errors;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

/**
 * Signs the admin panel on a computer in as this app's account: the panel's sign-in page shows
 * {@code fcguestsys://signin?c=<one-time code>} as a QR code (from the scanner, or the phone's own
 * camera app). It shows which computer asked, and asks first; only mentors and admins can.
 */
public class SignInActivity extends BaseActivity {
    static final String PREFIX = "fcguestsys://signin";

    private LinearLayout column;
    private String code;
    private boolean busy;

    /** The one-time code in a sign-in link, or null. */
    static String code(Uri uri) {
        if (uri == null || !"fcguestsys".equalsIgnoreCase(uri.getScheme()) || !"signin".equalsIgnoreCase(uri.getHost())) return null;
        String code = uri.getQueryParameter("c");
        return code == null || code.isEmpty() ? null : code;
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        column = Ui.column(this);
        int pad = Ui.dp(this, 24);
        column.setPadding(pad, pad, pad, pad);
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(Ui.BG);
        scroll.addView(column);
        Ui.padForSystemBars(scroll, true, true);
        setContentView(scroll);

        code = code(getIntent().getData());
        if (code == null) {
            problem(getString(R.string.link_bad));
            return;
        }
        if (Server.url(this) == null) {
            problem(getString(R.string.signin_need_account));
            return;
        }
        header(getString(R.string.signin_checking));
        column.addView(Ui.loading(this), Ui.top(this, 20));
        // Who this app is signed in as (it may have just started), then which computer asked.
        Async.run(this, () -> {
            Api.Session session = api().checkSession();
            if (session == null || !session.canEdit()) return null;
            return api().qrSignInLook(code);
        }, look -> {
            if (look == null) problem(getString(R.string.signin_need_account));
            else ask(look);
        }, error -> problem(Errors.message(this, error)));
    }

    private void header(String title) {
        column.removeAllViews();
        ImageView crest = new ImageView(this);
        crest.setImageResource(R.drawable.crest);
        crest.setContentDescription(getString(R.string.app_name));
        column.addView(crest, new LinearLayout.LayoutParams(Ui.dp(this, 64), Ui.dp(this, 64)));
        column.addView(Ui.eyebrow(this, getString(R.string.signin_kicker)), Ui.top(this, 24));
        column.addView(Ui.title(this, title, 30), Ui.top(this, 8));
    }

    private void ask(JSONObject look) {
        Api.Session session = api().session();
        String name = session == null ? "" : session.displayName.isEmpty() ? session.username : session.displayName;
        header(getString(R.string.signin_title));
        String browser = Json.str(look, "browser");
        String system = Json.str(look, "system");
        String computer = browser != null && system != null ? getString(R.string.signin_browser, browser, system)
                : browser != null ? browser : system != null ? system : getString(R.string.signin_unknown_browser);
        TextView what = Ui.mono(this, computer, Ui.ACCENT_FG);
        what.setTextSize(17);
        column.addView(what, Ui.top(this, 14));
        column.addView(Ui.small(this, getString(look.optBoolean("local") ? R.string.signin_from_workshop : R.string.signin_from_internet)),
                Ui.top(this, 4));
        column.addView(Ui.body(this, getString(R.string.signin_as, name)), Ui.top(this, 14));
        TextView warning = Ui.body(this, getString(R.string.signin_warning));
        warning.setTextColor(Ui.DANGER_FG);
        column.addView(warning, Ui.top(this, 14));
        LinearLayout buttons = Ui.row(this);
        TextView go = Ui.button(this, getString(R.string.signin_approve), Ui.Tone.ACCENT);
        go.setOnClickListener(v -> approve());
        buttons.addView(go);
        TextView cancel = Ui.button(this, getString(R.string.cancel), Ui.Tone.NEUTRAL);
        cancel.setOnClickListener(v -> finish());
        buttons.addView(cancel, Ui.left(this, 12));
        column.addView(buttons, Ui.top(this, 28));
    }

    private void approve() {
        if (busy) return;
        busy = true;
        header(getString(R.string.signin_checking));
        column.addView(Ui.loading(this), Ui.top(this, 20));
        Async.run(this, () -> {
            api().qrSignInApprove(code);
            return true;
        }, done -> {
            toast(getString(R.string.signin_done));
            finish();
        }, error -> {
            busy = false;
            problem(Errors.message(this, error));
        });
    }

    private void problem(String message) {
        header(getString(R.string.signin_failed));
        column.addView(Ui.body(this, message), Ui.top(this, 14));
        LinearLayout buttons = Ui.row(this);
        TextView again = Ui.button(this, getString(R.string.link_scan_again), Ui.Tone.ACCENT);
        again.setOnClickListener(v -> {
            startActivity(new Intent(this, ScanActivity.class));
            finish();
        });
        buttons.addView(again);
        TextView close = Ui.button(this, getString(R.string.cancel), Ui.Tone.NEUTRAL);
        close.setOnClickListener(v -> finish());
        buttons.addView(close, Ui.left(this, 12));
        column.addView(buttons, Ui.top(this, 28));
    }
}
