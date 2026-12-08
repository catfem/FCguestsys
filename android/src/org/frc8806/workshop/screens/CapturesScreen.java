package org.frc8806.workshop.screens;

import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.Async;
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

import java.util.ArrayList;
import java.util.List;

/**
 * Faces the kiosk saw but does not know: say who one is (someone already registered whom the
 * kiosk missed: its photos become more of theirs), register it as a new person (from its saved
 * photos), or delete it. They are deleted on their own after the retention period.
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

    /**
     * A saved face: photo, when it was seen, who it may be, and "Who is it?" for those who may
     * edit (from GET /api/admin/captures, which suggests who it may be).
     */
    public static LinearLayout row(BaseActivity activity, JSONObject face, Runnable onChange) {
        int id = face.optInt("id");
        Avatar photo = new Avatar(activity, 48);
        photo.show(activity, "?", Photos.captureKey(id));
        String title = activity.getString(R.string.unregistered_n, id);
        int seen = Math.max(1, face.optInt("sightings"));
        String under = activity.getResources().getQuantityString(R.plurals.seen_times, seen, seen) + " · "
                + activity.getString(R.string.last_seen, Format.when(activity, Json.instant(face, "last_seen_at")));
        JSONObject suggestion = face.optJSONObject("suggestion");
        if (suggestion != null) under += "\n" + activity.getString(R.string.face_may_be, Json.str(suggestion, "full_name", "?"));
        if (!activity.canEdit()) return Rows.item(activity, photo, title, under, null, null);
        View.OnClickListener who = v -> choose(activity, face, onChange);
        TextView button = Rows.action(activity, activity.getString(R.string.face_who), Ui.Tone.ACCENT, who);
        return Rows.item(activity, photo, title, under, button, who);
    }

    /** Who is it: someone already registered (the suggestion first), someone new, or delete. */
    private static void choose(BaseActivity activity, JSONObject face, Runnable onChange) {
        int id = face.optInt("id");
        JSONObject suggestion = face.optJSONObject("suggestion");
        List<String> labels = new ArrayList<>();
        List<Runnable> actions = new ArrayList<>();
        if (suggestion != null) {
            labels.add(activity.getString(R.string.face_is, Json.str(suggestion, "full_name", "?")));
            actions.add(() -> assign(activity, face, suggestion, onChange));
        }
        labels.add(activity.getString(R.string.face_someone_registered));
        actions.add(() -> PersonPicker.show(activity, activity.getString(R.string.pick_title, id), null,
                suggestion == null ? -1 : suggestion.optInt("person_id"), person -> assign(activity, face, person, onChange)));
        labels.add(activity.getString(R.string.face_someone_new));
        actions.add(() -> activity.startActivity(
                ScreenActivity.intent(activity, ScreenActivity.PERSON_EDIT).putExtra(ScreenActivity.EXTRA_CAPTURE, id)));
        labels.add(activity.getString(R.string.delete));
        actions.add(() -> activity.confirm(
                activity.getString(R.string.delete_face_title, id), activity.getString(R.string.delete_face_text),
                activity.getString(R.string.delete), () -> activity.act(() -> {
                    activity.api().deleteCapture(id);
                    return true;
                }, done -> {
                    Photos.forget(Photos.captureKey(id));
                    onChange.run();
                })));
        activity.dialog().setTitle(activity.getString(R.string.pick_title, id))
                .setItems(labels.toArray(new String[0]), (d, which) -> actions.get(which).run())
                .setNegativeButton(R.string.cancel, null).show();
    }

    /** Add the face's photos to `person` (a suggestion has "person_id", a person "id"). */
    private static void assign(BaseActivity activity, JSONObject face, JSONObject person, Runnable onChange) {
        int id = face.optInt("id");
        int personId = person.has("person_id") ? person.optInt("person_id") : person.optInt("id");
        String name = Json.str(person, "full_name", "?");
        int photos = Math.max(1, face.optInt("sample_count"));
        activity.confirm(activity.getString(R.string.face_assign_title, name),
                activity.getResources().getQuantityString(R.plurals.face_assign_text, photos, photos, name),
                activity.getString(R.string.face_assign), () -> send(activity, id, personId, name, false, onChange));
    }

    /** {@code anyway}: the mentor confirmed the face is them although it looks like someone else. */
    private static void send(BaseActivity activity, int id, int personId, String name, boolean anyway, Runnable onChange) {
        Async.run(activity, () -> activity.api().assignCapture(id, personId, anyway), done -> {
            Photos.forget(Photos.captureKey(id));
            activity.toast(activity.getString(R.string.face_assigned, name));
            onChange.run();
        }, error -> activity.lookAlike(error, name, () -> send(activity, id, personId, name, true, onChange)));
    }
}
