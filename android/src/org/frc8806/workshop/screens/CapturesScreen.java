package org.frc8806.workshop.screens;

import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.ScreenActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Avatar;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Photos;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.util.List;

/**
 * Faces the kiosk saw but does not know: register one as a person (from its saved photos) or
 * delete it. They are deleted on their own after the retention period.
 */
public final class CapturesScreen extends Screen<List<JSONObject>> {
    public CapturesScreen(BaseActivity activity) {
        super(activity);
    }

    @Override
    public CharSequence title() {
        return str(R.string.captures_title);
    }

    @Override
    protected List<JSONObject> fetch(Api api) throws Exception {
        return Json.objects(api.captures());
    }

    @Override
    protected void render(List<JSONObject> faces) {
        add(Ui.body(activity, str(R.string.captures_lede)), 0);
        add(Ui.section(activity, str(R.string.captures_title), plural(R.plurals.faces_count, faces.size())), 24);
        if (faces.isEmpty()) body.addView(Ui.empty(activity, str(R.string.captures_empty)));
        for (JSONObject face : faces) body.addView(row(activity, face, this::reload));
    }

    /** A saved face: photo, when it was seen, and Register / Delete for those who may edit. */
    public static LinearLayout row(BaseActivity activity, JSONObject face, Runnable onChange) {
        int id = face.optInt("id");
        Avatar photo = new Avatar(activity, 48);
        photo.show(activity, "?", Photos.captureKey(id));
        String title = activity.getString(R.string.unregistered_n, id);
        int seen = Math.max(1, face.optInt("sightings"));
        String under = activity.getResources().getQuantityString(R.plurals.seen_times, seen, seen) + " · "
                + activity.getString(R.string.last_seen, Format.when(activity, Json.instant(face, "last_seen_at")));
        LinearLayout actions = null;
        if (activity.canEdit()) {
            actions = Ui.row(activity);
            TextView register = Rows.action(activity, activity.getString(R.string.register), Ui.Tone.ACCENT, v -> activity.startActivity(
                    ScreenActivity.intent(activity, ScreenActivity.PERSON_EDIT).putExtra(ScreenActivity.EXTRA_CAPTURE, id)));
            actions.addView(register);
            TextView delete = Rows.action(activity, activity.getString(R.string.delete), Ui.Tone.QUIET, v -> activity.confirm(
                    activity.getString(R.string.delete_face_title, id), activity.getString(R.string.delete_face_text),
                    activity.getString(R.string.delete), () -> activity.act(() -> {
                        activity.api().deleteCapture(id);
                        return true;
                    }, done -> {
                        Photos.forget(Photos.captureKey(id));
                        onChange.run();
                    })));
            actions.addView(delete, Ui.left(activity, 4));
        }
        return Rows.item(activity, photo, title, under, actions, null);
    }
}
