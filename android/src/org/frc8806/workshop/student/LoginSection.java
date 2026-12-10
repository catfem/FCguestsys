package org.frc8806.workshop.student;

import android.app.AlertDialog;
import android.text.InputType;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.Async;
import org.frc8806.workshop.PasswordForm;
import org.frc8806.workshop.R;
import org.frc8806.workshop.StudentActivity;
import org.frc8806.workshop.net.Json;
import org.frc8806.workshop.ui.Errors;
import org.frc8806.workshop.ui.Ui;
import org.json.JSONObject;

/**
 * The student's own login, on the home tab: a username and password of their choice for the
 * team website, and for signing the app in on another phone. Make one, or change its username or
 * password (the current password confirms either).
 */
final class LoginSection {
    private static final int USERNAME = InputType.TYPE_CLASS_TEXT
            | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS;
    private static final int PASSWORD = InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD;

    private final StudentActivity activity;
    private final Runnable changed;

    private LoginSection(StudentActivity activity, Runnable changed) {
        this.activity = activity;
        this.changed = changed;
    }

    /** {@code login}: {"username" (null: none yet), "must_change_password"}; {@code changed} reloads the tab. */
    static View view(StudentActivity activity, JSONObject login, Runnable changed) {
        return new LoginSection(activity, changed).build(login);
    }

    private View build(JSONObject login) {
        LinearLayout column = Ui.column(activity);
        column.addView(Ui.section(activity, activity.getString(R.string.student_login_title), null));
        String username = Json.str(login, "username");
        if (username == null) {
            column.addView(Ui.body(activity, activity.getString(R.string.student_login_none)), Ui.top(activity, 12));
            TextView make = Ui.button(activity, activity.getString(R.string.student_login_make), Ui.Tone.ACCENT);
            make.setOnClickListener(v -> make());
            column.addView(make, Ui.wrapTop(activity, 14));
            return column;
        }
        boolean temporary = login.optBoolean("must_change_password");
        column.addView(Ui.mono(activity, activity.getString(R.string.student_login_username, username), Ui.FG), Ui.top(activity, 12));
        TextView note = Ui.body(activity, activity.getString(temporary ? R.string.student_login_temporary : R.string.student_login_text));
        if (temporary) note.setTextColor(Ui.ACCENT_FG);
        column.addView(note, Ui.top(activity, 8));
        TextView name = Ui.button(activity, activity.getString(R.string.student_login_change_username), Ui.Tone.NEUTRAL);
        name.setOnClickListener(v -> changeUsername(username));
        column.addView(name, Ui.wrapTop(activity, 14));
        TextView password = Ui.button(activity, activity.getString(R.string.password_change), temporary ? Ui.Tone.ACCENT : Ui.Tone.NEUTRAL);
        password.setOnClickListener(v -> changePassword(temporary));
        column.addView(password, Ui.wrapTop(activity, 10));
        return column;
    }

    /** A username and a password, typed twice. */
    private void make() {
        LinearLayout content = Ui.column(activity);
        Ui.Field username = new Ui.Field(activity, activity.getString(R.string.login_username), "", USERNAME);
        content.addView(username.view);
        content.addView(Ui.small(activity, activity.getString(R.string.student_login_username_rule)), Ui.top(activity, 6));
        Ui.Field password = new Ui.Field(activity, activity.getString(R.string.login_password), "", PASSWORD);
        content.addView(password.view, Ui.top(activity, 16));
        Ui.Field again = new Ui.Field(activity, activity.getString(R.string.student_login_password_again), "", PASSWORD);
        content.addView(again.view, Ui.top(activity, 16));
        content.addView(Ui.small(activity, activity.getString(R.string.password_rule)), Ui.top(activity, 8));
        TextView error = activity.formError();
        content.addView(error, Ui.top(activity, 8));
        AlertDialog[] dialog = new AlertDialog[1];
        dialog[0] = activity.form(activity.getString(R.string.student_login_make), content, activity.getString(R.string.save), () -> {
            String name = username.value();
            String secret = password.edit.getText().toString();
            if (name.length() < 2) {
                StudentActivity.showFormError(error, activity.getString(R.string.account_username_short));
                return false;
            }
            if (secret.isEmpty()) {
                StudentActivity.showFormError(error, activity.getString(R.string.password_missing));
                return false;
            }
            if (!secret.equals(again.edit.getText().toString())) {
                StudentActivity.showFormError(error, activity.getString(R.string.student_login_mismatch));
                return false;
            }
            StudentActivity.showFormError(error, null);
            Async.run(activity, () -> activity.api().studentMakeLogin(name, secret), done -> {
                dialog[0].dismiss();
                activity.toast(R.string.student_login_made);
                changed.run();
            }, failure -> {
                if (!activity.signedOutBy(failure)) StudentActivity.showFormError(error, Errors.message(activity, failure));
            });
            return false;
        });
    }

    /** Another username; the current password confirms it. */
    private void changeUsername(String current) {
        LinearLayout content = Ui.column(activity);
        Ui.Field username = new Ui.Field(activity, activity.getString(R.string.student_login_new_username), "", USERNAME);
        username.set(current);
        content.addView(username.view);
        content.addView(Ui.small(activity, activity.getString(R.string.student_login_username_rule)), Ui.top(activity, 6));
        Ui.Field password = new Ui.Field(activity, activity.getString(R.string.password_current), "", PASSWORD);
        content.addView(password.view, Ui.top(activity, 16));
        TextView error = activity.formError();
        content.addView(error, Ui.top(activity, 8));
        AlertDialog[] dialog = new AlertDialog[1];
        dialog[0] = activity.form(activity.getString(R.string.student_login_change_username), content, activity.getString(R.string.save), () -> {
            String name = username.value();
            String secret = password.edit.getText().toString();
            if (name.length() < 2) {
                StudentActivity.showFormError(error, activity.getString(R.string.account_username_short));
                return false;
            }
            if (secret.isEmpty()) {
                StudentActivity.showFormError(error, activity.getString(R.string.student_login_password_first));
                return false;
            }
            StudentActivity.showFormError(error, null);
            Async.run(activity, () -> activity.api().studentChangeLogin(secret, name, null), done -> {
                dialog[0].dismiss();
                activity.toast(R.string.student_login_username_changed);
                changed.run();
            }, failure -> {
                if (!activity.signedOutBy(failure)) StudentActivity.showFormError(error, Errors.message(activity, failure));
            });
            return false;
        });
    }

    /** The current (or temporary) password, then a new one twice. */
    private void changePassword(boolean temporary) {
        PasswordForm form = new PasswordForm(activity, temporary);
        AlertDialog[] dialog = new AlertDialog[1];
        dialog[0] = activity.form(activity.getString(R.string.password_change), form.view, activity.getString(R.string.password_save), () -> {
            if (!form.valid()) return false;
            Async.run(activity, () -> activity.api().studentChangeLogin(form.current(), null, form.next()), done -> {
                dialog[0].dismiss();
                activity.toast(R.string.student_login_password_changed);
                changed.run();
            }, failure -> {
                if (!activity.signedOutBy(failure)) form.showError(Errors.message(activity, failure));
            });
            return false;
        });
    }
}
