import SwiftUI

/// The server: its settings, data export, maintenance, updating it, and backups.
struct SystemScreen: View {
    @EnvironmentObject private var state: AppState
    @StateObject private var loader = Loader(SystemScreen.fetch)
    @StateObject private var downloader = Downloader()

    struct Page {
        var system: JSON
        var exports: JSON
        var update: JSON?
        var updateError: String?
        var backups: JSON?
    }

    @MainActor static func fetch() async throws -> Page {
        async let system = API.shared.system()
        async let exports = API.shared.exports()
        var page = Page(system: try await system, exports: try await exports)
        Format.setZone(page.system["timezone"].string)
        if AppState.shared.isAdmin {
            do {
                page.update = try await API.shared.serverUpdate()
            } catch {
                page.updateError = Errors.message(error) // an older server: the rest still works
            }
            page.backups = try? await API.shared.backups()
        }
        return page
    }

    var body: some View {
        Loaded(loader) { page in
            let system = page.system
            List {
                if system["default_admin_password"].bool {
                    Section {
                        Banner(title: L("default_password_title"), text: L("default_password_text"), danger: true)
                    }
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets())
                }
                server(system)
                rules(system)
                exports(page.exports)
                if state.isAdmin {
                    if let update = page.update {
                        ServerUpdateSection(info: update) { fresh in
                            var changed = page
                            changed.update = fresh
                            loader.set(changed)
                        }
                    } else if let error = page.updateError {
                        Section {
                            Text(L("ios_update_check_error", error)).font(.footnote).foregroundStyle(Color.muted).rowBackground()
                        } header: {
                            Header(L("ios_update_title"))
                        }
                    }
                    if let backups = page.backups { self.backups(backups) }
                    maintenance()
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("system_title"))
        .shareSheet($downloader.file)
    }

    // MARK: settings

    private func server(_ system: JSON) -> some View {
        let liveness = system["liveness"].string.map {
            $0 + String(format: " · < %.2f", system["liveness_threshold"].doubleValue)
        } ?? L("off")
        let address = system["public_url"].string ?? API.shared.base
        return Section {
            fact(L("system_app"), system["app_name"].string)
            fact(L("system_address"), address)
            fact(L("system_engine"), system["engine"].string)
            fact(L("system_liveness"), liveness)
            fact(L("system_faces"), L("system_faces_value", system["indexed_samples"].intValue, system["indexed_people"].intValue))
            fact(L("system_kiosks"), L(system["kiosk_access"].string == "paired" ? "system_kiosks_paired" : "system_kiosks_open"))
        } header: {
            Header(L("system_server"), note: system["version"].string)
        }
    }

    private func rules(_ system: JSON) -> some View {
        Section {
            fact(L("system_timezone"), system["timezone"].string)
            fact(L("system_closing"), system["closing_time"].string)
            fact(L("system_auto_out"), system["auto_sign_out"].bool
                 ? L("system_auto_out_at", system["auto_sign_out_time"].text) : L("off"))
            fact(L("system_season"), system["season_start"].string)
            fact(L("system_approval"), L(system["require_user_approval"].bool ? "on" : "off"))
            fact(L("system_guest_pass"), P("hours_count", system["guest_pass_hours"].intValue))
            fact(L("system_cooldown"), P("seconds_count", system["scan_cooldown_seconds"].intValue))
            fact(L("system_threshold"), String(format: "%.2f", system["match_threshold"].doubleValue))
            fact(L("system_min_face"), "\(system["min_face_size"].intValue) px")
            fact(L("system_retention"), P("days_count", system["unknown_retention_days"].intValue))
        } header: {
            Header(L("system_rules"))
        } footer: {
            Text(L("system_rules_note")).font(.footnote).foregroundStyle(Color.dim)
        }
    }

    @ViewBuilder
    private func fact(_ label: String, _ value: String?) -> some View {
        if let value, !value.isEmpty {
            HStack(alignment: .firstTextBaseline, spacing: 12) {
                Eyebrow(text: label, lines: 2).frame(maxWidth: .infinity, alignment: .leading)
                Text(value).font(.subheadline).foregroundStyle(Color.fg)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .textSelection(.enabled)
            }
            .rowBackground()
        }
    }

    // MARK: data out

    private func exports(_ exports: JSON) -> some View {
        let keep = exports["keep_days"].intValue
        let archives = exports["archives"].array
        return Section {
            Text(L("export_text")).font(.footnote).foregroundStyle(Color.muted).rowBackground()
            Button(L("export_all")) { downloader.get { try await API.shared.exportAll() } }
                .disabled(downloader.busy)
                .foregroundStyle(Color.accentFg)
                .rowBackground()
            Text(keep > 0 ? P("export_daily_on", keep) : L("export_daily_off")).font(.footnote).foregroundStyle(Color.muted)
                .rowBackground()
            ForEach(archives.indices, id: \.self) { index in
                let name = archives[index]["name"].text("?")
                fileRow(name, size: archives[index]["size"].intValue) { try await API.shared.exportFile(name) }
            }
        } header: {
            Header(L("export_title"))
        }
    }

    private func backups(_ info: JSON) -> some View {
        let keep = info["keep_days"].intValue
        let archives = info["archives"].array
        return Section {
            Text(L("ios_backup_note")).font(.footnote).foregroundStyle(Color.muted).rowBackground()
            Button(L("ios_backup_download")) { downloader.get { try await API.shared.backupNow() } }
                .disabled(downloader.busy)
                .foregroundStyle(Color.accentFg)
                .rowBackground()
            Text(keep > 0 ? P("ios_backup_auto", keep) : L("ios_backup_auto_off")).font(.footnote).foregroundStyle(Color.muted)
                .rowBackground()
            if archives.isEmpty { EmptyText(L("ios_backup_none")).rowBackground() }
            ForEach(archives.indices, id: \.self) { index in
                let name = archives[index]["name"].text("?")
                fileRow(name, size: archives[index]["size"].intValue) { try await API.shared.backupFile(name) }
            }
        } header: {
            Header(L("ios_backup_title"))
        }
    }

    private func fileRow(_ name: String, size: Int, fetch: @escaping () async throws -> Download) -> some View {
        Row(title: name, subtitle: Self.size(size), trailing: {
            Button(L("download")) { downloader.get(fetch) }
                .secondaryButton(.accentFg)
                .controlSize(.small)
                .disabled(downloader.busy)
                .accessibilityLabel(L("ios_share_file", name))
        })
        .rowBackground()
    }

    static func size(_ bytes: Int) -> String {
        bytes < 1_048_576 ? "\(max(1, bytes / 1024)) KB" : String(format: "%.1f MB", Double(bytes) / 1_048_576)
    }

    // MARK: maintenance

    private func maintenance() -> some View {
        Section {
            job("purge", done: "purged") { try await API.shared.purgeExpiredGuests() }
            job("reindex", done: "reindexed") { try await API.shared.reloadIndex() }
            job("clear_log", done: "log_cleared") { try await API.shared.clearLog() }
        } header: {
            Header(L("maintenance_title"))
        }
    }

    /// One maintenance job; the server's message is English only, so the result is told from its count.
    private func job(_ name: String, done: String, run: @escaping () async throws -> JSON) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(L(name + "_title")).font(.body.weight(.medium)).foregroundStyle(Color.fg)
            Text(L(name + "_text")).font(.footnote).foregroundStyle(Color.muted)
            Button(L(name + "_action")) {
                state.confirm(L(name + "_title"), message: L(name + "_text"), yes: L(name + "_action")) {
                    act(run) { result in
                        state.toast(P(done, result["count"].intValue))
                        Task { await loader.load() }
                    }
                }
            }
            .secondaryButton()
            .controlSize(.small)
            .padding(.top, 4)
        }
        .padding(.vertical, 6)
        .rowBackground()
    }
}

/// Updating the server itself from GitHub, like System → Updates in the admin panel.
struct ServerUpdateSection: View {
    @EnvironmentObject private var state: AppState
    let info: JSON
    let changed: (JSON) -> Void
    @State private var busy = false

    var body: some View {
        let latest = info["latest"]
        let current = info["current"]
        let stateName = info["state"].text("unknown")
        Section {
            Row(title: summary(stateName), subtitle: info["auto"].bool
                ? L("ios_update_auto_on", info["auto_time"].text) : L("ios_update_auto_off"), trailing: {
                    Badge(text: stateName == "available" ? "↑" : stateName == "up_to_date" ? "✓" : "•",
                          tone: stateName == "available" ? .accent : stateName == "up_to_date" ? .good : .neutral)
                })
                .rowBackground()
            commitRow(L("ios_update_current"), current)
            commitRow(L("ios_update_latest"), latest)
            HStack {
                Eyebrow(text: L("ios_update_checked"))
                Spacer()
                Text(info["checked_at"].date.map { Format.when($0) } ?? L("ios_update_never"))
                    .font(.subheadline).foregroundStyle(Color.fg)
            }
            .rowBackground()
            if let error = info["check_error"].string {
                Text(L("ios_update_check_error", error)).font(.footnote).foregroundStyle(Color.dangerFg).rowBackground()
            }
            if !info["supervised"].bool {
                Text(L("ios_update_unsupervised")).font(.footnote).foregroundStyle(Color.dangerFg).rowBackground()
            }
            if let blocked = info["blocked"].string {
                Text(blockedText(blocked)).font(.footnote).foregroundStyle(Color.dangerFg).rowBackground()
            }
            if let last = lastText(info["last"]) {
                Text(last).font(.footnote).foregroundStyle(Color.muted).rowBackground()
            }
            let changes = info["changes"].array
            if stateName == "available" && !changes.isEmpty {
                DisclosureGroup(L("ios_update_changes")) {
                    ForEach(changes.indices, id: \.self) { index in
                        let change = changes[index]
                        VStack(alignment: .leading, spacing: 2) {
                            Text(change["title"].text(short(change["commit"].text))).font(.subheadline).foregroundStyle(Color.fg)
                            Mono(short(change["commit"].text) + (change["date"].date.map { " · " + Format.when($0) } ?? ""))
                        }
                    }
                }
                .tint(.muted)
                .rowBackground()
            }
            HStack(spacing: 10) {
                Button(L("ios_update_check")) { check() }.secondaryButton().controlSize(.small)
                if canUpdate {
                    Button(L("ios_update_now")) { update() }.primaryButton().controlSize(.small)
                }
            }
            .disabled(busy || info["pending"].bool)
            .listRowBackground(Color.clear)
            Toggle(L("ios_update_auto_toggle"), isOn: Binding(get: { info["auto"].bool }, set: { setAuto($0) }))
                .tint(.accent)
                .disabled(busy)
                .rowBackground()
        } header: {
            Header(L("ios_update_title"))
        } footer: {
            VStack(alignment: .leading, spacing: 6) {
                Text(L("ios_update_auto_hint", info["auto_time"].text))
                Text(L("ios_update_note", info["repo"].text, info["branch"].text))
            }
            .font(.footnote)
            .foregroundStyle(Color.dim)
        }
    }

    private var canUpdate: Bool {
        info["state"].string == "available" && info["blocked"].string == nil && info["supervised"].bool && !info["pending"].bool
    }

    private func short(_ commit: String) -> String { String(commit.prefix(7)) }

    private func summary(_ name: String) -> String {
        if info["pending"].bool { return L("ios_update_restarting") }
        switch name {
        case "up_to_date": return L("ios_update_up_to_date")
        case "available":
            let count = info["changes"].array.count
            return count > 0 ? P("ios_update_available", count) : L("ios_update_available_any")
        case "newer": return L("ios_update_newer")
        case "diverged": return L("ios_update_diverged")
        default: return L("ios_update_unknown_state")
        }
    }

    private func commitRow(_ label: String, _ commit: JSON) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Eyebrow(text: label)
            Spacer()
            VStack(alignment: .trailing, spacing: 2) {
                if commit.isObject {
                    Mono(short(commit["commit"].text) + (commit["date"].date.map { " · " + Format.when($0) } ?? ""), color: .fg)
                    if let title = commit["title"].string {
                        Text(title).font(.footnote).foregroundStyle(Color.muted).multilineTextAlignment(.trailing).lineLimit(2)
                    }
                } else {
                    Text(L("ios_update_unknown")).font(.subheadline).foregroundStyle(Color.muted)
                }
            }
        }
        .rowBackground()
    }

    private func blockedText(_ code: String) -> String {
        let branch = info["branch"].text
        switch code {
        case "docker": return L("ios_update_blocked_docker")
        case "local_changes": return L("ios_update_blocked_local_changes")
        case "other_branch": return L("ios_update_blocked_other_branch", branch)
        case "diverged": return L("ios_update_blocked_diverged", branch)
        case "git_missing": return L("ios_update_blocked_git_missing")
        default: return code
        }
    }

    private func lastText(_ last: JSON) -> String? {
        guard last.isObject else { return nil }
        let when = Format.when(last["at"].date)
        let to = short(last["to_commit"].text("?"))
        switch last["result"].string {
        case "updated":
            let how = last["automatic"].bool ? L("ios_update_automatically") : L("ios_update_by_name", last["by"].text("?"))
            return L("ios_update_last_updated", short(last["from_commit"].text("?")), to, when, how)
        case "rolled_back":
            return L("ios_update_last_rolled_back", to, when)
        case "failed":
            let why: String
            switch last["reason"].string {
            case "unreachable": why = L("ios_update_reason_unreachable")
            case "none": why = L("ios_update_reason_none")
            case "backup": why = L("ios_update_reason_backup")
            case "code": why = L("ios_update_reason_code")
            default: why = last["message"].text(last["reason"].text("?"))
            }
            return L("ios_update_last_failed", when, why)
        default:
            return nil
        }
    }

    private func run(_ work: @escaping () async throws -> JSON) {
        busy = true
        act(work, done: { fresh in
            busy = false
            changed(fresh)
        }, failed: { busy = false })
    }

    private func check() { run { try await API.shared.checkServerUpdate() } }

    private func setAuto(_ on: Bool) { run { try await API.shared.setServerAutoUpdate(on) } }

    private func update() {
        let target = short(info["latest"]["commit"].text("?"))
        state.confirm(L("ios_update_confirm_title", target), message: L("ios_update_confirm_text"), yes: L("ios_update_confirm")) {
            busy = true
            act({ try await API.shared.startServerUpdate() }, done: { _ in
                state.toast(L("ios_update_restarting"))
                var pending = info.raw as? [String: Any] ?? [:]
                pending["pending"] = true
                changed(JSON(pending))
            }, failed: { busy = false })
        }
    }
}
