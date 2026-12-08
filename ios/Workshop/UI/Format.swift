import Foundation

/// The app's text: L("name", args...) and P("name", count, args...) read the strings that
/// ios/strings.py makes from the Android app's (Android's %1$s is %1$@ here, %d is %ld).
func L(_ key: String, _ args: CVarArg...) -> String {
    let format = Bundle.main.localizedString(forKey: key, value: nil, table: nil)
    return args.isEmpty ? format : String(format: format, locale: Format.locale, arguments: args)
}

/// A plural: name#one when count is 1 (and the language has it), else name#other. Without other
/// arguments the count is the only one, as with Android's getQuantityString(id, n, n).
func P(_ key: String, _ count: Int, _ args: CVarArg...) -> String {
    let missing = "\u{1}"
    let one = Bundle.main.localizedString(forKey: key + "#one", value: missing, table: nil)
    let format = count == 1 && one != missing ? one : Bundle.main.localizedString(forKey: key + "#other", value: nil, table: nil)
    let values: [CVarArg] = args.isEmpty ? [count] : args
    return String(format: format, locale: Format.locale, arguments: values)
}

/// A calendar day (no time), as the server sends them: 2026-12-03.
struct Day: Hashable, Comparable, Sendable, Identifiable {
    let year: Int
    let month: Int
    let day: Int

    var id: String { iso }

    init(year: Int, month: Int, day: Int) {
        self.year = year
        self.month = month
        self.day = day
    }

    init?(_ text: String) {
        let parts = text.prefix(10).split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3 else { return nil }
        self.init(year: parts[0], month: parts[1], day: parts[2])
    }

    /// The day it is at that moment in the workshop's time zone.
    init(_ date: Date, zone: TimeZone = Format.zone) {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        let parts = calendar.dateComponents([.year, .month, .day], from: date)
        self.init(year: parts.year ?? 2000, month: parts.month ?? 1, day: parts.day ?? 1)
    }

    static var today: Day { Day(Date()) }

    static func < (a: Day, b: Day) -> Bool { (a.year, a.month, a.day) < (b.year, b.month, b.day) }

    var iso: String { String(format: "%04d-%02d-%02d", year, month, day) }
    var monthKey: String { String(format: "%04d-%02d", year, month) }
    var firstOfMonth: Day { Day(year: year, month: month, day: 1) }

    private static let utc: Calendar = {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        return calendar
    }()

    /// Noon UTC that day: a date for formatting the day alone, whatever the zone.
    var noon: Date {
        Day.utc.date(from: DateComponents(year: year, month: month, day: day, hour: 12)) ?? Date()
    }

    func adding(days: Int) -> Day {
        Day(Day.utc.date(byAdding: .day, value: days, to: noon) ?? noon, zone: TimeZone(identifier: "UTC")!)
    }

    func adding(months: Int) -> Day {
        let moved = Day.utc.date(byAdding: .month, value: months, to: firstOfMonth.noon) ?? noon
        return Day(moved, zone: TimeZone(identifier: "UTC")!)
    }

    /// 1 = Sunday ... 7 = Saturday.
    var weekday: Int { Day.utc.component(.weekday, from: noon) }

    var daysInMonth: Int { Day.utc.range(of: .day, in: .month, for: noon)?.count ?? 30 }
}

/// Times in the workshop's time zone (the server's FC_TIMEZONE, e.g. Asia/Taipei), durations,
/// and the names of roles, subteams and other codes the server sends.
enum Format {
    private static let zoneLock = NSLock()
    nonisolated(unsafe) private static var savedZone =
        UserDefaults.standard.string(forKey: "workshop.zone").flatMap(TimeZone.init(identifier:)) ?? .current

    /// The workshop's time zone, from the server (kept for the next start); the phone's own until
    /// the server first says.
    static var zone: TimeZone {
        zoneLock.lock()
        defer { zoneLock.unlock() }
        return savedZone
    }

    static func setZone(_ id: String?) {
        guard let id, let zone = TimeZone(identifier: id) else { return }
        zoneLock.lock()
        savedZone = zone
        zoneLock.unlock()
        UserDefaults.standard.set(id, forKey: "workshop.zone")
    }

    /// The language the app shows (English or Traditional Chinese), with the phone's region.
    static let locale: Locale = {
        let language = Bundle.main.preferredLocalizations.first ?? "en"
        let current = Locale.current
        if language.hasPrefix("zh") {
            return current.identifier.hasPrefix("zh") ? current : Locale(identifier: "zh-Hant-TW")
        }
        return current.language.languageCode?.identifier == "en" ? current : Locale(identifier: "en")
    }()

    static var isChinese: Bool { locale.identifier.hasPrefix("zh") }

    private static func formatter(_ template: String, zone: TimeZone = Format.zone) -> DateFormatter {
        let format = DateFormatter()
        format.locale = locale
        format.timeZone = zone
        format.setLocalizedDateFormatFromTemplate(template)
        return format
    }

    /// 7:05 PM, 下午7:05.
    static func time(_ date: Date?) -> String {
        guard let date else { return "—" }
        let format = DateFormatter()
        format.locale = locale
        format.timeZone = zone
        format.dateStyle = .none
        format.timeStyle = .short
        return format.string(from: date)
    }

    /// Today, 7:05 PM · Yesterday, 7:05 PM · Dec 1, 7:05 PM.
    static func when(_ date: Date?) -> String {
        guard let date else { return L("time_never") }
        let day = Day(date)
        let today = Day.today
        if day == today { return L("time_today", time(date)) }
        if day == today.adding(days: -1) { return L("time_yesterday", time(date)) }
        return self.day(day, withYear: day.year != today.year) + ", " + time(date)
    }

    /// Dec 1 or 12月1日 (with the year when asked).
    static func day(_ day: Day, withYear: Bool = false) -> String {
        formatter(withYear ? "yMMMd" : "MMMd", zone: TimeZone(identifier: "UTC")!).string(from: day.noon)
    }

    /// Thursday, December 3 · 12月3日星期四.
    static func longDay(_ day: Day) -> String {
        formatter("EEEEMMMMd", zone: TimeZone(identifier: "UTC")!).string(from: day.noon)
    }

    /// Thu 3 · 3 週四, for short lists.
    static func shortDay(_ day: Day) -> String {
        formatter("EEEMMMd", zone: TimeZone(identifier: "UTC")!).string(from: day.noon)
    }

    /// December 2026 · 2026年12月.
    static func month(_ day: Day) -> String {
        formatter("yMMMM", zone: TimeZone(identifier: "UTC")!).string(from: day.noon)
    }

    /// The short names of the week's days, Sunday first.
    static var weekdayLetters: [String] {
        let format = DateFormatter()
        format.locale = locale
        return format.veryShortStandaloneWeekdaySymbols ?? ["S", "M", "T", "W", "T", "F", "S"]
    }

    /// 2 h 15 min, 45 min, 3 h.
    static func duration(_ seconds: Int) -> String {
        let minutes = max(0, seconds) / 60
        let h = minutes / 60
        let m = minutes % 60
        if h == 0 { return L("duration_m", m) }
        if m == 0 { return L("duration_h", h) }
        return L("duration_hm", h, m)
    }

    /// A countdown: 9:05.
    static func clockLeft(_ seconds: Int) -> String {
        let left = max(0, seconds)
        return String(format: "%d:%02d", left / 60, left % 60)
    }

    /// Hours with one decimal, for tables: 12.5.
    static func hours(_ seconds: Int) -> String {
        String(format: "%.1f", Double(seconds) / 3600)
    }

    static func percent(_ similarity: Double) -> String {
        "\(Int((similarity * 100).rounded()))%"
    }

    /// "19:30" from the server's "19:30" or "19:30:00".
    static func clock(_ text: String?) -> String {
        guard let text, !text.isEmpty else { return "" }
        let parts = text.split(separator: ":")
        guard parts.count >= 2, let h = Int(parts[0]), let m = Int(parts[1]) else { return text }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        guard let date = calendar.date(from: DateComponents(year: 2000, month: 1, day: 1, hour: h, minute: m)) else { return text }
        let format = DateFormatter()
        format.locale = locale
        format.timeZone = TimeZone(identifier: "UTC")
        format.dateStyle = .none
        format.timeStyle = .short
        return format.string(from: date)
    }

    // MARK: - names

    static func role(_ role: String?) -> String {
        switch role {
        case nil: return ""
        case "student": return L("role_student")
        case "mentor": return L("role_mentor")
        case "visiting_team": return L("role_visiting_team")
        case "sponsor": return L("role_sponsor")
        case "parent": return L("role_parent")
        case "alumni": return L("role_alumni")
        case "visitor": return L("role_visitor")
        default: return role ?? ""
        }
    }

    /// "Programming, Engineering", or "Every team" for none.
    static func teams(_ subteams: [String]) -> String {
        if subteams.isEmpty { return L("student_every_team") }
        return subteams.map { subteam($0) }.joined(separator: L("name_separator"))
    }

    static func subteam(_ subteam: String?) -> String {
        switch subteam {
        case nil: return ""
        case "marketing": return L("subteam_marketing")
        case "engineering": return L("subteam_engineering")
        case "programming": return L("subteam_programming")
        default: return subteam ?? ""
        }
    }

    static func status(_ status: String?) -> String {
        switch status {
        case nil: return ""
        case "active": return L("status_active")
        case "pending": return L("status_pending")
        case "disabled": return L("status_disabled")
        case "expired": return L("status_expired")
        default: return status ?? ""
        }
    }

    static func type(_ type: String?) -> String {
        type == "guest" ? L("type_guest") : L("type_user")
    }

    static func accountRole(_ role: String?) -> String {
        switch role {
        case "admin": return L("account_role_admin")
        case "mentor": return L("account_role_mentor")
        default: return L("account_role_viewer")
        }
    }

    /// Why the kiosk refused someone, or why an exit was recorded for them.
    static func reason(_ code: String?, fallback: String?) -> String {
        switch code {
        case nil: return fallback ?? ""
        case "disabled": return L("reason_disabled")
        case "pending": return L("reason_pending")
        case "expired": return L("reason_expired")
        case "closing": return L("reason_closing")
        case "unregistered": return L("reason_unregistered")
        case "admin_sign_out": return L("reason_admin_sign_out")
        case "spoof": return L("reason_spoof")
        case "wrong_person": return L("reason_wrong_person")
        default: return fallback ?? code ?? ""
        }
    }

    /// "Student · Engineering", "Mentor", "Sponsor · Zebra Technologies".
    static func roleLine(role: String?, subteam: String?, extra: String?) -> String {
        var out = self.role(role)
        let second = subteam != nil ? self.subteam(subteam) : (extra ?? "")
        if !second.isEmpty {
            if !out.isEmpty { out += " · " }
            out += second
        }
        return out
    }

    /// The role line for a person from any list the server sends.
    static func roleLine(_ person: JSON) -> String {
        let extra = person["person_type"].string == "guest" ? person["job_title"].string : nil
        return roleLine(role: person["role"].string, subteam: person["subteam"].string, extra: extra)
    }

    /// The name for a scan: the server logs unregistered faces as "Unregistered #12", in English
    /// (also a face an admin said the kiosk named wrongly, "wrong_person").
    static func eventName(_ event: JSON) -> String {
        let name = event["person_name"].text("?")
        let code = event["reason_code"].string
        if code == "unregistered" || code == "wrong_person", !event["person_id"].exists,
           let range = name.range(of: #"#(\d+)"#, options: .regularExpression),
           let number = Int(name[range].dropFirst()) {
            return L("unregistered_n", number)
        }
        return name
    }

    /// Chinese names show the given name (the last two characters); others their initials.
    static func initials(_ name: String?) -> String {
        let trimmed = (name ?? "").trimmingCharacters(in: .whitespaces)
        guard let first = trimmed.unicodeScalars.first else { return "?" }
        if (0x4E00...0x9FFF).contains(first.value) || (0x3400...0x4DBF).contains(first.value) {
            return trimmed.count >= 3 ? String(trimmed.suffix(2)) : trimmed
        }
        let words = trimmed.split(whereSeparator: \.isWhitespace)
        var out = String(words.first?.first ?? "?")
        if words.count > 1, let last = words.last?.first { out.append(last) }
        return out.uppercased()
    }
}
