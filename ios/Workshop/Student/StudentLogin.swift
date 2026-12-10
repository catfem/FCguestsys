import SwiftUI

/// The student's own login, on the home tab: a username and password of their choice for the
/// team website, and for signing the app in on another phone. Make one, or change its username or
/// password (the current password confirms either).
struct StudentLoginPanel: View {
    /// {"username" (nil: none yet), "must_change_password"}.
    let login: JSON
    /// Reloads the page after a change.
    let changed: () -> Void
    @State private var sheet: StudentLoginSheet.Kind?

    var body: some View {
        let username = login["username"].string
        let temporary = login["must_change_password"].bool
        VStack(alignment: .leading, spacing: 0) {
            StudentHeading(L("student_login_title"))
            if let username {
                Mono(L("student_login_username", username), color: .fg)
                Text(temporary ? L("student_login_temporary") : L("student_login_text"))
                    .foregroundStyle(temporary ? Color.accentFg : Color.muted)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.top, 8)
                VStack(alignment: .leading, spacing: 10) {
                    Button(L("student_login_change_username")) { sheet = .username }.secondaryButton()
                    if temporary {
                        Button(L("password_change")) { sheet = .password }.primaryButton()
                    } else {
                        Button(L("password_change")) { sheet = .password }.secondaryButton()
                    }
                }
                .padding(.top, 14)
            } else {
                Text(L("student_login_none")).foregroundStyle(Color.muted)
                    .fixedSize(horizontal: false, vertical: true)
                Button(L("student_login_make")) { sheet = .make }.primaryButton().padding(.top, 14)
            }
        }
        .sheet(item: $sheet) { kind in
            StudentLoginSheet(kind: kind, username: username ?? "", temporary: temporary, done: changed)
        }
    }
}

/// Make a login, or change its username or password. Errors show inline, under the boxes.
private struct StudentLoginSheet: View {
    enum Kind: String, Identifiable {
        case make, username, password
        var id: String { rawValue }
    }

    let kind: Kind
    let username: String
    let temporary: Bool
    let done: () -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var name = ""
    @State private var password = ""
    @State private var again = ""
    @State private var form = PasswordFields()
    @State private var problem: String?
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Form {
                switch kind {
                case .make: makeFields
                case .username: usernameFields
                case .password: PasswordFieldsView(form: $form, temporary: temporary)
                }
            }
            .onBackdrop()
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(L("cancel")) { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(kind == .password ? L("password_save") : L("save"), action: save).disabled(busy)
                }
            }
        }
        .onAppear { if kind == .username { name = username } }
    }

    private var title: String {
        switch kind {
        case .make: return L("student_login_make")
        case .username: return L("student_login_change_username")
        case .password: return L("password_change")
        }
    }

    private var makeFields: some View {
        Section {
            TextField(L("login_username"), text: $name)
                .textContentType(.username)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
            SecureField(L("login_password"), text: $password).textContentType(.newPassword)
            SecureField(L("student_login_password_again"), text: $again).textContentType(.newPassword)
        } footer: {
            VStack(alignment: .leading, spacing: 6) {
                Text(L("student_login_username_rule"))
                Text(L("password_rule"))
                if let problem { Text(problem).foregroundStyle(Color.dangerFg) }
            }
        }
        .rowBackground()
    }

    private var usernameFields: some View {
        Section {
            TextField(L("student_login_new_username"), text: $name)
                .textContentType(.username)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
            SecureField(L("password_current"), text: $password).textContentType(.password)
        } footer: {
            VStack(alignment: .leading, spacing: 6) {
                Text(L("student_login_username_rule"))
                if let problem { Text(problem).foregroundStyle(Color.dangerFg) }
            }
        }
        .rowBackground()
    }

    /// Checks what can be checked here; the server checks the rest.
    private func valid() -> Bool {
        let trimmed = name.trimmingCharacters(in: .whitespaces)
        switch kind {
        case .password:
            return form.validate()
        case .make:
            if trimmed.count < 2 { problem = L("account_username_short") }
            else if password.isEmpty { problem = L("password_missing") }
            else if password != again { problem = L("student_login_mismatch") }
            else { problem = nil }
        case .username:
            if trimmed.count < 2 { problem = L("account_username_short") }
            else if password.isEmpty { problem = L("student_login_password_first") }
            else { problem = nil }
        }
        return problem == nil
    }

    private func save() {
        guard !busy, valid() else { return }
        busy = true
        let trimmed = name.trimmingCharacters(in: .whitespaces)
        Task {
            do {
                switch kind {
                case .make:
                    _ = try await API.shared.studentMakeLogin(username: trimmed, password: password)
                    AppState.shared.toast(L("student_login_made"))
                case .username:
                    _ = try await API.shared.studentChangeLogin(current: password, username: trimmed, newPassword: nil)
                    AppState.shared.toast(L("student_login_username_changed"))
                case .password:
                    _ = try await API.shared.studentChangeLogin(current: form.current, username: nil, newPassword: form.next)
                    AppState.shared.toast(L("student_login_password_changed"))
                }
                done()
                dismiss()
            } catch {
                busy = false
                if kind == .password { form.error = Errors.message(error) } else { problem = Errors.message(error) }
            }
        }
    }
}
