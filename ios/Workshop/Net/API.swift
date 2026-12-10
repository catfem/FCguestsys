import Foundation

extension Notification.Name {
    /// A call found the sign-in gone (401): the app shows the sign-in screen.
    static let signedOut = Notification.Name("org.frc8806.workshop.signedOut")
    /// A student's phone found its link gone (a mentor unlinked it, or the student was deleted).
    static let studentGone = Notification.Name("org.frc8806.workshop.studentGone")
}

/// The signed-in account.
struct Session: Equatable, Sendable {
    let username: String
    let displayName: String
    let role: String // admin, mentor, viewer or student (only while choosing a password)
    let mustChangePassword: Bool

    init(_ json: JSON) {
        username = json["username"].text
        displayName = json["display_name"].text(username)
        role = json["role"].text("viewer")
        mustChangePassword = json["must_change_password"].bool
    }

    var name: String { displayName.isEmpty ? username : displayName }
    /// Mentors and admins change things; viewers only look.
    var canEdit: Bool { role == "admin" || role == "mentor" }
    var isAdmin: Bool { role == "admin" }
}

/// What signing in gave: the account's session or, for a student's own login, the student this
/// phone is now linked to (student mode is the phone's link, not an account session).
enum SignIn: Sendable {
    case account(Session)
    case student(JSON)
}

/// A file from the server, with the name it suggests.
struct Download: Sendable {
    let name: String
    let type: String
    let data: Data
}

/// The FCguestsys server's JSON API, one method per endpoint (see the API table in the README).
/// Errors arrive as APIError (the server said no), HTTP.UntrustedServer (certificate) or a
/// URLError (cannot reach the server).
final class API: @unchecked Sendable {
    static let shared = API()

    private static let timeout: TimeInterval = 15
    private static let slow: TimeInterval = 120 // uploads, exports

    private let lock = NSLock()
    private var current: Session?

    /// The account signed in on this phone, as last seen.
    var session: Session? {
        lock.lock()
        defer { lock.unlock() }
        return current
    }

    private func setSession(_ session: Session?) {
        lock.lock()
        current = session
        lock.unlock()
    }

    /// Forget the cached sign-in, e.g. after connecting to another server.
    func reset() { setSession(nil) }

    var base: String { Store.url ?? "" }

    // MARK: - transport

    @discardableResult
    private func call(_ method: String, _ path: String, body: Data? = nil, type: String? = nil,
                      timeout: TimeInterval = API.timeout) async throws -> HTTP.Response {
        guard let base = Store.url else { throw URLError(.badURL) }
        let response = try await HTTP.send(method, base + path, body: body, type: type, cookie: Cookies.shared.header,
                                           pin: Store.pin, timeout: timeout)
        if let url = URL(string: base + path) { Cookies.shared.store(response.response, url: url) }
        if response.status >= 400 {
            let error = APIError.from(response)
            // A wrong password, or a student's phone, says nothing about the sign-in.
            if error.signedOut && path != "/api/auth/login" && !path.hasPrefix("/api/student/") {
                Cookies.shared.clearSession()
                setSession(nil)
                await MainActor.run { NotificationCenter.default.post(name: .signedOut, object: nil) }
            }
            if error.code == "phone_not_linked" && path.hasPrefix("/api/student/") {
                Cookies.shared.clear(Cookies.student)
                await MainActor.run { NotificationCenter.default.post(name: .studentGone, object: nil) }
            }
            throw error
        }
        if response.status >= 300 { throw URLError(.badServerResponse) }
        return response
    }

    private func object(_ method: String, _ path: String, _ json: [String: Any]? = nil) async throws -> JSON {
        let data = try json.map { try JSONSerialization.data(withJSONObject: $0) }
        let response = try await call(method, path, body: data, type: data == nil ? nil : "application/json")
        return try JSON(data: response.body)
    }

    private func get(_ path: String) async throws -> JSON {
        try await object("GET", path)
    }

    private func upload(_ path: String, _ form: Multipart) async throws -> JSON {
        let response = try await call("POST", path, body: form.bytes(), type: form.contentType, timeout: API.slow)
        return try JSON(data: response.body)
    }

    private func delete(_ path: String) async throws {
        try await call("DELETE", path)
    }

    /// "/path?a=1&b=2", leaving out empty values.
    static func query(_ path: String, _ pairs: [(String, String?)]) -> String {
        var parts = URLComponents()
        parts.path = path
        let items = pairs.compactMap { key, value in
            value.flatMap { $0.isEmpty ? nil : URLQueryItem(name: key, value: $0) }
        }
        if !items.isEmpty { parts.queryItems = items }
        // URLComponents leaves "+" alone, which a server reads as a space.
        parts.percentEncodedQuery = parts.percentEncodedQuery?.replacingOccurrences(of: "+", with: "%2B")
        return parts.string ?? path
    }

    static func escape(_ text: String) -> String {
        text.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed.subtracting(CharacterSet(charactersIn: "/"))) ?? text
    }

    // MARK: - server

    /// {"status": "ok", "version": ...}; also checks that this is an FCguestsys server.
    func health() async throws -> JSON { try await get("/api/health") }

    // MARK: - signing in

    /// Sign in. `deviceName` is what the admin panel lists this phone as: a student's own login
    /// links the phone to them (student mode), as a mentor's QR code would.
    func login(_ username: String, _ password: String, deviceName: String) async throws -> SignIn {
        signedIn(try await object("POST", "/api/auth/login",
                                  ["username": username, "password": password, "device_name": deviceName]))
    }

    /// A temporary password: choose your own. A student then gets student mode on this phone.
    func choosePassword(current: String, next: String, deviceName: String) async throws -> SignIn {
        signedIn(try await object("POST", "/api/auth/password",
                                  ["current_password": current, "new_password": next, "device_name": deviceName]))
    }

    private func signedIn(_ info: JSON) -> SignIn {
        if info["student"].isObject {
            Cookies.shared.clearSession() // student mode is the student cookie
            setSession(nil)
            return .student(info["student"])
        }
        let session = Session(info)
        setSession(session)
        return .account(session)
    }

    /// Who is signed in, or nil when nobody is.
    @discardableResult
    func checkSession() async throws -> Session? {
        guard Cookies.shared.has(Cookies.session) else {
            setSession(nil)
            return nil
        }
        let info = try await get("/api/auth/session")
        let session = info["authenticated"].bool ? Session(info) : nil
        setSession(session)
        return session
    }

    func logout() async {
        _ = try? await object("POST", "/api/auth/logout")
        Cookies.shared.clearSession()
        setSession(nil)
    }

    /// Use a QR code from the admin panel on the server it names: {"mode": "account" | "student",
    /// "session", "student"}. Nothing changes on this phone unless the server accepts the code;
    /// then the phone uses that server, signed in as the account or holding the student's link.
    func link(base: String, pin: String?, code: String, deviceName: String) async throws -> JSON {
        let data = try JSONSerialization.data(withJSONObject: ["code": code, "device_name": deviceName])
        // Cookies only ever go to the server that set them.
        let cookie = base == Store.url ? Cookies.shared.header : nil
        let response = try await HTTP.send("POST", base + "/api/auth/link", body: data, type: "application/json",
                                           cookie: cookie, pin: pin, timeout: API.timeout)
        if response.status >= 400 { throw APIError.from(response) }
        if response.status >= 300 { throw URLError(.badServerResponse) }
        let result = try JSON(data: response.body)
        Store.save(url: base, pin: pin) // another server forgets the old sign-in and student
        if let url = URL(string: base + "/api/auth/link") { Cookies.shared.store(response.response, url: url) }
        if result["mode"].text == "account", result["session"].isObject {
            Cookies.shared.clear(Cookies.student)
            setSession(Session(result["session"]))
        } else {
            Cookies.shared.clearSession()
            setSession(nil)
        }
        return result
    }

    /// What to notify this account about: {"closing": {...} or null, "messages": {...}}.
    func alerts() async throws -> JSON { try await get("/api/auth/alerts") }

    @discardableResult
    func changePassword(current: String, next: String) async throws -> Session {
        let info = try await object("POST", "/api/auth/password", ["current_password": current, "new_password": next])
        let session = Session(info)
        setSession(session)
        return session
    }

    /// A QR code that signs a phone in as this account: {"id", "url", "expires_at", ...}.
    func accountLinkCode() async throws -> JSON { try await object("POST", "/api/auth/link-code") }

    /// Whether a QR code this account showed was used: {"used", "expired", "device_name"}.
    func linkCodeStatus(_ id: Int) async throws -> JSON { try await get("/api/auth/link-code/\(id)") }

    /// A sign-in code the admin panel showed: which computer asked ({"browser", "system", "local"}).
    func qrSignInLook(_ code: String) async throws -> JSON {
        try await object("POST", "/api/auth/qr-signin/look", ["code": code])
    }

    /// Signs the admin panel that shows this code in as this app's account.
    func qrSignInApprove(_ code: String) async throws {
        _ = try await object("POST", "/api/auth/qr-signin/approve", ["code": code])
    }

    // MARK: - student mode

    func studentMe() async throws -> JSON { try await get("/api/student/me") }
    func studentMessages() async throws -> JSON { try await get("/api/student/messages") }

    func studentSend(_ text: String) async throws -> JSON {
        try await object("POST", "/api/student/messages", ["body": text])
    }

    func studentHome() async throws -> JSON { try await get("/api/student/home") }
    func studentHours() async throws -> JSON { try await get("/api/student/hours") }

    /// Visits, newest first, a page at a time (before: the oldest start shown).
    func studentVisits(before: String?) async throws -> JSON {
        try await get(API.query("/api/student/visits", [("before", before)]))
    }

    func studentPoints() async throws -> JSON { try await get("/api/student/points") }

    /// A month (YYYY-MM) with hours, classes and the days they can't come.
    func studentCalendar(month: String?) async throws -> JSON {
        try await get(API.query("/api/student/calendar", [("month", month)]))
    }

    func studentClasses() async throws -> JSON { try await get("/api/student/classes") }
    func studentAnnouncements() async throws -> JSON { try await get("/api/student/announcements") }

    /// "I can't come" on a day (YYYY-MM-DD), with an optional reason.
    func studentAddAbsence(day: String, reason: String?) async throws -> JSON {
        try await object("POST", "/api/student/absences", body(["day": day, "reason": reason]))
    }

    func studentRemoveAbsence(_ id: Int) async throws { try await delete("/api/student/absences/\(id)") }

    /// The student's own login: {"username" (nil: none yet), "must_change_password"}.
    func studentLogin() async throws -> JSON { try await get("/api/student/login") }

    /// The student makes their own login, for the team website and for signing in on another phone.
    func studentMakeLogin(username: String, password: String) async throws -> JSON {
        try await object("POST", "/api/student/login", ["username": username, "password": password])
    }

    /// Another username or password (nil: keep it), confirmed by the current password. A new
    /// password signs out the student's other phones that signed in with the old one.
    func studentChangeLogin(current: String, username: String?, newPassword: String?) async throws -> JSON {
        try await object("PATCH", "/api/student/login",
                         body(["current_password": current, "username": username, "new_password": newPassword]))
    }

    func studentUnlink() async throws {
        try await call("POST", "/api/student/unlink")
        Cookies.shared.clear(Cookies.student)
    }

    // MARK: - messages

    /// Students' conversations with the mentors, the newest first (mentors and admins).
    func conversations() async throws -> JSON { try await get("/api/admin/messages") }

    /// One student's conversation; opening it marks their messages read.
    func thread(_ personId: Int) async throws -> JSON { try await get("/api/admin/people/\(personId)/messages") }

    func sendMessage(_ personId: Int, _ text: String) async throws -> JSON {
        try await object("POST", "/api/admin/people/\(personId)/messages", ["body": text])
    }

    // MARK: - phones

    /// A QR code that links a student's phone (mentors and admins).
    func studentLinkCode(_ personId: Int) async throws -> JSON {
        try await object("POST", "/api/admin/people/\(personId)/link-code")
    }

    func studentPhones(_ personId: Int) async throws -> JSON { try await get("/api/admin/people/\(personId)/phones") }

    func unlinkStudentPhone(_ personId: Int, _ linkId: Int) async throws {
        try await delete("/api/admin/people/\(personId)/phones/\(linkId)")
    }

    // MARK: - the workshop

    func stats() async throws -> JSON { try await get("/api/admin/stats") }
    func presence() async throws -> JSON { try await get("/api/admin/presence") }
    func signOutEveryone() async throws -> JSON { try await object("POST", "/api/admin/maintenance/sign-out-everyone") }
    func hours() async throws -> JSON { try await get("/api/admin/hours") }

    /// One page of the access log; direction "in"/"out", granted "true"/"false", or nil.
    func events(limit: Int, offset: Int, direction: String? = nil, granted: String? = nil, q: String? = nil,
                personId: Int? = nil) async throws -> JSON {
        try await get(API.query("/api/admin/events", [
            ("limit", String(limit)), ("offset", String(offset)), ("direction", direction), ("granted", granted),
            ("q", q), ("person_id", personId.map(String.init)),
        ]))
    }

    func clearLog() async throws -> JSON { try await object("DELETE", "/api/admin/events") }

    // MARK: - people

    /// type "user"/"guest", status "active"/"pending"/"disabled", inside "true"/"false", or nil.
    func people(q: String? = nil, type: String? = nil, status: String? = nil, inside: String? = nil) async throws -> JSON {
        try await get(API.query("/api/admin/people", [("q", q), ("type", type), ("status", status), ("inside", inside)]))
    }

    func person(_ id: Int) async throws -> JSON { try await get("/api/admin/people/\(id)") }

    /// Only the fields in changes change.
    @discardableResult
    func updatePerson(_ id: Int, _ changes: [String: Any]) async throws -> JSON {
        try await object("PATCH", "/api/admin/people/\(id)", changes)
    }

    func deletePerson(_ id: Int) async throws { try await delete("/api/admin/people/\(id)") }

    /// form holds the profile fields; the photos are added here.
    func createPerson(_ form: Multipart, photos: [Data]) async throws -> JSON {
        var form = form
        for (index, photo) in photos.enumerated() { form.jpeg("images", photo, index: index + 1) }
        return try await upload("/api/admin/people", form)
    }

    /// Photos that look like someone else on file are refused (409 face_registered) unless
    /// `anyway`: the mentor has confirmed they are this person.
    func addSamples(_ personId: Int, photos: [Data], anyway: Bool = false) async throws -> JSON {
        var form = Multipart()
        if anyway { form.field("anyway", "true") }
        for (index, photo) in photos.enumerated() { form.jpeg("images", photo, index: index + 1) }
        return try await upload("/api/admin/people/\(personId)/samples", form)
    }

    func deleteSample(_ id: Int) async throws { try await delete("/api/admin/samples/\(id)") }

    func sampleImage(_ id: Int) async throws -> Data {
        try await call("GET", "/api/admin/samples/\(id)/image").body
    }

    // MARK: - unregistered faces

    func captures() async throws -> JSON { try await get("/api/admin/captures") }

    func capturePhoto(_ id: Int) async throws -> Data {
        try await call("GET", "/api/admin/captures/\(id)/photo").body
    }

    func registerCapture(_ id: Int, _ form: Multipart) async throws -> JSON {
        try await upload("/api/admin/captures/\(id)/register", form)
    }

    /// This saved face is someone already registered: add its photos to them.
    func assignCapture(_ id: Int, personId: Int, anyway: Bool = false) async throws -> JSON {
        try await object("POST", "/api/admin/captures/\(id)/assign", ["person_id": personId, "anyway": anyway])
    }

    func deleteCapture(_ id: Int) async throws { try await delete("/api/admin/captures/\(id)") }

    // MARK: - calendar, classes, points

    /// month "YYYY-MM", or nil for this month.
    func calendar(month: String?) async throws -> JSON {
        try await get(API.query("/api/admin/calendar", [("month", month)]))
    }

    func calendarDay(_ date: String) async throws -> JSON { try await get("/api/admin/calendar/\(date)") }

    func setTeamDay(_ date: String, title: String?) async throws -> JSON {
        try await object("PUT", "/api/admin/calendar/\(date)/team-day", body(["title": title]))
    }

    func clearTeamDay(_ date: String) async throws -> JSON {
        try await object("DELETE", "/api/admin/calendar/\(date)/team-day")
    }

    func classAttendance(_ id: Int, day: String) async throws -> JSON {
        try await get(API.query("/api/admin/classes/\(id)/attendance", [("day", day)]))
    }

    func skipClass(_ id: Int, day: String) async throws -> JSON {
        try await object("POST", "/api/admin/classes/\(id)/skips", ["day": day])
    }

    func unskipClass(_ id: Int, day: String) async throws {
        try await delete("/api/admin/classes/\(id)/skips/\(day)")
    }

    /// The days students said they can't come, from start (default today) until end.
    func absences(start: String? = nil, end: String? = nil) async throws -> JSON {
        try await get(API.query("/api/admin/absences", [("start", start), ("end", end)]))
    }

    func announcements() async throws -> JSON { try await get("/api/admin/announcements") }

    func addAnnouncement(_ fields: [String: Any]) async throws -> JSON {
        try await object("POST", "/api/admin/announcements", fields)
    }

    func deleteAnnouncement(_ id: Int) async throws { try await delete("/api/admin/announcements/\(id)") }

    /// period "week", "month" or "season".
    func points(period: String) async throws -> JSON {
        try await get(API.query("/api/admin/points", [("period", period)]))
    }

    func addAdjustment(personId: Int, points: Int, reason: String) async throws -> JSON {
        try await object("POST", "/api/admin/points/adjustments", ["person_id": personId, "points": points, "reason": reason])
    }

    func deleteAdjustment(_ id: Int) async throws { try await delete("/api/admin/points/adjustments/\(id)") }

    // MARK: - accounts, system

    func accounts() async throws -> JSON { try await get("/api/admin/accounts") }

    /// {"account": ..., "temporary_password": ...}.
    func createAccount(username: String, displayName: String, role: String) async throws -> JSON {
        try await object("POST", "/api/admin/accounts", ["username": username, "display_name": displayName, "role": role])
    }

    func updateAccount(_ id: Int, _ changes: [String: Any]) async throws -> JSON {
        try await object("PATCH", "/api/admin/accounts/\(id)", changes)
    }

    func resetPassword(_ id: Int) async throws -> JSON {
        try await object("POST", "/api/admin/accounts/\(id)/reset-password")
    }

    func deleteAccount(_ id: Int) async throws { try await delete("/api/admin/accounts/\(id)") }

    func kioskDevices() async throws -> JSON { try await get("/api/admin/kiosk-devices") }
    func removeKioskDevice(_ id: Int) async throws { try await delete("/api/admin/kiosk-devices/\(id)") }

    func updateKioskDevice(_ id: Int, _ changes: [String: Any]) async throws -> JSON {
        try await object("PATCH", "/api/admin/kiosk-devices/\(id)", changes)
    }

    func system() async throws -> JSON { try await get("/api/admin/system") }
    func purgeExpiredGuests() async throws -> JSON { try await object("POST", "/api/admin/maintenance/purge-expired-guests") }
    func reloadIndex() async throws -> JSON { try await object("POST", "/api/admin/maintenance/reload-index") }
    func exports() async throws -> JSON { try await get("/api/admin/exports") }

    /// The server's own updates (admins): what is running and what is available.
    func serverUpdate() async throws -> JSON { try await get("/api/admin/update") }
    func checkServerUpdate() async throws -> JSON { try await object("POST", "/api/admin/update/check") }
    func startServerUpdate() async throws -> JSON { try await object("POST", "/api/admin/update") }

    func setServerAutoUpdate(_ on: Bool) async throws -> JSON {
        try await object("PATCH", "/api/admin/update", ["auto": on])
    }

    func backups() async throws -> JSON { try await get("/api/admin/backups") }

    /// Everything as CSV files in one ZIP.
    func exportAll() async throws -> Download { try await download("/api/admin/export") }
    func exportFile(_ name: String) async throws -> Download { try await download("/api/admin/exports/\(API.escape(name))") }
    /// A new backup of everything, faces and accounts included (admins only).
    func backupNow() async throws -> Download { try await download("/api/admin/backup") }
    func backupFile(_ name: String) async throws -> Download { try await download("/api/admin/backups/\(API.escape(name))") }

    private func download(_ path: String) async throws -> Download {
        let response = try await call("GET", path, timeout: API.slow)
        var name = String(path.split(separator: "/").last ?? "download")
        if let disposition = response.header("Content-Disposition"), let at = disposition.range(of: "filename=") {
            name = disposition[at.upperBound...].replacingOccurrences(of: "\"", with: "")
                .split(separator: ";").first.map { $0.trimmingCharacters(in: .whitespaces) } ?? name
        }
        let type = response.contentType.split(separator: ";").first.map { $0.trimmingCharacters(in: .whitespaces) } ?? ""
        return Download(name: name.removingPercentEncoding ?? name, type: type.isEmpty ? "application/octet-stream" : type,
                        data: response.body)
    }
}
