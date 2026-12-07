import SwiftUI

/// Faces the kiosk saw but does not know: say who one is (someone already registered whom the
/// kiosk missed: its photos become more of theirs), register it as a new person, or delete it.
/// They are deleted on their own after the retention period.
struct CapturesScreen: View {
    @StateObject private var loader = Loader { try await API.shared.captures().array }

    var body: some View {
        Loaded(loader) { faces in
            List {
                Section {
                    Text(L("captures_lede")).font(.subheadline).foregroundStyle(Color.muted)
                        .listRowBackground(Color.clear)
                }
                Section {
                    if faces.isEmpty { EmptyText(L("captures_empty")).rowBackground() }
                    ForEach(faces.indices, id: \.self) { index in
                        FaceRow(face: faces[index]) { Task { await loader.load() } }.rowBackground()
                    }
                } header: {
                    Header(L("captures_title"), note: P("faces_count", faces.count))
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("captures_title"))
    }
}

/// A saved face: photo, when it was seen, who it may be, and "Who is it?" for those who may edit.
struct FaceRow: View {
    @EnvironmentObject private var state: AppState
    let face: JSON
    let changed: () -> Void
    @State private var choosing = false
    @State private var picking = false
    @State private var registering = false

    private var id: Int { face["id"].intValue }

    var body: some View {
        Row(title: L("unregistered_n", id), subtitle: subtitle) {
            RemotePhoto(key: .capture(id))
                .frame(width: 48, height: 48)
                .clipShape(RoundedRectangle(cornerRadius: 13, style: .continuous))
        } trailing: {
            if state.canEdit {
                Button(L("face_who")) { choosing = true }.secondaryButton(.accentFg).controlSize(.small)
            }
        }
        .confirmationDialog(L("pick_title", id), isPresented: $choosing, titleVisibility: .visible) {
            let suggestion = face["suggestion"]
            if suggestion.isObject {
                Button(L("face_is", suggestion["full_name"].text("?"))) { assign(suggestion) }
            }
            Button(L("face_someone_registered")) { picking = true }
            Button(L("face_someone_new")) { registering = true }
            Button(L("delete"), role: .destructive) { delete() }
            Button(L("cancel"), role: .cancel) {}
        }
        .sheet(isPresented: $picking) {
            PersonPicker(title: L("pick_title", id), type: nil, suggested: face["suggestion"]["person_id"].int) { person in
                assign(person)
            }
        }
        .sheet(isPresented: $registering) {
            PersonEditView(mode: .new(type: "user", capture: id)) { _ in
                Photos.shared.forget(.capture(id))
                changed()
            }
        }
    }

    private var subtitle: String {
        let seen = max(1, face["sightings"].intValue)
        var under = P("seen_times", seen) + " · " + L("last_seen", Format.when(face["last_seen_at"].date))
        let suggestion = face["suggestion"]
        if suggestion.isObject { under += "\n" + L("face_may_be", suggestion["full_name"].text("?")) }
        return under
    }

    /// Add the face's photos to a person (a suggestion has "person_id", a person "id").
    private func assign(_ person: JSON) {
        let personId = person["person_id"].int ?? person["id"].intValue
        let name = person["full_name"].text("?")
        let photos = max(1, face["sample_count"].intValue)
        state.confirm(L("face_assign_title", name), message: P("face_assign_text", photos, photos, name),
                      yes: L("face_assign")) { send(personId, name: name) }
    }

    /// `anyway`: the mentor confirmed the face is them although it looks like someone else.
    private func send(_ personId: Int, name: String, anyway: Bool = false) {
        Task {
            do {
                _ = try await API.shared.assignCapture(id, personId: personId, anyway: anyway)
                Photos.shared.forget(.capture(id))
                state.toast(L("face_assigned", name))
                changed()
            } catch {
                state.lookAlike(error, person: name) { send(personId, name: name, anyway: true) }
            }
        }
    }

    private func delete() {
        state.confirm(L("delete_face_title", id), message: L("delete_face_text"), yes: L("delete"), destructive: true) {
            act({ try await API.shared.deleteCapture(id) }) { _ in
                Photos.shared.forget(.capture(id))
                changed()
            }
        }
    }
}

/// Choose a registered person, with a search box: members first, the suggested one on top.
struct PersonPicker: View {
    @Environment(\.dismiss) private var dismiss
    let title: String
    /// "user" for team members only, or nil for everyone.
    let type: String?
    let suggested: Int?
    let picked: (JSON) -> Void

    @State private var people: [JSON]?
    @State private var error: String?
    @State private var query = ""

    var body: some View {
        NavigationStack {
            List {
                if let error { Text(error).foregroundStyle(Color.dangerFg).rowBackground() }
                if let people {
                    let shown = filtered(people)
                    if shown.isEmpty { EmptyText(L("pick_none")).rowBackground() }
                    ForEach(shown.indices, id: \.self) { index in
                        let person = shown[index]
                        Button {
                            dismiss()
                            picked(person)
                        } label: {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(person["full_name"].text("?")).font(.body.weight(.medium)).foregroundStyle(Color.fg)
                                let line = detail(person)
                                if !line.isEmpty {
                                    Text(line).font(.footnote)
                                        .foregroundStyle(person["id"].int == suggested ? Color.accentFg : Color.muted)
                                }
                            }
                        }
                        .rowBackground()
                    }
                } else if error == nil {
                    ProgressView().frame(maxWidth: .infinity).listRowBackground(Color.clear)
                }
            }
            .onBackdrop()
            .searchable(text: $query, placement: .navigationBarDrawer(displayMode: .always), prompt: L("pick_find"))
            .navigationTitle(title)
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button(L("cancel")) { dismiss() } } }
        }
        .task {
            do {
                people = sorted(try await API.shared.people(type: type).array)
            } catch {
                self.error = Errors.message(error)
            }
        }
    }

    private func sorted(_ people: [JSON]) -> [JSON] {
        people.sorted { a, b in
            let aFirst = a["id"].int == suggested, bFirst = b["id"].int == suggested
            if aFirst != bFirst { return aFirst }
            let aGuest = a["person_type"].string == "guest", bGuest = b["person_type"].string == "guest"
            if aGuest != bGuest { return !aGuest }
            return a["full_name"].text.localizedCaseInsensitiveCompare(b["full_name"].text) == .orderedAscending
        }
    }

    private func filtered(_ people: [JSON]) -> [JSON] {
        let q = query.trimmingCharacters(in: .whitespaces).lowercased()
        guard !q.isEmpty else { return people }
        return people.filter { person in
            ["full_name", "member_id"].contains { person[$0].text.lowercased().contains(q) }
        }
    }

    private func detail(_ person: JSON) -> String {
        var parts: [String] = []
        if person["id"].int == suggested { parts.append(L("pick_looks_like")) }
        if let member = person["member_id"].string { parts.append(member) }
        if person["person_type"].string == "guest", let role = person["role"].string {
            parts.append(Format.role(role))
        } else if let subteam = person["subteam"].string {
            parts.append(Format.subteam(subteam))
        }
        return parts.joined(separator: " · ")
    }
}
