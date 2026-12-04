package org.frc8806.workshop;

import android.content.Intent;
import android.os.Bundle;
import android.view.View;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.frc8806.workshop.net.ApiException;
import org.frc8806.workshop.net.Cookies;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.ui.Chat;
import org.frc8806.workshop.ui.Errors;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * Student mode: the app on a student's own phone, linked by a mentor's QR code. It shows who the
 * phone belongs to, whether they are in the workshop, and their conversation with the mentors
 * (they write; any mentor answers). It never opens the admin screens.
 */
public class StudentActivity extends BaseActivity {
    private static final long REFRESH_MS = 15000;

    private LinearLayout column;
    private ScrollView scroll;
    private Chat.Compose compose;
    private UpdatePanel updates;
    private JSONArray messages = new JSONArray();
    private String shown = ""; // the newest message drawn: scroll down only for a new one
    private String drawn = ""; // everything drawn: the same again is not redrawn, so typing goes on
    private boolean loading;
    private boolean sending;
    private final Runnable tick = this::tick;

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
        compose = new Chat.Compose(this, getString(R.string.student_hint), v -> send());
        updates = new UpdatePanel(this);
        scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(Ui.BG);
        scroll.addView(column);
        Ui.padForSystemBars(scroll, true, true);
        setContentView(scroll);
        show(student, null);
        LateNightJob.schedule(this); // the mentors' answers arrive as notifications
        askForNotifications();
    }

    @Override
    protected void onResume() {
        super.onResume();
        refresh();
        Async.later(tick, REFRESH_MS);
    }

    @Override
    protected void onPause() {
        Async.cancel(tick);
        super.onPause();
    }

    private void tick() {
        refresh();
        Async.later(tick, REFRESH_MS);
    }

    private void refresh() {
        if (column == null || loading || Server.student(this) == null) return;
        loading = true;
        Async.run(this, () -> {
            JSONObject me = api().studentMe();
            JSONObject thread = api().studentMessages(); // marks the mentors' answers read
            me.put("unread_messages", 0);
            return new Object[] {me, thread};
        }, result -> {
            loading = false;
            JSONObject me = (JSONObject) result[0];
            JSONArray list = ((JSONObject) result[1]).optJSONArray("messages");
            messages = list == null ? new JSONArray() : list;
            Server.setStudent(this, me);
            LateNightJob.sawReply(this, me);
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
        String print = student + "|" + messages + "|" + note;
        if (print.equals(drawn)) return;
        drawn = print;
        View focused = getCurrentFocus();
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

        column.addView(Ui.section(this, getString(R.string.student_messages_title), null), Ui.top(this, 32));
        column.addView(Ui.small(this, getString(R.string.student_messages_text)), Ui.top(this, 4));
        if (messages.length() == 0) column.addView(Ui.empty(this, getString(R.string.student_messages_empty)), Ui.top(this, 12));
        for (int i = 0; i < messages.length(); i++) {
            JSONObject message = messages.optJSONObject(i);
            if (message == null) continue;
            boolean mine = message.optBoolean("from_student");
            column.addView(Chat.bubble(this, message, mine, mine ? getString(R.string.student_you) : Json.str(message, "author_name", getString(R.string.student_mentors))),
                    Ui.top(this, i == 0 ? 16 : 14));
        }
        column.addView(compose.detached(), Ui.top(this, 20));
        if (focused == compose.field) compose.field.requestFocus();
        JSONObject newest = messages.optJSONObject(messages.length() - 1);
        String key = messages.length() + ":" + (newest == null ? "" : newest.optInt("id"));
        if (!key.equals(shown)) {
            boolean first = shown.isEmpty();
            shown = key;
            if (!first || messages.length() > 0) scroll.post(() -> scroll.smoothScrollTo(0, column.getHeight()));
        }

        Ui.addRule(column, 32);
        column.addView(updates.detached(), Ui.top(this, 20));
        Ui.addRule(column, 28);
        TextView unlink = Ui.button(this, getString(R.string.student_unlink), Ui.Tone.NEUTRAL);
        unlink.setOnClickListener(v -> unlink());
        column.addView(unlink, Ui.wrapTop(this, 20));
        column.addView(Ui.mono(this, Server.url(this), Ui.DIM), Ui.top(this, 28));
    }

    private void send() {
        String text = compose.text();
        if (text.isEmpty() || sending) return;
        sending = true;
        Ui.enable(compose.send, false);
        Async.run(this, () -> api().studentSend(text), sent -> {
            sending = false;
            Ui.enable(compose.send, true);
            compose.field.setText("");
            messages.put(sent);
            JSONObject saved = Server.student(this);
            if (saved != null) show(saved, null);
            refresh();
        }, error -> {
            sending = false;
            Ui.enable(compose.send, true);
            if (error instanceof ApiException && "phone_not_linked".equals(((ApiException) error).code)) gone();
            else toast(Errors.message(this, error)); // what was typed stays, to send again
        });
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
        drawn = "";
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
