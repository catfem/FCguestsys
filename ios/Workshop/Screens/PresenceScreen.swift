import SwiftUI

/// Who is here right now, who is not, unregistered faces today, and late nights.
struct PresenceScreen: View {
    @EnvironmentObject private var state: AppState
    @StateObject private var loader = Loader(PresenceScreen.fetch)

    static func fetch() async throws -> JSON {
        let report = try await API.shared.presence()
        Format.setZone(report["timezone"].string)
        // The report names today's unknown faces; the captures list has their photos and guesses.
        let today = Set(report["unregistered_today"].array.compactMap { $0["id"].int })
        guard !today.isEmpty, var raw = report.raw as? [String: Any] else { return report }
        let faces = try await API.shared.captures().array.filter { today.contains($0["id"].intValue) }
        raw["unregistered_today"] = faces.compactMap(\.raw)
        return JSON(raw)
    }

    var body: some View {
        Loaded(loader, every: 15) { report in
            let inside = report["inside"].array
            let out = report["members_out"].array
            let faces = report["unregistered_today"].array
            let nights = report["late_nights"].array
            let now = report["now"].date ?? Date()
            List {
                if let notice = notice(report, inside: inside) {
                    Section { notice }.listRowBackground(Color.clear).listRowInsets(EdgeInsets())
                }
                Section {
                    if inside.isEmpty { EmptyText(L("nobody_signed_in")).rowBackground() }
                    ForEach(inside.indices, id: \.self) { index in insideRow(inside[index], now: now) }
                } header: {
                    Header(L("presence_inside"), note: P("people_count", inside.count))
                }
                Section {
                    if out.isEmpty { EmptyText(L("everyone_in")).rowBackground() }
                    ForEach(out.indices, id: \.self) { index in
                        let person = out[index]
                        let last = person["last_seen_at"].date
                        let when = last == nil ? L("never_in") : L("last_in", Format.when(last))
                        let role = Format.roleLine(person)
                        NavigationLink(value: Route.person(person["id"].intValue)) {
                            PersonRow(person: person, subtitle: role.isEmpty ? when : role + "\n" + when, size: 40)
                        }
                        .rowBackground()
                    }
                } header: {
                    Header(L("presence_out"), note: P("people_count", out.count))
                }
                Section {
                    if faces.isEmpty { EmptyText(L("no_unregistered_today")).rowBackground() }
                    ForEach(faces.indices, id: \.self) { index in
                        FaceRow(face: faces[index]) { Task { await loader.load() } }.rowBackground()
                    }
                    NavigationLink(value: Route.captures) { Text(L("all_saved_faces")).foregroundStyle(Color.accentFg) }
                        .rowBackground()
                } header: {
                    Header(L("unregistered_faces"), note: L("seen_today"))
                }
                Section {
                    if nights.isEmpty { EmptyText(L("no_late_nights")).rowBackground() }
                    ForEach(nights.indices, id: \.self) { index in
                        let night = nights[index]
                        let entered = night["entered_at"].date
                        Row(title: night["person_name"].text,
                            subtitle: L("late_night_line", entered.map { Format.time($0) } ?? "—", Format.time(night["noted_at"].date))) {
                            Mark(color: .danger)
                        } trailing: {
                            Mono(night["night"].day.map { Format.day($0) } ?? "")
                        }
                        .rowBackground()
                    }
                } header: {
                    Header(L("late_nights"), note: L("late_nights_note"))
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("presence_title"))
    }

    private func notice(_ report: JSON, inside: [JSON]) -> Banner? {
        guard !inside.isEmpty else { return nil }
        if report["is_night"].bool {
            let late = inside.filter { $0["late_night"].bool }.count
            return Banner(title: P("late_title", max(late, inside.count)), text: L("late_check_text"), danger: true)
        }
        if report["after_closing"].bool {
            return Banner(title: P("after_closing_title", inside.count, report["closing_time"].text, inside.count),
                          text: L("after_closing_text"))
        }
        return nil
    }

    private func insideRow(_ person: JSON, now: Date) -> some View {
        let since = person["since"].date
        let under = since.map { L("in_since", Format.time($0), Format.duration(Int(now.timeIntervalSince($0)))) }
            ?? Format.roleLine(person)
        let late = person["late_night"].bool
        return NavigationLink(value: Route.person(person["id"].intValue)) {
            HStack(spacing: 12) {
                Avatar(person, size: 44)
                VStack(alignment: .leading, spacing: 3) {
                    Text(person["full_name"].text).font(.body.weight(.medium)).foregroundStyle(Color.fg).lineLimit(1)
                    Text(under).font(.footnote).foregroundStyle(Color.muted)
                    if late || person["after_closing"].bool {
                        Badge(text: late ? L("flag_late") : L("flag_after_closing"), tone: late ? .danger : .neutral)
                    }
                }
                Spacer(minLength: 4)
                if state.canEdit {
                    Button(L("sign_out_person")) { signOut(person) }.secondaryButton().controlSize(.small)
                }
            }
        }
        .rowBackground()
    }

    private func signOut(_ person: JSON) {
        let name = person["full_name"].text
        state.confirm(L("sign_out_title", name), message: L("sign_out_text"), yes: L("sign_out_person")) {
            act({ try await API.shared.updatePerson(person["id"].intValue, ["is_inside": false]) }) { _ in
                state.toast(L("signed_out_person", name))
                Task { await loader.load() }
            }
        }
    }
}
