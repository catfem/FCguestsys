package org.frc8806.workshop;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.content.pm.SigningInfo;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;

import org.frc8806.workshop.ui.Ui;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Keeps the app up to date from the team's GitHub releases ({@link BuildConfig#UPDATE_REPO}):
 * asks GitHub for the latest release, downloads its APK, checks it (checksum, package, signing
 * key, version) and hands it to Android's installer.
 *
 * <p>Android 12 and later let an app install its own updates without asking anyone, so phones
 * update by themselves: {@link UpdateJob} checks every 6 hours and installs while the app is not
 * on screen. On Android 8 to 11 (or when the phone's settings forbid it) Android asks the person
 * to tap Update, so a notification, and the app when it is next opened, offer the update.
 * Settings shows the version and has Check for updates and Install.
 */
public final class Updater {
    /** The file the release workflow attaches to each release. */
    static final String APK = "8806-workshop.apk";
    /** GitHub's API (a test points this at a fake one). */
    static String api = "https://api.github.com";
    /** After the app leaves the screen, wait this long before installing (a quick switch away is not leaving). */
    static final long AFTER_LEAVING_MS = 60 * 1000L;
    /** The app was on screen when the update was ready: look again after this long. */
    static final long WHILE_IN_USE_MS = 10 * 60 * 1000L;

    private static final long MAX_SIZE = 64L * 1024 * 1024;
    private static final String PREFS = "updates";
    private static final String KEY_AUTO = "auto";
    private static final String KEY_CHECKED_AT = "checked_at";
    private static final String KEY_VERSION = "version"; // the latest release, while it is newer than this app
    private static final String KEY_URL = "url";
    private static final String KEY_SIZE = "size";
    private static final String KEY_SHA256 = "sha256";
    private static final String KEY_OTHER_KEY = "other_key"; // a version signed with another key: it cannot install over this app
    private static final String KEY_INSTALLING = "installing"; // the version handed to Android's installer
    private static final String KEY_TAP = "tap"; // a downloaded version that waits for the person to tap Update
    private static final String KEY_ERROR = "error"; // why Android did not install it, for Settings
    private static final String CHANNEL = "updates";
    private static final int NOTIFICATION_ID = 3;

    public enum Step { IDLE, CHECKING, DOWNLOADING, INSTALLING }

    /** The latest release. */
    public static final class Release {
        public final String version;
        final String url;
        final long size; // -1 when GitHub did not say
        final String sha256; // lowercase hex, or "" when GitHub did not say

        Release(String version, String url, long size, String sha256) {
            this.version = version;
            this.url = url;
            this.size = size;
            this.sha256 = sha256;
        }
    }

    /** An update that cannot be used; {@code reason} is a string resource that says why. */
    public static final class Failure extends IOException {
        private static final long serialVersionUID = 1L;
        public final int reason;

        Failure(int reason, String detail) {
            super(detail);
            this.reason = reason;
        }
    }

    private static final Object LOCK = new Object();
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final List<Runnable> LISTENERS = new CopyOnWriteArrayList<>();
    private static volatile Step step = Step.IDLE;
    private static volatile String working = ""; // the version being downloaded or installed
    private static volatile int percent;
    private static volatile int started; // the app's screens that are showing
    private static boolean offered; // the update that waits for a tap was offered since the app started

    private Updater() {}

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    /* ---------------------------------------------------------------- the state */

    /** Whether this build updates itself at all (a build without UPDATE_REPO does not). */
    public static boolean enabled() {
        return !BuildConfig.UPDATE_REPO.isEmpty();
    }

    /** Install updates by themselves (on by default). */
    public static boolean automatic(Context context) {
        return prefs(context).getBoolean(KEY_AUTO, true);
    }

    public static void setAutomatic(Context context, boolean on) {
        prefs(context).edit().putBoolean(KEY_AUTO, on).apply();
        UpdateJob.schedule(context);
    }

    /** When GitHub was last asked (0: never). */
    public static long checkedAt(Context context) {
        return prefs(context).getLong(KEY_CHECKED_AT, 0);
    }

    public static String installedVersion(Context context) {
        try {
            String name = context.getPackageManager().getPackageInfo(context.getPackageName(), 0).versionName;
            return name == null ? "0" : name;
        } catch (PackageManager.NameNotFoundException e) {
            return "0";
        }
    }

    /** The latest release when it is newer than this app, as last seen; else null. */
    public static Release available(Context context) {
        SharedPreferences prefs = prefs(context);
        String version = prefs.getString(KEY_VERSION, null);
        if (version == null || !newer(version, installedVersion(context))) return null;
        return new Release(version, prefs.getString(KEY_URL, ""), prefs.getLong(KEY_SIZE, -1), prefs.getString(KEY_SHA256, ""));
    }

    /** This version is signed with another key than this app, so Android will not install it over it. */
    public static boolean otherKey(Context context, String version) {
        return version.equals(prefs(context).getString(KEY_OTHER_KEY, null));
    }

    /** Why Android did not install the last update (null: nothing to say). */
    public static String installError(Context context) {
        return prefs(context).getString(KEY_ERROR, null);
    }

    public static Step step() {
        return step;
    }

    public static String working() {
        return working;
    }

    public static int percent() {
        return percent;
    }

    /** Called on the main thread whenever the state changes. */
    public static void listen(Runnable listener) {
        LISTENERS.add(listener);
    }

    public static void unlisten(Runnable listener) {
        LISTENERS.remove(listener);
    }

    private static void set(Step next, String version, int done) {
        step = next;
        working = version;
        percent = done;
        changed();
    }

    private static void changed() {
        MAIN.post(() -> {
            for (Runnable listener : LISTENERS) listener.run();
        });
    }

    /** The release page, where someone can download the app by hand. */
    public static String releasePage() {
        return "https://github.com/" + BuildConfig.UPDATE_REPO + "/releases/latest";
    }

    /* ---------------------------------------------------- whether the app is used */

    /** A screen of the app came to the front (BaseActivity.onStart). */
    static void screenStarted(Context context) {
        started++;
        if (prefs(context).getString(KEY_TAP, null) == null) cancelNotification(context); // "Updated to ..." was seen
    }

    /** A screen left (BaseActivity.onStop): when it was the last one, an update can go in now. */
    static void screenStopped(Context context) {
        started = Math.max(0, started - 1);
        if (started == 0 && automatic(context) && downloaded(context) != null) UpdateJob.soon(context, AFTER_LEAVING_MS);
    }

    static boolean inUse() {
        return started > 0;
    }

    /* ------------------------------------------------------------------- checking */

    /** Asks GitHub for the latest release; returns it when it is newer than this app, else null. */
    static Release check(Context context) throws IOException {
        if (!enabled()) return null;
        HttpURLConnection connection = open(api + "/repos/" + BuildConfig.UPDATE_REPO + "/releases/latest");
        connection.setRequestProperty("Accept", "application/vnd.github+json");
        try {
            int code = connection.getResponseCode();
            // GitHub allows a phone 60 questions an hour (per address, so a school network shares them).
            if (code == 403 || code == 429) throw new Failure(R.string.update_err_busy, "GitHub answered " + code);
            if (code != 200 && code != 404) throw new IOException("GitHub answered " + code); // 404: no release yet
            Release release = code == 200 ? release(new JSONObject(text(connection.getInputStream()))) : null;
            SharedPreferences.Editor edit = prefs(context).edit().putLong(KEY_CHECKED_AT, System.currentTimeMillis()).remove(KEY_ERROR);
            if (release != null && newer(release.version, installedVersion(context))) {
                edit.putString(KEY_VERSION, release.version).putString(KEY_URL, release.url)
                        .putLong(KEY_SIZE, release.size).putString(KEY_SHA256, release.sha256);
            } else {
                release = null;
                edit.remove(KEY_VERSION).remove(KEY_URL).remove(KEY_SIZE).remove(KEY_SHA256).remove(KEY_TAP);
                deleteDownloads(context, null);
            }
            edit.apply();
            changed();
            return release;
        } catch (JSONException e) {
            throw new IOException("Not a release", e);
        } finally {
            connection.disconnect();
        }
    }

    /** The release's version and APK, from GitHub's answer; null when it has none. */
    static Release release(JSONObject latest) {
        String version = version(latest.optString("tag_name"));
        JSONArray assets = latest.optJSONArray("assets");
        if (version == null || assets == null) return null;
        for (int i = 0; i < assets.length(); i++) {
            JSONObject asset = assets.optJSONObject(i);
            if (asset == null || !APK.equals(asset.optString("name"))) continue;
            String url = asset.optString("browser_download_url", "");
            if (url.isEmpty()) return null;
            String digest = asset.optString("digest", "");
            String sha256 = digest.startsWith("sha256:") ? digest.substring(7).toLowerCase(Locale.ROOT) : "";
            return new Release(version, url, asset.optLong("size", -1), sha256);
        }
        return null;
    }

    private static final Pattern TAG = Pattern.compile("^v?(\\d{1,9}(\\.\\d{1,9}){0,3})$");

    /** "v2.2.30" is version 2.2.30; null when the tag is not a version. */
    static String version(String tag) {
        Matcher matcher = TAG.matcher(tag == null ? "" : tag.trim());
        return matcher.matches() ? matcher.group(1) : null;
    }

    /** Whether version {@code a} is newer than {@code b}, part by part (2.2.30 is newer than 2.2.4). */
    static boolean newer(String a, String b) {
        long[] x = parts(a);
        long[] y = parts(b);
        for (int i = 0; i < Math.max(x.length, y.length); i++) {
            long p = i < x.length ? x[i] : 0;
            long q = i < y.length ? y[i] : 0;
            if (p != q) return p > q;
        }
        return false;
    }

    private static long[] parts(String version) {
        String[] pieces = (version == null ? "" : version).split("[.-]");
        long[] parts = new long[pieces.length];
        for (int i = 0; i < pieces.length; i++) {
            Matcher digits = Pattern.compile("^\\d{1,9}").matcher(pieces[i]);
            parts[i] = digits.find() ? Long.parseLong(digits.group()) : 0;
        }
        return parts;
    }

    /* ---------------------------------------------------------------- downloading */

    private static File folder(Context context) {
        File folder = new File(context.getCacheDir(), "update");
        //noinspection ResultOfMethodCallIgnored
        folder.mkdirs();
        return folder;
    }

    private static File file(Context context, String version) {
        return new File(folder(context), "8806-workshop-" + version + ".apk");
    }

    /** The available update's file, when it is downloaded already; else null. */
    static File downloaded(Context context) {
        Release release = available(context);
        if (release == null) return null;
        File apk = file(context, release.version);
        return apk.isFile() ? apk : null;
    }

    private static void deleteDownloads(Context context, File keep) {
        File[] files = folder(context).listFiles();
        if (files == null) return;
        for (File file : files) {
            //noinspection ResultOfMethodCallIgnored
            if (!file.equals(keep)) file.delete();
        }
    }

    /** Downloads the release's APK (once: a second call uses the file) and checks it. */
    static File download(Context context, Release release) throws IOException {
        File apk = file(context, release.version);
        if (apk.isFile() && (release.size < 0 || apk.length() == release.size)
                && (release.sha256.isEmpty() || release.sha256.equals(sha256(apk)))) {
            verify(context, apk, release);
            return apk;
        }
        deleteDownloads(context, null);
        set(Step.DOWNLOADING, release.version, 0);
        File part = new File(folder(context), "download.part");
        HttpURLConnection connection = open(release.url);
        connection.setInstanceFollowRedirects(true); // GitHub sends the file from another host
        try {
            int code = connection.getResponseCode();
            if (code != 200) throw new IOException("The download answered " + code);
            long total = release.size > 0 ? release.size : connection.getContentLengthLong();
            MessageDigest digest = sha256();
            long done = 0;
            try (InputStream in = connection.getInputStream(); OutputStream out = new FileOutputStream(part)) {
                byte[] buffer = new byte[65536];
                int n;
                while ((n = in.read(buffer)) > 0) {
                    done += n;
                    if (done > MAX_SIZE || (release.size > 0 && done > release.size)) {
                        throw new Failure(R.string.update_err_download, "Larger than the release says");
                    }
                    out.write(buffer, 0, n);
                    digest.update(buffer, 0, n);
                    int now = total > 0 ? (int) Math.min(100, done * 100 / total) : 0;
                    if (now != percent) set(Step.DOWNLOADING, release.version, now);
                }
            }
            if (release.size > 0 && done != release.size) throw new Failure(R.string.update_err_download, "Cut off at " + done);
            if (!release.sha256.isEmpty() && !release.sha256.equals(hex(digest.digest()))) {
                throw new Failure(R.string.update_err_download, "Checksum does not match");
            }
            if (!part.renameTo(apk)) throw new IOException("Could not save the download");
        } finally {
            connection.disconnect();
            //noinspection ResultOfMethodCallIgnored
            part.delete();
        }
        verify(context, apk, release);
        return apk;
    }

    /**
     * The file must be this app, newer than it, and signed with the same key: Android would refuse
     * it anyway, but after the person tapped Update, and with a less useful message.
     */
    static void verify(Context context, File apk, Release release) throws Failure {
        PackageManager manager = context.getPackageManager();
        int flags = Build.VERSION.SDK_INT >= 28 ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
        PackageInfo theirs = manager.getPackageArchiveInfo(apk.getPath(), flags);
        PackageInfo ours;
        try {
            ours = manager.getPackageInfo(context.getPackageName(), flags);
        } catch (PackageManager.NameNotFoundException e) {
            throw new IllegalStateException(e);
        }
        if (theirs == null || !context.getPackageName().equals(theirs.packageName)) {
            throw refuse(apk, R.string.update_err_broken, "Not this app");
        }
        if (theirs.getLongVersionCode() <= ours.getLongVersionCode()) {
            throw refuse(apk, R.string.update_err_older, "Version code " + theirs.getLongVersionCode());
        }
        Set<String> theirKeys = keys(theirs, true);
        Set<String> ourKeys = keys(ours, false);
        if (!theirKeys.isEmpty() && !ourKeys.isEmpty() && !theirKeys.containsAll(ourKeys)) {
            prefs(context).edit().putString(KEY_OTHER_KEY, release.version).apply();
            throw refuse(apk, R.string.update_err_other_key, "Signed with another key");
        }
    }

    private static Failure refuse(File apk, int reason, String detail) {
        //noinspection ResultOfMethodCallIgnored
        apk.delete();
        return new Failure(reason, detail);
    }

    /** SHA-256 of the signing certificates; for the new file, also the keys it was rotated from. */
    private static Set<String> keys(PackageInfo info, boolean withHistory) {
        Signature[] signatures;
        if (Build.VERSION.SDK_INT >= 28) {
            SigningInfo signing = info.signingInfo;
            if (signing == null) return Collections.emptySet();
            signatures = withHistory && !signing.hasMultipleSigners() ? signing.getSigningCertificateHistory() : signing.getApkContentsSigners();
        } else {
            signatures = info.signatures;
        }
        Set<String> keys = new HashSet<>();
        if (signatures != null) {
            for (Signature signature : signatures) keys.add(hex(sha256().digest(signature.toByteArray())));
        }
        return keys;
    }

    /* ------------------------------------------------------------------ installing */

    /** Hands the file to Android's installer; its answer comes to {@link UpdateReceiver}. */
    static void install(Context context, File apk, String version, boolean byPerson) throws IOException {
        PackageInstaller installer = context.getPackageManager().getPackageInstaller();
        // A try that never finished (nobody tapped, or the phone restarted) is dropped.
        for (PackageInstaller.SessionInfo old : installer.getMySessions()) {
            try {
                installer.abandonSession(old.getSessionId());
            } catch (RuntimeException ignored) {
                // already gone
            }
        }
        PackageInstaller.SessionParams params = new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        params.setAppPackageName(context.getPackageName());
        params.setSize(apk.length());
        // Android 12+: an app's update of itself needs no tap (UPDATE_PACKAGES_WITHOUT_USER_ACTION).
        if (Build.VERSION.SDK_INT >= 31) params.setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED);
        set(Step.INSTALLING, version, 100);
        int id = installer.createSession(params);
        PackageInstaller.Session session = installer.openSession(id);
        try {
            try (InputStream in = new FileInputStream(apk); OutputStream out = session.openWrite(APK, 0, apk.length())) {
                byte[] buffer = new byte[65536];
                int n;
                while ((n = in.read(buffer)) > 0) out.write(buffer, 0, n);
                session.fsync(out);
            }
            // Saved at once: Android closes the app to replace it, perhaps before apply() would.
            prefs(context).edit().putString(KEY_INSTALLING, version).remove(KEY_TAP).remove(KEY_ERROR).commit();
            Intent answer = new Intent(context, UpdateReceiver.class).setAction(UpdateReceiver.ACTION_ANSWER)
                    .putExtra(UpdateReceiver.EXTRA_VERSION, version);
            int mutable = Build.VERSION.SDK_INT >= 31 ? PendingIntent.FLAG_MUTABLE : 0; // Android adds the answer to it
            PendingIntent pending = PendingIntent.getBroadcast(context, id, answer, PendingIntent.FLAG_UPDATE_CURRENT | mutable);
            session.commit(pending.getIntentSender());
        } catch (IOException | RuntimeException e) {
            session.abandon();
            set(Step.IDLE, "", 0);
            throw e;
        } finally {
            session.close();
        }
        if (!byPerson) cancelNotification(context);
    }

    /** Android's answer to {@link #install}. */
    static void answered(Context context, Intent intent) {
        if (!intent.hasExtra(PackageInstaller.EXTRA_STATUS)) return; // not an answer
        int status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE);
        String version = intent.getStringExtra(UpdateReceiver.EXTRA_VERSION);
        if (status == PackageInstaller.STATUS_SUCCESS) {
            replaced(context); // usually Android has done this already, as it restarted the app
            return;
        }
        if (status == PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Intent confirm = intent.getParcelableExtra(Intent.EXTRA_INTENT);
            if (inUse() && confirm != null) {
                // Android's "Update this app?" over the app; its answer comes here again.
                context.startActivity(confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                return;
            }
            // Nobody is looking: the update waits for a tap (a notification, and the app when opened).
            try {
                context.getPackageManager().getPackageInstaller().abandonSession(intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1));
            } catch (RuntimeException ignored) {
                // already gone
            }
            prefs(context).edit().remove(KEY_INSTALLING).putString(KEY_TAP, version).apply();
            set(Step.IDLE, "", 0);
            Intent open = new Intent(context, SetupActivity.class).putExtra(SetupActivity.EXTRA_FROM_APP, true)
                    .putExtra(SetupActivity.EXTRA_INSTALL, true).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            notify(context, context.getString(R.string.notify_update_ready, version), context.getString(R.string.notify_update_ready_text), open);
            return;
        }
        String detail = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE);
        String why = status == PackageInstaller.STATUS_FAILURE_ABORTED ? context.getString(R.string.update_err_cancelled)
                : status == PackageInstaller.STATUS_FAILURE_STORAGE ? context.getString(R.string.update_err_space)
                : context.getString(R.string.update_err_android, detail == null ? Integer.toString(status) : detail);
        prefs(context).edit().remove(KEY_INSTALLING).putString(KEY_ERROR, why).apply();
        set(Step.IDLE, "", 0);
    }

    /** This app was replaced by a new version (Android's MY_PACKAGE_REPLACED, in the new version). */
    static void replaced(Context context) {
        SharedPreferences prefs = prefs(context);
        String installing = prefs.getString(KEY_INSTALLING, null);
        String now = installedVersion(context);
        SharedPreferences.Editor edit = prefs.edit().remove(KEY_INSTALLING).remove(KEY_TAP).remove(KEY_ERROR);
        String latest = prefs.getString(KEY_VERSION, null);
        if (latest != null && !newer(latest, now)) edit.remove(KEY_VERSION).remove(KEY_URL).remove(KEY_SIZE).remove(KEY_SHA256);
        edit.apply();
        deleteDownloads(context, null);
        set(Step.IDLE, "", 0);
        LateNightJob.schedule(context);
        UpdateJob.schedule(context);
        if (installing != null && installing.equals(now)) {
            Intent open = new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            notify(context, context.getString(R.string.notify_updated, now), context.getString(R.string.notify_updated_text), open);
        }
    }

    /* --------------------------------------------------------------- the three ways */

    /** UpdateJob, in the background: check, download, and install while nobody uses the app. */
    static void inBackground(Context context) {
        if (!automatic(context)) return;
        synchronized (LOCK) {
            try {
                Release release = check(context);
                if (release == null || otherKey(context, release.version)) return;
                // Already offered for a tap: the person decides when (Android 8 to 11).
                if (release.version.equals(prefs(context).getString(KEY_TAP, null)) && downloaded(context) != null) return;
                File apk = download(context, release);
                if (inUse()) {
                    UpdateJob.soon(context, WHILE_IN_USE_MS); // not under someone's fingers
                    return;
                }
                install(context, apk, release.version, false);
            } catch (Exception ignored) {
                // Offline, GitHub busy, or a broken download: next time.
            } finally {
                if (step != Step.INSTALLING) set(Step.IDLE, "", 0);
            }
        }
    }

    /** Check for updates (Settings): the latest release when it is newer, else null. */
    static Release checkNow(Context context) throws IOException {
        synchronized (LOCK) {
            set(Step.CHECKING, "", 0);
            try {
                return check(context);
            } finally {
                set(Step.IDLE, "", 0);
            }
        }
    }

    /** Install (Settings, the offer, the notification): download if need be, then install now. */
    static void installNow(Context context) throws IOException {
        synchronized (LOCK) {
            try {
                Release release = available(context);
                if (release == null) release = check(context);
                if (release == null) return; // up to date after all
                install(context, download(context, release), release.version, true);
            } catch (IOException | RuntimeException e) {
                set(Step.IDLE, "", 0);
                throw e;
            }
        }
    }

    /**
     * When an update waits for a tap (Android 8 to 11), the app offers it once each time it starts.
     * Settings does not: it shows the update itself.
     */
    static void offer(BaseActivity activity) {
        String version = prefs(activity).getString(KEY_TAP, null);
        if (offered || version == null || activity instanceof SetupActivity || downloaded(activity) == null) return;
        offered = true;
        activity.dialog().setTitle(activity.getString(R.string.update_offer_title, version))
                .setMessage(R.string.update_offer_text)
                .setPositiveButton(R.string.update_offer_install, (d, w) -> installFrom(activity))
                .setNegativeButton(R.string.update_later, null)
                .show();
    }

    /** installNow from a screen: what goes wrong is shown as a message. */
    static void installFrom(BaseActivity activity) {
        Context context = activity.getApplicationContext();
        Async.run(activity, () -> {
            installNow(context);
            return true;
        }, done -> {}, error -> activity.toast(activity.getString(R.string.update_failed, describe(activity, error))));
    }

    /** What went wrong, for people. */
    static String describe(Context context, Exception error) {
        if (error instanceof Failure) return context.getString(((Failure) error).reason);
        if (error instanceof IOException) return context.getString(R.string.update_err_offline);
        return String.valueOf(error.getMessage());
    }

    /* --------------------------------------------------------------------- helpers */

    private static void notify(Context context, String title, String text, Intent open) {
        NotificationManager notifications = context.getSystemService(NotificationManager.class);
        if (notifications == null || !notifications.areNotificationsEnabled()) return;
        NotificationChannel channel = new NotificationChannel(
                CHANNEL, context.getString(R.string.channel_updates_name), NotificationManager.IMPORTANCE_LOW);
        channel.setDescription(context.getString(R.string.channel_updates_text));
        notifications.createNotificationChannel(channel);
        PendingIntent tap = PendingIntent.getActivity(
                context, NOTIFICATION_ID, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
        Notification notification = new Notification.Builder(context, CHANNEL)
                .setSmallIcon(R.drawable.ic_notification)
                .setColor(Ui.ACCENT)
                .setContentTitle(title)
                .setContentText(text)
                .setCategory(Notification.CATEGORY_STATUS)
                .setContentIntent(tap)
                .setAutoCancel(true)
                .build();
        notifications.notify(NOTIFICATION_ID, notification);
    }

    private static void cancelNotification(Context context) {
        NotificationManager notifications = context.getSystemService(NotificationManager.class);
        if (notifications != null) notifications.cancel(NOTIFICATION_ID);
    }

    private static HttpURLConnection open(String url) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        connection.setConnectTimeout(15000);
        connection.setReadTimeout(30000);
        connection.setUseCaches(false);
        connection.setRequestProperty("User-Agent", "8806-workshop-app");
        return connection;
    }

    private static String text(InputStream stream) throws IOException {
        try (InputStream in = stream; ByteArrayOutputStream out = new ByteArrayOutputStream()) {
            byte[] buffer = new byte[16384];
            int n;
            while ((n = in.read(buffer)) > 0) {
                out.write(buffer, 0, n);
                if (out.size() > 4 * 1024 * 1024) throw new IOException("Answer too large");
            }
            return new String(out.toByteArray(), StandardCharsets.UTF_8);
        }
    }

    private static MessageDigest sha256() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    private static String sha256(File file) throws IOException {
        MessageDigest digest = sha256();
        try (InputStream in = new FileInputStream(file)) {
            byte[] buffer = new byte[65536];
            int n;
            while ((n = in.read(buffer)) > 0) digest.update(buffer, 0, n);
        }
        return hex(digest.digest());
    }

    private static String hex(byte[] bytes) {
        StringBuilder out = new StringBuilder(bytes.length * 2);
        for (byte b : bytes) out.append(String.format(Locale.ROOT, "%02x", b));
        return out.toString();
    }
}
