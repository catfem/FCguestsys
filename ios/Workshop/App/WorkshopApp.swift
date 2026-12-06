import SwiftUI
import UserNotifications

@main
struct WorkshopApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @StateObject private var state = AppState.shared
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(state)
                .preferredColorScheme(.dark)
                .tint(.accent)
                .onOpenURL { state.open($0) }
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active {
                Task { await Alerts.check(foreground: true) }
                Task { await AppUpdates.check() }
            }
            if phase == .background { Alerts.schedule() }
        }
        .backgroundTask(.appRefresh(Alerts.taskID)) {
            await Alerts.check(foreground: false)
            await MainActor.run { Alerts.schedule() }
        }
    }
}

/// Notifications show while the app is open too, and tapping one opens the right tab.
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .sound, .list])
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        let target = response.notification.request.content.userInfo["open"] as? String
        Task { @MainActor in
            Alerts.opened(target)
            completionHandler()
        }
    }
}

struct RootView: View {
    @EnvironmentObject private var state: AppState

    var body: some View {
        ZStack(alignment: .bottom) {
            Backdrop()
            content
            if let text = state.toastText {
                Text(text)
                    .font(.subheadline.weight(.medium))
                    .foregroundStyle(Color.fg)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 18)
                    .padding(.vertical, 12)
                    .glassCard(radius: 22)
                    .padding(.horizontal, 24)
                    .padding(.bottom, 96)
                    .transition(.move(edge: .bottom).combined(with: .opacity))
                    .onTapGesture { state.toastText = nil }
                    .accessibilityAddTraits(.isStaticText)
            }
        }
        .task { await state.start() }
        .alert(state.confirmation?.title ?? "", isPresented: Binding(
            get: { state.confirmation != nil }, set: { if !$0 { state.confirmation = nil } }
        ), presenting: state.confirmation) { confirmation in
            Button(confirmation.yes, role: confirmation.destructive ? .destructive : nil) { confirmation.action() }
            Button(L("cancel"), role: .cancel) {}
        } message: { confirmation in
            if let message = confirmation.message { Text(message) }
        }
        .sheet(item: $state.link) { link in
            LinkView(link: link)
        }
        .fullScreenCover(isPresented: $state.showScanner) {
            ScannerView()
        }
        .sheet(isPresented: $state.showSettings) {
            NavigationStack { SetupView(fromApp: true) }
        }
    }

    @ViewBuilder
    private var content: some View {
        switch state.phase {
        case .starting:
            VStack(spacing: 20) {
                Crest(size: 88)
                ProgressView().tint(.muted)
            }
        case .setup:
            NavigationStack { SetupView(fromApp: false) }
        case let .login(notice):
            LoginView(notice: notice)
        case .choosePassword:
            ChoosePasswordView()
        case let .offline(message):
            OfflineView(message: message)
        case .main:
            MainTabs()
        case .student:
            StudentTabs()
        }
    }
}

/// "Can't reach the server", with Try again and Settings.
struct OfflineView: View {
    @EnvironmentObject private var state: AppState
    let message: String

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Spacer()
            Eyebrow(text: L("app_name"))
            Text(L("offline_title")).font(.system(size: 28, weight: .heavy)).foregroundStyle(Color.fg)
            Text(message).foregroundStyle(Color.muted).fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 12) {
                Button(L("try_again")) {
                    state.phase = .starting
                    Task { await state.start() }
                }
                .primaryButton()
                Button(L("settings")) { state.showSettings = true }.secondaryButton()
            }
            .padding(.top, 12)
            Spacer()
        }
        .padding(28)
        .frame(maxWidth: 560, alignment: .leading)
    }
}
