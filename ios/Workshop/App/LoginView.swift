import SwiftUI

/// Sign in with your own account. Someone with a temporary password chooses their own next. A
/// student's own login puts the app in student mode on this phone, as a mentor's QR code would.
struct LoginView: View {
    @EnvironmentObject private var state: AppState
    let notice: String?

    @State private var username = Store.lastUsername
    @State private var password = ""
    @State private var error: String?
    @State private var busy = false
    @FocusState private var focus: Field?

    private enum Field { case username, password }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                Crest(size: 64)
                Eyebrow(text: Store.url ?? "").padding(.top, 24)
                Text(L("login_title")).font(.system(size: 32, weight: .heavy)).foregroundStyle(Color.fg).padding(.top, 8)
                Text(L("login_lede")).foregroundStyle(Color.muted).padding(.top, 12)
                    .fixedSize(horizontal: false, vertical: true)
                if let notice {
                    Text(notice).foregroundStyle(Color.accentFg).padding(.top, 16)
                }

                VStack(alignment: .leading, spacing: 14) {
                    VStack(alignment: .leading, spacing: 6) {
                        Eyebrow(text: L("login_username"))
                        TextField("", text: $username)
                            .textContentType(.username)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .submitLabel(.next)
                            .focused($focus, equals: .username)
                            .onSubmit { focus = .password }
                            .fieldBox()
                    }
                    VStack(alignment: .leading, spacing: 6) {
                        Eyebrow(text: L("login_password"))
                        SecureField("", text: $password)
                            .textContentType(.password)
                            .submitLabel(.go)
                            .focused($focus, equals: .password)
                            .onSubmit(signIn)
                            .fieldBox()
                    }
                    if let error {
                        Text(error).font(.footnote).foregroundStyle(Color.dangerFg).fixedSize(horizontal: false, vertical: true)
                    }
                    Button(action: signIn) {
                        if busy { ProgressView().tint(.fg).frame(maxWidth: .infinity) } else {
                            Text(L("login_sign_in")).frame(maxWidth: .infinity)
                        }
                    }
                    .primaryButton()
                    .controlSize(.large)
                    .disabled(busy)
                }
                .padding(16)
                .glassCard()
                .padding(.top, 28)

                VStack(alignment: .leading, spacing: 12) {
                    Text(L("scan_setup_hint")).font(.footnote).foregroundStyle(Color.muted)
                        .fixedSize(horizontal: false, vertical: true)
                    Button { state.scan() } label: { Label(L("scan_qr"), systemImage: "qrcode.viewfinder") }
                        .secondaryButton()
                    Text(L("login_other_server")).font(.footnote).foregroundStyle(Color.muted).padding(.top, 12)
                        .fixedSize(horizontal: false, vertical: true)
                    Button { state.showSettings = true } label: { Label(L("settings"), systemImage: "gearshape") }
                        .secondaryButton()
                }
                .padding(.top, 28)
            }
            .padding(24)
            .frame(maxWidth: 560, alignment: .leading)
            .frame(maxWidth: .infinity)
        }
        .scrollDismissesKeyboard(.interactively)
        .onAppear { focus = username.isEmpty ? .username : .password }
    }

    private func signIn() {
        guard !busy else { return }
        let name = username.trimmingCharacters(in: .whitespaces)
        guard !name.isEmpty, !password.isEmpty else {
            error = L("login_missing")
            return
        }
        busy = true
        error = nil
        Task {
            do {
                let result = try await API.shared.login(name, password, deviceName: AppState.deviceName)
                Store.lastUsername = name
                busy = false
                switch result {
                case .account(let session): state.signedIn(session)
                case .student(let student): state.studentSignedIn(student)
                }
            } catch {
                busy = false
                self.error = Errors.message(error)
            }
        }
    }
}

/// A temporary password: choose your own before anything else.
struct ChoosePasswordView: View {
    @EnvironmentObject private var state: AppState
    @State private var form = PasswordFields()
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(alignment: .leading, spacing: 8) {
                        Crest(size: 48)
                        Text(L("password_forced_title")).font(.title2.weight(.heavy)).foregroundStyle(Color.fg)
                        Text(L("password_forced_text")).font(.subheadline).foregroundStyle(Color.muted)
                    }
                    .listRowBackground(Color.clear)
                }
                PasswordFieldsView(form: $form, temporary: true)
                Section {
                    Button(action: save) {
                        if busy { ProgressView() } else { Text(L("password_save")).frame(maxWidth: .infinity) }
                    }
                    .primaryButton()
                    .disabled(busy)
                    .listRowBackground(Color.clear)
                    Button(L("sign_out"), role: .destructive) {
                        Task {
                            await API.shared.logout()
                            state.session = nil
                            state.phase = .login(notice: nil)
                        }
                    }
                    .frame(maxWidth: .infinity)
                    .listRowBackground(Color.clear)
                }
            }
            .onBackdrop()
        }
    }

    private func save() {
        guard !busy, form.validate() else { return }
        busy = true
        Task {
            do {
                let result = try await API.shared.choosePassword(current: form.current, next: form.next,
                                                                 deviceName: AppState.deviceName)
                state.toast(L("password_changed"))
                switch result {
                case .account(let session): state.signedIn(session)
                case .student(let student): state.studentSignedIn(student)
                }
            } catch {
                busy = false
                form.error = Errors.message(error)
            }
        }
    }
}

extension View {
    /// A text box on the glass: a darker well with rounded corners.
    func fieldBox() -> some View {
        padding(12)
            .background(Color.well.opacity(0.7), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Color.rule, lineWidth: 1))
    }
}
