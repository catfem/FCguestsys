package org.frc8806.workshop;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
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

import org.json.JSONObject;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** First screen (and Settings): which workshop server to use, and late-night alerts. */
public class SetupActivity extends Activity {
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private EditText address;
    private TextView status;
    private TextView connect;
    private boolean busy;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        int pad = Ui.dp(this, 24);

        LinearLayout column = new LinearLayout(this);
        column.setOrientation(LinearLayout.VERTICAL);
        column.setPadding(pad, pad, pad, pad);

        ImageView crest = new ImageView(this);
        crest.setImageResource(R.drawable.crest);
        crest.setContentDescription(getString(R.string.app_name));
        column.addView(crest, new LinearLayout.LayoutParams(Ui.dp(this, 72), Ui.dp(this, 72)));

        TextView kicker = Ui.eyebrow(this, getString(R.string.setup_kicker));
        column.addView(kicker, spaced(28));

        TextView title = Ui.text(this, getString(R.string.setup_title), 32, Ui.FG, Ui.DISPLAY);
        title.setLineSpacing(0, 1.05f);
        column.addView(title, spaced(8));

        TextView lede = Ui.text(this, getString(R.string.setup_lede), 15, Ui.MUTED, null);
        lede.setLineSpacing(0, 1.3f);
        column.addView(lede, spaced(12));

        column.addView(Ui.eyebrow(this, getString(R.string.setup_label)), spaced(32));
        address = new EditText(this);
        address.setSingleLine(true);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setImeOptions(EditorInfo.IME_ACTION_GO);
        address.setHint(R.string.setup_hint);
        address.setHintTextColor(Ui.DIM);
        address.setTextColor(Ui.FG);
        address.setTypeface(Ui.MONO);
        address.setTextSize(17);
        address.setOnEditorActionListener((view, action, event) -> {
            if (action == EditorInfo.IME_ACTION_GO) {
                startCheck();
                return true;
            }
            return false;
        });
        String current = Server.url(this);
        if (current != null) address.setText(current);
        column.addView(address, spaced(4));

        status = Ui.text(this, current != null ? getString(R.string.setup_current, current) : "", 14, Ui.MUTED, null);
        status.setLineSpacing(0, 1.3f);
        column.addView(status, spaced(8));

        connect = Ui.button(this, getString(R.string.setup_connect), true);
        connect.setOnClickListener(view -> startCheck());
        LinearLayout.LayoutParams buttonParams = spaced(20);
        buttonParams.width = LinearLayout.LayoutParams.WRAP_CONTENT;
        column.addView(connect, buttonParams);

        column.addView(Ui.rule(this), ruleParams(36));

        LinearLayout alertsRow = new LinearLayout(this);
        alertsRow.setOrientation(LinearLayout.HORIZONTAL);
        alertsRow.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout alertsText = new LinearLayout(this);
        alertsText.setOrientation(LinearLayout.VERTICAL);
        alertsText.addView(Ui.text(this, getString(R.string.setup_alerts), 17, Ui.FG, Ui.MEDIUM));
        TextView alertsHelp = Ui.text(this, getString(R.string.setup_alerts_text), 13, Ui.MUTED, null);
        alertsHelp.setLineSpacing(0, 1.3f);
        alertsText.addView(alertsHelp, spaced(4));
        alertsRow.addView(alertsText, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        Switch alerts = new Switch(this);
        alerts.setChecked(Server.alerts(this));
        alerts.setOnCheckedChangeListener((button, on) -> {
            Server.setAlerts(this, on);
            LateNightJob.schedule(this);
        });
        alertsRow.addView(alerts);
        column.addView(alertsRow, spaced(20));

        column.addView(Ui.text(this, getString(R.string.setup_version, versionName()), 12, Ui.DIM, Ui.MONO), spaced(36));

        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(Ui.BG);
        scroll.addView(column);
        Ui.padForSystemBars(scroll);
        setContentView(scroll);
    }

    @Override
    protected void onDestroy() {
        worker.shutdownNow();
        super.onDestroy();
    }

    private LinearLayout.LayoutParams spaced(int topDp) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        params.topMargin = Ui.dp(this, topDp);
        return params;
    }

    private LinearLayout.LayoutParams ruleParams(int topDp) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 1);
        params.topMargin = Ui.dp(this, topDp);
        return params;
    }

    private String versionName() {
        try {
            PackageInfo info = getPackageManager().getPackageInfo(getPackageName(), 0);
            return info.versionName;
        } catch (Exception e) {
            return "?";
        }
    }

    /* ------------------------------------------------------------------ checking */

    private void startCheck() {
        if (busy) return;
        String cleaned = Server.clean(address.getText().toString());
        if (cleaned == null) {
            showStatus(getString(R.string.setup_empty), true);
            return;
        }
        // Without a scheme, try HTTPS first (camera needs it), then plain HTTP.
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
        worker.execute(() -> {
            try {
                Http.Response health = Http.get(base + "/api/health", null, pin);
                JSONObject body = health.code == 200 ? new JSONObject(health.body) : null;
                if (body == null || !"ok".equals(body.optString("status"))) {
                    main.post(() -> fail(getString(R.string.setup_not_server, base)));
                    return;
                }
                Http.Response config = Http.get(base + "/api/kiosk/config", null, pin);
                JSONObject team = config.code == 200 ? new JSONObject(config.body) : new JSONObject();
                String label = team.optString("team_number", "?") + " " + team.optString("team_name", "");
                String version = body.optString("version", "?");
                main.post(() -> connected(base, pin, label.trim(), version));
            } catch (Http.UntrustedServer e) {
                main.post(() -> askToTrust(candidates, index, e));
            } catch (IOException e) {
                main.post(() -> {
                    if (index + 1 < candidates.size()) {
                        check(candidates, index + 1, pin);
                    } else {
                        fail(getString(R.string.setup_unreachable, base));
                    }
                });
            } catch (Exception e) {
                main.post(() -> fail(getString(R.string.setup_not_server, base)));
            }
        });
    }

    private void askToTrust(List<String> candidates, int index, Http.UntrustedServer error) {
        setBusy(false);
        String fingerprint = Server.fingerprint(error.certificate);
        TextView message = Ui.text(this, getString(R.string.cert_message, candidates.get(index)), 15, Ui.FG, null);
        TextView print = Ui.text(this, fingerprint, 13, Ui.ACCENT_FG, Ui.MONO);
        print.setTextIsSelectable(true);
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        int pad = Ui.dp(this, 20);
        box.setPadding(pad, Ui.dp(this, 8), pad, 0);
        box.addView(message);
        box.addView(print, spaced(12));
        new AlertDialog.Builder(this, android.R.style.Theme_Material_Dialog_Alert)
                .setTitle(R.string.cert_title)
                .setView(box)
                .setPositiveButton(R.string.cert_trust, (dialog, which) -> check(candidates, index, fingerprint))
                .setNegativeButton(R.string.cancel, (dialog, which) -> showStatus("", false))
                .show();
    }

    private void connected(String base, String pin, String team, String version) {
        setBusy(false);
        Server.save(this, base, pin);
        showStatus(getString(R.string.setup_connected, team, version), false);
        LateNightJob.schedule(this);
        Intent intent = new Intent(this, MainActivity.class);
        intent.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        intent.putExtra(MainActivity.EXTRA_RELOAD, true);
        startActivity(intent);
        finish();
    }

    private void fail(String message) {
        setBusy(false);
        showStatus(message, true);
    }

    private void setBusy(boolean on) {
        busy = on;
        connect.setAlpha(on ? 0.5f : 1f);
        connect.setEnabled(!on);
    }

    private void showStatus(String message, boolean error) {
        status.setText(message);
        status.setTextColor(error ? Ui.DANGER_FG : Ui.MUTED);
        status.setVisibility(message.isEmpty() ? View.GONE : View.VISIBLE);
    }
}
