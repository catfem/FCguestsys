package org.frc8806.workshop.net;

import android.content.Context;
import android.net.Uri;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.nio.charset.StandardCharsets;

/**
 * The FCguestsys server's JSON API, one method per endpoint (see the API table in the main
 * README). Every call blocks: run it with {@link org.frc8806.workshop.Async}. Errors arrive as
 * {@link ApiException} (the server said no), {@link Http.UntrustedServer} (certificate) or
 * another {@link IOException} (cannot reach the server).
 */
public final class Api {
    /** The signed-in account. */
    public static final class Session {
        public final String username;
        public final String displayName;
        public final String role; // admin, mentor, viewer or student
        public final boolean mustChangePassword;
        /**
         * A student's own login: the student this phone is now linked to (student mode), else
         * null. Student mode is the phone's link, not an account session.
         */
        public final JSONObject student;

        Session(JSONObject json) {
            username = json.optString("username");
            displayName = Json.str(json, "display_name", username);
            role = json.optString("role", "viewer");
            mustChangePassword = json.optBoolean("must_change_password");
            student = json.optJSONObject("student");
        }

        /** Mentors and admins change things; viewers only look. */
        public boolean canEdit() {
            return "admin".equals(role) || "mentor".equals(role);
        }

        public boolean isAdmin() {
            return "admin".equals(role);
        }
    }

    private static final int TIMEOUT = 15000;
    private static final int SLOW = 120000; // uploads, exports
    private static Api instance;

    private final Context app;
    private volatile Session session;

    private Api(Context context) {
        app = context.getApplicationContext();
    }

    public static synchronized Api get(Context context) {
        if (instance == null) instance = new Api(context);
        return instance;
    }

    /** Forget the cached sign-in, e.g. after connecting to another server. */
    public void reset() {
        session = null;
    }

    /** The account signed in on this phone, as last seen; null before {@link #checkSession}. */
    public Session session() {
        return session;
    }

    public String base() {
        return Server.url(app);
    }

    /* ------------------------------------------------------------------- transport */

    private Http.Response call(String method, String path, byte[] body, String type, int timeout) throws IOException {
        String base = Server.url(app);
        if (base == null) throw new IOException("No server set up");
        Cookies cookies = Cookies.get(app);
        Http.Response response = Http.send(method, base + path, body, type, cookies.header(), Server.pin(app), timeout);
        cookies.store(response.header("Set-Cookie"));
        if (response.code >= 400) {
            ApiException error = ApiException.from(response);
            // A wrong password, or a student's phone, says nothing about the sign-in.
            if (error.signedOut() && !path.equals("/api/auth/login") && !path.startsWith("/api/student/")) {
                cookies.clearSession();
                session = null;
            }
            throw error;
        }
        if (response.code >= 300) throw new IOException("Unexpected redirect (" + response.code + ")");
        return response;
    }

    private JSONObject object(String method, String path, JSONObject body) throws IOException {
        byte[] data = body == null ? null : body.toString().getBytes(StandardCharsets.UTF_8);
        return parseObject(call(method, path, data, "application/json", TIMEOUT));
    }

    private JSONObject object(String path, Multipart form) throws IOException {
        return parseObject(call("POST", path, form.bytes(), form.contentType(), SLOW));
    }

    private JSONArray array(String path) throws IOException {
        Http.Response response = call("GET", path, null, null, TIMEOUT);
        try {
            return new JSONArray(response.text());
        } catch (JSONException e) {
            throw new IOException("Not a JSON list", e);
        }
    }

    private static JSONObject parseObject(Http.Response response) throws IOException {
        if (response.body.length == 0) return new JSONObject();
        try {
            return new JSONObject(response.text());
        } catch (JSONException e) {
            throw new IOException("Not a JSON object", e);
        }
    }

    private void delete(String path) throws IOException {
        call("DELETE", path, null, null, TIMEOUT);
    }

    private byte[] bytes(String path, int timeout) throws IOException {
        return call("GET", path, null, null, timeout).body;
    }

    /** "/path?a=1&b=2", leaving out empty values. */
    private static String query(String path, String... pairs) {
        Uri.Builder builder = new Uri.Builder().encodedPath(path);
        for (int i = 0; i + 1 < pairs.length; i += 2) {
            if (pairs[i + 1] != null && !pairs[i + 1].isEmpty()) builder.appendQueryParameter(pairs[i], pairs[i + 1]);
        }
        return builder.build().toString();
    }

    private static JSONObject json(Object... pairs) {
        JSONObject out = new JSONObject();
        try {
            for (int i = 0; i + 1 < pairs.length; i += 2) out.put((String) pairs[i], pairs[i + 1] == null ? JSONObject.NULL : pairs[i + 1]);
        } catch (JSONException e) {
            throw new IllegalArgumentException(e);
        }
        return out;
    }

    /* ---------------------------------------------------------------------- server */

    /** {"status": "ok", "version": ...}; also checks that this is an FCguestsys server. */
    public JSONObject health() throws IOException {
        return object("GET", "/api/health", null);
    }

    /* ------------------------------------------------------------------ signing in */

    /**
     * Sign in. {@code deviceName} is what the admin panel lists this phone as: a student's own
     * login links the phone to them (student mode, {@link Session#student}).
     */
    public Session login(String username, String password, String deviceName) throws IOException {
        return signedIn(object("POST", "/api/auth/login",
                json("username", username, "password", password, "device_name", deviceName)));
    }

    private Session signedIn(JSONObject info) {
        Session result = new Session(info);
        if (result.student != null) {
            Cookies.get(app).clearSession(); // student mode is the fc_student cookie
            session = null;
        } else {
            session = result;
        }
        return result;
    }

    /** Who is signed in, or null when nobody is. */
    public Session checkSession() throws IOException {
        if (!Cookies.get(app).has(Cookies.SESSION)) {
            session = null;
            return null;
        }
        JSONObject info = object("GET", "/api/auth/session", null);
        session = info.optBoolean("authenticated") ? new Session(info) : null;
        return session;
    }

    public void logout() throws IOException {
        try {
            object("POST", "/api/auth/logout", null);
        } finally {
            Cookies.get(app).clearSession();
            session = null;
        }
    }

    /**
     * Use a QR code from the admin panel on the server it names: {"mode": "account" | "student",
     * "session", "student"}. Nothing changes on this phone unless the server accepts the code;
     * then the phone uses that server, signed in as the account (account mode) or holding the
     * student's link (student mode).
     */
    public JSONObject link(String base, String pin, String code, String deviceName) throws IOException {
        byte[] body = json("code", code, "device_name", deviceName).toString().getBytes(StandardCharsets.UTF_8);
        Cookies cookies = Cookies.get(app);
        // Cookies only ever go to the server that set them.
        String header = base.equals(Server.url(app)) ? cookies.header() : null;
        Http.Response response = Http.send("POST", base + "/api/auth/link", body, "application/json", header, pin, TIMEOUT);
        if (response.code >= 400) throw ApiException.from(response);
        if (response.code >= 300) throw new IOException("Unexpected redirect (" + response.code + ")");
        JSONObject result = parseObject(response);
        Server.save(app, base, pin); // another server forgets the old sign-in and student
        cookies.store(response.header("Set-Cookie"));
        JSONObject info = result.optJSONObject("session");
        if ("account".equals(result.optString("mode")) && info != null) {
            cookies.clear(Cookies.STUDENT);
            session = new Session(info);
        } else {
            cookies.clearSession();
            session = null;
        }
        return result;
    }

    /** What to notify this account about: {"closing": {...} or null}. */
    public JSONObject alerts() throws IOException {
        return object("GET", "/api/auth/alerts", null);
    }

    /** Student mode: the student this phone is linked to. */
    public JSONObject studentMe() throws IOException {
        return object("GET", "/api/student/me", null);
    }

    /** Student mode: the conversation with the mentors ({"messages": [...]}, oldest first). */
    public JSONObject studentMessages() throws IOException {
        return object("GET", "/api/student/messages", null);
    }

    /** Student mode: write to the mentors. */
    public JSONObject studentSend(String body) throws IOException {
        return object("POST", "/api/student/messages", json("body", body));
    }

    /**
     * Student mode: the home page. {"me", "timezone", "workshop" (how many are in), "hours"
     * (today, week, season in seconds), "points", "next_classes", "announcements", "absences"}.
     */
    public JSONObject studentHome() throws IOException {
        return object("GET", "/api/student/home", null);
    }

    /** Student mode: this season's hours, with every week. */
    public JSONObject studentHours() throws IOException {
        return object("GET", "/api/student/hours", null);
    }

    /** Student mode: visits, newest first, a page at a time ({@code before}: the oldest start shown). */
    public JSONObject studentVisits(String before) throws IOException {
        return object("GET", query("/api/student/visits", "before", before), null);
    }

    /** Student mode: points by day and the mentors' awards. */
    public JSONObject studentPoints() throws IOException {
        return object("GET", "/api/student/points", null);
    }

    /** Student mode: a month (YYYY-MM) with hours, classes and the days they can't come. */
    public JSONObject studentCalendar(String month) throws IOException {
        return object("GET", query("/api/student/calendar", "month", month), null);
    }

    /** Student mode: their classes this season and the next four weeks, with attendance. */
    public JSONObject studentClasses() throws IOException {
        return object("GET", "/api/student/classes", null);
    }

    /** Student mode: announcements for them, newest first. */
    public JSONArray studentAnnouncements() throws IOException {
        return array("/api/student/announcements");
    }

    /** Student mode: "I can't come" on a day (YYYY-MM-DD), with an optional reason. */
    public JSONObject studentAddAbsence(String day, String reason) throws IOException {
        return object("POST", "/api/student/absences", json("day", day, "reason", reason));
    }

    public void studentRemoveAbsence(int id) throws IOException {
        delete("/api/student/absences/" + id);
    }

    /** Students' conversations with the mentors, the newest first (mentors and admins). */
    public JSONArray conversations() throws IOException {
        return array("/api/admin/messages");
    }

    /** One student's conversation; opening it marks their messages read. */
    public JSONObject thread(int personId) throws IOException {
        return object("GET", "/api/admin/people/" + personId + "/messages", null);
    }

    public JSONObject sendMessage(int personId, String body) throws IOException {
        return object("POST", "/api/admin/people/" + personId + "/messages", json("body", body));
    }

    /** Student mode: the student's own login, {"username", "must_change_password"} (username null: none yet). */
    public JSONObject studentLogin() throws IOException {
        return object("GET", "/api/student/login", null);
    }

    /** Student mode: make their own login, for the team website and for signing in on another phone. */
    public JSONObject studentMakeLogin(String username, String password) throws IOException {
        return object("POST", "/api/student/login", json("username", username, "password", password));
    }

    /**
     * Student mode: another username or password (null: keep it), confirmed by the current
     * password. A new password signs out the student's other phones that signed in with the old one.
     */
    public JSONObject studentChangeLogin(String current, String username, String newPassword) throws IOException {
        return object("PATCH", "/api/student/login",
                json("current_password", current, "username", username, "new_password", newPassword));
    }

    /** Student mode: unlink this phone. */
    public void studentUnlink() throws IOException {
        call("POST", "/api/student/unlink", null, null, TIMEOUT);
        Cookies.get(app).clear(Cookies.STUDENT);
    }

    /** A QR code that links a student's phone (mentors and admins). */
    public JSONObject studentLinkCode(int personId) throws IOException {
        return object("POST", "/api/admin/people/" + personId + "/link-code", null);
    }

    /** Whether a QR code this account showed was used: {"used", "expired", "device_name"}. */
    public JSONObject linkCodeStatus(int codeId) throws IOException {
        return object("GET", "/api/auth/link-code/" + codeId, null);
    }

    /** A sign-in code the admin panel showed: which computer asked ({"browser", "system", "local"}). */
    public JSONObject qrSignInLook(String code) throws IOException {
        return object("POST", "/api/auth/qr-signin/look", json("code", code));
    }

    /** Signs the admin panel that shows this code in as this app's account. */
    public void qrSignInApprove(String code) throws IOException {
        object("POST", "/api/auth/qr-signin/approve", json("code", code));
    }

    public JSONArray studentPhones(int personId) throws IOException {
        return array("/api/admin/people/" + personId + "/phones");
    }

    public void unlinkStudentPhone(int personId, int linkId) throws IOException {
        delete("/api/admin/people/" + personId + "/phones/" + linkId);
    }

    public Session changePassword(String current, String next) throws IOException {
        return changePassword(current, next, null);
    }

    /**
     * Choose your own password. A student who signed in with a temporary one then gets student
     * mode on this phone ({@code deviceName}, as for {@link #login}).
     */
    public Session changePassword(String current, String next, String deviceName) throws IOException {
        return signedIn(object("POST", "/api/auth/password",
                json("current_password", current, "new_password", next, "device_name", deviceName)));
    }

    /* -------------------------------------------------------------- the workshop */

    public JSONObject stats() throws IOException {
        return object("GET", "/api/admin/stats", null);
    }

    public JSONObject presence() throws IOException {
        return object("GET", "/api/admin/presence", null);
    }

    public JSONObject signOutEveryone() throws IOException {
        return object("POST", "/api/admin/maintenance/sign-out-everyone", null);
    }

    public JSONObject hours() throws IOException {
        return object("GET", "/api/admin/hours", null);
    }

    /** One page of the access log; direction "in"/"out", granted "true"/"false", or null. */
    public JSONObject events(int limit, int offset, String direction, String granted, String q, Integer personId) throws IOException {
        return object("GET", query("/api/admin/events", "limit", Integer.toString(limit), "offset", Integer.toString(offset),
                "direction", direction, "granted", granted, "q", q,
                "person_id", personId == null ? null : personId.toString()), null);
    }

    public JSONObject clearLog() throws IOException {
        return object("DELETE", "/api/admin/events", null);
    }

    /* ---------------------------------------------------------------------- people */

    /** type "user"/"guest", status "active"/"pending"/"disabled", inside "true"/"false", or null. */
    public JSONArray people(String q, String type, String status, String inside) throws IOException {
        return array(query("/api/admin/people", "q", q, "type", type, "status", status, "inside", inside));
    }

    public JSONObject person(int id) throws IOException {
        return object("GET", "/api/admin/people/" + id, null);
    }

    /** Only the fields in {@code changes} change. */
    public JSONObject updatePerson(int id, JSONObject changes) throws IOException {
        return object("PATCH", "/api/admin/people/" + id, changes);
    }

    public void deletePerson(int id) throws IOException {
        delete("/api/admin/people/" + id);
    }

    /** {@code form} holds the profile fields; photos are added here. */
    public JSONObject createPerson(Multipart form, java.util.List<byte[]> photos) throws IOException {
        for (int i = 0; i < photos.size(); i++) form.jpeg("images", photos.get(i), i + 1);
        return object("/api/admin/people", form);
    }

    /**
     * Photos that look like someone else on file are refused (409 face_registered) unless
     * {@code anyway}: the mentor has confirmed they are this person.
     */
    public JSONArray addSamples(int personId, java.util.List<byte[]> photos, boolean anyway) throws IOException {
        Multipart form = new Multipart();
        if (anyway) form.field("anyway", "true");
        for (int i = 0; i < photos.size(); i++) form.jpeg("images", photos.get(i), i + 1);
        Http.Response response = call("POST", "/api/admin/people/" + personId + "/samples", form.bytes(), form.contentType(), SLOW);
        try {
            return new JSONArray(response.text());
        } catch (JSONException e) {
            return new JSONArray();
        }
    }

    public void deleteSample(int sampleId) throws IOException {
        delete("/api/admin/samples/" + sampleId);
    }

    public byte[] sampleImage(int sampleId) throws IOException {
        return bytes("/api/admin/samples/" + sampleId + "/image", TIMEOUT);
    }

    /* ------------------------------------------------------- unregistered faces */

    public JSONArray captures() throws IOException {
        return array("/api/admin/captures");
    }

    public byte[] capturePhoto(int captureId) throws IOException {
        return bytes("/api/admin/captures/" + captureId + "/photo", TIMEOUT);
    }

    public JSONObject registerCapture(int captureId, Multipart form) throws IOException {
        return object("/api/admin/captures/" + captureId + "/register", form);
    }

    /** This saved face is someone already registered: add its photos to them ({@code anyway}: as in addSamples). */
    public JSONObject assignCapture(int captureId, int personId, boolean anyway) throws IOException {
        return object("POST", "/api/admin/captures/" + captureId + "/assign", json("person_id", personId, "anyway", anyway));
    }

    public void deleteCapture(int captureId) throws IOException {
        delete("/api/admin/captures/" + captureId);
    }

    /* ---------------------------------------------------------- calendar, points */

    /** month "YYYY-MM", or null for this month. */
    public JSONObject calendar(String month) throws IOException {
        return object("GET", query("/api/admin/calendar", "month", month), null);
    }

    public JSONObject calendarDay(String date) throws IOException {
        return object("GET", "/api/admin/calendar/" + date, null);
    }

    public JSONObject setTeamDay(String date, String title) throws IOException {
        return object("PUT", "/api/admin/calendar/" + date + "/team-day", json("title", title));
    }

    public JSONObject clearTeamDay(String date) throws IOException {
        return object("DELETE", "/api/admin/calendar/" + date + "/team-day", null);
    }

    /** period "week", "month" or "season". */
    public JSONObject points(String period) throws IOException {
        return object("GET", query("/api/admin/points", "period", period), null);
    }

    public JSONObject addAdjustment(int personId, int points, String reason) throws IOException {
        return object("POST", "/api/admin/points/adjustments", json("person_id", personId, "points", points, "reason", reason));
    }

    public void deleteAdjustment(int id) throws IOException {
        delete("/api/admin/points/adjustments/" + id);
    }

    /* ---------------------------------------------------------- accounts, system */

    public JSONArray accounts() throws IOException {
        return array("/api/admin/accounts");
    }

    /** Returns {"account": ..., "temporary_password": ...}. */
    public JSONObject createAccount(String username, String displayName, String role) throws IOException {
        return object("POST", "/api/admin/accounts", json("username", username, "display_name", displayName, "role", role));
    }

    public JSONObject updateAccount(int id, JSONObject changes) throws IOException {
        return object("PATCH", "/api/admin/accounts/" + id, changes);
    }

    public JSONObject resetPassword(int id) throws IOException {
        return object("POST", "/api/admin/accounts/" + id + "/reset-password", null);
    }

    public void deleteAccount(int id) throws IOException {
        delete("/api/admin/accounts/" + id);
    }

    public JSONArray kioskDevices() throws IOException {
        return array("/api/admin/kiosk-devices");
    }

    public void removeKioskDevice(int id) throws IOException {
        delete("/api/admin/kiosk-devices/" + id);
    }

    public JSONObject system() throws IOException {
        return object("GET", "/api/admin/system", null);
    }

    public JSONObject purgeExpiredGuests() throws IOException {
        return object("POST", "/api/admin/maintenance/purge-expired-guests", null);
    }

    public JSONObject reloadIndex() throws IOException {
        return object("POST", "/api/admin/maintenance/reload-index", null);
    }

    public JSONObject exports() throws IOException {
        return object("GET", "/api/admin/exports", null);
    }

    /** Everything as CSV files in one ZIP. */
    public Download exportAll() throws IOException {
        return download("/api/admin/export");
    }

    public Download exportFile(String name) throws IOException {
        return download("/api/admin/exports/" + Uri.encode(name));
    }

    /** A file from the server, with the name it suggests. */
    public static final class Download {
        public final String name;
        public final String type;
        public final byte[] data;

        Download(String name, String type, byte[] data) {
            this.name = name;
            this.type = type;
            this.data = data;
        }
    }

    private Download download(String path) throws IOException {
        Http.Response response = call("GET", path, null, null, SLOW);
        String name = path.substring(path.lastIndexOf('/') + 1);
        for (String disposition : response.header("Content-Disposition")) {
            int at = disposition.indexOf("filename=");
            if (at >= 0) name = disposition.substring(at + 9).replace("\"", "").split(";")[0].trim();
        }
        String type = response.contentType.split(";")[0].trim();
        return new Download(Uri.decode(name), type.isEmpty() ? "application/octet-stream" : type, response.body);
    }
}
