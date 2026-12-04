package org.frc8806.workshop;

import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Http;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.ui.Errors;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

/**
 * Links this phone with a QR code from the admin panel,
 * {@code fcguestsys://link?s=<server>&t=<one-time code>[&p=<certificate pin>]}: from the
 * scanner, or from another app (a camera app can open such a link too). A mentor's or admin's
 * own code signs the app in as them; a student's code puts the app in student mode.
 */
public class LinkActivity extends BaseActivity {
    /** Set by {@link ScanActivity}: the person just pointed this app at the code. */
    public static final String EXTRA_FROM_SCANNER = "from_scanner";

    /** What a QR code says, or null when it is not a complete link. */
    static final class Link {
        final String base;
        final String code;
        final String pin; // "AB:CD:..." or null

        Link(String base, String code, String pin) {
            this.base = base;
            this.code = code;
            this.pin = pin;
        }

        static Link parse(Uri uri) {
            if (uri == null || !"fcguestsys".equalsIgnoreCase(uri.getScheme()) || !"link".equalsIgnoreCase(uri.getHost())) return null;
            String server = uri.getQueryParameter("s");
            String code = uri.getQueryParameter("t");
            String pinText = uri.getQueryParameter("p");
            String base = Server.clean(server);
            if (base == null || !(base.startsWith("https://") || base.startsWith("http://"))) return null;
            if (code == null || code.length() < 8 || code.length() > 100) return null;
            String pin = null;
            if (pinText != null && !pinText.isEmpty()) {
                pin = Server.pinFromQr(pinText);
                if (pin == null) return null;
            }
            return new Link(base, code, pin);
        }
    }

    private LinearLayout column;
    private Link link;
    private boolean busy;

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

        link = Link.parse(getIntent().getData());
        if (link == null) {
            problem(getString(R.string.link_bad));
            return;
        }
        String current = Server.url(this);
        boolean fromScanner = getIntent().getBooleanExtra(EXTRA_FROM_SCANNER, false);
        // Straight on when the person scanned it here, for this server or a phone not set up yet.
        // From another app, or to switch servers, ask first.
        if (fromScanner && (current == null || current.equals(link.base))) start();
        else ask(current);
    }

    private void header(String title) {
        column.removeAllViews();
        ImageView crest = new ImageView(this);
        crest.setImageResource(R.drawable.crest);
        crest.setContentDescription(getString(R.string.app_name));
        column.addView(crest, new LinearLayout.LayoutParams(Ui.dp(this, 64), Ui.dp(this, 64)));
        column.addView(Ui.eyebrow(this, getString(R.string.link_kicker)), Ui.top(this, 24));
        column.addView(Ui.title(this, title, 30), Ui.top(this, 8));
    }

    private void ask(String current) {
        header(getString(R.string.link_title));
        TextView server = Ui.mono(this, link.base, Ui.ACCENT_FG);
        server.setTextSize(17);
        server.setTextIsSelectable(true);
        column.addView(server, Ui.top(this, 14));
        column.addView(Ui.body(this, getString(R.string.link_lede)), Ui.top(this, 14));
        if (current != null && !current.equals(link.base)) {
            TextView warning = Ui.body(this, getString(R.string.link_switch, current));
            warning.setTextColor(Ui.DANGER_FG);
            column.addView(warning, Ui.top(this, 14));
        }
        LinearLayout buttons = Ui.row(this);
        TextView go = Ui.button(this, getString(R.string.link_go), Ui.Tone.ACCENT);
        go.setOnClickListener(v -> start());
        buttons.addView(go);
        TextView cancel = Ui.button(this, getString(R.string.cancel), Ui.Tone.NEUTRAL);
        cancel.setOnClickListener(v -> finish());
        buttons.addView(cancel, Ui.left(this, 12));
        column.addView(buttons, Ui.top(this, 28));
    }

    private void start() {
        if (busy) return;
        busy = true;
        header(getString(R.string.link_working));
        column.addView(Ui.mono(this, link.base, Ui.MUTED), Ui.top(this, 14));
        column.addView(Ui.loading(this), Ui.top(this, 20));
        String pin = link.pin != null ? link.pin : link.base.equals(Server.url(this)) ? Server.pin(this) : null;
        String device = deviceName();
        Async.run(this, () -> api().link(link.base, pin, link.code, device), this::linked, error -> {
            busy = false;
            problem(error instanceof Http.UntrustedServer ? getString(R.string.link_cert) : Errors.message(this, error));
        });
    }

    private void linked(JSONObject result) {
        Intent next;
        if ("student".equals(result.optString("mode"))) {
            Server.setStudent(this, result.optJSONObject("student"));
            next = new Intent(this, StudentActivity.class);
        } else {
            Server.setStudent(this, null);
            Api.Session session = api().session();
            if (session != null) {
                String name = session.displayName.isEmpty() ? session.username : session.displayName;
                toast(getString(R.string.link_signed_in, name));
            }
            // Someone with a temporary password chooses their own first, on the sign-in screen.
            next = new Intent(this, session != null && session.mustChangePassword ? LoginActivity.class : MainActivity.class);
        }
        LateNightJob.schedule(this);
        startActivity(next.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
        finish();
    }

    private void problem(String message) {
        header(getString(R.string.link_failed));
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

    /** What the admin panel lists this phone as: the name its owner gave it, else the model. */
    private String deviceName() {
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
}
