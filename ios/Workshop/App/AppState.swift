import SwiftUI
import UIKit

/// A QR code from the admin panel: fcguestsys://link?s=<server>&t=<one-time code>[&p=<pin>].
struct LinkCode: Identifiable, Equatable {
    let base: String
    let code: String
    let pin: String? // "AB:CD:..."
    /// The person pointed this app's own scanner at it (not another app opening the link).
    var fromScanner = false

    var id: String { base + code }

    static func parse(_ url: URL) -> LinkCode? {
        guard url.scheme?.lowercased() == "fcguestsys", url.host?.lowercased() == "link",
              let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems
        else { return nil }
        func value(_ name: String) -> String? { items.first { $0.name == name }?.value }
        guard let base = Store.clean(value("s")), base.hasPrefix("https://") || base.hasPrefix("http://"),
              let code = value("t"), (8...100).contains(code.count)
        else { return nil }
        var pin: String?
        if let text = value("p"), !text.isEmpty {
            guard let parsed = Store.pinFromQR(text) else { return nil }
            pin = parsed
        }
        return LinkCode(base: base, code: code, pin: pin)
    }
}

enum MainTab: Hashable {
    case overview, presence, people, more
}

/// Where the app is: setting up, signing in, the mentor tabs or a student's phone; plus the
/// things any screen may show (a toast, a confirmation, a link being opened).
@MainActor
final class AppState: ObservableObject {
    static let shared = AppState()

    enum Phase: Equatable {
        case starting
        case setup
        case login(notice: String?)
        case choosePassword
        case offline(String)
        case main
        case student
        /// A mentor unlinked this student's phone.
        case studentGone
    }

    @Published var phase: Phase = .starting
    @Published var session: Session?
    @Published var tab: MainTab = .overview
    @Published var toastText: String?
    @Published var link: LinkCode?
    /// The admin panel's sign-in QR code: sign that computer in as this account (SignInView).
    @Published var signInCode: SignInCode?
    @Published var showSettings = false
    @Published var showScanner = false
    /// A page to open, from a notification: the tabs on screen take it (MainTabs, StudentTabs).
    @Published var screenRequest: String?

    private var toastTask: Task<Void, Never>?
    private var observers: [NSObjectProtocol] = []

    private init() {
        observers.append(NotificationCenter.default.addObserver(forName: .signedOut, object: nil, queue: .main) { _ in
            Task { @MainActor in AppState.shared.sessionEnded() }
        })
        observers.append(NotificationCenter.default.addObserver(forName: .studentGone, object: nil, queue: .main) { _ in
            Task { @MainActor in AppState.shared.studentGone() }
        })
    }

    var canEdit: Bool { session?.canEdit ?? false }
    var isAdmin: Bool { session?.isAdmin ?? false }

    // MARK: - where to go

    /// Launch arguments used once: `-link <fcguestsys://link?...>` (as if scanned; CI uses it for
    /// screenshots), `-screen <name>` (open a page), `-noPrompts YES` (no permission questions).
    private var launchLinkUsed = false
    private var launchScreenUsed = false

    /// The page named by `-screen`, the first time it is asked for.
    func launchScreen() -> String? {
        guard !launchScreenUsed, let screen = UserDefaults.standard.string(forKey: "screen") else { return nil }
        launchScreenUsed = true
        return screen
    }

    static var noPrompts: Bool { UserDefaults.standard.bool(forKey: "noPrompts") }

    /// Decide the first screen: setup, a student's phone, the sign-in or the app.
    func start() async {
        if !launchLinkUsed, let text = UserDefaults.standard.string(forKey: "link"), let url = URL(string: text),
           var code = LinkCode.parse(url) {
            launchLinkUsed = true
            code.fromScanner = true
            link = code
        }
        guard Store.url != nil else {
            phase = .setup
            return
        }
        if Store.student != nil {
            phase = .student
            Alerts.schedule()
            return
        }
        if let session = API.shared.session, !session.mustChangePassword {
            self.session = session
            phase = .main
            return
        }
        // "Signed out" only when there was a sign-in to lose; the first start just asks.
        let hadSession = Cookies.shared.has(Cookies.session)
        do {
            let checked = try await API.shared.checkSession()
            session = checked
            if let checked {
                phase = checked.mustChangePassword ? .choosePassword : .main
            } else {
                phase = .login(notice: hadSession ? L("notice_expired") : nil)
            }
        } catch {
            if let api = error as? APIError, api.signedOut {
                phase = .login(notice: L("notice_expired"))
            } else {
                phase = .offline(Errors.message(error))
            }
        }
        if phase == .main { Alerts.schedule() }
    }

    /// A call found the sign-in gone.
    func sessionEnded() {
        session = nil
        switch phase {
        case .main, .choosePassword, .offline: phase = .login(notice: L("notice_expired"))
        default: break
        }
    }

    /// A mentor unlinked this phone, or the student was deleted: no page can load any more.
    func studentGone() {
        guard phase == .student else { return }
        Store.setStudent(nil)
        Cookies.shared.clear(Cookies.student)
        Alerts.schedule()
        phase = .studentGone
    }

    /// The student unlinked this phone themselves: back to the start (the sign-in).
    func studentUnlinked() {
        Store.setStudent(nil)
        Cookies.shared.clear(Cookies.student)
        Alerts.schedule()
        phase = .starting
        Task { await start() }
    }

    /// A student signed in with their own login (or a mentor's QR code): this phone is theirs now.
    func studentSignedIn(_ student: JSON) {
        session = nil
        Store.setStudent(student)
        phase = .student
        Alerts.schedule()
        Alerts.askOnce()
    }

    func signedIn(_ session: Session) {
        self.session = session
        Store.setStudent(nil)
        phase = session.mustChangePassword ? .choosePassword : .main
        if phase == .main {
            tab = .overview
            Alerts.schedule()
            Alerts.askOnce()
        }
    }

    func signOut() {
        confirm(L("sign_out_confirm"), yes: L("sign_out")) {
            Task {
                await API.shared.logout()
                self.session = nil
                self.showSettings = false
                self.phase = .login(notice: nil)
            }
        }
    }

    /// Open the QR scanner (closing Settings or a link sheet first: one screen at a time).
    func scan() {
        guard showSettings || link != nil || signInCode != nil else {
            showScanner = true
            return
        }
        showSettings = false
        link = nil
        signInCode = nil
        Task {
            try? await Task.sleep(nanoseconds: 650_000_000)
            showScanner = true
        }
    }

    /// Open a fcguestsys:// link from another app (or the camera).
    func open(_ url: URL) {
        guard url.scheme?.lowercased() == "fcguestsys" else { return }
        if let code = LinkCode.parse(url) {
            showScanner = false
            link = code
        } else if let code = SignInCode.parse(url) {
            showScanner = false
            signInCode = code
        } else {
            toast(L("link_bad"))
        }
    }

    // MARK: - messages on screen

    /// A short message at the bottom of the screen, above sheets too (Overlay.swift).
    func toast(_ text: String) {
        ToastWindow.show()
        UIAccessibility.post(notification: .announcement, argument: text)
        toastTask?.cancel()
        withAnimation(.spring(duration: 0.3)) { toastText = text }
        toastTask = Task {
            try? await Task.sleep(nanoseconds: 3_800_000_000)
            if Task.isCancelled { return }
            withAnimation(.easeOut(duration: 0.25)) { self.toastText = nil }
        }
    }

    /// "Are you sure?" with what happens, over whatever is on screen (a sheet too), once any
    /// sheet or dialog that is closing has gone.
    func confirm(_ title: String, message: String? = nil, yes: String, destructive: Bool = false,
                 action: @escaping () -> Void) {
        let alert = UIAlertController(title: title, message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: L("cancel"), style: .cancel))
        alert.addAction(UIAlertAction(title: yes, style: destructive ? .destructive : .default) { _ in action() })
        alert.view.tintColor = UIColor(Color.accentFg)
        Overlay.present(alert)
    }

    /// Photos added to `person` that the server took for someone else on file (409
    /// face_registered): ask whether they really are `person`, and if so run `again` (the same
    /// request with "anyway"). Someone the kiosk keeps calling by another name needs exactly such
    /// photos of their own. Any other error shows as a toast, as `act` shows it.
    func lookAlike(_ error: Error, person: String, again: @escaping () -> Void) {
        guard let api = error as? APIError, api.code == "face_registered" else {
            if let api = error as? APIError, api.signedOut { return }
            toast(Errors.message(error))
            return
        }
        let name = api.params["name"].text("?")
        confirm(L("look_alike_title", name), message: L("look_alike_text", name, person),
                yes: L("look_alike_confirm"), action: again)
    }

    /// What the admin panel lists this phone as.
    static var deviceName: String {
        let name = UIDevice.current.name.trimmingCharacters(in: .whitespaces)
        let model = UIDevice.current.model
        let shown = name.isEmpty || name == model ? "\(model) (iOS \(UIDevice.current.systemVersion))" : name
        return String(shown.prefix(80))
    }
}
