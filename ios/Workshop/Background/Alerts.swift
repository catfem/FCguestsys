import BackgroundTasks
import SwiftUI
import UIKit
import UserNotifications

/// The app's notifications, as the Android app's LateNightJob sends them. A mentor's phone:
/// someone still in after closing time, and a new message from a student. A student's phone: their
/// sign-ins and sign-outs, announcements, and the mentors' answers.
///
/// iOS has no push from this server, so the app asks the server itself: every time it opens, and
/// in the background when iOS lets it (a BGAppRefreshTask asked for every 15 minutes; iOS decides
/// when it really runs, by how often the app is used). The first check after linking only takes
/// note of what is already there.
enum Alerts {
    static let taskID = "org.frc8806.workshop.check"
    /// A sign-in older than this when the phone hears of it is not news any more.
    private static let passageFresh: TimeInterval = 2 * 60 * 60
    /// Stands for this account's own person in the list of who was already notified about.
    private static let you = "\u{1}you"

    // MARK: - scheduling and permission

    /// Ask iOS for the next background check (or cancel it: alerts off, nobody signed in).
    @MainActor
    static func schedule() {
        let scheduler = BGTaskScheduler.shared
        let someone = Store.student != nil || Cookies.shared.has(Cookies.session)
        guard Store.alerts, Store.url != nil, someone else {
            scheduler.cancel(taskRequestWithIdentifier: taskID)
            return
        }
        let request = BGAppRefreshTaskRequest(identifier: taskID)
        request.earliestBeginDate = Date(timeIntervalSinceNow: 15 * 60)
        try? scheduler.submit(request) // the simulator has no background refresh
    }

    /// Ask for permission to notify: once (after the first sign-in or link), or again when the
    /// person turns alerts on in Settings (`force`).
    @MainActor
    static func askOnce(force: Bool = false) {
        guard Store.alerts, !AppState.noPrompts, force || Store.firstNotificationAsk() else { return }
        Task {
            let center = UNUserNotificationCenter.current()
            switch await center.notificationSettings().authorizationStatus {
            case .notDetermined:
                _ = try? await center.requestAuthorization(options: [.alert, .sound, .badge])
            case .denied where force:
                // Only the Settings app can turn them back on.
                AppState.shared.confirm(L("ios_alerts_off_title"), message: L("ios_alerts_off_text"),
                                        yes: L("ios_open_settings")) {
                    if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
                }
            default:
                break
            }
        }
    }

    /// A notification was tapped: open its page.
    @MainActor
    static func opened(_ target: String?) {
        guard let target, !target.isEmpty else { return }
        AppState.shared.screenRequest = target
    }

    // MARK: - checking

    /// Ask the server what is new and notify about it. Errors are left for the next check: off
    /// the workshop's network, signed out, or the server is down.
    static func check(foreground: Bool) async {
        guard Store.alerts, Store.url != nil else { return }
        let status = await UNUserNotificationCenter.current().notificationSettings().authorizationStatus
        guard status == .authorized || status == .provisional || status == .ephemeral else { return }
        do {
            if Store.student != nil {
                guard Cookies.shared.has(Cookies.student) else { return }
                try await checkStudent()
            } else if Cookies.shared.has(Cookies.session) {
                let alerts: JSON
                do {
                    alerts = try await API.shared.alerts()
                } catch let error as APIError where error.status == 404 {
                    try await checkOldServer()
                    return
                }
                await closing(alerts["closing"])
                await message(alerts["messages"])
            }
        } catch {
            // Try again next time.
        }
    }

    /// A student wrote and no mentor has read it yet: once per newest message.
    private static func message(_ message: JSON) async {
        guard message.isObject else { return }
        let key = "msg:\(message["latest_id"].intValue)"
        if key == Store.lastMessage { return }
        Store.lastMessage = key
        let unread = message["unread"].int ?? 1
        var text = message["body"].text
        if unread > 1 { text = P("messages_unread", unread) + " · " + text }
        await notify(id: "message", title: L("notify_message_title", message["full_name"].text("?")), text: text,
                     open: "thread:\(message["person_id"].intValue)")
    }

    /// Someone still in after closing time: once a night, and again only when someone new comes
    /// in (or this account's own person comes back).
    private static func closing(_ closing: JSON) async {
        guard closing.isObject else {
            Store.lastAlert = ""
            return
        }
        let youInside = closing["you_are_inside"].bool
        let others = closing["others"].strings
        let day = closing["day"].text
        var now = others
        if youInside { now.append(you) }
        let told = Store.lastAlert
        var before: [String] = []
        if told.hasPrefix(day + "|") { before = String(told.dropFirst(day.count + 1)).components(separatedBy: "\n") }
        if now.allSatisfy({ before.contains($0) }) { return }
        before.removeAll { now.contains($0) }
        Store.lastAlert = day + "|" + (now + before).joined(separator: "\n")

        let who = others.joined(separator: L("name_separator"))
        let text = !youInside ? L("closing_others", who) : others.isEmpty ? L("closing_you_last") : L("closing_you_and", who)
        await notify(id: "closing", title: L("closing_title", closing["closing_time"].text), text: text, open: "presence")
    }

    /// A server from before alerts: anyone still signed in after midnight.
    private static func checkOldServer() async throws {
        let report = try await API.shared.presence()
        let names = report["inside"].array.map { $0["full_name"].text }
        guard report["is_night"].bool, !names.isEmpty else {
            Store.lastAlert = ""
            return
        }
        // Once per night and set of people: a new name notifies again, the same list does not.
        let key = String(report["now"].text.prefix(10)) + "|" + names.joined(separator: ",")
        if key == Store.lastAlert { return }
        Store.lastAlert = key
        await notify(id: "closing", title: P("late_title", names.count),
                     text: L("late_text", names.joined(separator: L("name_separator"))), open: "presence")
    }

    // MARK: - a student's phone

    private static func checkStudent() async throws {
        let me = try await API.shared.studentMe()
        await passage(me["last_passage"])
        await announcement(me["latest_announcement"])
        let reply = me["latest_reply"]
        guard me["unread_messages"].intValue > 0, reply.isObject else { return }
        let key = "reply:\(reply["id"].intValue)"
        if key == Store.lastMessage { return }
        Store.lastMessage = key
        await notify(id: "message", title: L("notify_reply_title", reply["author_name"].text("?")), text: reply["body"].text,
                     open: "messages")
    }

    /// "Signed in at 6:02 PM · Front door", once per sign-in or sign-out, while it is fresh.
    private static func passage(_ passage: JSON) async {
        let told = Store.lastPassage
        let id = passage.isObject ? passage["id"].intValue : 0
        guard id > told else { return }
        Store.lastPassage = id
        guard told >= 0, let at = passage["at"].date, Date().timeIntervalSince(at) <= passageFresh else { return }
        let time = Format.time(at)
        let camera = passage["camera"].string
        let title: String
        let text: String
        if passage["direction"].string == "in" {
            title = L("notify_signed_in", time)
            text = camera ?? L("notify_signed_in_text")
        } else if passage["auto"].bool {
            title = L("notify_auto_out_title")
            text = L("notify_auto_out_text", time)
        } else {
            title = L("notify_signed_out", time)
            text = passage["by_mentor"].bool ? L("notify_signed_out_mentor") : camera ?? L("notify_signed_out_text")
        }
        await notify(id: "passage", title: title, text: text, open: "home")
    }

    /// A new announcement for this student, once.
    private static func announcement(_ announcement: JSON) async {
        let told = Store.lastAnnouncement
        let id = announcement.isObject ? announcement["id"].intValue : 0
        guard id > told else { return }
        Store.lastAnnouncement = id
        guard told >= 0 else { return }
        await notify(id: "announcement", title: L("notify_announcement_title", announcement["author_name"].text("?")),
                     text: announcement["body"].text, open: "messages")
    }

    /// The student has the conversation open: what is on screen needs no notification.
    static func sawReply(_ me: JSON) {
        let reply = me["latest_reply"]
        if reply.isObject { Store.lastMessage = "reply:\(reply["id"].intValue)" }
        UNUserNotificationCenter.current().removeDeliveredNotifications(withIdentifiers: ["message"])
    }

    /// One notification per kind: a newer one of the same kind replaces it.
    private static func notify(id: String, title: String, text: String, open: String) async {
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = text
        content.sound = .default
        content.threadIdentifier = id
        content.userInfo = ["open": open]
        let request = UNNotificationRequest(identifier: id, content: content, trigger: nil)
        try? await UNUserNotificationCenter.current().add(request)
    }
}
