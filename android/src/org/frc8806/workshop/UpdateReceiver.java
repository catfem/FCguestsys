package org.frc8806.workshop;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/**
 * Android's answers about updates: how an install went ({@link #ACTION_ANSWER}, from
 * {@link Updater#install}), and that this app was replaced by a new version (in the new version).
 */
public class UpdateReceiver extends BroadcastReceiver {
    static final String ACTION_ANSWER = "org.frc8806.workshop.action.UPDATE_ANSWER";
    static final String EXTRA_VERSION = "version";

    @Override
    public void onReceive(Context context, Intent intent) {
        String action = intent.getAction();
        if (Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) Updater.replaced(context);
        else if (ACTION_ANSWER.equals(action)) Updater.answered(context, intent);
    }
}
