import SwiftUI

// Pages not written yet (removed one by one as they are).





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
