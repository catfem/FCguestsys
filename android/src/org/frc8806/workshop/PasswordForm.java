package org.frc8806.workshop;

import android.text.InputType;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.frc8806.workshop.ui.Ui;

/** Current password, new password twice: for a temporary password, Settings and a student's own login. */
public final class PasswordForm {
    public final LinearLayout view;
    private final Ui.Field current;
    private final Ui.Field next;
    private final Ui.Field again;
    private final TextView error;

    public PasswordForm(BaseActivity activity, boolean temporary) {
        int type = InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD;
        view = Ui.column(activity);
        current = new Ui.Field(activity, activity.getString(temporary ? R.string.password_temporary : R.string.password_current), "", type);
        view.addView(current.view);
        next = new Ui.Field(activity, activity.getString(R.string.password_new), "", type);
        view.addView(next.view, Ui.top(activity, 16));
        again = new Ui.Field(activity, activity.getString(R.string.password_again), "", type);
        view.addView(again.view, Ui.top(activity, 16));
        view.addView(Ui.small(activity, activity.getString(R.string.password_rule)), Ui.top(activity, 8));
        error = activity.formError();
        view.addView(error, Ui.top(activity, 8));
    }

    public String current() {
        return current.edit.getText().toString();
    }

    public String next() {
        return next.edit.getText().toString();
    }

    /** Checks what can be checked here; the server checks the length. */
    public boolean valid() {
        if (current().isEmpty() || next().isEmpty()) {
            showError(view.getContext().getString(R.string.password_missing));
            return false;
        }
        if (!next().equals(again.edit.getText().toString())) {
            showError(view.getContext().getString(R.string.password_mismatch));
            return false;
        }
        showError(null);
        return true;
    }

    public void showError(CharSequence message) {
        BaseActivity.showFormError(error, message);
    }
}
