package org.frc8806.workshop.screens;

import android.widget.TextView;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.ScreenActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Chat;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.util.List;

/**
 * One student's conversation with the mentors, oldest first, and a box to answer in. Opening it
 * marks the student's messages read; the answer goes to the student's phone.
 */
public final class ThreadScreen extends Screen<JSONObject> {
    private final int personId;
    private final Chat.Compose compose;
    private String shown = ""; // the newest message drawn: scroll down only when there is a new one
    private boolean sending;

    public ThreadScreen(BaseActivity activity, int personId) {
        super(activity);
        this.personId = personId;
        compose = new Chat.Compose(activity, str(R.string.chat_hint_mentor), v -> send());
    }

    public static void open(BaseActivity activity, int personId) {
        activity.startActivity(ScreenActivity.intent(activity, ScreenActivity.THREAD).putExtra(ScreenActivity.EXTRA_ID, personId));
    }

    @Override
    public CharSequence title() {
        return str(R.string.messages_title);
    }

    @Override
    protected int refreshSeconds() {
        return 15;
    }

    @Override
    protected boolean reloadOnShow() {
        return true;
    }

    @Override
    protected String fingerprint(JSONObject thread) {
        return thread.toString();
    }

    @Override
    protected JSONObject fetch(Api api) throws Exception {
        return api.thread(personId);
    }

    @Override
    protected void render(JSONObject thread) {
        JSONObject person = thread.optJSONObject("person");
        String name = Json.str(person, "full_name", "?");
        String memberId = Json.str(person, "member_id");
        body.addView(Rows.item(activity, Rows.avatar(activity, person, 44), name, memberId, Rows.chevron(activity),
                v -> PeopleScreen.openPerson(activity, personId)));
        if (!thread.optBoolean("has_phone")) {
            TextView note = Ui.small(activity, str(R.string.chat_no_phone, name));
            note.setTextColor(Ui.MUTED);
            add(note, 12);
        }
        List<JSONObject> messages = Json.objects(thread, "messages");
        if (messages.isEmpty()) add(Ui.empty(activity, str(R.string.chat_empty, name)), 16);
        for (int i = 0; i < messages.size(); i++) {
            JSONObject message = messages.get(i);
            boolean mine = !message.optBoolean("from_student");
            add(Chat.bubble(activity, message, mine, mine ? Json.str(message, "author_name", "?") : name), i == 0 ? 20 : 14);
        }
        compose.field.setHint(str(R.string.chat_hint, name));
        add(compose.detached(), 24);
        JSONObject newest = messages.isEmpty() ? null : messages.get(messages.size() - 1);
        String key = messages.size() + ":" + (newest == null ? "" : newest.optInt("id"));
        if (!key.equals(shown)) {
            shown = key;
            scrollToEnd();
        }
    }

    private void send() {
        String text = compose.text();
        if (text.isEmpty() || sending) return;
        sending = true;
        Ui.enable(compose.send, false);
        Async.run(activity, () -> activity.api().sendMessage(personId, text), done -> {
            sending = false;
            Ui.enable(compose.send, true);
            compose.field.setText("");
            reload();
        }, error -> {
            sending = false;
            Ui.enable(compose.send, true);
            activity.showError(error); // what was typed stays, to send again
        });
    }
}
