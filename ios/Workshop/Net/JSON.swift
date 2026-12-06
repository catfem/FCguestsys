import Foundation

/// Null-safe reading of the server's JSON, the way the Android app reads it: a missing key, a
/// JSON null and an empty string all read as nothing.
struct JSON: @unchecked Sendable {
    let raw: Any?

    init(_ raw: Any?) {
        self.raw = raw is NSNull ? nil : raw
    }

    init(data: Data) throws {
        if data.isEmpty {
            raw = [String: Any]()
        } else {
            raw = try JSONSerialization.jsonObject(with: data, options: [.fragmentsAllowed])
        }
    }

    static let empty = JSON([String: Any]())

    subscript(key: String) -> JSON {
        JSON((raw as? [String: Any])?[key])
    }

    subscript(index: Int) -> JSON {
        guard let list = raw as? [Any], index >= 0, index < list.count else { return JSON(nil) }
        return JSON(list[index])
    }

    var exists: Bool { raw != nil }
    var isObject: Bool { raw is [String: Any] }

    /// The text, or nil when missing, null or empty.
    var string: String? {
        switch raw {
        case let text as String: return text.isEmpty ? nil : text
        case let number as NSNumber where !(number === kCFBooleanTrue || number === kCFBooleanFalse):
            return number.stringValue
        default: return nil
        }
    }

    var text: String { string ?? "" }

    func text(_ fallback: String) -> String { string ?? fallback }

    var int: Int? {
        switch raw {
        case let number as NSNumber: return number.intValue
        case let text as String: return Int(text)
        default: return nil
        }
    }

    var intValue: Int { int ?? 0 }

    var double: Double? {
        switch raw {
        case let number as NSNumber: return number.doubleValue
        case let text as String: return Double(text)
        default: return nil
        }
    }

    var doubleValue: Double { double ?? 0 }

    var bool: Bool {
        switch raw {
        case let number as NSNumber: return number.boolValue
        case let text as String: return text == "true"
        default: return false
        }
    }

    var array: [JSON] { (raw as? [Any])?.map { JSON($0) } ?? [] }

    var strings: [String] { array.compactMap(\.string) }

    var keys: [String] { (raw as? [String: Any]).map { Array($0.keys) } ?? [] }

    /// A UTC timestamp such as 2026-12-03T07:39:00.123456Z.
    var date: Date? { string.flatMap(JSON.parseDate) }

    /// A day such as 2026-12-03, as midnight in the workshop's time zone.
    var day: Day? { string.flatMap(Day.init) }

    var data: Data {
        guard let raw else { return Data() }
        return (try? JSONSerialization.data(withJSONObject: raw, options: [.fragmentsAllowed])) ?? Data()
    }

    // MARK: - dates

    private static let withFraction: ISO8601DateFormatter = {
        let format = ISO8601DateFormatter()
        format.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return format
    }()

    private static let plain: ISO8601DateFormatter = {
        let format = ISO8601DateFormatter()
        format.formatOptions = [.withInternetDateTime]
        return format
    }()

    static func parseDate(_ text: String) -> Date? {
        var value = text
        // A timestamp without a zone is UTC.
        if !value.hasSuffix("Z"), value.range(of: #"[+-]\d\d:?\d\d$"#, options: .regularExpression) == nil {
            value += "Z"
        }
        // ISO8601DateFormatter reads at most milliseconds; Python writes microseconds.
        if let dot = value.firstIndex(of: ".") {
            let digits = value[value.index(after: dot)...].prefix { $0.isNumber }
            if digits.count > 3 {
                let end = value.index(value.index(after: dot), offsetBy: digits.count)
                let kept = value.index(value.index(after: dot), offsetBy: 3)
                value.removeSubrange(kept..<end)
            }
        }
        return withFraction.date(from: value) ?? plain.date(from: value)
    }
}

/// Builds a JSON body: nil values become JSON null.
func body(_ pairs: [String: Any?]) -> [String: Any] {
    var out: [String: Any] = [:]
    for (key, value) in pairs { out[key] = value ?? NSNull() }
    return out
}
