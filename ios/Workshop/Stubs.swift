import SwiftUI

// Pages not written yet (removed one by one as they are).

struct PresenceScreen: View { var body: some View { Text(L("presence_title")) } }
struct PeopleScreen: View { var body: some View { Text(L("people_title")) } }
struct MoreScreen: View { var body: some View { Text(L("tab_more")) } }
struct PersonScreen: View {
    let id: Int
    var body: some View { Text("\(id)") }
}

struct PersonEditView: View {
    enum Mode {
        case new(type: String, capture: Int?)
        case edit(JSON)
    }

    let mode: Mode
    let onSave: (JSON) -> Void
    var body: some View { Text(L("add_person")) }
}

struct MessagesScreen: View { var body: some View { Text(L("messages_title")) } }
struct ThreadScreen: View {
    let personId: Int
    let name: String
    var body: some View { Text(name) }
}

struct HoursScreen: View { var body: some View { Text(L("hours_title")) } }
struct CalendarScreen: View { var body: some View { Text(L("calendar_title")) } }
struct DayScreen: View {
    let date: String
    var body: some View { Text(date) }
}

struct PointsScreen: View { var body: some View { Text(L("points_title")) } }
struct LogScreen: View {
    let personId: Int?
    let personName: String?
    var body: some View { Text(L("log_title")) }
}

struct CapturesScreen: View { var body: some View { Text(L("captures_title")) } }
struct AccountsScreen: View { var body: some View { Text(L("accounts_title")) } }
struct KiosksScreen: View { var body: some View { Text(L("kiosks_title")) } }
struct SystemScreen: View { var body: some View { Text(L("system_title")) } }
struct AnnouncementsScreen: View { var body: some View { Text("") } }
struct LinkPhoneScreen: View { var body: some View { Text("") } }
struct StudentTabs: View { var body: some View { Text("") } }

struct AppRelease: Equatable {
    let version: String
}

enum AppUpdates {
    static func check() async {}
}

struct AppUpdatePanel: View { var body: some View { EmptyView() } }

enum Alerts {
    static let taskID = "org.frc8806.workshop.check"
    static func check(foreground: Bool) async {}
    @MainActor static func schedule() {}
    @MainActor static func askOnce(force: Bool = false) {}
    @MainActor static func opened(_ target: String?) {}
}
