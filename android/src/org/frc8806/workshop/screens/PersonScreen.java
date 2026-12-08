package org.frc8806.workshop.screens;

import android.content.Intent;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.GridLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.ScreenActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.ApiException;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Avatar;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Photos;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/** One person: profile, hours, face photos and recent scans; mentors can change it all. */
public final class PersonScreen extends Screen<PersonScreen.Data> {
    static final class Data {
        JSONObject person;
        JSONObject hours; // a row of the hours report; null for guests
        List<JSONObject> events;
        List<JSONObject> phones; // a student's linked phones; null for everyone else
    }

    private final int id;
    private final PhotoPicker picker;
    private JSONObject person;
    private boolean photosShown; // the face photos were asked for (they are not loaded before)

    public PersonScreen(BaseActivity activity, int id) {
        super(activity);
        this.id = id;
        picker = new PhotoPicker(activity, this::upload);
    }

    @Override
    public CharSequence title() {
        return str(R.string.person_title);
    }

    @Override
    public void addActions(TopBar bar) {
        if (activity.isAdmin()) bar.addAction(R.drawable.ic_edit, str(R.string.edit), v -> edit());
        super.addActions(bar);
    }

    @Override
    protected Data fetch(Api api) throws Exception {
        Data data = new Data();
        data.person = api.person(id);
        if (!"guest".equals(Json.str(data.person, "person_type"))) {
            for (JSONObject row : Json.objects(api.hours(), "items")) {
                if (row.optInt("id") == id) data.hours = row;
            }
        }
        data.events = Json.objects(api.events(10, 0, null, null, null, id), "items");
        if (isStudent(data.person)) {
            try {
                data.phones = Json.objects(api.studentPhones(id));
            } catch (ApiException e) {
                if (e.status != 404) throw e; // a server from before phone links
            }
        }
        return data;
    }

    @Override
    protected void render(Data data) {
        person = data.person;
        boolean guest = "guest".equals(Json.str(person, "person_type"));
        String name = Json.str(person, "full_name", "?");
        String status = Json.str(person, "status", "active");

        // Header: photo, name, role, tags.
        LinearLayout head = Ui.row(activity);
        head.setGravity(android.view.Gravity.TOP);
        Avatar avatar = Rows.avatar(activity, person, 88);
        head.addView(avatar);
        LinearLayout names = Ui.column(activity);
        names.addView(Ui.title(activity, name, 28));
        String role = Rows.roleLine(activity, person);
        if (!role.isEmpty()) names.addView(Ui.body(activity, role), Ui.top(activity, 4));
        String memberId = Json.str(person, "member_id");
        if (memberId != null) names.addView(Ui.mono(activity, memberId, Ui.MUTED), Ui.top(activity, 4));
        LinearLayout tags = Ui.row(activity);
        if (!"active".equals(status)) tags.addView(Ui.badge(activity, Format.status(activity, status),
                "disabled".equals(status) ? Ui.Tone.DANGER : Ui.Tone.NEUTRAL), rightGap());
        if (guest && PeopleScreen.expired(person)) tags.addView(Ui.badge(activity, str(R.string.status_expired), Ui.Tone.DANGER), rightGap());
        tags.addView(Ui.badge(activity, str(person.optBoolean("is_inside") ? R.string.inside : R.string.outside),
                person.optBoolean("is_inside") ? Ui.Tone.ACCENT : Ui.Tone.NEUTRAL));
        names.addView(tags, Ui.top(activity, 10));
        LinearLayout.LayoutParams namesParams = Ui.fill();
        namesParams.leftMargin = Ui.dp(activity, 16);
        head.addView(names, namesParams);
        body.addView(head, Ui.matchWrap());

        if (activity.canEdit()) actions(status);

        if (data.hours != null) hours(data.hours);
        details(guest);
        photos(name);
        if (data.phones != null) phones(data.phones, name, status);
        recent(data.events);

        if (activity.isAdmin()) {
            TextView delete = Rows.action(activity, str(R.string.delete_person), Ui.Tone.DANGER, v -> delete(name));
            add(delete, 36);
        }
    }

    private LinearLayout.LayoutParams rightGap() {
        LinearLayout.LayoutParams params = Ui.wrap();
        params.rightMargin = Ui.dp(activity, 6);
        return params;
    }

    private void actions(String status) {
        LinearLayout row = Ui.row(activity);
        if ("pending".equals(status) && activity.isAdmin()) {
            row.addView(Rows.action(activity, str(R.string.approve), Ui.Tone.ACCENT, v -> change("status", "active", str(R.string.approved, Json.str(person, "full_name")))), rightGap());
        }
        boolean inside = person.optBoolean("is_inside");
        row.addView(Rows.action(activity, str(inside ? R.string.sign_out_person : R.string.sign_in_person), Ui.Tone.NEUTRAL,
                v -> change("is_inside", !inside, str(inside ? R.string.signed_out_person : R.string.signed_in_person, Json.str(person, "full_name")))), rightGap());
        add(row, 20);
    }

    private void change(String field, Object value, String done) {
        JSONObject changes = new JSONObject();
        try {
            changes.put(field, value);
        } catch (Exception e) {
            return;
        }
        activity.act(() -> activity.api().updatePerson(id, changes), result -> {
            activity.toast(done);
            reload();
        });
    }

    private void hours(JSONObject row) {
        add(Ui.section(activity, str(R.string.hours_title), row.optBoolean("is_inside") ? str(R.string.in_now) : null), 28);
        LinearLayout tiles = Ui.row(activity);
        tiles.setGravity(android.view.Gravity.TOP);
        String[] labels = {str(R.string.hours_today), str(R.string.hours_week), str(R.string.hours_season), str(R.string.hours_days)};
        String[] values = {Format.duration(activity, row.optLong("today")), Format.duration(activity, row.optLong("week")),
                Format.hours(row.optLong("season")) + " h", Integer.toString(row.optInt("days"))};
        // Durations ("2 小時 45 分") need more room than the day count.
        float[] widths = {1.15f, 1.15f, 1f, 0.7f};
        for (int i = 0; i < labels.length; i++) {
            LinearLayout cell = Ui.column(activity);
            cell.addView(Ui.eyebrow(activity, labels[i]));
            cell.addView(Ui.text(activity, values[i], 17, Ui.FG, Ui.BOLD), Ui.top(activity, 4));
            tiles.addView(cell, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, widths[i]));
        }
        add(tiles, 12);
    }

    private void details(boolean guest) {
        add(Ui.section(activity, str(R.string.profile), null), 28);
        detail(str(R.string.field_type), Format.type(activity, Json.str(person, "person_type")));
        detail(str(R.string.field_status), Format.status(activity, Json.str(person, "status")));
        if (!guest) {
            detail(str(R.string.field_subteam), Json.str(person, "subteam") == null ? str(R.string.no_subteam)
                    : Format.subteam(activity, Json.str(person, "subteam")));
            detail(str(R.string.field_job_title), Json.str(person, "job_title"));
            detail(str(R.string.field_class), Json.str(person, "department"));
        } else {
            detail(str(R.string.field_organisation), Json.str(person, "department"));
            detail(str(R.string.field_visiting), Json.str(person, "host_name"));
            detail(str(R.string.field_purpose), Json.str(person, "visit_purpose"));
            Instant until = Json.instant(person, "valid_until");
            detail(str(R.string.field_valid_until), until == null ? str(R.string.never_expires) : Format.when(activity, until));
        }
        detail(str(R.string.field_note), Json.str(person, "description"));
        detail(str(R.string.field_last_seen), Format.when(activity, Json.instant(person, "last_seen_at")));
        detail(str(R.string.field_added), Format.when(activity, Json.instant(person, "created_at")));
    }

    /** A label and a value on one line; nothing when the value is empty. */
    private TextView detail(String label, String value) {
        if (value == null || value.isEmpty()) return null;
        LinearLayout line = Ui.row(activity);
        line.setGravity(android.view.Gravity.TOP);
        int pad = Ui.dp(activity, 10);
        line.setPadding(0, pad, 0, pad);
        TextView key = Ui.eyebrow(activity, label);
        line.addView(key, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 2));
        TextView text = Ui.text(activity, value, 15, Ui.FG, Ui.TEXT);
        line.addView(text, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 3));
        body.addView(line, Ui.matchWrap());
        body.addView(Ui.rule(activity));
        return text;
    }

    private void photos(String name) {
        List<JSONObject> samples = Json.objects(person, "samples");
        add(Ui.section(activity, str(R.string.face_photos), Integer.toString(samples.size())), 28);
        if (samples.isEmpty()) {
            TextView empty = Ui.empty(activity, str(R.string.no_photos_text));
            empty.setTextColor(Ui.DANGER_FG);
            body.addView(empty);
        } else {
            // Photos are downloaded only when asked for, to spare mobile data: until then the
            // section shows how many there are.
            LinearLayout holder = add(Ui.column(activity), 0);
            if (photosShown) {
                photoGrids(holder, name, samples);
            } else {
                TextView show = Rows.action(activity, plural(R.plurals.photos_show, samples.size()), Ui.Tone.NEUTRAL, null);
                show.setOnClickListener(v -> {
                    photosShown = true;
                    holder.removeAllViews();
                    photoGrids(holder, name, samples);
                });
                holder.addView(show, Ui.wrapTop(activity, 10));
            }
        }
        body.addView(Ui.small(activity, str(R.string.photos_help)), Ui.top(activity, 10));
        if (activity.isAdmin()) {
            LinearLayout buttons = Ui.row(activity);
            buttons.addView(Rows.action(activity, str(R.string.take_photos), Ui.Tone.NEUTRAL, v -> picker.takePhotos()), rightGap());
            buttons.addView(Rows.action(activity, str(R.string.choose_photos), Ui.Tone.NEUTRAL, v -> picker.choosePhotos()));
            add(buttons, 12);
        }
    }

    static boolean isStudent(JSONObject person) {
        return "user".equals(Json.str(person, "person_type")) && "student".equals(Json.str(person, "role"));
    }

    /** The phones linked to this student (student mode), and a QR code to link another. */
    private void phones(List<JSONObject> phones, String name, String status) {
        add(Ui.section(activity, str(R.string.phones_title), phones.isEmpty() ? null : Integer.toString(phones.size())), 28);
        if (phones.isEmpty()) body.addView(Ui.empty(activity, str(R.string.phones_none)));
        for (JSONObject phone : phones) {
            String device = Json.str(phone, "name");
            if (device == null || device.isEmpty()) device = str(R.string.a_phone);
            String when = Format.when(activity, Json.instant(phone, "created_at"));
            String by = Json.str(phone, "created_by");
            String line = by != null ? str(R.string.phones_linked_by, by, when) : str(R.string.phones_linked_at, when);
            Instant seen = Json.instant(phone, "last_seen_at");
            if (seen != null) line += "\n" + str(R.string.phones_last_seen, Format.when(activity, seen));
            String shown = device;
            TextView unlink = activity.isAdmin()
                    ? Rows.action(activity, str(R.string.phones_unlink), Ui.Tone.QUIET, v -> unlinkPhone(phone.optInt("id"), shown, name)) : null;
            body.addView(Rows.item(activity, null, device, line, unlink, null));
        }
        body.addView(Ui.small(activity, str(R.string.phones_help)), Ui.top(activity, 10));
        if (activity.canEdit()) {
            boolean active = "active".equals(status);
            LinearLayout buttons = Ui.row(activity);
            if (activity.isAdmin()) { // linking a student's phone is an admin's change
                TextView link = Rows.action(activity, str(R.string.phones_link), Ui.Tone.NEUTRAL, v -> PhoneQr.show(activity, id, name, this::reload));
                Ui.enable(link, active);
                buttons.addView(link, rightGap());
            }
            buttons.addView(Rows.action(activity, str(R.string.messages_title), Ui.Tone.NEUTRAL, v -> ThreadScreen.open(activity, id)));
            body.addView(buttons, Ui.wrapTop(activity, 12));
            if (!active && activity.isAdmin()) body.addView(Ui.small(activity, str(R.string.phones_not_active)), Ui.top(activity, 8));
        }
    }

    private void unlinkPhone(int linkId, String device, String name) {
        activity.confirm(str(R.string.phones_unlink_title, device), str(R.string.phones_unlink_text, name), str(R.string.phones_unlink),
                () -> activity.act(() -> {
                    activity.api().unlinkStudentPhone(id, linkId);
                    return true;
                }, done -> {
                    activity.toast(str(R.string.phones_unlinked, device));
                    reload();
                }));
    }

    /**
     * The photos, in {@code holder}. Photos learned from the kiosk camera (app/services/learning.py)
     * go apart, newest first, marked so a wrong one is easy to spot and remove. There can be a
     * hundred: the newest few show until "Show all" is tapped.
     */
    private void photoGrids(LinearLayout holder, String name, List<JSONObject> samples) {
        List<JSONObject> registered = new ArrayList<>();
        List<JSONObject> learned = new ArrayList<>();
        for (JSONObject sample : samples) {
            ("kiosk".equals(sample.optString("source")) ? learned : registered).add(sample);
        }
        Collections.reverse(learned);
        int total = samples.size();
        if (!registered.isEmpty()) {
            GridLayout grid = photoGrid();
            for (JSONObject sample : registered) addPhoto(grid, name, sample, false, total);
            holder.addView(grid, Ui.top(activity, 0));
        }
        if (!learned.isEmpty()) {
            holder.addView(Ui.text(activity, plural(R.plurals.photos_learned_count, learned.size()), 14, Ui.FG, Ui.MEDIUM),
                    Ui.top(activity, registered.isEmpty() ? 6 : 18));
            GridLayout grid = photoGrid();
            int shown = Math.min(LEARNED_SHOWN, learned.size());
            for (JSONObject sample : learned.subList(0, shown)) addPhoto(grid, name, sample, true, total);
            holder.addView(grid, Ui.top(activity, 0));
            if (shown < learned.size()) {
                TextView all = Rows.action(activity, str(R.string.photos_learned_all, learned.size()), Ui.Tone.NEUTRAL, null);
                all.setOnClickListener(v -> {
                    for (JSONObject sample : learned.subList(shown, learned.size())) addPhoto(grid, name, sample, true, total);
                    holder.removeView(all);
                });
                holder.addView(all, Ui.top(activity, 10));
            }
            holder.addView(Ui.small(activity, str(R.string.photos_learned_note)), Ui.top(activity, 10));
        }
    }

    /** The newest learned photos shown before "Show all". */
    private static final int LEARNED_SHOWN = 12;

    private GridLayout photoGrid() {
        GridLayout grid = new GridLayout(activity);
        grid.setColumnCount(4);
        return grid;
    }

    /** One photo in a 4-column grid; mentors tap it to remove it. */
    private void addPhoto(GridLayout grid, String name, JSONObject sample, boolean learned, int total) {
        int index = grid.getChildCount();
        int gap = Ui.dp(activity, 6);
        int size = (activity.getResources().getDisplayMetrics().widthPixels - Ui.dp(activity, 32) - gap * 3) / 4;
        size = Math.min(size, Ui.dp(activity, 120));
        Avatar photo = new Avatar(activity, 80);
        photo.show(activity, name, Photos.sampleKey(sample.optInt("id")));
        photo.setContentDescription(str(learned ? R.string.photo_n_learned : R.string.photo_n, index + 1));
        if (activity.isAdmin()) photo.setOnClickListener(v -> removePhoto(sample, total));
        View cell = photo;
        if (learned) {
            FrameLayout frame = new FrameLayout(activity);
            frame.addView(photo, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            TextView tag = Ui.text(activity, str(R.string.photo_learned_tag), 10, Ui.BG, Ui.MEDIUM);
            tag.setBackgroundColor(Ui.FG);
            int pad = Ui.dp(activity, 3);
            tag.setPadding(pad, 0, pad, 0);
            FrameLayout.LayoutParams corner = new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP | Gravity.START);
            corner.setMargins(pad, pad, 0, 0);
            frame.addView(tag, corner);
            cell = frame;
        }
        GridLayout.LayoutParams params = new GridLayout.LayoutParams();
        params.width = size;
        params.height = size;
        params.setMargins(0, gap, (index % 4 == 3) ? 0 : gap, 0);
        grid.addView(cell, params);
    }

    private void removePhoto(JSONObject sample, int count) {
        String name = Json.str(person, "full_name");
        boolean only = count == 1;
        activity.confirm(str(only ? R.string.remove_only_photo_title : R.string.remove_photo_title),
                only ? str(R.string.remove_only_photo_text, name) : str(R.string.remove_photo_text),
                str(R.string.remove_photo), () -> activity.act(() -> {
                    activity.api().deleteSample(sample.optInt("id"));
                    return true;
                }, done -> {
                    Photos.forget(Photos.sampleKey(sample.optInt("id")));
                    reload();
                }));
    }

    private void upload(List<byte[]> photos) {
        send(photos, false);
    }

    /** {@code anyway}: the mentor confirmed photos that look like someone else are this person. */
    private void send(List<byte[]> photos, boolean anyway) {
        if (photos.isEmpty()) return;
        activity.toast(str(R.string.uploading));
        Async.run(activity, () -> activity.api().addSamples(id, photos, anyway), added -> {
            int saved = added.length();
            activity.toast(saved == photos.size() ? plural(R.plurals.photos_added, saved)
                    : str(R.string.photos_partly, plural(R.plurals.photos_added, saved), photos.size() - saved));
            photosShown = true;
            reload();
        }, error -> activity.lookAlike(error, Json.str(person, "full_name"), () -> send(photos, true)));
    }

    private void recent(List<JSONObject> events) {
        add(Ui.section(activity, str(R.string.recent_scans), null), 28);
        if (events.isEmpty()) body.addView(Ui.empty(activity, str(R.string.no_scans_person)));
        for (JSONObject event : events) body.addView(Rows.event(activity, event, null));
        if (events.size() >= 10) {
            add(Rows.action(activity, str(R.string.all_scans), Ui.Tone.QUIET, v -> activity.startActivity(
                    ScreenActivity.intent(activity, ScreenActivity.LOG).putExtra(ScreenActivity.EXTRA_ID, id))), 8);
        }
    }

    private void edit() {
        activity.startActivity(ScreenActivity.intent(activity, ScreenActivity.PERSON_EDIT).putExtra(ScreenActivity.EXTRA_ID, id));
    }

    private void delete(String name) {
        int count = person.optInt("sample_count");
        activity.confirm(str(R.string.delete_person_title, name), plural(R.plurals.delete_person_text, count), str(R.string.delete), () ->
                activity.act(() -> {
                    activity.api().deletePerson(id);
                    return true;
                }, done -> {
                    activity.toast(str(R.string.deleted_person, name));
                    activity.finish();
                }));
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        picker.onActivityResult(requestCode, resultCode, data);
    }
}
