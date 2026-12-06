import SwiftUI
import UIKit

/// Shows UIKit alerts over whatever is on screen. SwiftUI's own `.alert` only shows from the
/// view it is attached to, so one attached to the root stays hidden under an open sheet, and
/// cannot appear while a sheet or dialog is still closing.
@MainActor
enum Overlay {
    static var scene: UIWindowScene? {
        let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
        return scenes.first { $0.activationState == .foregroundActive } ?? scenes.first
    }

    /// The screen on top: the root, or the sheet or cover it presents (not one that is closing).
    static func top() -> UIViewController? {
        let windows = scene?.windows.filter { !($0 is PassthroughWindow) } ?? []
        var top = (windows.first { $0.isKeyWindow } ?? windows.first)?.rootViewController
        while let next = top?.presentedViewController, !next.isBeingDismissed { top = next }
        return top
    }

    /// Present once nothing is moving; tries for about three seconds.
    static func present(_ controller: UIViewController, attempt: Int = 0) {
        guard let top = top() else { return }
        let busy = top.isBeingPresented || top.transitionCoordinator != nil
            || (top.presentedViewController?.isBeingDismissed ?? false)
        if busy {
            if attempt < 30 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) { present(controller, attempt: attempt + 1) }
            }
            return
        }
        top.present(controller, animated: true)
    }
}

/// A window that never takes touches: the toast floats above sheets and the scanner.
final class PassthroughWindow: UIWindow {
    override func hitTest(_ point: CGPoint, with event: UIEvent?) -> UIView? { nil }
}

/// The window that shows `AppState.toastText`.
@MainActor
enum ToastWindow {
    private static var window: PassthroughWindow?

    static func show() {
        guard window == nil, let scene = Overlay.scene else { return }
        let host = UIHostingController(rootView: ToastView().environmentObject(AppState.shared))
        host.view.backgroundColor = .clear
        let window = PassthroughWindow(windowScene: scene)
        window.windowLevel = .alert + 1
        window.rootViewController = host
        window.isHidden = false
        self.window = window
    }
}

private struct ToastView: View {
    @EnvironmentObject private var state: AppState

    var body: some View {
        ZStack(alignment: .bottom) {
            Color.clear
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
                    .accessibilityAddTraits(.isStaticText)
            }
        }
        .preferredColorScheme(.dark)
        .allowsHitTesting(false)
    }
}
