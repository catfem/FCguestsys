package org.frc8806.workshop.screens;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.time.Instant;
import java.util.List;

/**
 * The browsers set up as sign-in kiosks. A kiosk is paired from its own browser (the pairing is
 * a cookie there), so this only lists them and removes them.
 */
public final class KioskScreensScreen extends Screen<KioskScreensScreen.Data> {
    static final class Data {
        String access;
        List<JSONObject> devices;
    }

    public KioskScreensScreen(BaseActivity activity) {
        super(activity);
    }

    @Override
    public CharSequence title() {
        return str(R.string.kiosks_title);
    }

    @Override
    protected Data fetch(Api api) throws Exception {
        Data data = new Data();
        data.access = Json.str(api.system(), "kiosk_access", "open");
        data.devices = Json.objects(api.kioskDevices());
        return data;
    }

    @Override
    protected void render(Data data) {
        boolean paired = "paired".equals(data.access);
        add(Rows.banner(activity, str(paired ? R.string.kiosks_paired_title : R.string.kiosks_open_title),
                str(paired ? R.string.kiosks_paired_text : R.string.kiosks_open_text), false, null, null), 0);
        add(Ui.section(activity, str(R.string.kiosks_title), plural(R.plurals.screens_count, data.devices.size())), 28);
        if (data.devices.isEmpty()) body.addView(Ui.empty(activity, str(R.string.kiosks_empty)));
        for (JSONObject device : data.devices) {
            Instant seen = Json.instant(device, "last_seen_at");
            String by = Json.str(device, "created_by");
            String under = str(R.string.kiosk_added, Format.when(activity, Json.instant(device, "created_at")), by == null ? "—" : by)
                    + "\n" + (seen == null ? str(R.string.kiosk_never_used) : str(R.string.kiosk_last_used, Format.when(activity, seen)));
            body.addView(Rows.item(activity, Ui.mark(activity, seen == null ? Ui.RULE_3 : Ui.ACCENT, 10), Json.str(device, "name", "?"), under,
                    activity.isAdmin() ? Rows.action(activity, str(R.string.remove), Ui.Tone.QUIET, v -> remove(device)) : null, null));
        }
        add(Ui.section(activity, str(R.string.kiosks_how_title), null), 32);
        add(Ui.small(activity, str(R.string.kiosks_how_text)), 0);
    }

    private void remove(JSONObject device) {
        String name = Json.str(device, "name", "?");
        activity.confirm(str(R.string.kiosk_remove_title, name), str(R.string.kiosk_remove_text), str(R.string.remove), () -> activity.act(() -> {
            activity.api().removeKioskDevice(device.optInt("id"));
            return true;
        }, done -> reload()));
    }
}
