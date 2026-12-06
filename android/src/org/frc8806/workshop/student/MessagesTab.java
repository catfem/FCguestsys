package org.frc8806.workshop.student;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.LateNightJob;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.StudentActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.net.Server;
import org.frc8806.workshop.ui.Chat;
import org.frc8806.workshop.ui.Errors;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONArray;
import org.json.JSONObject;

import java.util.List;

/**
 * The mentors' announcements for this student, and their own conversation with the mentors: they
 * write, any mentor answers, and the phone tells them when one does.
 */
public final class MessagesTab extends Screen<MessagesTab.Data> {
    private static final int ANNOUNCEMENTS = 5;

    static final class Data {
        JSONObject me;
        JSONArray messages;
        JSONArray announcements;
    }

    private final StudentActivity student;
    private final Chat.Compose compose;
    private String shown = ""; // the newest message drawn: scroll down only for a new one
    private boolean allNews;
    private boolean sending;

    public MessagesTab(StudentActivity activity) {
        super(activity);
        student = activity;
        compose = new Chat.Compose(activity, activity.getString(R.string.student_hint), v -> send());
    }

    @Override
    public CharSequence title() {
        return str(R.string.student_tab_messages);
    }

    @Override
    protected int refreshSeconds() {
        return 15;
    }

    @Override
    protected Data fetch(Api api) throws Exception {
        Data data = new Data();
        data.me = api.studentMe();
        JSONArray list = api.studentMessages().optJSONArray("messages"); // marks the mentors' answers read
        data.messages = list == null ? new JSONArray() : list;
        data.announcements = api.studentAnnouncements();
        data.me.put("unread_messages", 0);
        return data;
    }

    /** The same answer again is not redrawn, so typing goes on undisturbed. */
    @Override
    protected String fingerprint(Data data) {
        return data.messages + "|" + data.announcements + "|" + allNews;
    }

    @Override
    protected void render(Data data) {
        Server.setStudent(activity, data.me);
        LateNightJob.sawReply(activity, data.me);
        student.markMessages(false);

        List<JSONObject> news = Json.objects(data.announcements);
        add(Ui.section(activity, str(R.string.student_announcements), null), 4);
        if (news.isEmpty()) add(Ui.empty(activity, str(R.string.student_no_announcements)), 0);
        int count = allNews ? news.size() : Math.min(ANNOUNCEMENTS, news.size());
        for (int i = 0; i < count; i++) add(Views.announcement(activity, news.get(i)), 10);
        Server.setLastAnnouncement(activity, Math.max(Server.lastAnnouncement(activity), news.isEmpty() ? 0 : news.get(0).optInt("id")));
        if (count < news.size()) {
            android.widget.TextView all = Ui.button(activity, str(R.string.student_more_announcements, news.size() - count), Ui.Tone.QUIET);
            all.setOnClickListener(v -> {
                allNews = true;
                redraw();
            });
            body.addView(all, Ui.wrapTop(activity, 6));
        }

        add(Ui.section(activity, str(R.string.student_messages_title), null), 32);
        add(Ui.small(activity, str(R.string.student_messages_text)), 4);
        JSONArray messages = data.messages;
        if (messages.length() == 0) add(Ui.empty(activity, str(R.string.student_messages_empty)), 12);
        for (int i = 0; i < messages.length(); i++) {
            JSONObject message = messages.optJSONObject(i);
            if (message == null) continue;
            boolean mine = message.optBoolean("from_student");
            add(Chat.bubble(activity, message, mine, mine ? str(R.string.student_you) : Json.str(message, "author_name", str(R.string.student_mentors))),
                    i == 0 ? 16 : 14);
        }
        add(compose.detached(), 20);
        JSONObject newest = messages.optJSONObject(messages.length() - 1);
        String key = messages.length() + ":" + (newest == null ? "" : newest.optInt("id"));
        if (!key.equals(shown)) {
            boolean first = shown.isEmpty();
            shown = key;
            if (!first) scrollToEnd(); // a new message: show it
        }
    }

    private void send() {
        String text = compose.text();
        if (text.isEmpty() || sending) return;
        sending = true;
        Ui.enable(compose.send, false);
        Async.run(activity, () -> activity.api().studentSend(text), sent -> {
            sending = false;
            Ui.enable(compose.send, true);
            compose.field.setText("");
            reload();
        }, error -> {
            sending = false;
            Ui.enable(compose.send, true);
            if (!activity.signedOutBy(error)) activity.toast(Errors.message(activity, error)); // what was typed stays
        });
    }
}
