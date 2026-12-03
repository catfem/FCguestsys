package org.frc8806.workshop;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.PermissionRequest;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;
import android.window.OnBackInvokedDispatcher;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.security.cert.X509Certificate;

/**
 * The workshop's admin panel and kiosk from the FCguestsys server, in a web view with the
 * phone's camera, photo picker and Downloads folder wired in.
 */
public class MainActivity extends Activity {
    static final String EXTRA_TAB = "tab";
    static final String EXTRA_RELOAD = "reload";
    static final String TAB_PRESENCE = "presence";

    private static final int REQ_CAMERA = 1;
    private static final int REQ_FILES = 2;
    private static final int REQ_NOTIFICATIONS = 3;

    private enum Tab {
        OVERVIEW("/admin#/overview", R.string.tab_overview),
        PRESENCE("/admin#/presence", R.string.tab_presence),
        KIOSK("/", R.string.tab_kiosk);

        final String path;
        final int label;

        Tab(String path, int label) {
            this.path = path;
            this.label = label;
        }
    }

    /**
     * Downloads in the web pages are links to blob: URLs, which a web view cannot save. This hook
     * keeps each blob when its URL is made, and hands the file to the app when the link is
     * tapped or clicked by a script; same-origin file links (the daily data exports) are
     * fetched with the session cookie.
     */
    private static final String DOWNLOAD_HOOK = "(function () {"
            + "if (window.__fcApp) return; window.__fcApp = true;"
            + "var blobs = new Map(); var make = URL.createObjectURL.bind(URL);"
            + "URL.createObjectURL = function (obj) { var url = make(obj); if (obj instanceof Blob) blobs.set(url, obj); return url; };"
            + "function send(name, blob) { var reader = new FileReader();"
            + "  reader.onload = function () { FCguestsysApp.save(name, blob.type || 'application/octet-stream', String(reader.result).split(',')[1] || ''); };"
            + "  reader.onerror = function () { FCguestsysApp.failed(); }; reader.readAsDataURL(blob); }"
            + "function handle(a) {"
            + "  var name = a.getAttribute('download') || 'download'; var kept = blobs.get(a.href);"
            + "  if (kept) { send(name, kept); return true; }"
            + "  if (new URL(a.href, location.href).origin !== location.origin) return false;"
            + "  fetch(a.href, { credentials: 'same-origin' }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.blob(); })"
            + "    .then(function (b) { send(name, b); }).catch(function () { FCguestsysApp.failed(); });"
            + "  return true; }"
            // Someone tapping a download link...
            + "document.addEventListener('click', function (e) {"
            + "  var a = e.target && e.target.closest ? e.target.closest('a[download]') : null;"
            + "  if (a && a.href && handle(a)) e.preventDefault(); }, true);"
            // ...and scripts calling link.click() (also on links not in the page).
            + "var click = HTMLAnchorElement.prototype.click;"
            + "HTMLAnchorElement.prototype.click = function () {"
            + "  if (this.hasAttribute('download') && this.href && handle(this)) return;"
            + "  return click.call(this); };"
            + "})();";

    private WebView web;
    private ProgressBar progress;
    private LinearLayout offline;
    private TextView offlineText;
    private final TextView[] tabLabels = new TextView[Tab.values().length];
    private final View[] tabMarks = new View[Tab.values().length];
    private String base;
    private PermissionRequest pendingCamera;
    private ValueCallback<Uri[]> fileCallback;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        base = Server.url(this);
        if (base == null) {
            startActivity(new Intent(this, SetupActivity.class));
            finish();
            return;
        }
        setContentView(buildLayout());
        configureWebView();
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::goBack);
        }
        LateNightJob.schedule(this);
        askForNotifications();
        if (savedInstanceState == null || web.restoreState(savedInstanceState) == null) {
            open(TAB_PRESENCE.equals(getIntent().getStringExtra(EXTRA_TAB)) ? Tab.PRESENCE : Tab.OVERVIEW);
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if (intent.getBooleanExtra(EXTRA_RELOAD, false)) {
            base = Server.url(this); // connected to another server in Settings
            web.clearHistory();
            open(Tab.OVERVIEW);
        } else if (TAB_PRESENCE.equals(intent.getStringExtra(EXTRA_TAB))) {
            open(Tab.PRESENCE);
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        if (web != null) web.saveState(outState);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null) web.onResume();
    }

    @Override
    protected void onPause() {
        if (web != null) web.onPause();
        // The late-night check reads the admin session cookie; make sure it is on disk.
        CookieManager.getInstance().flush();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        if (web != null) web.destroy();
        super.onDestroy();
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        goBack();
    }

    private void goBack() {
        if (web != null && web.canGoBack()) web.goBack();
        else finish();
    }

    /* ------------------------------------------------------------------ layout */

    private View buildLayout() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Ui.BG);

        FrameLayout content = new FrameLayout(this);
        web = new WebView(this);
        web.setBackgroundColor(Ui.BG);
        content.addView(web, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setMax(100);
        progress.setProgressTintList(ColorStateList.valueOf(Ui.ACCENT));
        progress.setProgressBackgroundTintList(ColorStateList.valueOf(Ui.BG));
        content.addView(progress, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, Ui.dp(this, 3), Gravity.TOP));

        offline = new LinearLayout(this);
        offline.setOrientation(LinearLayout.VERTICAL);
        offline.setGravity(Gravity.CENTER_VERTICAL);
        int pad = Ui.dp(this, 32);
        offline.setPadding(pad, pad, pad, pad);
        offline.setBackgroundColor(Ui.BG);
        offline.setVisibility(View.GONE);
        offline.addView(Ui.eyebrow(this, getString(R.string.app_name)));
        TextView title = Ui.text(this, getString(R.string.offline_title), 28, Ui.FG, Ui.DISPLAY);
        offline.addView(title, margins(8));
        offlineText = Ui.text(this, "", 15, Ui.MUTED, null);
        offlineText.setLineSpacing(0, 1.3f);
        offline.addView(offlineText, margins(12));
        TextView retry = Ui.button(this, getString(R.string.retry), true);
        retry.setOnClickListener(view -> retry());
        LinearLayout.LayoutParams retryParams = margins(24);
        retryParams.width = LinearLayout.LayoutParams.WRAP_CONTENT;
        offline.addView(retry, retryParams);
        content.addView(offline, new FrameLayout.LayoutParams(FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT));

        root.addView(content, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1));
        root.addView(Ui.rule(this), new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 1));
        root.addView(buildTabBar(), new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT));
        Ui.padForSystemBars(root);
        return root;
    }

    private View buildTabBar() {
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        for (Tab tab : Tab.values()) {
            bar.addView(tabButton(getString(tab.label), tab.ordinal(), view -> open(tab)), new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        }
        bar.addView(tabButton(getString(R.string.tab_settings), -1,
                view -> startActivity(new Intent(this, SetupActivity.class))),
                new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        return bar;
    }

    private View tabButton(String label, int index, View.OnClickListener onClick) {
        LinearLayout cell = new LinearLayout(this);
        cell.setOrientation(LinearLayout.VERTICAL);
        cell.setClickable(true);
        cell.setFocusable(true);
        cell.setOnClickListener(onClick);
        View mark = new View(this);
        mark.setBackgroundColor(Ui.ACCENT);
        mark.setVisibility(View.INVISIBLE);
        cell.addView(mark, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, Ui.dp(this, 2)));
        TextView text = Ui.text(this, label, 13, Ui.MUTED, Ui.MEDIUM);
        text.setGravity(Gravity.CENTER);
        int padV = Ui.dp(this, 14);
        text.setPadding(0, padV, 0, padV);
        text.setSingleLine(true);
        cell.addView(text);
        if (index >= 0) {
            tabLabels[index] = text;
            tabMarks[index] = mark;
        }
        return cell;
    }

    private LinearLayout.LayoutParams margins(int topDp) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        params.topMargin = Ui.dp(this, topDp);
        return params;
    }

    private void select(Tab tab) {
        for (Tab each : Tab.values()) {
            boolean on = each == tab;
            tabLabels[each.ordinal()].setTextColor(on ? Ui.FG : Ui.MUTED);
            tabMarks[each.ordinal()].setVisibility(on ? View.VISIBLE : View.INVISIBLE);
        }
        // A phone or tablet used as the kiosk should not dim and lock.
        if (tab == Tab.KIOSK) getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        else getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
    }

    private void open(Tab tab) {
        select(tab);
        offline.setVisibility(View.GONE);
        web.loadUrl(base + tab.path);
    }

    private void retry() {
        offline.setVisibility(View.GONE);
        if (web.getUrl() != null) web.reload();
        else open(Tab.OVERVIEW);
    }

    private void showOffline(String message) {
        offlineText.setText(message);
        offline.setVisibility(View.VISIBLE);
        progress.setVisibility(View.GONE);
    }

    /** Highlight the tab for the page being shown (the admin panel changes pages by #hash). */
    private void syncTab(String url) {
        if (url == null || !Server.sameOrigin(this, url)) return;
        Uri uri = Uri.parse(url);
        String path = uri.getPath() == null ? "/" : uri.getPath();
        String fragment = uri.getFragment() == null ? "" : uri.getFragment();
        if (path.startsWith("/admin")) select(fragment.startsWith("/presence") ? Tab.PRESENCE : Tab.OVERVIEW);
        else if ("/".equals(path) || path.isEmpty()) select(Tab.KIOSK);
    }

    /* ---------------------------------------------------------------- web view */

    private void configureWebView() {
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setMediaPlaybackRequiresUserGesture(false); // the kiosk's camera preview
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setUserAgentString(settings.getUserAgentString() + " FCguestsysApp/1");
        CookieManager.getInstance().setAcceptCookie(true);
        web.addJavascriptInterface(new Bridge(), "FCguestsysApp");
        web.setWebViewClient(new Client());
        web.setWebChromeClient(new Chrome());
    }

    private final class Client extends WebViewClient {
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            Uri url = request.getUrl();
            if (Server.sameOrigin(MainActivity.this, url.toString())) return false;
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, url)); // other sites: the browser
            } catch (ActivityNotFoundException ignored) {
                // nothing can open it
            }
            return true;
        }

        @Override
        public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
            progress.setVisibility(View.VISIBLE);
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            progress.setVisibility(View.GONE);
            if (Server.sameOrigin(MainActivity.this, url)) view.evaluateJavascript(DOWNLOAD_HOOK, null);
            syncTab(url);
        }

        @Override
        public void doUpdateVisitedHistory(WebView view, String url, boolean isReload) {
            syncTab(url);
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            if (request.isForMainFrame()) showOffline(getString(R.string.offline_text, base));
        }

        @Override
        public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
            // Only the self-signed certificate the person trusted in Settings, only for our server.
            X509Certificate certificate = Server.certificate(error.getCertificate());
            String pin = Server.pin(MainActivity.this);
            if (certificate != null && pin != null && pin.equals(Server.fingerprint(certificate))
                    && Server.sameOrigin(MainActivity.this, error.getUrl())) {
                handler.proceed();
            } else {
                handler.cancel();
                showOffline(getString(R.string.cert_changed));
            }
        }
    }

    private final class Chrome extends WebChromeClient {
        @Override
        public void onProgressChanged(WebView view, int newProgress) {
            progress.setProgress(newProgress);
        }

        @Override
        public void onPermissionRequest(PermissionRequest request) {
            runOnUiThread(() -> handleCamera(request));
        }

        @Override
        public void onPermissionRequestCanceled(PermissionRequest request) {
            if (pendingCamera == request) pendingCamera = null;
        }

        @Override
        public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
            if (fileCallback != null) fileCallback.onReceiveValue(null);
            fileCallback = callback;
            Intent intent = params.createIntent();
            if (params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) {
                intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
            }
            try {
                startActivityForResult(intent, REQ_FILES);
                return true;
            } catch (ActivityNotFoundException e) {
                fileCallback = null;
                return false;
            }
        }
    }

    /* ------------------------------------------------------------- permissions */

    private void handleCamera(PermissionRequest request) {
        boolean wantsVideo = false;
        for (String resource : request.getResources()) {
            if (PermissionRequest.RESOURCE_VIDEO_CAPTURE.equals(resource)) wantsVideo = true;
        }
        if (!wantsVideo || !Server.sameOrigin(this, request.getOrigin().toString())) {
            request.deny();
            return;
        }
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
            request.grant(new String[] {PermissionRequest.RESOURCE_VIDEO_CAPTURE});
        } else {
            pendingCamera = request;
            requestPermissions(new String[] {Manifest.permission.CAMERA}, REQ_CAMERA);
        }
    }

    private void askForNotifications() {
        if (Build.VERSION.SDK_INT < 33 || !Server.alerts(this)) return;
        if (checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return;
        if (Server.firstNotificationAsk(this)) {
            requestPermissions(new String[] {Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFICATIONS);
        }
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        if (requestCode != REQ_CAMERA || pendingCamera == null) return;
        boolean granted = results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED;
        if (granted) {
            pendingCamera.grant(new String[] {PermissionRequest.RESOURCE_VIDEO_CAPTURE});
        } else {
            pendingCamera.deny();
            Toast.makeText(this, R.string.camera_denied, Toast.LENGTH_LONG).show();
        }
        pendingCamera = null;
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQ_FILES || fileCallback == null) return;
        Uri[] uris = null;
        if (resultCode == RESULT_OK && data != null) {
            ClipData clip = data.getClipData();
            if (clip != null) {
                uris = new Uri[clip.getItemCount()];
                for (int i = 0; i < uris.length; i++) uris[i] = clip.getItemAt(i).getUri();
            } else if (data.getData() != null) {
                uris = new Uri[] {data.getData()};
            }
        }
        fileCallback.onReceiveValue(uris);
        fileCallback = null;
    }

    /* --------------------------------------------------------------- downloads */

    /** Called from the page (see DOWNLOAD_HOOK) to put a CSV or the data export in Downloads. */
    private final class Bridge {
        @JavascriptInterface
        public void save(String name, String mime, String base64) {
            String fileName = safeName(name);
            boolean saved;
            try {
                saved = writeDownload(fileName, mime, Base64.decode(base64, Base64.DEFAULT));
            } catch (Exception e) {
                saved = false;
            }
            boolean ok = saved;
            runOnUiThread(() -> Toast.makeText(MainActivity.this,
                    ok ? getString(R.string.saved_file, fileName) : getString(R.string.save_failed),
                    Toast.LENGTH_LONG).show());
        }

        @JavascriptInterface
        public void failed() {
            runOnUiThread(() -> Toast.makeText(MainActivity.this, R.string.save_failed, Toast.LENGTH_LONG).show());
        }
    }

    private static String safeName(String name) {
        String cleaned = name == null ? "" : name.replaceAll("[\\\\/:*?\"<>|]", "_").trim();
        return cleaned.isEmpty() ? "download" : cleaned;
    }

    private boolean writeDownload(String name, String mime, byte[] data) throws Exception {
        if (Build.VERSION.SDK_INT >= 29) {
            ContentResolver resolver = getContentResolver();
            ContentValues values = new ContentValues();
            values.put(MediaStore.Downloads.DISPLAY_NAME, name);
            values.put(MediaStore.Downloads.MIME_TYPE, mime);
            values.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
            values.put(MediaStore.Downloads.IS_PENDING, 1);
            Uri uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values);
            if (uri == null) return false;
            try (OutputStream out = resolver.openOutputStream(uri)) {
                if (out == null) return false;
                out.write(data);
            }
            values.clear();
            values.put(MediaStore.Downloads.IS_PENDING, 0);
            resolver.update(uri, values, null, null);
            return true;
        }
        // Android 8-9: the app's own Downloads folder (no storage permission needed).
        File folder = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
        if (folder == null) return false;
        try (FileOutputStream out = new FileOutputStream(new File(folder, name))) {
            out.write(data);
        }
        return true;
    }
}
