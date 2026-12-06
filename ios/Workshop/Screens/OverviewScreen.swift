import SwiftUI

/// Today in the workshop: who is in, the figures, approvals waiting, the latest scans.
struct OverviewScreen: View {
    @EnvironmentObject private var state: AppState
    @StateObject private var loader = Loader(OverviewScreen.fetch)
    @State private var adding = false

    struct Page {
        var stats: JSON
        var system: JSON
        var inside: [JSON]
        var pending: [JSON]
        var events: [JSON]
    }

    static func fetch() async throws -> Page {
        let api = API.shared
        async let stats = api.stats()
        async let system = api.system()
        async let inside = api.people(inside: "true")
        async let pending = api.people(status: "pending")
        async let events = api.events(limit: 8, offset: 0)
        let data = try await Page(stats: stats, system: system, inside: inside.array, pending: pending.array,
                                  events: events["items"].array)
        Format.setZone(data.system["timezone"].string)
        return data
    }

    var body: some View {
        Loaded(loader, every: 15) { data in
            List {
                Section {
                    notices(data)
                    figures(data.stats).listRowInsets(EdgeInsets(top: 4, leading: 0, bottom: 4, trailing: 0))
                }
                .listRowBackground(Color.clear)
                .listRowSeparator(.hidden)

                if !data.pending.isEmpty {
                    Section {
                        ForEach(data.pending.indices, id: \.self) { index in pendingRow(data.pending[index]) }
                    } header: {
                        Header(L("overview_waiting"), note: P("profiles", data.pending.count))
                    }
                }

                Section {
                    if data.inside.isEmpty { EmptyText(L("nobody_inside")).rowBackground() }
                    ForEach(data.inside.indices, id: \.self) { index in
                        let person = data.inside[index]
                        NavigationLink(value: Route.person(person["id"].intValue)) {
                            PersonRow(person: person, size: 40) {
                                Mono(L("since_time", Format.time(person["last_seen_at"].date)))
                            }
                        }
                        .rowBackground()
                    }
                    if state.canEdit, !data.inside.isEmpty {
                        Button(L("sign_out_all")) { signOutAll() }.foregroundStyle(Color.dangerFg).rowBackground()
                    }
                } header: {
                    Header(L("overview_inside_now"), note: P("people_count", data.inside.count))
                }

                Section {
                    if data.events.isEmpty { EmptyText(L("no_scans")).rowBackground() }
                    ForEach(data.events.indices, id: \.self) { index in EventRow(event: data.events[index]).rowBackground() }
                    NavigationLink(value: Route.log(nil, nil)) {
                        Text(L("full_log")).foregroundStyle(Color.accentFg)
                    }
                    .rowBackground()
                } header: {
                    Header(L("overview_latest"))
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("overview_title"))
        .toolbar {
            if state.canEdit {
                ToolbarItem(placement: .primaryAction) {
                    Button { adding = true } label: { Image(systemName: "person.badge.plus") }
                        .accessibilityLabel(L("add_person"))
                }
            }
        }
        .sheet(isPresented: $adding) {
            PersonEditView(mode: .new(type: "user", capture: nil)) { _ in Task { await loader.load() } }
        }
    }

    // MARK: - parts

    @ViewBuilder
    private func notices(_ data: Page) -> some View {
        let edge = EdgeInsets(top: 4, leading: 0, bottom: 4, trailing: 0) // as wide as the figures
        let late = data.stats["late_night_names"].strings
        if !late.isEmpty {
            Banner(title: P("late_title", late.count), text: late.joined(separator: L("list_separator")) + ". " + L("late_text_short"),
                   danger: true, action: L("see_who")) { state.tab = .presence }
                .listRowInsets(edge)
        }
        let unregistered = data.stats["unregistered_today"].intValue
        if unregistered > 0 {
            Banner(title: P("unregistered_today", unregistered), text: L("unregistered_today_text"))
                .opens(.captures)
                .listRowInsets(edge)
        }
        if state.isAdmin, data.system["default_admin_password"].bool {
            Banner(title: L("default_password_title"), text: L("default_password_text"), danger: true)
                .opens(.accounts)
                .listRowInsets(edge)
        }
    }

    private func figures(_ stats: JSON) -> some View {
        let site = stats["site"]
        let pending = stats["pending"].intValue
        let expired = stats["expired_guests"].intValue
        let columns = [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)]
        return LazyVGrid(columns: columns, spacing: 10) {
            StatCard(label: L("overview_in_workshop"), value: "\(stats["inside"].intValue)",
                     note: site.exists ? P("students", site["students_inside"].intValue) + " · "
                         + P("mentors", site["mentors_inside"].intValue) + " · " + P("guests", site["guests_inside"].intValue) : nil)
            StatCard(label: L("overview_members"), value: "\(stats["users"].intValue)",
                     note: pending > 0 ? L("overview_awaiting", pending)
                         : L("overview_members_note", P("students", stats["students"].intValue), P("mentors", stats["mentors"].intValue)))
            StatCard(label: L("overview_guests"), value: "\(stats["guests"].intValue)",
                     note: expired > 0 ? P("passes_expired", expired) : L("overview_all_valid"))
            StatCard(label: L("overview_team_hours"), value: Format.hours(stats["team_hours_week"].intValue) + " h",
                     note: L("overview_team_hours_note"))
        }
    }

    private func pendingRow(_ person: JSON) -> some View {
        var under = Format.roleLine(person)
        under += (under.isEmpty ? "" : " · ") + L("registered_when", Format.when(person["created_at"].date))
        return NavigationLink(value: Route.person(person["id"].intValue)) {
            PersonRow(person: person, subtitle: under) {
                if state.canEdit {
                    Button(L("approve")) { approve(person) }.secondaryButton(.accentFg).controlSize(.small)
                }
            }
        }
        .rowBackground()
    }

    private func approve(_ person: JSON) {
        act({ try await API.shared.updatePerson(person["id"].intValue, ["status": "active"]) }) { _ in
            state.toast(L("approved", person["full_name"].text))
            Task { await loader.load() }
        }
    }

    private func signOutAll() {
        state.confirm(L("sign_out_all_title"), message: L("sign_out_all_text"), yes: L("sign_out_all"), destructive: true) {
            act({ try await API.shared.signOutEveryone() }) { result in
                state.toast(P("signed_out_people", result["count"].intValue))
                Task { await loader.load() }
            }
        }
    }
}

private extension View {
    /// The whole card opens the page, without the list's chevron beside it.
    func opens(_ route: Route) -> some View {
        background { NavigationLink(value: route) { EmptyView() }.opacity(0) }
    }
}
