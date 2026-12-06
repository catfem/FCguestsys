import SwiftUI

/// The form for a new person (a team member or a guest, with face photos), for registering a
/// saved unknown face, or for changing someone.
struct PersonEditView: View {
    enum Mode {
        case new(type: String, capture: Int?)
        case edit(JSON)
    }

    @Environment(\.dismiss) private var dismiss
    let mode: Mode
    let onSave: (JSON) -> Void

    @State private var type = "user"
    @State private var name = ""
    @State private var role = "student"
    @State private var memberId = ""
    @State private var subteam = ""
    @State private var department = ""
    @State private var jobTitle = ""
    @State private var host = ""
    @State private var purpose = ""
    @State private var pass = 0
    @State private var status = "active"
    @State private var note = ""
    @State private var photos: [Data] = []
    @State private var problem: String?
    @State private var saving = false
    @State private var initial = ""
    @State private var ready = false
    @State private var discarding = false
    @State private var removing: Int?

    private static let userRoles = ["student", "mentor"]
    private static let guestRoles = ["visiting_team", "sponsor", "parent", "alumni", "visitor"]
    private static let subteams = ["", "marketing", "engineering", "programming"]
    private static let statuses = ["active", "pending", "disabled"]
    /// Guest pass choices: hours from now; 0 keeps the current end, -1 means no end.
    private static let newPass = [24, 72, 168, 720]
    private static let editPass = [0, 24, 168, -1]

    init(mode: Mode, onSave: @escaping (JSON) -> Void) {
        self.mode = mode
        self.onSave = onSave
    }

    private var person: JSON? {
        if case let .edit(person) = mode { return person }
        return nil
    }

    private var capture: Int? {
        if case let .new(_, capture) = mode { return capture }
        return nil
    }

    private var isNew: Bool { person == nil }
    private var guest: Bool { type == "guest" }

    var body: some View {
        NavigationStack {
            Form {
                if let capture {
                    Section {
                        HStack(spacing: 14) {
                            RemotePhoto(key: .capture(capture))
                                .frame(width: 64, height: 64)
                                .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
                            Text(L("register_face_text")).font(.footnote).foregroundStyle(Color.muted)
                        }
                        .listRowBackground(Color.clear)
                    }
                }
                Section {
                    Picker(L("field_type"), selection: $type) {
                        Text(L("team_member")).tag("user")
                        Text(L("guest")).tag("guest")
                    }
                    .pickerStyle(.segmented)
                    .listRowBackground(Color.clear)
                    .onChange(of: type) { _, next in switchType(next) }
                } header: {
                    Header(L("field_type"))
                }
                Section {
                    labelled(L("field_name"), $name)
                    Picker(L("field_role"), selection: $role) {
                        ForEach(guest ? Self.guestRoles : Self.userRoles, id: \.self) { Text(Format.role($0)).tag($0) }
                    }
                    .rowBackground()
                    labelled(L("field_member_id"), $memberId, prompt: L("member_id_hint"))
                    if !guest {
                        Picker(L("field_subteam"), selection: $subteam) {
                            ForEach(Self.subteams, id: \.self) { Text($0.isEmpty ? L("no_subteam") : Format.subteam($0)).tag($0) }
                        }
                        .rowBackground()
                    }
                    labelled(departmentLabel, $department)
                    if guest {
                        labelled(L("field_visiting"), $host)
                        labelled(L("field_purpose"), $purpose)
                        Picker(L("field_valid_until"), selection: $pass) {
                            ForEach(passChoices.indices, id: \.self) { Text(passChoices[$0]).tag($0) }
                        }
                        .rowBackground()
                    } else {
                        labelled(L("field_job_title"), $jobTitle)
                    }
                    Picker(L("field_status"), selection: $status) {
                        ForEach(Self.statuses, id: \.self) { Text(Format.status($0)).tag($0) }
                    }
                    .rowBackground()
                    TextField(L("field_note"), text: $note, prompt: Text(L("note_hint")), axis: .vertical)
                        .lineLimit(2...6)
                        .rowBackground()
                } header: {
                    Header(L("profile"))
                }
                if isNew && capture == nil { photoSection }
                if let problem {
                    Section { Text(problem).foregroundStyle(Color.dangerFg).listRowBackground(Color.clear) }
                }
            }
            .onBackdrop()
            .tint(.accent)
            .navigationTitle(capture != nil ? L("register_face_title") : isNew ? L("add_person") : L("edit_person"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(L("cancel")) { close() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(isNew ? L("add_person") : L("save")) { save() }.disabled(saving)
                }
            }
            .interactiveDismissDisabled(changed)
            .confirmationDialog(L("discard_title"), isPresented: $discarding, titleVisibility: .visible) {
                Button(L("discard"), role: .destructive) { dismiss() }
                Button(L("cancel"), role: .cancel) {}
            } message: {
                Text(L("discard_text"))
            }
            .confirmationDialog(L("remove_photo_title"), isPresented: Binding(get: { removing != nil }, set: { if !$0 { removing = nil } }),
                                titleVisibility: .visible, presenting: removing) { index in
                Button(L("remove_photo"), role: .destructive) { if photos.indices.contains(index) { photos.remove(at: index) } }
                Button(L("cancel"), role: .cancel) {}
            }
        }
        .onAppear(perform: fill)
    }

    // MARK: fields

    /// A text field with its name above it, so a filled-in field still says what it is.
    private func labelled(_ label: String, _ text: Binding<String>, prompt: String? = nil) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(label).font(.caption).foregroundStyle(Color.muted)
            TextField(label, text: text, prompt: Text(prompt ?? label).foregroundStyle(Color.dim))
                .foregroundStyle(Color.fg)
        }
        .rowBackground()
    }

    private var departmentLabel: String {
        guest ? L("field_organisation") : role == "mentor" ? L("field_mentor_org") : L("field_class")
    }

    private var passChoices: [String] {
        if isNew { return Self.newPass.map(passLabel) }
        let until = person?["valid_until"].date
        return [until == nil ? L("pass_keep_open") : L("pass_keep", Format.when(until))] + Self.editPass.dropFirst().map(passLabel)
    }

    private func passLabel(_ hours: Int) -> String {
        if hours < 0 { return L("pass_no_end") }
        if hours % 24 != 0 || hours < 24 { return P("pass_hours", hours) }
        let days = hours / 24
        return days % 7 == 0 ? P("pass_weeks", days / 7) : P("pass_days", days)
    }

    private func fill() {
        guard !ready else { return }
        ready = true
        if case let .new(newType, _) = mode { type = newType == "guest" ? "guest" : "user" }
        if let person {
            type = person["person_type"].string == "guest" ? "guest" : "user"
            name = person["full_name"].text
            memberId = person["member_id"].text
            subteam = person["subteam"].text
            department = person["department"].text
            jobTitle = person["job_title"].text
            host = person["host_name"].text
            purpose = person["visit_purpose"].text
            status = Self.statuses.contains(person["status"].text) ? person["status"].text : "active"
            note = person["description"].text
        }
        let options = guest ? Self.guestRoles : Self.userRoles
        let current = person?["role"].string
        role = current.flatMap { options.contains($0) ? $0 : nil } ?? (guest ? "visitor" : "student")
        initial = snapshot
    }

    private func switchType(_ next: String) {
        let options = next == "guest" ? Self.guestRoles : Self.userRoles
        if !options.contains(role) { role = next == "guest" ? "visitor" : "student" }
    }

    // MARK: photos

    private var photoSection: some View {
        Section {
            Text(L("photos_new_help")).font(.footnote).foregroundStyle(Color.muted).listRowBackground(Color.clear)
            if !photos.isEmpty {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(photos.indices, id: \.self) { index in
                            Thumbnail(data: photos[index])
                                .onTapGesture { removing = index }
                                .accessibilityLabel(L("photo_n", index + 1))
                        }
                    }
                }
                .listRowBackground(Color.clear)
            }
            Mono(photos.isEmpty ? L("photos_none_yet") : P("photos_ready", photos.count)).listRowBackground(Color.clear)
            PhotoButtons(takeLabel: L("take_photo")) { photos.append(contentsOf: $0) }
                .listRowBackground(Color.clear)
        } header: {
            Header(L("face_photos"))
        }
    }

    // MARK: save

    private var snapshot: String {
        [type, role, name, memberId, subteam, department, jobTitle, host, purpose, String(pass), status, note, String(photos.count)]
            .joined(separator: "|")
    }

    private var changed: Bool { ready && !saving && snapshot != initial }

    private func close() {
        if changed { discarding = true } else { dismiss() }
    }

    private func clean(_ text: String) -> String { text.trimmingCharacters(in: .whitespacesAndNewlines) }

    private func orNull(_ text: String) -> Any { clean(text).isEmpty ? NSNull() : clean(text) }

    private func passEnd() -> Date? {
        let hours = (isNew ? Self.newPass : Self.editPass)[max(0, min(pass, 3))]
        return hours > 0 ? Date().addingTimeInterval(Double(hours) * 3600) : nil
    }

    private static func iso(_ date: Date) -> String {
        let format = ISO8601DateFormatter()
        format.formatOptions = [.withInternetDateTime]
        return format.string(from: date)
    }

    private func save() {
        guard !saving else { return }
        if clean(name).isEmpty {
            problem = L("name_missing")
            return
        }
        if isNew && capture == nil && photos.isEmpty {
            problem = L("photos_missing")
            return
        }
        problem = nil
        saving = true
        if let person { update(person["id"].intValue) } else { create() }
    }

    private func create() {
        var form = Multipart()
        form.field("person_type", type)
        form.field("status", status)
        form.field("full_name", clean(name))
        form.field("member_id", clean(memberId))
        form.field("department", clean(department))
        form.field("description", clean(note))
        form.field("role", role)
        if guest {
            form.field("host_name", clean(host))
            form.field("visit_purpose", clean(purpose))
            if let end = passEnd() { form.field("valid_until", Self.iso(end)) }
        } else {
            form.field("job_title", clean(jobTitle))
            form.field("subteam", subteam)
        }
        let upload = photos
        let capture = capture
        act({
            if let capture { return try await API.shared.registerCapture(capture, form) }
            return try await API.shared.createPerson(form, photos: upload)
        }, done: { created in
            saving = false
            initial = snapshot
            if let capture { Photos.shared.forget(.capture(capture)) }
            AppState.shared.toast(L("person_added", created["full_name"].text))
            onSave(created)
            dismiss()
        }, failed: { saving = false })
    }

    private func update(_ id: Int) {
        var changes: [String: Any] = [
            "person_type": type, "status": status, "full_name": clean(name), "member_id": orNull(memberId),
            "department": orNull(department), "description": orNull(note), "role": role,
        ]
        if guest {
            changes["host_name"] = orNull(host)
            changes["visit_purpose"] = orNull(purpose)
            if pass > 0 { changes["valid_until"] = passEnd().map { Self.iso($0) as Any } ?? NSNull() }
        } else {
            changes["job_title"] = orNull(jobTitle)
            changes["subteam"] = subteam.isEmpty ? NSNull() : subteam
        }
        act({ try await API.shared.updatePerson(id, changes) }, done: { updated in
            saving = false
            initial = snapshot
            AppState.shared.toast(L("saved_person", updated["full_name"].text))
            onSave(updated)
            dismiss()
        }, failed: { saving = false })
    }
}

/// A photo picked for a new person, small.
private struct Thumbnail: View {
    let data: Data
    @State private var image: UIImage?

    var body: some View {
        Color.surface2
            .frame(width: 72, height: 72)
            .overlay {
                if let image { Image(uiImage: image).resizable().scaledToFill() }
            }
            .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
            .task {
                let data = data
                image = await Task.detached { UIImage(data: data)?.preparingThumbnail(of: CGSize(width: 144, height: 144)) }.value
            }
    }
}
