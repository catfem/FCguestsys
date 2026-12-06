import SwiftUI

/// Everyone on file, in tabs, with a search.
struct PeopleScreen: View {
    @EnvironmentObject private var state: AppState
    @StateObject private var loader = Loader { try await API.shared.people().array }
    @State private var query = ""
    @State private var view = "all"
    @State private var adding = false

    private static let views: [(String, String)] = [
        ("all", "people_all"), ("students", "people_students"), ("mentors", "people_mentors"), ("guests", "people_guests"),
        ("inside", "people_inside"), ("pending", "people_pending"), ("attention", "people_attention"),
    ]

    var body: some View {
        Loaded(loader) { people in
            let q = query.trimmingCharacters(in: .whitespaces)
            let shown = people.filter { matches($0, q.lowercased()) }
            List {
                Section {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 8) {
                            ForEach(Self.views, id: \.0) { key, label in
                                Chip(text: L(label), selected: view == key) { view = key }
                            }
                        }
                        .padding(.horizontal, 2)
                    }
                    .listRowBackground(Color.clear)
                    .listRowInsets(EdgeInsets(top: 4, leading: 16, bottom: 4, trailing: 16))
                }
                Section {
                    if shown.isEmpty {
                        EmptyText(people.isEmpty ? L("people_empty")
                                  : !q.isEmpty ? L("people_no_match", q) : L("people_empty_view")).rowBackground()
                    }
                    ForEach(shown.indices, id: \.self) { index in
                        let person = shown[index]
                        NavigationLink(value: Route.person(person["id"].intValue)) { row(person) }.rowBackground()
                    }
                } footer: {
                    if !shown.isEmpty { Mono(P("showing_people", shown.count)).padding(.top, 6) }
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .searchable(text: $query, prompt: L("people_search"))
        .navigationTitle(L("people_title"))
        .toolbar {
            if state.canEdit {
                ToolbarItem(placement: .primaryAction) {
                    Button { adding = true } label: { Image(systemName: "plus") }.accessibilityLabel(L("add_person"))
                }
            }
        }
        .sheet(isPresented: $adding) {
            PersonEditView(mode: .new(type: "user", capture: nil)) { _ in Task { await loader.load() } }
        }
    }

    private func matches(_ person: JSON, _ q: String) -> Bool {
        let guest = person["person_type"].string == "guest"
        let mentor = person["role"].string == "mentor"
        let ok: Bool
        switch view {
        case "students": ok = !guest && !mentor
        case "mentors": ok = !guest && mentor
        case "guests": ok = guest
        case "inside": ok = person["is_inside"].bool
        case "pending": ok = person["status"].string == "pending"
        case "attention": ok = person["status"].string == "pending" || Self.expired(person) || person["sample_count"].intValue == 0
        default: ok = true
        }
        if !ok || q.isEmpty { return ok }
        return ["full_name", "member_id", "job_title", "department", "host_name"].contains {
            person[$0].text.lowercased().contains(q)
        }
    }

    static func expired(_ person: JSON) -> Bool {
        guard let until = person["valid_until"].date else { return false }
        return until < Date()
    }

    private func row(_ person: JSON) -> some View {
        let guest = person["person_type"].string == "guest"
        var under = ""
        if let id = person["member_id"].string { under += id + " · " }
        under += Format.roleLine(person)
        if guest {
            if let org = person["department"].string { under += " · " + org }
            if let host = person["host_name"].string { under += "\n" + L("visiting_host", host) }
        }
        let status = person["status"].text("active")
        return PersonRow(person: person, subtitle: under) {
            VStack(alignment: .trailing, spacing: 4) {
                if status != "active" {
                    Badge(text: Format.status(status), tone: status == "disabled" ? .danger : .neutral)
                } else if guest && Self.expired(person) {
                    Badge(text: L("status_expired"), tone: .danger)
                }
                if person["is_inside"].bool { Badge(text: L("inside"), tone: .accent) }
                if person["sample_count"].intValue == 0 { Badge(text: L("no_photos"), tone: .danger) }
            }
        }
    }
}

/// A filter button in a row of them.
struct Chip: View {
    let text: String
    let selected: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(text)
                .font(.subheadline.weight(selected ? .semibold : .regular))
                .foregroundStyle(selected ? Color.fg : Color.muted)
                .padding(.horizontal, 14)
                .padding(.vertical, 8)
        }
        .buttonStyle(.plain)
        .glassCard(radius: 18, tint: selected ? .accent : nil)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}
