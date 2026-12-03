package org.frc8806.workshop;

import android.content.Intent;
import android.os.Bundle;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.frc8806.workshop.net.ApiException;
import org.frc8806.workshop.net.Cookies;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.ui.Errors;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

/**
 * Student mode: the app on a student's own phone, linked by a mentor's QR code. For now it shows
 * who the phone belongs to and whether they are in the workshop; student features come later.
 * It never opens the admin screens.
 */
public class StudentActivity extends BaseActivity {
    private LinearLayout column;
    private boolean loading;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        JSONObject student = Server.student(this);
        if (student == null) {
            startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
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
        show(student, null);
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh();
    }

    private void refresh() {
        if (column == null || loading || Server.student(this) == null) return;
        loading = true;
        Async.run(this, () -> api().studentMe(), me -> {
            loading = false;
            Server.setStudent(this, me);
            show(me, null);
        }, error -> {
            loading = false;
            JSONObject saved = Server.student(this);
            if (saved == null) return;
            if (error instanceof ApiException && "phone_not_linked".equals(((ApiException) error).code)) gone();
            else if (error instanceof ApiException && "student_not_active".equals(((ApiException) error).code)) show(saved, getString(R.string.student_off));
            else if (error instanceof ApiException) show(saved, Errors.message(this, error));
            else show(saved, getString(R.string.student_offline));
        });
    }

    private void crest() {
        column.removeAllViews();
        ImageView crest = new ImageView(this);
        crest.setImageResource(R.drawable.crest);
        crest.setContentDescription(getString(R.string.app_name));
        column.addView(crest, new LinearLayout.LayoutParams(Ui.dp(this, 64), Ui.dp(this, 64)));
    }

    private void show(JSONObject student, String note) {
        crest();
        column.addView(Ui.eyebrow(this, getString(R.string.student_kicker)), Ui.top(this, 24));
        column.addView(Ui.title(this, Json.str(student, "full_name", "?"), 32), Ui.top(this, 8));
        String memberId = Json.str(student, "member_id");
        String subteam = Json.str(student, "subteam");
        StringBuilder line = new StringBuilder();
        if (memberId != null) line.append(memberId);
        if (subteam != null) line.append(line.length() > 0 ? " · " : "").append(Format.subteam(this, subteam));
        if (line.length() > 0) column.addView(Ui.mono(this, line, Ui.MUTED), Ui.top(this, 6));
        boolean inside = student.optBoolean("is_inside");
        column.addView(Ui.badge(this, getString(inside ? R.string.student_inside : R.string.student_outside),
                inside ? Ui.Tone.ACCENT : Ui.Tone.NEUTRAL), Ui.wrapTop(this, 14));
        if (note != null) {
            TextView noteView = Ui.small(this, note);
            noteView.setTextColor(Ui.DANGER_FG);
            column.addView(noteView, Ui.top(this, 14));
        }

        LinearLayout soon = Ui.panel(this, 18);
        soon.addView(Ui.text(this, getString(R.string.student_soon_title), 17, Ui.FG, Ui.BOLD));
        soon.addView(Ui.body(this, getString(R.string.student_soon_text)), Ui.top(this, 6));
        column.addView(soon, Ui.top(this, 28));

        Ui.addRule(column, 32);
        TextView unlink = Ui.button(this, getString(R.string.student_unlink), Ui.Tone.NEUTRAL);
        unlink.setOnClickListener(v -> unlink());
        column.addView(unlink, Ui.wrapTop(this, 20));
        column.addView(Ui.mono(this, Server.url(this), Ui.DIM), Ui.top(this, 28));
    }

    private void unlink() {
        confirm(getString(R.string.student_unlink_title), getString(R.string.student_unlink_text), getString(R.string.student_unlink),
                () -> act(() -> {
                    api().studentUnlink();
                    return true;
                }, done -> {
                    forget();
                    toast(R.string.student_unlinked);
                    startActivity(new Intent(this, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK));
                    finish();
                }));
    }

    /** A mentor unlinked this phone, or the student was deleted. */
    private void gone() {
        forget();
        crest();
        column.addView(Ui.eyebrow(this, getString(R.string.student_kicker)), Ui.top(this, 24));
        column.addView(Ui.title(this, getString(R.string.student_gone_title), 30), Ui.top(this, 8));
        column.addView(Ui.body(this, getString(R.string.student_gone)), Ui.top(this, 12));
        LinearLayout buttons = Ui.row(this);
        TextView scan = Ui.button(this, getString(R.string.scan_qr), Ui.Tone.ACCENT);
        scan.setOnClickListener(v -> startActivity(new Intent(this, ScanActivity.class)));
        buttons.addView(scan);
        TextView settings = Ui.button(this, getString(R.string.settings), Ui.Tone.NEUTRAL);
        settings.setOnClickListener(v -> startActivity(new Intent(this, SetupActivity.class)));
        buttons.addView(settings, Ui.left(this, 12));
        column.addView(buttons, Ui.top(this, 24));
    }

    private void forget() {
        Server.setStudent(this, null);
        Cookies.get(this).clear(Cookies.STUDENT);
        LateNightJob.schedule(this);
    }
}
