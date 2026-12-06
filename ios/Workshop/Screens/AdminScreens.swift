import SwiftUI
import UIKit

/// Who can sign in to the admin panel and the app, and as what (admins only).
struct AccountsScreen: View {
    @EnvironmentObject private var state: AppState
    @StateObject private var loader = Loader { try await API.shared.accounts().array }
    @State private var managing: JSON?
    @State private var adding = false
    @State private var renaming: JSON?
    @State private var newName = ""
    @State private var choosingRole: JSON?
    @State private var choosingProfile: JSON?

    private static let roles = ["admin", "mentor", "viewer"]

    var body: some View {
        Loaded(loader) { accounts in
            List {
                Section {
                    Text(L("accounts_lede")).font(.subheadline).foregroundStyle(Color.muted).listRowBackground(Color.clear)
                }
                Section {
                    ForEach(accounts.indices, id: \.self) { index in
                        let account = accounts[index]
                        Button { managing = account } label: { row(account) }.rowBackground()
                    }
                } header: {
                    Header(L("accounts_title"), note: P("accounts_count", accounts.count))
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("accounts_title"))
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { adding = true } label: { Image(systemName: "person.badge.plus") }.accessibilityLabel(L("account_add"))
            }
        }
        .confirmationDialog(managing.map { name($0) } ?? "", isPresented: Binding(get: { managing != nil }, set: { if !$0 { managing = nil } }),
                            titleVisibility: .visible, presenting: managing) { account in
            actions(account)
        }
        .alert(L("account_rename"), isPresented: Binding(get: { renaming != nil }, set: { if !$0 { renaming = nil } }), presenting: renaming) { account in
            TextField(L("account_display_name"), text: $newName)
            Button(L("cancel"), role: .cancel) {}
            Button(L("save")) { update(account, ["display_name": newName.trimmingCharacters(in: .whitespaces)]) }
        }
        .confirmationDialog(L("account_role"), isPresented: Binding(get: { choosingRole != nil }, set: { if !$0 { choosingRole = nil } }),
                            titleVisibility: .visible, presenting: choosingRole) { account in
            ForEach(Self.roles, id: \.self) { role in
                Button(Format.accountRole(role) + (account["role"].string == role ? " ✓" : "")) {
                    if account["role"].string != role { update(account, ["role": role]) }
                }
            }
            Button(L("cancel"), role: .cancel) {}
        } message: { _ in
            Text(Self.roles.map { Format.accountRole($0) + ": " + roleHelp($0) }.joined(separator: "\n"))
        }
        .sheet(item: Binding(get: { choosingProfile.map(Picked.init) }, set: { if $0 == nil { choosingProfile = nil } })) { picked in
            PersonPicker(title: L("account_profile_title", name(picked.account)), type: "user",
                         suggested: picked.account["person_id"].int) { person in
                update(picked.account, ["person_id": person["id"].intValue])
            }
        }
        .sheet(isPresented: $adding) {
            NewAccountSheet { who, result in
                Task { await loader.load() }
                showPassword(who, result["temporary_password"].text)
            }
        }
    }

    /// The account the profile picker is for (a sheet needs something Identifiable).
    private struct Picked: Identifiable {
        let account: JSON
        var id: Int { account["id"].intValue }
    }

    private var me: String { state.session?.username ?? "" }

    private func name(_ account: JSON) -> String {
        account["display_name"].string ?? account["username"].text("?")
    }

    private func row(_ account: JSON) -> some View {
        let username = account["username"].text("?")
        let display = account["display_name"].string
        let named = display != nil && display != username
        let last = account["last_login_at"].date
        var under = (named ? username + " · " : "") + (last == nil ? L("account_never") : L("account_last", Format.when(last)))
        if let person = account["person_name"].string { under += "\n" + L("account_profile_line", person) }
        var title = named ? display! : username
        if username == me { title = L("account_you", title) }
        return Row(title: title, subtitle: under, trailing: {
            VStack(alignment: .trailing, spacing: 4) {
                Badge(text: Format.accountRole(account["role"].string), tone: account["role"].string == "admin" ? .accent : .neutral)
                if !account["is_active"].bool {
                    Badge(text: L("account_disabled"), tone: .danger)
                } else if account["must_change_password"].bool {
                    Badge(text: L("account_temporary"), tone: .neutral)
                }
            }
        })
    }

    @ViewBuilder
    private func actions(_ account: JSON) -> some View {
        let who = name(account)
        let mine = account["username"].string == me
        Button(L("account_rename")) {
            newName = who
            renaming = account
        }
        Button(L("account_profile")) { choosingProfile = account }
        if !mine {
            Button(L("account_role")) { choosingRole = account }
            Button(L("account_reset")) {
                state.confirm(L("account_reset_title", who), message: L("account_reset_text"), yes: L("account_reset")) {
                    act({ try await API.shared.resetPassword(account["id"].intValue) }) { result in
                        showPassword(who, result["temporary_password"].text)
                        Task { await loader.load() }
                    }
                }
            }
            let active = account["is_active"].bool
            Button(active ? L("account_disable") : L("account_enable")) { update(account, ["is_active": !active]) }
            Button(L("account_delete"), role: .destructive) {
                state.confirm(L("account_delete_title", who), message: L("account_delete_text"), yes: L("delete"), destructive: true) {
                    act({ try await API.shared.deleteAccount(account["id"].intValue) }) { _ in Task { await loader.load() } }
                }
            }
        }
        Button(L("cancel"), role: .cancel) {}
    }

    /// The temporary password, shown once: the person chooses their own when they first sign in.
    private func showPassword(_ who: String, _ password: String) {
        let alert = UIAlertController(title: L("account_password_title"),
                                      message: L("account_password_text", who) + "\n\n" + password, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: L("copy"), style: .default) { _ in
            UIPasteboard.general.string = password
            AppState.shared.toast(L("copied"))
        })
        alert.addAction(UIAlertAction(title: L("done"), style: .cancel))
        alert.view.tintColor = UIColor(Color.accentFg)
        Overlay.present(alert)
    }

    private func roleHelp(_ role: String) -> String {
        switch role {
        case "admin": return L("account_role_admin_help")
        case "mentor": return L("account_role_mentor_help")
        default: return L("account_role_viewer_help")
        }
    }

    private func update(_ account: JSON, _ changes: [String: Any]) {
        act({ try await API.shared.updateAccount(account["id"].intValue, changes) }) { _ in Task { await loader.load() } }
    }
}

/// A new account: username, the name shown, and a role. The server answers with a temporary
/// password, shown once.
struct NewAccountSheet: View {
    @Environment(\.dismiss) private var dismiss
    let created: (String, JSON) -> Void
    @State private var username = ""
    @State private var display = ""
    @State private var role = "mentor"
    @State private var problem: String?
    @State private var saving = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(L("login_username"), text: $username, prompt: Text(verbatim: "chen"))
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .rowBackground()
                    TextField(L("account_display_name"), text: $display).rowBackground()
                }
                Section {
                    Picker(L("account_role"), selection: $role) {
                        ForEach(["admin", "mentor", "viewer"], id: \.self) { Text(Format.accountRole($0)).tag($0) }
                    }
                    .pickerStyle(.segmented)
                    .listRowBackground(Color.clear)
                } header: {
                    Header(L("account_role"))
                } footer: {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(L("account_add_help"))
                        if let problem { Text(problem).foregroundStyle(Color.dangerFg) }
                    }
                    .font(.footnote)
                    .foregroundStyle(Color.dim)
                }
            }
            .onBackdrop()
            .navigationTitle(L("account_add"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(L("cancel")) { dismiss() } }
                ToolbarItem(placement: .confirmationAction) { Button(L("account_create")) { create() }.disabled(saving) }
            }
        }
    }

    private func create() {
        let user = username.trimmingCharacters(in: .whitespaces)
        let shown = display.trimmingCharacters(in: .whitespaces)
        guard user.count >= 2 else {
            problem = L("account_username_short")
            return
        }
        saving = true
        problem = nil
        act({ try await API.shared.createAccount(username: user, displayName: shown, role: role) }, done: { result in
            dismiss()
            created(shown.isEmpty ? user : shown, result)
        }, failed: { saving = false })
    }
}

/// The browsers set up as sign-in kiosks, one per door. A kiosk is paired from its own browser
/// (the pairing is a cookie there), so this lists them, renames them and removes them.
struct KiosksScreen: View {
    @EnvironmentObject private var state: AppState
    @StateObject private var loader = Loader { () -> (String, [JSON]) in
        async let system = API.shared.system()
        async let devices = API.shared.kioskDevices()
        let access = (try await system)["kiosk_access"].text("open")
        return (access, (try await devices).array)
    }
    @State private var renaming: JSON?
    @State private var newName = ""

    var body: some View {
        Loaded(loader) { page in
            let (access, devices) = page
            let paired = access == "paired"
            List {
                Section {
                    Banner(title: L(paired ? "kiosks_paired_title" : "kiosks_open_title"),
                           text: L(paired ? "kiosks_paired_text" : "kiosks_open_text"))
                }
                .listRowBackground(Color.clear)
                .listRowInsets(EdgeInsets())
                Section {
                    if devices.isEmpty { EmptyText(L("kiosks_empty")).rowBackground() }
                    ForEach(devices.indices, id: \.self) { index in
                        row(devices[index]).rowBackground()
                    }
                } header: {
                    Header(L("kiosks_title"), note: P("screens_count", devices.count))
                }
                Section {
                    Text(L("kiosks_how_text")).font(.footnote).foregroundStyle(Color.muted).listRowBackground(Color.clear)
                } header: {
                    Header(L("kiosks_how_title"))
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("kiosks_title"))
        .alert(renaming.map { L("ios_kiosk_rename_title", $0["name"].text("?")) } ?? "",
               isPresented: Binding(get: { renaming != nil }, set: { if !$0 { renaming = nil } }), presenting: renaming) { device in
            TextField(L("ios_kiosk_name"), text: $newName)
            Button(L("cancel"), role: .cancel) {}
            Button(L("save")) {
                let name = newName.trimmingCharacters(in: .whitespaces)
                guard !name.isEmpty else { return }
                act({ try await API.shared.updateKioskDevice(device["id"].intValue, ["name": name]) }) { _ in
                    Task { await loader.load() }
                }
            }
        }
    }

    private func row(_ device: JSON) -> some View {
        let seen = device["last_seen_at"].date
        var under = L("kiosk_added", Format.when(device["created_at"].date), device["created_by"].text("—"))
            + "\n" + (seen == nil ? L("kiosk_never_used") : L("kiosk_last_used", Format.when(seen)))
        let cameras = device["cameras"].array.map { camera -> String in
            let name = camera["name"].string ?? camera["label"].text("?")
            guard camera["used"].bool else { return name + " · " + L("ios_camera_off") }
            switch camera["mode"].string {
            case "in": return name + " · " + L("ios_camera_mode_in")
            case "out": return name + " · " + L("ios_camera_mode_out")
            default: return name + " · " + L("ios_camera_mode_kiosk")
            }
        }
        if !cameras.isEmpty { under += "\n" + cameras.joined(separator: "\n") }
        return Row(title: device["name"].text("?"), subtitle: under) {
            Mark(color: seen == nil ? .rule2 : .accent)
        } trailing: {
            if state.isAdmin {
                Menu {
                    Button(L("ios_kiosk_rename")) {
                        newName = device["name"].text
                        renaming = device
                    }
                    Button(L("remove"), role: .destructive) { remove(device) }
                } label: {
                    Image(systemName: "ellipsis.circle").font(.title3).foregroundStyle(Color.muted)
                }
                .accessibilityLabel(L("remove"))
            }
        }
    }

    private func remove(_ device: JSON) {
        let name = device["name"].text("?")
        state.confirm(L("kiosk_remove_title", name), message: L("kiosk_remove_text"), yes: L("remove"), destructive: true) {
            act({ try await API.shared.removeKioskDevice(device["id"].intValue) }) { _ in Task { await loader.load() } }
        }
    }
}
