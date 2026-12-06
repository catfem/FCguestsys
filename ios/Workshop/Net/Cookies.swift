import Foundation

/// The cookies the server sets, kept across restarts in the Keychain: the admin session
/// (fc_admin) or a student's phone link (fc_student). There is only ever one server, so cookies
/// are kept by name alone, as in the Android app.
final class Cookies: @unchecked Sendable {
    static let session = "fc_admin"
    static let student = "fc_student"
    static let shared = Cookies()

    private struct Cookie: Codable {
        var value: String
        var expires: Date?
    }

    private let lock = NSLock()
    private var jar: [String: Cookie]

    private init() {
        // The Keychain outlives the app: a sign-in from before it was deleted must not come back.
        if !UserDefaults.standard.bool(forKey: "cookies.installed") {
            Keychain.write("cookies", nil)
            UserDefaults.standard.set(true, forKey: "cookies.installed")
        }
        if let data = Keychain.read("cookies"), let saved = try? JSONDecoder().decode([String: Cookie].self, from: data) {
            jar = saved
        } else {
            jar = [:]
        }
    }

    private func save() {
        Keychain.write("cookies", jar.isEmpty ? nil : try? JSONEncoder().encode(jar))
    }

    private func live(_ cookie: Cookie, now: Date = Date()) -> Bool {
        cookie.expires.map { $0 >= now } ?? true
    }

    /// The Cookie request header, or nil when there is nothing to send.
    var header: String? {
        lock.lock()
        defer { lock.unlock() }
        let pairs = jar.sorted { $0.key < $1.key }.filter { live($0.value) }.map { "\($0.key)=\($0.value.value)" }
        return pairs.isEmpty ? nil : pairs.joined(separator: "; ")
    }

    func has(_ name: String) -> Bool {
        lock.lock()
        defer { lock.unlock() }
        return jar[name].map { live($0) } ?? false
    }

    /// Take in a response's Set-Cookie headers (URLSession joins several into one line).
    func store(_ response: HTTPURLResponse, url: URL) {
        guard let line = response.value(forHTTPHeaderField: "Set-Cookie"), !line.isEmpty else { return }
        let cookies = HTTPCookie.cookies(withResponseHeaderFields: ["Set-Cookie": line], for: url)
        guard !cookies.isEmpty else { return }
        lock.lock()
        defer { lock.unlock() }
        let now = Date()
        for cookie in cookies {
            let value = cookie.value
            let gone = value.isEmpty || value == "\"\"" || value == "null" || (cookie.expiresDate.map { $0 <= now } ?? false)
            if gone {
                jar[cookie.name] = nil
            } else {
                jar[cookie.name] = Cookie(value: value, expires: cookie.expiresDate)
            }
        }
        save()
    }

    func clear(_ name: String) {
        lock.lock()
        defer { lock.unlock() }
        jar[name] = nil
        save()
    }

    /// Sign out of the admin panel.
    func clearSession() { clear(Cookies.session) }

    func clearAll() {
        lock.lock()
        defer { lock.unlock() }
        jar.removeAll()
        save()
    }
}
