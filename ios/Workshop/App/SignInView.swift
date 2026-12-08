import SwiftUI

/// The admin panel's sign-in page as a QR code: fcguestsys://signin?c=<one-time code>.
struct SignInCode: Identifiable, Equatable {
    let code: String
    var id: String { code }

    static func parse(_ url: URL) -> SignInCode? {
        guard url.scheme?.lowercased() == "fcguestsys", url.host?.lowercased() == "signin",
              let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems,
              let code = items.first(where: { $0.name == "c" })?.value, (8...100).contains(code.count)
        else { return nil }
        return SignInCode(code: code)
    }
}

/// Signs the admin panel on a computer in as this app's account (mentors and admins). It shows
/// which computer asked, and asks first.
struct SignInView: View {
    @EnvironmentObject private var state: AppState
    @Environment(\.dismiss) private var dismiss
    let request: SignInCode

    @State private var look: JSON?
    @State private var working = true
    @State private var problem: String?

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Crest(size: 64)
                    Eyebrow(text: L("signin_kicker")).padding(.top, 10)
                    if let problem {
                        Text(L("signin_failed")).font(.system(size: 30, weight: .heavy)).foregroundStyle(Color.fg)
                        Text(problem).foregroundStyle(Color.muted).fixedSize(horizontal: false, vertical: true)
                        HStack(spacing: 12) {
                            Button(L("link_scan_again")) { state.scan() }.primaryButton()
                            Button(L("cancel")) { dismiss() }.secondaryButton()
                        }
                        .padding(.top, 14)
                    } else if working || look == nil {
                        Text(L("signin_checking")).font(.system(size: 30, weight: .heavy)).foregroundStyle(Color.fg)
                        ProgressView().tint(.muted).padding(.top, 12)
                    } else if let look {
                        Text(L("signin_title")).font(.system(size: 30, weight: .heavy)).foregroundStyle(Color.fg)
                        Text(computer(look)).font(.system(size: 17, design: .monospaced)).foregroundStyle(Color.accentFg)
                        Text(look["local"].bool ? L("signin_from_workshop") : L("signin_from_internet"))
                            .font(.footnote).foregroundStyle(Color.muted)
                        Text(L("signin_as", state.session?.name ?? "")).foregroundStyle(Color.muted)
                            .fixedSize(horizontal: false, vertical: true)
                        Text(L("signin_warning")).foregroundStyle(Color.dangerFg)
                            .fixedSize(horizontal: false, vertical: true)
                        HStack(spacing: 12) {
                            Button(L("signin_approve"), action: approve).primaryButton()
                            Button(L("cancel")) { dismiss() }.secondaryButton()
                        }
                        .padding(.top, 14)
                    }
                }
                .padding(24)
                .frame(maxWidth: 560, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .background(Backdrop())
        }
        .task { await load() }
    }

    /// "Chrome on Windows", or as much of it as the server could tell.
    private func computer(_ look: JSON) -> String {
        switch (look["browser"].string, look["system"].string) {
        case let (browser?, system?): return L("signin_browser", browser, system)
        case let (browser?, nil): return browser
        case let (nil, system?): return system
        default: return L("signin_unknown_browser")
        }
    }

    private func load() async {
        guard Store.url != nil, Store.student == nil else {
            problem = L("signin_need_account")
            return
        }
        do {
            let session = try await API.shared.checkSession()
            guard let session, session.canEdit else {
                problem = L("signin_need_account")
                return
            }
            state.session = session
            look = try await API.shared.qrSignInLook(request.code)
            working = false
        } catch {
            problem = Errors.message(error)
        }
    }

    private func approve() {
        working = true
        Task {
            do {
                try await API.shared.qrSignInApprove(request.code)
                state.toast(L("signin_done"))
                dismiss()
            } catch {
                problem = Errors.message(error)
            }
        }
    }
}
