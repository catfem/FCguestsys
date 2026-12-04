package org.frc8806.workshop.screens;

import android.widget.TextView;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.ScreenActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.util.List;

/**
 * Students' messages to the mentors (mentors and admins): one conversation per student, the
 * newest first, with how many no mentor has read yet.
 */
public final class MessagesScreen extends Screen<List<JSONObject>> {
    public MessagesScreen(BaseActivity activity) {
        super(activity);
    }

    @Override
    public CharSequence title() {
        return str(R.string.messages_title);
    }

    @Override
    public void addActions(TopBar bar) {
        bar.addAction(R.drawable.ic_add, str(R.string.messages_write), v -> PersonPicker.show(activity,
                str(R.string.messages_write), "user", -1, person -> ThreadScreen.open(activity, person.optInt("id"))));
        super.addActions(bar);
    }

    @Override
    protected int refreshSeconds() {
        return 20;
    }

    @Override
    protected List<JSONObject> fetch(Api api) throws Exception {
        return Json.objects(api.conversations());
    }

    @Override
    protected void render(List<JSONObject> conversations) {
        add(Ui.body(activity, str(R.string.messages_lede)), 0);
        add(Ui.section(activity, str(R.string.messages_conversations), Integer.toString(conversations.size())), 24);
        if (conversations.isEmpty()) body.addView(Ui.empty(activity, str(R.string.messages_none)));
        for (JSONObject conversation : conversations) {
            JSONObject person = conversation.optJSONObject("person");
            JSONObject last = conversation.optJSONObject("last");
            if (person == null || last == null) continue;
            String text = Json.str(last, "body", "").split("\n", 2)[0];
            if (!last.optBoolean("from_student")) text = str(R.string.messages_by, Json.str(last, "author_name", "?"), text);
            String under = text + "\n" + Format.when(activity, Json.instant(last, "created_at"));
            int unread = conversation.optInt("unread");
            TextView badge = unread > 0 ? Ui.badge(activity, Integer.toString(unread), Ui.Tone.ACCENT) : null;
            body.addView(Rows.item(activity, Rows.avatar(activity, person, 40), Json.str(person, "full_name", "?"), under, badge,
                    v -> ThreadScreen.open(activity, person.optInt("id"))));
        }
    }

    /** For the More list: how many students' messages wait (fetched with it). */
    static String summary(BaseActivity activity, int unread) {
        return unread > 0 ? activity.getResources().getQuantityString(R.plurals.messages_unread, unread, unread)
                : activity.getString(R.string.more_messages);
    }

    static void open(BaseActivity activity) {
        ScreenActivity.open(activity, ScreenActivity.MESSAGES);
    }
}
