package org.frc8806.workshop.screens;

import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.Downloads;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.util.List;
import java.util.Locale;

/** How the server is set up, the data export, and maintenance (admins). */
public final class SystemScreen extends Screen<SystemScreen.Data> {
    static final class Data {
        JSONObject system;
        JSONObject exports;
    }

    private boolean downloading;

    public SystemScreen(BaseActivity activity) {
        super(activity);
    }

    @Override
    public CharSequence title() {
        return str(R.string.system_title);
    }

    @Override
    protected Data fetch(Api api) throws Exception {
        Data data = new Data();
        data.system = api.system();
        data.exports = api.exports();
        Format.setZone(Json.str(data.system, "timezone"));
        return data;
    }

    @Override
    protected void render(Data data) {
        JSONObject system = data.system;
        if (system.optBoolean("default_admin_password")) {
            add(Rows.banner(activity, str(R.string.default_password_title), str(R.string.default_password_text), true, null, null), 0);
        }

        add(Ui.section(activity, str(R.string.system_server), Json.str(system, "version")), body.getChildCount() == 0 ? 0 : 24);
        fact(str(R.string.system_app), Json.str(system, "app_name"));
        fact(str(R.string.system_address), Json.str(system, "public_url", "").isEmpty() ? activity.api().base() : Json.str(system, "public_url"));
        fact(str(R.string.system_engine), Json.str(system, "engine"));
        fact(str(R.string.system_liveness), system.isNull("liveness") ? str(R.string.off)
                : Json.str(system, "liveness") + String.format(Locale.ROOT, " · < %.2f", system.optDouble("liveness_threshold")));
        fact(str(R.string.system_faces), str(R.string.system_faces_value, system.optInt("indexed_samples"), system.optInt("indexed_people")));
        fact(str(R.string.system_kiosks), str("paired".equals(Json.str(system, "kiosk_access")) ? R.string.system_kiosks_paired : R.string.system_kiosks_open));

        add(Ui.section(activity, str(R.string.system_rules), null), 28);
        fact(str(R.string.system_timezone), Json.str(system, "timezone"));
        fact(str(R.string.system_closing), Json.str(system, "closing_time"));
        fact(str(R.string.system_auto_out), system.optBoolean("auto_sign_out")
                ? str(R.string.system_auto_out_at, Json.str(system, "auto_sign_out_time", "")) : str(R.string.off));
        fact(str(R.string.system_season), Json.str(system, "season_start"));
        fact(str(R.string.system_approval), str(system.optBoolean("require_user_approval") ? R.string.on : R.string.off));
        fact(str(R.string.system_guest_pass), plural(R.plurals.hours_count, system.optInt("guest_pass_hours")));
        fact(str(R.string.system_cooldown), plural(R.plurals.seconds_count, system.optInt("scan_cooldown_seconds")));
        fact(str(R.string.system_threshold), String.format(Locale.ROOT, "%.2f", system.optDouble("match_threshold")));
        fact(str(R.string.system_min_face), system.optInt("min_face_size") + " px");
        fact(str(R.string.system_retention), plural(R.plurals.days_count, system.optInt("unknown_retention_days")));
        add(Ui.small(activity, str(R.string.system_rules_note)), 10);

        exports(data.exports);
        if (activity.isAdmin()) maintenance();
    }

    private void fact(String label, String value) {
        if (value == null || value.isEmpty()) return;
        LinearLayout line = Ui.row(activity);
        int pad = Ui.dp(activity, 9);
        line.setPadding(0, pad, 0, pad);
        line.addView(Ui.eyebrow(activity, label), new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 2));
        line.addView(Ui.text(activity, value, 15, Ui.FG, Ui.TEXT), new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 3));
        body.addView(line, Ui.matchWrap());
        body.addView(Ui.rule(activity));
    }

    private void exports(JSONObject exports) {
        add(Ui.section(activity, str(R.string.export_title), null), 28);
        add(Ui.small(activity, str(R.string.export_text)), 0);
        add(Rows.action(activity, str(R.string.export_all), Ui.Tone.ACCENT, v -> download(null)), 12);
        int keep = exports.optInt("keep_days");
        List<JSONObject> archives = Json.objects(exports, "archives");
        add(Ui.eyebrow(activity, str(R.string.export_daily)), 24);
        add(Ui.small(activity, keep > 0 ? plural(R.plurals.export_daily_on, keep) : str(R.string.export_daily_off)), 4);
        for (JSONObject archive : archives) {
            String name = Json.str(archive, "name", "?");
            String size = String.format(Locale.ROOT, "%.1f MB", archive.optLong("size") / 1048576.0);
            if (archive.optLong("size") < 1048576) size = Math.max(1, archive.optLong("size") / 1024) + " KB";
            body.addView(Rows.item(activity, null, name, size, Rows.action(activity, str(R.string.download), Ui.Tone.QUIET, v -> download(name)), null));
        }
    }

    private void download(String name) {
        if (downloading) return;
        downloading = true;
        activity.toast(R.string.downloading);
        Async.run(activity, () -> {
            Api.Download file = name == null ? activity.api().exportAll() : activity.api().exportFile(name);
            return Downloads.save(activity, file.name, file.type, file.data);
        }, saved -> {
            downloading = false;
            activity.toast(str(R.string.saved_file, saved));
        }, error -> {
            downloading = false;
            activity.showError(error);
        });
    }

    private void maintenance() {
        add(Ui.section(activity, str(R.string.maintenance_title), null), 28);
        maintenanceItem(R.string.purge_title, R.string.purge_text, R.string.purge_action, R.plurals.purged,
                () -> activity.api().purgeExpiredGuests());
        maintenanceItem(R.string.reindex_title, R.string.reindex_text, R.string.reindex_action, R.plurals.reindexed,
                () -> activity.api().reloadIndex());
        maintenanceItem(R.string.clear_log_title, R.string.clear_log_text, R.string.clear_log_action, R.plurals.log_cleared,
                () -> activity.api().clearLog());
    }

    private interface Job {
        JSONObject run() throws Exception;
    }

    /** One maintenance job; the server's message is English only, so the result is told from its count. */
    private void maintenanceItem(int title, int text, int action, int done, Job job) {
        LinearLayout item = Ui.column(activity);
        item.addView(Ui.text(activity, str(title), 16, Ui.FG, Ui.MEDIUM));
        item.addView(Ui.small(activity, str(text)), Ui.top(activity, 4));
        TextView button = Rows.action(activity, str(action), Ui.Tone.NEUTRAL, v -> activity.confirm(str(title), str(text), str(action),
                () -> activity.act(job::run, result -> {
                    activity.toast(plural(done, result.optInt("count")));
                    reload();
                })));
        item.addView(button, Ui.wrapTop(activity, 10));
        int pad = Ui.dp(activity, 12);
        item.setPadding(0, pad, 0, pad);
        body.addView(item, Ui.matchWrap());
        body.addView(Ui.rule(activity));
    }
}
