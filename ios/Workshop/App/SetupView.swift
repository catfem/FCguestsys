import SwiftUI
import UIKit

/// First screen, and Settings: which workshop server to use (trusting a self-signed certificate
/// when the server has one), the account signed in on this phone, notifications, the app's
/// language and its updates.
struct SetupView: View {
    @EnvironmentObject private var state: AppState
    @Environment(\.dismiss) private var dismiss
    let fromApp: Bool

    @State private var address = Store.url ?? ""
    @State private var status = Store.url.map { L("setup_current", $0) } ?? ""
    @State private var statusIsError = false
    @State private var busy = false
    @State private var trust: (candidates: [String], index: Int, fingerprint: String)?
    @State private var showPassword = false
    @State private var alerts = Store.alerts
    @FocusState private var focused: Bool

    private var current: String? { Store.url }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                Crest(size: 64)
                Eyebrow(text: current == nil ? L("setup_kicker") : L("settings")).padding(.top, 24)
                Text(L("setup_title")).font(.system(size: 30, weight: .heavy)).foregroundStyle(Color.fg).padding(.top, 8)
                Text(L("setup_lede")).foregroundStyle(Color.muted).padding(.top, 12)
                    .fixedSize(horizontal: false, vertical: true)

                serverCard.padding(.top, 24)

                if current != nil, state.phase == .main || state.session != nil {
                    accountCard.padding(.top, 16)
                }
                alertsCard.padding(.top, 16)
                languageCard.padding(.top, 16)
                AppUpdatePanel().padding(.top, 16)
                PrivacyPanel().padding(.top, 16)
            }
            .padding(24)
            .frame(maxWidth: 640, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .scrollDismissesKeyboard(.interactively)
        .background(Backdrop())
        .toolbar {
            if fromApp {
                ToolbarItem(placement: .confirmationAction) {
                    Button(L("done")) { dismiss() }
                }
            }
        }
        .alert(L("cert_title"), isPresented: Binding(get: { trust != nil }, set: { if !$0 { trust = nil } }),
               presenting: trust) { trust in
            Button(L("cert_trust")) { check(trust.candidates, trust.index, pin: trust.fingerprint) }
            Button(L("cancel"), role: .cancel) { show("", error: false) }
        } message: { trust in
            Text(L("cert_message", trust.candidates[trust.index]) + "\n\n" + trust.fingerprint)
        }
        .sheet(isPresented: $showPassword) { PasswordSheet() }
    }

    // MARK: - server

    private var serverCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            Eyebrow(text: L("setup_label"))
            TextField(L("setup_hint"), text: $address)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .keyboardType(.URL)
                .submitLabel(.go)
                .font(.system(size: 17, design: .monospaced))
                .focused($focused)
                .onSubmit(startCheck)
                .padding(12)
                .background(Color.well.opacity(0.7), in: RoundedRectangle(cornerRadius: 12))
            if !status.isEmpty {
                Text(status).font(.footnote).foregroundStyle(statusIsError ? Color.dangerFg : Color.muted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Flow(spacing: 12) {
                Button {
                    startCheck()
                } label: {
                    if busy { ProgressView().tint(.fg) } else { Text(current == nil ? L("setup_connect") : L("setup_change")) }
                }
                .primaryButton()
                .disabled(busy)
                Button {
                    state.scan()
                } label: {
                    Label(L("scan_qr"), systemImage: "qrcode.viewfinder")
                }
                .secondaryButton()
            }
            .padding(.top, 4)
            Text(L("scan_setup_hint")).font(.footnote).foregroundStyle(Color.dim).padding(.top, 6)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(16)
        .glassCard()
    }

    private func startCheck() {
        guard !busy else { return }
        focused = false
        guard let cleaned = Store.clean(address) else {
            show(L("setup_empty"), error: true)
            return
        }
        // Without a scheme, try HTTPS first, then plain HTTP (common on a school network).
        let candidates = cleaned.hasPrefix("http://") || cleaned.hasPrefix("https://")
            ? [cleaned] : ["https://" + cleaned, "http://" + cleaned]
        check(candidates, 0, pin: Store.pin)
    }

    private func check(_ candidates: [String], _ index: Int, pin: String?) {
        let base = candidates[index]
        busy = true
        show(L("setup_checking", base), error: false)
        Task {
            do {
                let health = try await HTTP.send("GET", base + "/api/health", pin: pin, timeout: 10)
                let body = health.status == 200 ? try? JSON(data: health.body) : nil
                guard let body, body["status"].text == "ok" else {
                    fail(L("setup_not_server", base))
                    return
                }
                let config = try? await HTTP.send("GET", base + "/api/kiosk/config", pin: pin, timeout: 10)
                let team = config.flatMap { $0.status == 200 ? try? JSON(data: $0.body) : nil } ?? .empty
                let name = (team["team_number"].text + " " + team["team_name"].text).trimmingCharacters(in: .whitespaces)
                connected(base, pin: pin, team: name, version: body["version"].text("?"))
            } catch let untrusted as HTTP.UntrustedServer {
                busy = false
                trust = (candidates, index, untrusted.fingerprint)
            } catch {
                if index + 1 < candidates.count, !(error is APIError) {
                    check(candidates, index + 1, pin: pin)
                } else if error is URLError {
                    fail(L("setup_unreachable", base))
                } else {
                    fail(L("setup_not_server", base))
                }
            }
        }
    }

    private func connected(_ base: String, pin: String?, team: String, version: String) {
        busy = false
        let changed = base != Store.url
        Store.save(url: base, pin: pin) // a different server forgets the sign-in
        if changed { API.shared.reset() }
        show(L("setup_connected", team, version), error: false)
        address = base
        if fromApp, !changed {
            state.showSettings = false
            return
        }
        state.showSettings = false
        state.session = nil
        state.phase = .starting
        Task { await state.start() }
    }

    private func fail(_ message: String) {
        busy = false
        show(message, error: true)
    }

    private func show(_ message: String, error: Bool) {
        status = message
        statusIsError = error
    }

    // MARK: - account

    private var accountCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            Eyebrow(text: L("setup_account"))
            if let session = state.session {
                Text(L("setup_signed_in", session.name, Format.accountRole(session.role))).foregroundStyle(Color.fg)
                HStack(spacing: 12) {
                    Button(L("password_change")) { showPassword = true }.secondaryButton()
                    Button(L("sign_out")) { state.signOut() }.secondaryButton(.dangerFg)
                }
                .padding(.top, 4)
            } else {
                Text(L("setup_signed_out")).foregroundStyle(Color.muted)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(16)
        .glassCard()
    }

    // MARK: - alerts

    private var alertsCard: some View {
        Toggle(isOn: $alerts) {
            VStack(alignment: .leading, spacing: 4) {
                Text(L("setup_alerts")).font(.body.weight(.medium)).foregroundStyle(Color.fg)
                Text(L("ios_alerts_text")).font(.footnote).foregroundStyle(Color.muted)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .tint(.accent)
        .onChange(of: alerts) { _, on in
            Store.alerts = on
            if on { Alerts.askOnce(force: true) }
            Alerts.schedule()
        }
        .padding(16)
        .glassCard()
    }

    // MARK: - language

    private var languageCard: some View {
        HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                Text(L("ios_language")).font(.body.weight(.medium)).foregroundStyle(Color.fg)
                Text(L("ios_language_text")).font(.footnote).foregroundStyle(Color.muted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer()
            Button(L("ios_open_settings")) {
                if let url = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(url) }
            }
            .secondaryButton()
        }
        .padding(16)
        .glassCard()
    }
}

/// Current password, new password twice (Settings → Change password).
struct PasswordSheet: View {
    @EnvironmentObject private var state: AppState
    @Environment(\.dismiss) private var dismiss
    @State private var form = PasswordFields()
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Form {
                PasswordFieldsView(form: $form, temporary: false)
            }
            .onBackdrop()
            .navigationTitle(L("password_change"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(L("cancel")) { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(L("password_save")) { save() }.disabled(busy)
                }
            }
        }
    }

    private func save() {
        guard form.validate() else { return }
        busy = true
        Task {
            do {
                state.session = try await API.shared.changePassword(current: form.current, next: form.next)
                state.toast(L("password_changed"))
                dismiss()
            } catch {
                busy = false
                form.error = Errors.message(error)
            }
        }
    }
}

/// The three password boxes and what is wrong with them.
struct PasswordFields {
    var current = ""
    var next = ""
    var again = ""
    var error: String?

    /// Checks what can be checked here; the server checks the length.
    mutating func validate() -> Bool {
        if current.isEmpty || next.isEmpty {
            error = L("password_missing")
            return false
        }
        if next != again {
            error = L("password_mismatch")
            return false
        }
        error = nil
        return true
    }
}

struct PasswordFieldsView: View {
    @Binding var form: PasswordFields
    let temporary: Bool

    var body: some View {
        Section {
            SecureField(temporary ? L("password_temporary") : L("password_current"), text: $form.current)
                .textContentType(.password)
            SecureField(L("password_new"), text: $form.next).textContentType(.newPassword)
            SecureField(L("password_again"), text: $form.again).textContentType(.newPassword)
        } footer: {
            VStack(alignment: .leading, spacing: 6) {
                Text(L("password_rule"))
                if let error = form.error { Text(error).foregroundStyle(Color.dangerFg) }
            }
        }
        .rowBackground()
    }
}
