package org.frc8806.workshop.screens;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.text.InputType;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.BaseActivity;
import org.frc8806.workshop.R;
import org.frc8806.workshop.Screen;
import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Format;
import org.frc8806.workshop.ui.Rows;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

import java.time.Instant;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Who may sign in to the admin panel and the app, and as what (admins only). */
public final class AccountsScreen extends Screen<List<JSONObject>> {
    private static final String[] ROLES = {"admin", "mentor", "viewer"};

    public AccountsScreen(BaseActivity activity) {
        super(activity);
    }

    @Override
    public CharSequence title() {
        return str(R.string.accounts_title);
    }

    @Override
    public void addActions(TopBar bar) {
        bar.addAction(R.drawable.ic_add, str(R.string.account_add), v -> addAccount());
        super.addActions(bar);
    }

    @Override
    protected List<JSONObject> fetch(Api api) throws Exception {
        return Json.objects(api.accounts());
    }

    @Override
    protected void render(List<JSONObject> accounts) {
        add(Ui.body(activity, str(R.string.accounts_lede)), 0);
        add(Ui.section(activity, str(R.string.accounts_title), plural(R.plurals.accounts_count, accounts.size())), 24);
        String me = activity.session() == null ? "" : activity.session().username;
        for (JSONObject account : accounts) {
            String username = Json.str(account, "username", "?");
            String display = Json.str(account, "display_name");
            Instant last = Json.instant(account, "last_login_at");
            boolean named = display != null && !display.isEmpty() && !display.equals(username);
            String under = (named ? username + " · " : "")
                    + (last == null ? str(R.string.account_never) : str(R.string.account_last, Format.when(activity, last)));
            String person = Json.str(account, "person_name");
            if (person != null) under += "\n" + str(R.string.account_profile_line, person);
            LinearLayout tags = Ui.column(activity);
            tags.setGravity(android.view.Gravity.END);
            tags.addView(Ui.badge(activity, Format.accountRole(activity, Json.str(account, "role")),
                    "admin".equals(Json.str(account, "role")) ? Ui.Tone.ACCENT : Ui.Tone.NEUTRAL), Ui.wrap());
            if (!account.optBoolean("is_active")) tags.addView(Ui.badge(activity, str(R.string.account_disabled), Ui.Tone.DANGER), Ui.wrapTop(activity, 4));
            else if (account.optBoolean("must_change_password")) tags.addView(Ui.badge(activity, str(R.string.account_temporary), Ui.Tone.NEUTRAL), Ui.wrapTop(activity, 4));
            String title = named ? display : username;
            if (username.equals(me)) title = str(R.string.account_you, title);
            body.addView(Rows.item(activity, null, title, under, tags, v -> manage(account, username.equals(me))));
        }
    }

    private void manage(JSONObject account, boolean self) {
        int id = account.optInt("id");
        String name = Json.str(account, "display_name");
        if (name == null || name.isEmpty()) name = Json.str(account, "username");
        String who = name;
        boolean active = account.optBoolean("is_active");
        List<String> labels = new ArrayList<>();
        List<Runnable> actions = new ArrayList<>();
        labels.add(str(R.string.account_rename));
        actions.add(() -> rename(id, who));
        labels.add(str(R.string.account_profile));
        actions.add(() -> chooseProfile(id, who, account.has("person_id") && !account.isNull("person_id") ? account.optInt("person_id") : -1));
        if (!self) {
            labels.add(str(R.string.account_role));
            actions.add(() -> changeRole(id, Json.str(account, "role")));
            labels.add(str(R.string.account_reset));
            actions.add(() -> activity.confirm(str(R.string.account_reset_title, who), str(R.string.account_reset_text), str(R.string.account_reset),
                    () -> activity.act(() -> activity.api().resetPassword(id), result -> showPassword(who, result))));
            labels.add(str(active ? R.string.account_disable : R.string.account_enable));
            actions.add(() -> update(id, "is_active", !active));
            labels.add(str(R.string.account_delete));
            actions.add(() -> activity.confirm(str(R.string.account_delete_title, who), str(R.string.account_delete_text), str(R.string.delete),
                    () -> activity.act(() -> {
                        activity.api().deleteAccount(id);
                        return true;
                    }, done -> reload())));
        }
        activity.dialog().setTitle(who).setItems(labels.toArray(new String[0]), (d, which) -> actions.get(which).run())
                .setNegativeButton(R.string.cancel, null).show();
    }

    /**
     * Who the account is at the kiosk. Past closing time only the linked mentors still in are
     * notified (or every mentor and admin when none of them is).
     */
    private void chooseProfile(int id, String who, int current) {
        activity.act(() -> Json.objects(activity.api().people(null, "user", null, null)), people -> {
            List<JSONObject> sorted = new ArrayList<>(people);
            sorted.sort((a, b) -> {
                int mentor = Boolean.compare(!"mentor".equals(Json.str(a, "role")), !"mentor".equals(Json.str(b, "role")));
                return mentor != 0 ? mentor : Json.str(a, "full_name", "").compareToIgnoreCase(Json.str(b, "full_name", ""));
            });
            String[] labels = new String[sorted.size() + 1];
            labels[0] = str(R.string.account_profile_none);
            int checked = 0;
            for (int i = 0; i < sorted.size(); i++) {
                JSONObject person = sorted.get(i);
                String role = Json.str(person, "role");
                labels[i + 1] = Json.str(person, "full_name", "?") + (role == null ? "" : " · " + Format.role(activity, role));
                if (person.optInt("id") == current) checked = i + 1;
            }
            int was = checked;
            activity.dialog().setTitle(str(R.string.account_profile_title, who))
                    .setSingleChoiceItems(labels, checked, (d, which) -> {
                        d.dismiss();
                        if (which != was) update(id, "person_id", which == 0 ? JSONObject.NULL : sorted.get(which - 1).optInt("id"));
                    })
                    .setNegativeButton(R.string.cancel, null).show();
        });
    }

    private void update(int id, String field, Object value) {
        JSONObject changes = new JSONObject();
        try {
            changes.put(field, value);
        } catch (Exception e) {
            return;
        }
        activity.act(() -> activity.api().updateAccount(id, changes), done -> reload());
    }

    private void rename(int id, String current) {
        Ui.Field name = new Ui.Field(activity, str(R.string.account_display_name), "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS);
        name.set(current);
        activity.form(str(R.string.account_rename), name.view, str(R.string.save), () -> {
            update(id, "display_name", name.value());
            return true;
        });
    }

    private void changeRole(int id, String current) {
        String[] labels = new String[ROLES.length];
        for (int i = 0; i < ROLES.length; i++) labels[i] = Format.accountRole(activity, ROLES[i]) + " — " + roleHelp(ROLES[i]);
        int checked = Math.max(0, Arrays.asList(ROLES).indexOf(current));
        activity.dialog().setTitle(R.string.account_role).setSingleChoiceItems(labels, checked, (d, which) -> {
            d.dismiss();
            if (which != checked) update(id, "role", ROLES[which]);
        }).setNegativeButton(R.string.cancel, null).show();
    }

    private String roleHelp(String role) {
        switch (role) {
            case "admin": return str(R.string.account_role_admin_help);
            case "mentor": return str(R.string.account_role_mentor_help);
            default: return str(R.string.account_role_viewer_help);
        }
    }

    private void addAccount() {
        LinearLayout content = Ui.column(activity);
        Ui.Field username = new Ui.Field(activity, str(R.string.login_username), "chen",
                InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        content.addView(username.view);
        Ui.Field display = new Ui.Field(activity, str(R.string.account_display_name), "", InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_CAP_WORDS);
        content.addView(display.view, Ui.top(activity, 16));
        content.addView(Ui.eyebrow(activity, str(R.string.account_role)), Ui.top(activity, 16));
        Ui.Chips role = new Ui.Chips(activity, Arrays.asList(Format.accountRole(activity, "admin"), Format.accountRole(activity, "mentor"),
                Format.accountRole(activity, "viewer")), 1, index -> {});
        content.addView(role.view, Ui.top(activity, 6));
        content.addView(Ui.small(activity, str(R.string.account_add_help)), Ui.top(activity, 10));
        TextView error = activity.formError();
        content.addView(error, Ui.top(activity, 6));
        activity.form(str(R.string.account_add), content, str(R.string.account_create), () -> {
            if (username.value().length() < 2) {
                BaseActivity.showFormError(error, str(R.string.account_username_short));
                return false;
            }
            String name = display.value().isEmpty() ? username.value() : display.value();
            activity.act(() -> activity.api().createAccount(username.value(), display.value(), ROLES[Math.max(0, role.selected())]), result -> {
                reload();
                showPassword(name, result);
            });
            return true;
        });
    }

    /** The temporary password, shown once: the person chooses their own when they first sign in. */
    private void showPassword(String who, JSONObject result) {
        String password = Json.str(result, "temporary_password", "");
        LinearLayout content = Ui.column(activity);
        content.addView(Ui.body(activity, str(R.string.account_password_text, who)));
        TextView value = Ui.text(activity, password, 22, Ui.ACCENT_FG, Ui.MONO);
        value.setTextIsSelectable(true);
        content.addView(value, Ui.top(activity, 14));
        int pad = Ui.dp(activity, 22);
        content.setPadding(pad, Ui.dp(activity, 8), pad, 0);
        activity.dialog().setTitle(R.string.account_password_title).setView(content)
                .setPositiveButton(R.string.copy, (d, w) -> {
                    ClipboardManager clipboard = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
                    if (clipboard != null) clipboard.setPrimaryClip(ClipData.newPlainText(str(R.string.account_password_title), password));
                    activity.toast(R.string.copied);
                })
                .setNegativeButton(R.string.done, null)
                .show();
    }
}
