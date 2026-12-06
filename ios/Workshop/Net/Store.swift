import Foundation
import Security

/// The server this phone uses, the certificate it trusts, and what it already told about.
/// Settings live in UserDefaults; the sign-in cookies in the Keychain (see Cookies).
enum Store {
    private static let defaults = UserDefaults.standard

    private enum Key {
        static let url = "server.url"
        static let pin = "server.pin"
        static let student = "server.student"
        static let alerts = "alerts.on"
        static let lastAlert = "alerts.last"
        static let lastMessage = "alerts.lastMessage"
        static let lastPassage = "alerts.lastPassage"
        static let lastAnnouncement = "alerts.lastAnnouncement"
        static let askedNotifications = "alerts.asked"
        static let username = "login.username"
        static let updateSeen = "update.seen"
    }

    /// Base address such as https://192.168.1.20:8000, or nil before setup.
    static var url: String? { defaults.string(forKey: Key.url) }

    /// SHA-256 fingerprint ("AB:CD:...") of the self-signed certificate this phone trusts.
    static var pin: String? { defaults.string(forKey: Key.pin) }

    /// Use another server (or the same one with a new certificate). A different server forgets
    /// the sign-in and the student link, which belong to the old one.
    static func save(url: String, pin: String?) {
        let old = self.url
        defaults.set(url, forKey: Key.url)
        if let pin { defaults.set(pin, forKey: Key.pin) } else { defaults.removeObject(forKey: Key.pin) }
        if let old, old != url {
            Cookies.shared.clearAll()
            for key in [Key.student, Key.lastPassage, Key.lastAnnouncement, Key.lastMessage, Key.lastAlert] {
                defaults.removeObject(forKey: key)
            }
        }
    }

    /// The student this phone is linked to (student mode), or nil when it is used with an account.
    static var student: JSON? {
        guard let data = defaults.data(forKey: Key.student), let json = try? JSON(data: data) else { return nil }
        return json.isObject ? json : nil
    }

    static func setStudent(_ student: JSON?) {
        if let student, student.isObject {
            // Another student on this phone: what the last one was told about means nothing.
            if let old = self.student, old["id"].int != student["id"].int {
                for key in [Key.lastPassage, Key.lastAnnouncement, Key.lastMessage] { defaults.removeObject(forKey: key) }
            }
            defaults.set(student.data, forKey: Key.student)
        } else {
            for key in [Key.student, Key.lastPassage, Key.lastAnnouncement] { defaults.removeObject(forKey: key) }
        }
    }

    static var alerts: Bool {
        get { defaults.object(forKey: Key.alerts) as? Bool ?? true }
        set { defaults.set(newValue, forKey: Key.alerts) }
    }

    static var lastAlert: String {
        get { defaults.string(forKey: Key.lastAlert) ?? "" }
        set { defaults.set(newValue, forKey: Key.lastAlert) }
    }

    /// The last message notified about ("msg:12" on a mentor's phone, "reply:12" on a student's).
    static var lastMessage: String {
        get { defaults.string(forKey: Key.lastMessage) ?? "" }
        set { defaults.set(newValue, forKey: Key.lastMessage) }
    }

    /// A student's phone: the newest sign-in or sign-out already shown or told about; 0 when
    /// there was none, -1 before the phone first looked.
    static var lastPassage: Int {
        get { defaults.object(forKey: Key.lastPassage) as? Int ?? -1 }
        set { defaults.set(newValue, forKey: Key.lastPassage) }
    }

    static var lastAnnouncement: Int {
        get { defaults.object(forKey: Key.lastAnnouncement) as? Int ?? -1 }
        set { defaults.set(newValue, forKey: Key.lastAnnouncement) }
    }

    static var lastUsername: String {
        get { defaults.string(forKey: Key.username) ?? "" }
        set { defaults.set(newValue, forKey: Key.username) }
    }

    /// True the first time only: ask for notifications once, not on every start.
    static func firstNotificationAsk() -> Bool {
        let first = !defaults.bool(forKey: Key.askedNotifications)
        defaults.set(true, forKey: Key.askedNotifications)
        return first
    }

    /// The newest app release the person was told about.
    static var updateSeen: String {
        get { defaults.string(forKey: Key.updateSeen) ?? "" }
        set { defaults.set(newValue, forKey: Key.updateSeen) }
    }

    /// Clean up a typed address: trims, drops a trailing slash and anything after the host and
    /// port. Keeps the scheme when one was typed. Nil when it is not an address at all.
    static func clean(_ input: String?) -> String? {
        let text = (input ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        if text.isEmpty { return nil }
        let lower = text.lowercased()
        let hasScheme = lower.hasPrefix("http://") || lower.hasPrefix("https://")
        guard let parts = URLComponents(string: hasScheme ? text : "https://" + text),
              let host = parts.host, !host.isEmpty, !host.contains(" ")
        else { return nil }
        let scheme = (parts.scheme ?? "https").lowercased()
        let shownHost = host.contains(":") && !host.hasPrefix("[") ? "[\(host)]" : host
        let base = "\(scheme)://\(shownHost)" + (parts.port.map { ":\($0)" } ?? "")
        return hasScheme ? base : String(base.dropFirst("https://".count))
    }

    /// A QR code's certificate pin (SHA-256, base64url without padding) as "AB:CD:...".
    static func pinFromQR(_ pin: String?) -> String? {
        guard var text = pin, !text.isEmpty else { return nil }
        text = text.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        while text.count % 4 != 0 { text += "=" }
        guard let digest = Data(base64Encoded: text), digest.count == 32 else { return nil }
        return fingerprint(digest: digest)
    }

    static func fingerprint(digest: Data) -> String {
        digest.map { String(format: "%02X", $0) }.joined(separator: ":")
    }
}

/// A small Keychain store for the sign-in cookies.
enum Keychain {
    private static let service = "org.frc8806.workshop"

    static func read(_ account: String) -> Data? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var result: AnyObject?
        guard SecItemCopyMatching(query as CFDictionary, &result) == errSecSuccess else {
            return simulator ? UserDefaults.standard.data(forKey: "simulator." + account) : nil
        }
        return result as? Data
    }

    static func write(_ account: String, _ data: Data?) {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        SecItemDelete(query as CFDictionary)
        if simulator { UserDefaults.standard.removeObject(forKey: "simulator." + account) }
        guard let data else { return }
        var item = query
        item[kSecValueData as String] = data
        // Readable in the background (the alerts check) once the phone was unlocked after start.
        item[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        if SecItemAdd(item as CFDictionary, nil) != errSecSuccess, simulator {
            UserDefaults.standard.set(data, forKey: "simulator." + account)
        }
    }

    /// The Simulator's Keychain refuses an app built without signing (CI's screenshots build), so
    /// there, and only there, the cookies fall back to UserDefaults. A phone never does this.
    private static var simulator: Bool {
        #if targetEnvironment(simulator)
        return true
        #else
        return false
        #endif
    }
}
