package org.frc8806.workshop.screens;

import android.app.AlertDialog;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.net.ApiException;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.qr.QrEncoder;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.util.Locale;

/**
 * The QR code that links a student's phone, shown on a mentor's phone: the student scans it with
 * their own app. Counts down until it expires and says when it was used, like the admin panel.
 */
final class PhoneQr {
    private static final long POLL_MS = 2000;

    private final BaseActivity activity;
    private final int personId;
    private final String name;
    private final Runnable onLinked;

    private AlertDialog dialog;
    private ImageView image;
    private TextView countdown;
    private TextView server;
    private TextView result;
    private int codeId;
    private long expiresAt; // SystemClock.elapsedRealtime()
    private boolean finished;
    private boolean closed;
    private boolean asking;
    private final Runnable tick = this::tick;
    private final Runnable poll = this::poll;

    private PhoneQr(BaseActivity activity, int personId, String name, Runnable onLinked) {
        this.activity = activity;
        this.personId = personId;
        this.name = name;
        this.onLinked = onLinked;
    }

    /** Ask the server for a code, then show it. */
    static void show(BaseActivity activity, int personId, String name, Runnable onLinked) {
        PhoneQr qr = new PhoneQr(activity, personId, name, onLinked);
        activity.act(() -> activity.api().studentLinkCode(personId), qr::open);
    }

    private void open(JSONObject code) {
        LinearLayout box = Ui.column(activity);
        int pad = Ui.dp(activity, 22);
        box.setPadding(pad, Ui.dp(activity, 8), pad, 0);
        String[] steps = {activity.getString(R.string.qr_step_open, name), activity.getString(R.string.qr_step_scan),
            activity.getString(R.string.qr_step_done, name)};
        for (int i = 0; i < steps.length; i++) {
            LinearLayout step = Ui.row(activity);
            step.setGravity(Gravity.TOP);
            step.addView(Ui.mono(activity, (i + 1) + ".", Ui.ACCENT_FG), new LinearLayout.LayoutParams(Ui.dp(activity, 22), LinearLayout.LayoutParams.WRAP_CONTENT));
            step.addView(Ui.small(activity, steps[i]), Ui.fill());
            box.addView(step, Ui.top(activity, i == 0 ? 0 : 6));
        }

        // Dark modules on white with a quiet zone, whatever the theme: what phone cameras read best.
        FrameLayout frame = new FrameLayout(activity);
        frame.setBackgroundColor(Color.WHITE);
        image = new ImageView(activity);
        image.setScaleType(ImageView.ScaleType.CENTER);
        image.setContentDescription(activity.getString(R.string.qr_label));
        frame.addView(image, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.CENTER));
        LinearLayout.LayoutParams frameParams = Ui.wrapTop(activity, 16);
        frameParams.gravity = Gravity.CENTER_HORIZONTAL;
        box.addView(frame, frameParams);

        countdown = Ui.mono(activity, "", Ui.FG_2);
        countdown.setGravity(Gravity.CENTER_HORIZONTAL);
        box.addView(countdown, Ui.top(activity, 12));
        server = Ui.mono(activity, "", Ui.DIM);
        server.setTextSize(12);
        server.setGravity(Gravity.CENTER_HORIZONTAL);
        box.addView(server, Ui.top(activity, 4));
        result = Ui.body(activity, "");
        result.setGravity(Gravity.CENTER_HORIZONTAL);
        result.setVisibility(View.GONE);
        box.addView(result, Ui.top(activity, 10));

        dialog = activity.dialog()
                .setTitle(activity.getString(R.string.qr_title, name))
                .setView(box)
                .setPositiveButton(R.string.qr_new, null)
                .setNegativeButton(R.string.done, null)
                .create();
        dialog.setOnShowListener(d -> {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(v -> renew());
            showCode(code);
        });
        dialog.setOnDismissListener(d -> {
            closed = true;
            Async.cancel(tick);
            Async.cancel(poll);
        });
        dialog.show();
    }

    private void showCode(JSONObject code) {
        codeId = code.optInt("id");
        expiresAt = SystemClock.elapsedRealtime() + code.optLong("expires_in", 600) * 1000L;
        finished = false;
        int max = Math.min(Ui.dp(activity, 260), activity.getResources().getDisplayMetrics().widthPixels - Ui.dp(activity, 120));
        image.setImageBitmap(bitmap(Json.str(code, "payload", ""), max));
        image.setAlpha(1f);
        server.setText(activity.getString(R.string.qr_server, Json.str(code, "server", "")));
        result.setVisibility(View.GONE);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setVisibility(View.GONE);
        Async.cancel(tick);
        Async.cancel(poll);
        tick();
        Async.later(poll, POLL_MS);
    }

    private void renew() {
        if (asking) return;
        asking = true;
        Async.run(activity, () -> activity.api().studentLinkCode(personId), code -> {
            asking = false;
            if (!closed) showCode(code);
        }, error -> {
            asking = false;
            if (!closed) end(activity.getString(R.string.qr_expired), true);
            activity.showError(error);
        });
    }

    private void tick() {
        if (closed || finished || activity.isDestroyed()) return;
        long left = Math.max(0, (expiresAt - SystemClock.elapsedRealtime() + 999) / 1000);
        if (left == 0) {
            end(activity.getString(R.string.qr_expired), true);
            return;
        }
        String time = String.format(Locale.ROOT, "%d:%02d", left / 60, left % 60);
        countdown.setText(activity.getString(R.string.qr_expires, time));
        Async.later(tick, 1000);
    }

    private void poll() {
        if (closed || finished || activity.isDestroyed()) return;
        int id = codeId;
        Async.run(activity, () -> activity.api().linkCodeStatus(id), status -> {
            if (closed || finished || id != codeId) return;
            if (status.optBoolean("used")) {
                String device = Json.str(status, "device_name");
                if (device == null || device.isEmpty()) device = activity.getString(R.string.a_phone);
                end(activity.getString(R.string.qr_linked, device, name), false);
                onLinked.run();
            } else if (status.optBoolean("expired")) {
                end(activity.getString(R.string.qr_expired), true);
            } else {
                Async.later(poll, POLL_MS);
            }
        }, error -> {
            if (closed || finished || id != codeId) return;
            if (error instanceof ApiException && ((ApiException) error).status == 404) end(activity.getString(R.string.qr_expired), true);
            else if (!activity.signedOutBy(error)) Async.later(poll, POLL_MS); // a moment offline: keep asking
        });
    }

    /** The code is spent: fade it, say why, and offer a new one when it expired. */
    private void end(String message, boolean expired) {
        finished = true;
        Async.cancel(tick);
        Async.cancel(poll);
        image.setAlpha(0.08f);
        countdown.setText("");
        result.setText(message);
        result.setTextColor(expired ? Ui.DANGER_FG : Ui.ACCENT_FG);
        result.setVisibility(View.VISIBLE);
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setVisibility(expired ? View.VISIBLE : View.GONE);
    }

    /** The QR code as a bitmap with whole pixels per module (sharp at any size), up to {@code max}. */
    static Bitmap bitmap(String text, int max) {
        boolean[][] dark = QrEncoder.encode(text);
        int quiet = 4;
        int modules = dark.length + quiet * 2;
        int scale = Math.max(1, max / modules);
        int side = modules * scale;
        int[] pixels = new int[side * side];
        java.util.Arrays.fill(pixels, Color.WHITE);
        for (int y = 0; y < dark.length; y++) {
            for (int x = 0; x < dark.length; x++) {
                if (!dark[y][x]) continue;
                for (int dy = 0; dy < scale; dy++) {
                    int row = ((y + quiet) * scale + dy) * side + (x + quiet) * scale;
                    java.util.Arrays.fill(pixels, row, row + scale, Color.BLACK);
                }
            }
        }
        return Bitmap.createBitmap(pixels, side, side, Bitmap.Config.ARGB_8888);
    }
}
