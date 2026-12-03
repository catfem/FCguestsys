package org.frc8806.workshop.screens;

import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.text.InputType;
import android.view.View;
import android.widget.CheckBox;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.ScreenActivity;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.net.Multipart;
import org.frc8806.workshop.ui.Avatar;
import org.frc8806.workshop.ui.Errors;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Photos;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONArray;
import org.json.JSONObject;

import java.time.Duration;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Add a person (with face photos), change one, or register a saved unregistered face. Team
 * members and guests have different fields; switching the type keeps what was typed.
 */
public final class PersonEditScreen extends Screen<JSONObject> implements ScreenActivity.BackHandler {
    private static final String[] TYPES = {"user", "guest"};
    private static final String[] USER_ROLES = {"student", "mentor"};
    private static final String[] GUEST_ROLES = {"visiting_team", "sponsor", "parent", "alumni", "visitor"};
    private static final String[] SUBTEAMS = {"", "marketing", "engineering", "programming"};
    private static final String[] STATUSES = {"active", "pending", "disabled"};
    private static final String[] CLEARANCES = {"laser_cutter", "cnc", "large_machines"};
    /** Guest pass choices: hours from now; 0 keeps the current end, -1 means no end. */
    private static final int[] NEW_PASS = {24, 72, 168, 720};
    private static final int[] EDIT_PASS = {0, 24, 168, -1};

    private final int id;
    private final int captureId;
    private final PhotoPicker picker;
    private final List<byte[]> photos = new ArrayList<>();
    private String type;
    private JSONObject person;
    private boolean built;
    private boolean saving;
    private String initial;

    private Ui.Chips typeChips;
    private Ui.Field name;
    private Ui.Field memberId;
    private Ui.Field department;
    private Ui.Field jobTitle;
    private Ui.Field host;
    private Ui.Field purpose;
    private Ui.Field note;
    private LinearLayout roleBox;
    private Ui.Chips roles;
    private Ui.Chips subteams;
    private Ui.Chips statuses;
    private Ui.Chips pass;
    private final List<CheckBox> clearances = new ArrayList<>();
    private final List<View> userOnly = new ArrayList<>();
    private final List<View> guestOnly = new ArrayList<>();
    private LinearLayout photoRow;
    private TextView photoCount;
    private TextView error;
    private TextView save;

    /**
     * @param id        the person to change, or 0 for a new one
     * @param type      "user" or "guest" for a new person
     * @param captureId a saved unregistered face to register, or 0
     */
    public PersonEditScreen(BaseActivity activity, int id, String type, int captureId) {
        super(activity);
        this.id = id;
        this.captureId = captureId;
        this.type = "guest".equals(type) ? "guest" : "user";
        picker = new PhotoPicker(activity, this::added);
    }

    private boolean isNew() {
        return id == 0;
    }

    @Override
    public CharSequence title() {
        if (captureId > 0) return str(R.string.register_face_title);
        return str(isNew() ? R.string.add_person : R.string.edit_person);
    }

    @Override
    public void addActions(TopBar bar) {
        bar.addTextAction(str(R.string.save), v -> save());
    }

    @Override
    protected boolean reloadOnShow() {
        return false;
    }

    @Override
    protected JSONObject fetch(Api api) throws Exception {
        return isNew() ? new JSONObject() : api.person(id);
    }

    @Override
    protected void render(JSONObject data) {
        if (built) return;
        built = true;
        person = data;
        if (!isNew()) type = "guest".equals(Json.str(person, "person_type")) ? "guest" : "user";

        if (captureId > 0) {
            LinearLayout head = Ui.row(activity);
            Avatar face = new Avatar(activity, 64);
            face.show(activity, "?", Photos.captureKey(captureId));
            head.addView(face);
            TextView text = Ui.small(activity, str(R.string.register_face_text));
            LinearLayout.LayoutParams params = Ui.fill();
            params.leftMargin = Ui.dp(activity, 14);
            head.addView(text, params);
            add(head, 0);
        }

        typeChips = new Ui.Chips(activity, Arrays.asList(str(R.string.team_member), str(R.string.guest)),
                "guest".equals(type) ? 1 : 0, index -> switchType(TYPES[index]));
        add(label(R.string.field_type), captureId > 0 ? 20 : 0);
        add(typeChips.view, 6);

        name = field(R.string.field_name, "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS, null);
        name.set(Json.str(person, "full_name"));

        roleBox = Ui.column(activity);
        add(label(R.string.field_role), 20);
        add(roleBox, 6);

        memberId = field(R.string.field_member_id, str(R.string.member_id_hint), InputType.TYPE_CLASS_TEXT, null);
        memberId.set(Json.str(person, "member_id"));

        View subteamLabel = add(label(R.string.field_subteam), 20);
        subteams = new Ui.Chips(activity, Arrays.asList(str(R.string.no_subteam), Format.subteam(activity, "marketing"),
                Format.subteam(activity, "engineering"), Format.subteam(activity, "programming")),
                Math.max(0, Arrays.asList(SUBTEAMS).indexOf(Json.str(person, "subteam", ""))), index -> {});
        add(subteams.view, 6);
        userOnly.add(subteamLabel);
        userOnly.add(subteams.view);

        department = field(R.string.field_class, "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES, null);
        department.set(Json.str(person, "department"));
        jobTitle = field(R.string.field_job_title, "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES, userOnly);
        jobTitle.set(Json.str(person, "job_title"));
        host = field(R.string.field_visiting, "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS, guestOnly);
        host.set(Json.str(person, "host_name"));
        purpose = field(R.string.field_purpose, "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES, guestOnly);
        purpose.set(Json.str(person, "visit_purpose"));

        // Machines a member is signed off on.
        View clearLabel = add(label(R.string.field_clearances), 20);
        userOnly.add(clearLabel);
        List<String> have = Json.strings(person.optJSONArray("clearances"));
        for (String key : CLEARANCES) {
            CheckBox box = new CheckBox(activity);
            box.setText(Format.clearance(activity, key));
            box.setTextColor(Ui.FG);
            box.setTextSize(15);
            box.setButtonTintList(android.content.res.ColorStateList.valueOf(Ui.ACCENT));
            box.setChecked(have.contains(key));
            box.setTag(key);
            add(box, 2);
            clearances.add(box);
            userOnly.add(box);
        }

        // The guest pass.
        Instant until = Json.instant(person, "valid_until");
        View passLabel = add(label(R.string.field_valid_until), 20);
        List<String> passLabels = new ArrayList<>();
        if (isNew()) {
            for (int hours : NEW_PASS) passLabels.add(passLabel(hours));
        } else {
            passLabels.add(until == null ? str(R.string.pass_keep_open) : str(R.string.pass_keep, Format.when(activity, until)));
            for (int i = 1; i < EDIT_PASS.length; i++) passLabels.add(passLabel(EDIT_PASS[i]));
        }
        pass = new Ui.Chips(activity, passLabels, 0, index -> {});
        add(pass.view, 6);
        guestOnly.add(passLabel);
        guestOnly.add(pass.view);

        add(label(R.string.field_status), 20);
        statuses = new Ui.Chips(activity, Arrays.asList(Format.status(activity, "active"), Format.status(activity, "pending"),
                Format.status(activity, "disabled")), Math.max(0, Arrays.asList(STATUSES).indexOf(Json.str(person, "status", "active"))), index -> {});
        add(statuses.view, 6);

        note = field(R.string.field_note, str(R.string.note_hint),
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES, null);
        note.edit.setMinLines(2);
        note.set(Json.str(person, "description"));

        if (isNew() && captureId == 0) photosSection();

        error = activity.formError();
        add(error, 16);
        save = Ui.button(activity, str(isNew() ? R.string.add_person : R.string.save), Ui.Tone.ACCENT);
        save.setOnClickListener(v -> save());
        add(save, 16);

        switchType(type);
        initial = snapshot();
    }

    private TextView label(int text) {
        return Ui.eyebrow(activity, str(text));
    }

    private Ui.Field field(int label, String hint, int inputType, List<View> group) {
        Ui.Field field = new Ui.Field(activity, str(label), hint, inputType);
        add(field.view, 20);
        if (group != null) group.add(field.view);
        return field;
    }

    private String passLabel(int hours) {
        if (hours < 0) return str(R.string.pass_no_end);
        if (hours % 24 != 0 || hours < 24) return activity.getResources().getQuantityString(R.plurals.pass_hours, hours, hours);
        int days = hours / 24;
        return days % 7 == 0 ? activity.getResources().getQuantityString(R.plurals.pass_weeks, days / 7, days / 7)
                : activity.getResources().getQuantityString(R.plurals.pass_days, days, days);
    }

    private void switchType(String next) {
        type = next;
        boolean guest = "guest".equals(type);
        for (View view : userOnly) view.setVisibility(guest ? View.GONE : View.VISIBLE);
        for (View view : guestOnly) view.setVisibility(guest ? View.VISIBLE : View.GONE);
        String[] options = guest ? GUEST_ROLES : USER_ROLES;
        List<String> labels = new ArrayList<>();
        for (String role : options) labels.add(Format.role(activity, role));
        String currentRole = roles == null ? Json.str(person, "role") : null;
        if (roles != null) {
            int was = roles.selected();
            String[] before = guest ? USER_ROLES : GUEST_ROLES;
            currentRole = was >= 0 && was < before.length ? before[was] : null;
        }
        int pick = Math.max(0, Arrays.asList(options).indexOf(currentRole));
        if (currentRole == null || !Arrays.asList(options).contains(currentRole)) pick = guest ? options.length - 1 : 0;
        roleBox.removeAllViews();
        roles = new Ui.Chips(activity, labels, pick, index -> updateDepartmentLabel());
        roleBox.addView(roles.view, Ui.matchWrap());
        updateDepartmentLabel();
    }

    private String role() {
        String[] options = "guest".equals(type) ? GUEST_ROLES : USER_ROLES;
        int index = roles.selected();
        return index >= 0 && index < options.length ? options[index] : null;
    }

    private void updateDepartmentLabel() {
        boolean guest = "guest".equals(type);
        department.setLabel(str(guest ? R.string.field_organisation : "mentor".equals(role()) ? R.string.field_mentor_org : R.string.field_class));
    }

    /* -------------------------------------------------------------------- photos */

    private void photosSection() {
        add(Ui.section(activity, str(R.string.face_photos), null), 28);
        add(Ui.small(activity, str(R.string.photos_new_help)), 0);
        photoRow = Ui.row(activity);
        HorizontalScrollView strip = new HorizontalScrollView(activity);
        strip.setHorizontalScrollBarEnabled(false);
        strip.addView(photoRow);
        add(strip, 12);
        photoCount = Ui.mono(activity, "", Ui.DIM);
        add(photoCount, 8);
        LinearLayout buttons = Ui.row(activity);
        TextView take = Ui.button(activity, str(R.string.take_photo), Ui.Tone.NEUTRAL);
        take.setOnClickListener(v -> picker.takePhotos());
        buttons.addView(take);
        TextView choose = Ui.button(activity, str(R.string.choose_photos), Ui.Tone.QUIET);
        choose.setOnClickListener(v -> picker.choosePhotos());
        buttons.addView(choose, Ui.left(activity, 12));
        add(buttons, 12);
        paintPhotos();
    }

    private void added(List<byte[]> picked) {
        photos.addAll(picked);
        paintPhotos();
    }

    private void paintPhotos() {
        if (photoRow == null) return;
        photoRow.removeAllViews();
        for (int i = 0; i < photos.size(); i++) {
            byte[] jpeg = photos.get(i);
            Avatar thumb = new Avatar(activity, 72);
            BitmapFactory.Options options = new BitmapFactory.Options();
            options.inSampleSize = 4;
            Bitmap bitmap = BitmapFactory.decodeByteArray(jpeg, 0, jpeg.length, options);
            if (bitmap != null) thumb.show(bitmap);
            thumb.setContentDescription(str(R.string.photo_n, i + 1));
            thumb.setOnClickListener(v -> activity.confirm(str(R.string.remove_photo_title), null, str(R.string.remove_photo), () -> {
                photos.remove(jpeg);
                paintPhotos();
            }));
            LinearLayout.LayoutParams params = Ui.wrap();
            params.rightMargin = Ui.dp(activity, 8);
            photoRow.addView(thumb, params);
        }
        photoCount.setText(photos.isEmpty() ? str(R.string.photos_none_yet) : activity.getResources()
                .getQuantityString(R.plurals.photos_ready, photos.size(), photos.size()));
    }

    /* ---------------------------------------------------------------------- save */

    private String snapshot() {
        StringBuilder all = new StringBuilder(type).append('|').append(role());
        for (Ui.Field field : new Ui.Field[] {name, memberId, department, jobTitle, host, purpose, note}) all.append('|').append(field.value());
        all.append('|').append(subteams.selected()).append('|').append(statuses.selected()).append('|').append(pass.selected());
        for (CheckBox box : clearances) all.append(box.isChecked() ? '1' : '0');
        return all.append('|').append(photos.size()).toString();
    }

    @Override
    public boolean handleBack() {
        if (!built || saving || snapshot().equals(initial)) return false;
        activity.confirm(str(R.string.discard_title), str(R.string.discard_text), str(R.string.discard), activity::finish);
        return true;
    }

    private Instant passEnd() {
        int index = Math.max(0, pass.selected());
        int hours = isNew() ? NEW_PASS[index] : EDIT_PASS[index];
        if (hours <= 0) return null;
        return Instant.now().plus(Duration.ofHours(hours));
    }

    private List<String> chosenClearances() {
        List<String> chosen = new ArrayList<>();
        for (CheckBox box : clearances) if (box.isChecked()) chosen.add((String) box.getTag());
        return chosen;
    }

    private void save() {
        if (saving || !built) return;
        boolean guest = "guest".equals(type);
        if (name.value().isEmpty()) {
            BaseActivity.showFormError(error, str(R.string.name_missing));
            name.edit.requestFocus();
            return;
        }
        if (isNew() && captureId == 0 && photos.isEmpty()) {
            BaseActivity.showFormError(error, str(R.string.photos_missing));
            return;
        }
        BaseActivity.showFormError(error, null);
        saving = true;
        Ui.enable(save, false);
        if (isNew()) create(guest);
        else update(guest);
    }

    private void create(boolean guest) {
        Multipart form = new Multipart()
                .field("person_type", type)
                .field("status", STATUSES[Math.max(0, statuses.selected())])
                .field("full_name", name.value())
                .field("member_id", memberId.value())
                .field("department", department.value())
                .field("description", note.value())
                .field("role", role());
        if (guest) {
            form.field("host_name", host.value()).field("visit_purpose", purpose.value());
            Instant end = passEnd();
            if (end != null) form.field("valid_until", end.toString());
        } else {
            form.field("job_title", jobTitle.value()).field("subteam", SUBTEAMS[Math.max(0, subteams.selected())]);
            for (String key : chosenClearances()) form.field("clearances", key);
        }
        List<byte[]> upload = new ArrayList<>(photos);
        Async.run(activity, () -> captureId > 0 ? activity.api().registerCapture(captureId, form) : activity.api().createPerson(form, upload), created -> {
            saving = false;
            initial = snapshot();
            if (captureId > 0) Photos.forget(Photos.captureKey(captureId));
            activity.toast(str(R.string.person_added, Json.str(created, "full_name")));
            activity.finish();
            PeopleScreen.openPerson(activity, created.optInt("id"));
        }, this::failed);
    }

    private void update(boolean guest) {
        JSONObject changes = new JSONObject();
        try {
            changes.put("person_type", type);
            changes.put("status", STATUSES[Math.max(0, statuses.selected())]);
            changes.put("full_name", name.value());
            changes.put("member_id", orNull(memberId.value()));
            changes.put("department", orNull(department.value()));
            changes.put("description", orNull(note.value()));
            changes.put("role", role());
            if (guest) {
                changes.put("host_name", orNull(host.value()));
                changes.put("visit_purpose", orNull(purpose.value()));
                int index = Math.max(0, pass.selected());
                if (index > 0) {
                    Instant end = passEnd();
                    changes.put("valid_until", end == null ? JSONObject.NULL : end.toString());
                }
            } else {
                changes.put("job_title", orNull(jobTitle.value()));
                String subteam = SUBTEAMS[Math.max(0, subteams.selected())];
                changes.put("subteam", subteam.isEmpty() ? JSONObject.NULL : subteam);
                changes.put("clearances", new JSONArray(chosenClearances()));
            }
        } catch (Exception e) {
            saving = false;
            Ui.enable(save, true);
            return;
        }
        Async.run(activity, () -> activity.api().updatePerson(id, changes), updated -> {
            saving = false;
            initial = snapshot();
            activity.toast(str(R.string.saved_person, Json.str(updated, "full_name")));
            activity.finish();
        }, this::failed);
    }

    private static Object orNull(String value) {
        return value.isEmpty() ? JSONObject.NULL : value;
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        picker.onActivityResult(requestCode, resultCode, data);
    }

    /** Saving failed: say why under the form. */
    private void failed(Exception failure) {
        saving = false;
        Ui.enable(save, true);
        if (!activity.signedOutBy(failure)) BaseActivity.showFormError(error, Errors.message(activity, failure));
    }
}
