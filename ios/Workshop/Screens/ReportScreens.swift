import SwiftUI

/// Time each member spent in the workshop: this season, this week, today.
struct HoursScreen: View {
    @StateObject private var loader = Loader { () -> JSON in
        let report = try await API.shared.hours()
        Format.setZone(report["timezone"].string)
        return report
    }
    @State private var key = "season"

    var body: some View {
        Loaded(loader) { report in
            let items = report["items"].array
            let total = items.reduce(0) { $0 + $1["season"].intValue }
            let sorted = items.sorted { $0[key].intValue > $1[key].intValue }
            List {
                Section {
                    VStack(alignment: .leading, spacing: 14) {
                        Text(report["season_start"].day.map { L("hours_lede", Format.day($0, withYear: true)) } ?? L("hours_lede_plain"))
                            .font(.subheadline).foregroundStyle(Color.muted)
                        StatCard(label: L("hours_team_season"), value: Format.hours(total) + " h", note: P("members_count", items.count))
                        HStack(spacing: 8) {
                            Chip(text: L("hours_season"), selected: key == "season") { key = "season" }
                            Chip(text: L("hours_week"), selected: key == "week") { key = "week" }
                            Chip(text: L("hours_today"), selected: key == "today") { key = "today" }
                        }
                    }
                    .listRowBackground(Color.clear)
                }
                Section {
                    if sorted.isEmpty { EmptyText(L("hours_empty")).rowBackground() }
                    ForEach(sorted.indices, id: \.self) { index in
                        let row = sorted[index]
                        NavigationLink(value: Route.person(row["id"].intValue)) { line(row) }.rowBackground()
                    }
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("hours_title"))
    }

    private func line(_ row: JSON) -> some View {
        let role = Format.roleLine(row)
        let numbers = L("hours_line", Format.duration(row["today"].intValue), Format.duration(row["week"].intValue),
                        P("days_count", row["days"].intValue))
        let value = key == "season" ? Format.hours(row["season"].intValue) + " h" : Format.duration(row[key].intValue)
        return HStack(spacing: 12) {
            Avatar(row, size: 40)
            VStack(alignment: .leading, spacing: 2) {
                Text(row["full_name"].text("?")).font(.body.weight(.medium)).foregroundStyle(Color.fg).lineLimit(1)
                Text(role.isEmpty ? numbers : role + "\n" + numbers).font(.footnote).foregroundStyle(Color.muted)
                if row["is_inside"].bool { Badge(text: L("inside"), tone: .accent).padding(.top, 4) }
            }
            Spacer(minLength: 4)
            Text(value).font(.system(size: 16, weight: .bold)).foregroundStyle(Color.fg).lineLimit(1)
        }
    }
}

/// Every entry, exit and refusal, newest first, with filters; or one person's.
struct LogScreen: View {
    let personId: Int?
    let personName: String?
    @State private var events: [JSON] = []
    @State private var total = 0
    @State private var filter = 0
    @State private var query = ""
    @State private var loaded = false
    @State private var error: Error?
    @State private var loadingMore = false

    private static let page = 50

    var body: some View {
        Group {
            if loaded {
                List {
                    Section {
                        HStack(spacing: 8) {
                            ForEach(Array([L("log_all"), L("log_in"), L("log_out"), L("log_refused")].enumerated()), id: \.offset) { index, label in
                                Chip(text: label, selected: filter == index) {
                                    filter = index
                                    Task { await reload() }
                                }
                            }
                        }
                        .listRowBackground(Color.clear)
                    }
                    Section {
                        if events.isEmpty { EmptyText(L("log_empty")).rowBackground() }
                        ForEach(events.indices, id: \.self) { index in
                            let event = events[index]
                            if personId == nil, let person = event["person_id"].int {
                                NavigationLink(value: Route.person(person)) { EventRow(event: event) }.rowBackground()
                            } else {
                                EventRow(event: event).rowBackground()
                            }
                        }
                        if events.count < total {
                            Button(L("log_more")) { Task { await more() } }
                                .disabled(loadingMore)
                                .foregroundStyle(Color.accentFg)
                                .rowBackground()
                        }
                    } header: {
                        Header(personName ?? L("log_title"), note: P("events_count", total))
                    }
                }
                .onBackdrop()
                .refreshable { await reload() }
            } else if let error {
                Failure(message: Errors.message(error)) { Task { await reload() } }
            } else {
                ProgressView().tint(.muted).frame(maxWidth: .infinity, maxHeight: .infinity).background(Backdrop())
            }
        }
        .modifier(SearchIf(on: personId == nil, text: $query, prompt: L("log_search")) { Task { await reload() } })
        .navigationTitle(personId == nil ? L("log_title") : L("log_person_title"))
        .task { if !loaded { await reload() } }
    }

    private func fetch(offset: Int) async throws -> JSON {
        let direction = filter == 1 ? "in" : filter == 2 ? "out" : nil
        let granted = filter == 3 ? "false" : filter == 1 || filter == 2 ? "true" : nil
        let q = query.trimmingCharacters(in: .whitespaces)
        return try await API.shared.events(limit: Self.page, offset: offset, direction: direction, granted: granted,
                                           q: q.isEmpty ? nil : q, personId: personId)
    }

    private func reload() async {
        do {
            let page = try await fetch(offset: 0)
            events = page["items"].array
            total = page["total"].int ?? events.count
            error = nil
            loaded = true
        } catch is CancellationError {
        } catch {
            if loaded { AppState.shared.toast(Errors.message(error)) } else { self.error = error }
        }
    }

    private func more() async {
        guard !loadingMore else { return }
        loadingMore = true
        defer { loadingMore = false }
        do {
            let page = try await fetch(offset: events.count)
            events += page["items"].array
            total = page["total"].int ?? total
        } catch {
            AppState.shared.toast(Errors.message(error))
        }
    }
}

/// A search field only where there is something to search, searching when Search is pressed.
private struct SearchIf: ViewModifier {
    let on: Bool
    @Binding var text: String
    let prompt: String
    let submit: () -> Void

    func body(content: Content) -> some View {
        if on {
            content.searchable(text: $text, prompt: prompt).onSubmit(of: .search, submit)
                .onChange(of: text) { old, new in if !old.isEmpty && new.isEmpty { submit() } }
        } else {
            content
        }
    }
}
