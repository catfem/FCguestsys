package org.frc8806.workshop;

import android.content.Intent;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.frc8806.workshop.net.Api;
import org.frc8806.workshop.ui.Errors;
import org.frc8806.workshop.ui.TopBar;
import org.frc8806.workshop.ui.Ui;

import java.util.concurrent.Future;

/**
 * One page of the app: loads its data from the server, then draws it. A screen is shown either
 * as a tab of {@link MainActivity} or on its own in {@link ScreenActivity}.
 *
 * <p>Each time a screen comes back into view it reloads quietly: what is on screen stays until
 * the new answer arrives, so returning from an edit shows the change without a spinner.
 *
 * @param <T> what {@link #fetch} returns
 */
public abstract class Screen<T> {
    protected final BaseActivity activity;
    /** Where {@link #render} puts the page. */
    protected final LinearLayout body;
    private final FrameLayout root;
    private final ScrollView scroll;
    private final View spinner;
    /** Made the first time a load fails. */
    private LinearLayout failure;
    private TextView failureText;
    private final Runnable tick = this::tick;
    private Future<?> pending;
    private boolean loaded;
    private boolean visible;
    private boolean again;
    private boolean toEnd;
    private String drawn;
    private long loadedAt;
    /** The last answer drawn, for {@link #redraw}. */
    private T last;

    protected Screen(BaseActivity activity) {
        this.activity = activity;
        root = new FrameLayout(activity);
        scroll = new ScrollView(activity);
        scroll.setFillViewport(true);
        body = Ui.column(activity);
        int pad = Ui.dp(activity, 16);
        body.setPadding(pad, Ui.dp(activity, 20), pad, Ui.dp(activity, 40));
        scroll.addView(body, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT));
        root.addView(scroll, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        spinner = Ui.loading(activity);
        root.addView(spinner, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.TOP));
    }

    /** The whole page says it could not load, with Try again; only before anything loaded. */
    private void showFailure(CharSequence message) {
        if (failure == null) {
            failure = Ui.column(activity);
            int pad = Ui.dp(activity, 24);
            failure.setPadding(pad, Ui.dp(activity, 40), pad, pad);
            failure.setBackgroundColor(Ui.BG);
            failure.addView(Ui.title(activity, activity.getString(R.string.load_failed), 26));
            failureText = Ui.body(activity, "");
            failure.addView(failureText, Ui.top(activity, 10));
            TextView retry = Ui.button(activity, activity.getString(R.string.try_again), Ui.Tone.ACCENT);
            retry.setOnClickListener(v -> reload());
            failure.addView(retry, Ui.wrapTop(activity, 20));
            root.addView(failure, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));
        }
        failureText.setText(message);
        failure.setVisibility(View.VISIBLE);
    }

    private void hideFailure() {
        if (failure != null) failure.setVisibility(View.GONE);
    }

    public View view() {
        return root;
    }

    public abstract CharSequence title();

    /** Icon buttons for the top bar; by default a refresh. */
    public void addActions(TopBar bar) {
        bar.addAction(R.drawable.ic_refresh, activity.getString(R.string.refresh), v -> reload());
    }

    /** Runs off the main thread. */
    protected abstract T fetch(Api api) throws Exception;

    /** Draws the page into {@link #body}, which is empty. */
    protected abstract void render(T data);

    /** Reload every so many seconds while visible (0: only when shown). */
    protected int refreshSeconds() {
        return 0;
    }

    /**
     * For a page with a box someone may be typing in: the same answer as last time is not drawn
     * again, so the box keeps its focus. Null (the default): always redraw.
     */
    protected String fingerprint(T data) {
        return null;
    }

    /** False for forms: what someone typed must survive a trip to the camera app. */
    protected boolean reloadOnShow() {
        return true;
    }

    /** For screens that pick photos and the like. */
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {}

    /* ---------------------------------------------------------------- lifecycle */

    public final void show() {
        visible = true;
        // Coming back within a second (say, after a dialog) needs no new answer.
        if (!loaded || (reloadOnShow() && SystemClock.elapsedRealtime() - loadedAt > 1000)) load();
        schedule();
    }

    public final void hide() {
        visible = false;
        Async.cancel(tick);
    }

    public boolean isVisible() {
        return visible;
    }

    /** Load again now (after a change, or the refresh button). */
    public final void reload() {
        load();
    }

    private void tick() {
        if (!visible) return;
        load();
        schedule();
    }

    private void schedule() {
        Async.cancel(tick);
        if (visible && refreshSeconds() > 0) Async.later(tick, refreshSeconds() * 1000L);
    }

    private void load() {
        if (pending != null && !pending.isDone()) {
            again = true;
            return;
        }
        if (!loaded) {
            spinner.setVisibility(View.VISIBLE);
            hideFailure();
        }
        Api api = activity.api();
        pending = Async.run(activity, () -> fetch(api), data -> {
            spinner.setVisibility(View.GONE);
            hideFailure();
            String print = fingerprint(data);
            if (loaded && print != null && print.equals(drawn)) {
                loadedAt = SystemClock.elapsedRealtime();
                next();
                return;
            }
            drawn = print;
            int y = scroll.getScrollY();
            View focused = activity.getCurrentFocus();
            toEnd = false;
            last = data;
            body.removeAllViews();
            render(data);
            // A box kept across redraws (the reply box) keeps the focus, and the keyboard stays.
            if (focused != null && focused.isAttachedToWindow() && !focused.hasFocus()) focused.requestFocus();
            loaded = true;
            loadedAt = SystemClock.elapsedRealtime();
            boolean end = toEnd;
            scroll.post(() -> scroll.scrollTo(0, end ? body.getHeight() : y));
            next();
        }, error -> {
            spinner.setVisibility(View.GONE);
            if (activity.signedOutBy(error)) return;
            if (!loaded) showFailure(Errors.message(activity, error));
            next();
        });
    }

    private void next() {
        if (again) {
            again = false;
            load();
        }
    }

    /* ------------------------------------------------------------------ helpers */

    protected String str(int id, Object... args) {
        return activity.getString(id, args);
    }

    protected String plural(int id, int count) {
        return activity.getResources().getQuantityString(id, count, count);
    }

    /** Draw the last answer again without asking the server (a choice on the page changed). */
    protected final void redraw() {
        if (last == null) return;
        int y = scroll.getScrollY();
        body.removeAllViews();
        render(last);
        scroll.post(() -> scroll.scrollTo(0, y));
    }

    /** From {@link #render}: after this redraw, show the end of the page (a conversation's newest). */
    protected void scrollToEnd() {
        toEnd = true;
    }

    /** Adds a view to the page with a top margin. */
    protected <V extends View> V add(V view, int topDp) {
        body.addView(view, Ui.top(activity, topDp));
        return view;
    }
}
