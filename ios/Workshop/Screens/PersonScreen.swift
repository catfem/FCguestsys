import SwiftUI

/// One person: who they are, their hours, face photos, linked phones and latest scans.
struct PersonScreen: View {
    @EnvironmentObject private var state: AppState
    @Environment(\.dismiss) private var dismiss
    let id: Int
    @StateObject private var loader: Loader<Page>
    @State private var editing = false
    @State private var linking = false
    @State private var uploading = false
    @State private var allLearned = false  // every learned photo shown, not only the newest
    @State private var photosShown = false  // photos load only when asked for, to spare mobile data

    struct Page {
        var person: JSON
        var hours: JSON? // a row of the hours report; nil for guests
        var events: [JSON]
        var phones: [JSON]? // a student's linked phones; nil for everyone else
    }

    init(id: Int) {
        self.id = id
        _loader = StateObject(wrappedValue: Loader { try await PersonScreen.fetch(id) })
    }

    static func fetch(_ id: Int) async throws -> Page {
        let person = try await API.shared.person(id)
        var hours: JSON?
        if person["person_type"].string != "guest" {
            hours = try await API.shared.hours()["items"].array.first { $0["id"].int == id }
        }
        let events = try await API.shared.events(limit: 10, offset: 0, personId: id)["items"].array
        var phones: [JSON]?
        if isStudent(person) {
            do {
                phones = try await API.shared.studentPhones(id).array
            } catch let error as APIError where error.status == 404 {
                phones = nil // a server from before phone links
            }
        }
        return Page(person: person, hours: hours, events: events, phones: phones)
    }

    static func isStudent(_ person: JSON) -> Bool {
        person["person_type"].string == "user" && person["role"].string == "student"
    }

    var body: some View {
        Loaded(loader) { page in
            let person = page.person
            let name = person["full_name"].text("?")
            List {
                Section { head(person) }.listRowBackground(Color.clear)
                if state.canEdit { Section { actions(person) }.listRowBackground(Color.clear) }
                if let hours = page.hours { hoursSection(hours) }
                details(person)
                photos(person, name: name)
                if let phones = page.phones { phonesSection(phones, person: person, name: name) }
                recent(page.events, name: name)
                if state.isAdmin {
                    Section {
                        Button(L("delete_person"), role: .destructive) { delete(person) }
                            .foregroundStyle(Color.dangerFg)
                            .rowBackground()
                    }
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
            .sheet(isPresented: $editing) {
                PersonEditView(mode: .edit(person)) { _ in Task { await loader.load() } }
            }
            .sheet(isPresented: $linking) {
                StudentQRSheet(personId: id, name: name) { Task { await loader.load() } }
            }
        }
        .navigationTitle(L("person_title"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            if state.isAdmin && loader.value != nil {
                ToolbarItem(placement: .primaryAction) { Button(L("edit")) { editing = true } }
            }
        }
    }

    // MARK: header and actions

    private func head(_ person: JSON) -> some View {
        let guest = person["person_type"].string == "guest"
        let status = person["status"].text("active")
        let inside = person["is_inside"].bool
        return HStack(alignment: .top, spacing: 16) {
            Avatar(person, size: 88)
            VStack(alignment: .leading, spacing: 4) {
                Text(person["full_name"].text("?")).font(.system(size: 28, weight: .bold)).foregroundStyle(Color.fg)
                let role = Format.roleLine(person)
                if !role.isEmpty { Text(role).foregroundStyle(Color.muted) }
                if let member = person["member_id"].string { Mono(member, color: .muted) }
                Flow(spacing: 6) {
                    if status != "active" { Badge(text: Format.status(status), tone: status == "disabled" ? .danger : .neutral) }
                    if guest && PeopleScreen.expired(person) { Badge(text: L("status_expired"), tone: .danger) }
                    Badge(text: inside ? L("inside") : L("outside"), tone: inside ? .accent : .neutral)
                }
                .padding(.top, 6)
            }
        }
    }

    private func actions(_ person: JSON) -> some View {
        let name = person["full_name"].text
        let inside = person["is_inside"].bool
        return HStack(spacing: 10) {
            if person["status"].string == "pending" && state.isAdmin {
                Button(L("approve")) { change(["status": "active"], done: L("approved", name)) }.primaryButton()
            }
            Button(inside ? L("sign_out_person") : L("sign_in_person")) {
                change(["is_inside": !inside], done: inside ? L("signed_out_person", name) : L("signed_in_person", name))
            }
            .secondaryButton()
        }
        .controlSize(.small)
    }

    private func change(_ changes: [String: Any], done: String) {
        act({ try await API.shared.updatePerson(id, changes) }) { _ in
            state.toast(done)
            Task { await loader.load() }
        }
    }

    // MARK: hours and profile

    private func hoursSection(_ row: JSON) -> some View {
        Section {
            HStack(alignment: .top, spacing: 8) {
                tile(L("hours_today"), Format.duration(row["today"].intValue))
                tile(L("hours_week"), Format.duration(row["week"].intValue))
                tile(L("hours_season"), Format.hours(row["season"].intValue) + " h")
                tile(L("hours_days"), "\(row["days"].intValue)").frame(maxWidth: 70)
            }
            .rowBackground()
        } header: {
            Header(L("hours_title"), note: row["is_inside"].bool ? L("in_now") : nil)
        }
    }

    private func tile(_ label: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Eyebrow(text: label)
            Text(value).font(.system(size: 17, weight: .bold)).foregroundStyle(Color.fg).minimumScaleFactor(0.7).lineLimit(1)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.vertical, 4)
    }

    private func details(_ person: JSON) -> some View {
        let guest = person["person_type"].string == "guest"
        return Section {
            detail(L("field_type"), Format.type(person["person_type"].string))
            detail(L("field_status"), Format.status(person["status"].string))
            if !guest {
                detail(L("field_subteam"), person["subteam"].string.map { Format.subteam($0) } ?? L("no_subteam"))
                detail(L("field_job_title"), person["job_title"].string)
                detail(L("field_class"), person["department"].string)
            } else {
                detail(L("field_organisation"), person["department"].string)
                detail(L("field_visiting"), person["host_name"].string)
                detail(L("field_purpose"), person["visit_purpose"].string)
                let until = person["valid_until"].date
                detail(L("field_valid_until"), until == nil ? L("never_expires") : Format.when(until))
            }
            detail(L("field_note"), person["description"].string)
            detail(L("field_last_seen"), person["last_seen_at"].date.map { Format.when($0) })
            detail(L("field_added"), person["created_at"].date.map { Format.when($0) })
        } header: {
            Header(L("profile"))
        }
    }

    @ViewBuilder
    private func detail(_ label: String, _ value: String?) -> some View {
        if let value, !value.isEmpty {
            HStack(alignment: .firstTextBaseline, spacing: 12) {
                Eyebrow(text: label).frame(maxWidth: .infinity, alignment: .leading)
                Text(value).font(.subheadline).foregroundStyle(Color.fg)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .layoutPriority(1)
            }
            .rowBackground()
        }
    }

    // MARK: photos

    /// The newest learned photos shown before "Show all".
    private static let learnedShown = 12

    private func photos(_ person: JSON, name: String) -> some View {
        let samples = person["samples"].array
        // Photos learned from the kiosk camera (app/services/learning.py) go apart, newest
        // first. There can be a hundred: the newest few show until "Show all" is tapped.
        let registered = samples.filter { $0["source"].string != "kiosk" }
        let learned = Array(samples.filter { $0["source"].string == "kiosk" }.reversed())
        let shown = allLearned ? learned : Array(learned.prefix(Self.learnedShown))
        return Section {
            if samples.isEmpty {
                Text(L("no_photos_text")).font(.subheadline).foregroundStyle(Color.dangerFg).rowBackground()
            } else if !photosShown {
                Button(P("photos_show", samples.count)) { photosShown = true }
                    .secondaryButton()
                    .listRowBackground(Color.clear)
            } else {
                if !registered.isEmpty {
                    photoGrid(registered, count: samples.count, name: name)
                }
                if !learned.isEmpty {
                    Text(P("photos_learned_count", learned.count)).font(.subheadline.weight(.medium)).rowBackground()
                    photoGrid(shown, count: samples.count, name: name)
                    if shown.count < learned.count {
                        Button(L("photos_learned_all", learned.count)) { allLearned = true }
                            .secondaryButton()
                            .listRowBackground(Color.clear)
                    }
                    Text(L("photos_learned_note")).font(.footnote).foregroundStyle(Color.muted).rowBackground()
                }
            }
            Text(L("photos_help")).font(.footnote).foregroundStyle(Color.muted).rowBackground()
            if state.isAdmin {
                PhotoButtons { upload($0, name: name) }
                    .disabled(uploading)
                    .listRowBackground(Color.clear)
            }
        } header: {
            Header(L("face_photos"), note: "\(samples.count)")
        }
    }

    private func photoGrid(_ samples: [JSON], count: Int, name: String) -> some View {
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 6), count: 4), spacing: 6) {
            ForEach(samples.indices, id: \.self) { index in
                photo(samples[index], number: index + 1, count: count, name: name)
            }
        }
        .padding(.vertical, 6)
        .rowBackground()
    }

    private func photo(_ sample: JSON, number: Int, count: Int, name: String) -> some View {
        // Learned from the kiosk camera (app/services/learning.py): marked, so a wrong one is
        // easy to spot and remove.
        let learned = sample["source"].string == "kiosk"
        let key = PhotoKey.sample(sample["id"].intValue)
        return Color.surface2
            .aspectRatio(1, contentMode: .fit)
            .overlay { RemotePhoto(key: key, placeholder: Format.initials(name)) }
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
            .overlay(alignment: .topLeading) {
                if learned {
                    Text(L("photo_learned_tag")).font(.system(size: 10, weight: .semibold))
                        .foregroundStyle(Color.bg).padding(.horizontal, 4).background(Color.fg).padding(4)
                }
            }
            .accessibilityLabel(learned ? L("photo_n_learned", number) : L("photo_n", number))
            .onTapGesture { if state.isAdmin { removePhoto(sample, count: count, name: name) } }
    }

    private func removePhoto(_ sample: JSON, count: Int, name: String) {
        let only = count == 1
        state.confirm(only ? L("remove_only_photo_title") : L("remove_photo_title"),
                      message: only ? L("remove_only_photo_text", name) : L("remove_photo_text"),
                      yes: L("remove_photo"), destructive: true) {
            act({ try await API.shared.deleteSample(sample["id"].intValue) }) { _ in
                Photos.shared.forget(.sample(sample["id"].intValue))
                Task { await loader.load() }
            }
        }
    }

    /// `anyway`: the mentor confirmed photos that look like someone else are this person.
    private func upload(_ photos: [Data], name: String, anyway: Bool = false) {
        guard !photos.isEmpty else { return }
        uploading = true
        state.toast(L("uploading"))
        Task {
            do {
                let added = try await API.shared.addSamples(id, photos: photos, anyway: anyway)
                uploading = false
                photosShown = true  // show what was added
                let saved = added.array.count
                state.toast(saved == photos.count ? P("photos_added", saved)
                            : L("photos_partly", P("photos_added", saved), photos.count - saved))
                await loader.load()
            } catch {
                uploading = false
                state.lookAlike(error, person: name) { upload(photos, name: name, anyway: true) }
            }
        }
    }

    // MARK: phones, scans, delete

    /// The phones linked to this student (student mode), and a QR code to link another.
    private func phonesSection(_ phones: [JSON], person: JSON, name: String) -> some View {
        let active = person["status"].string == "active"
        return Section {
            if phones.isEmpty { EmptyText(L("phones_none")).rowBackground() }
            ForEach(phones.indices, id: \.self) { index in
                let phone = phones[index]
                let device = phone["name"].string ?? L("a_phone")
                Row(title: device, subtitle: phoneLine(phone), trailing: {
                    if state.isAdmin {
                        Button(L("phones_unlink")) { unlink(phone["id"].intValue, device: device, name: name) }
                            .secondaryButton().controlSize(.small)
                    }
                })
                .rowBackground()
            }
            Text(L("phones_help")).font(.footnote).foregroundStyle(Color.muted).rowBackground()
            if state.canEdit {
                HStack(spacing: 10) {
                    if state.isAdmin { // linking a student's phone is an admin's change
                        Button(L("phones_link")) { linking = true }.secondaryButton().disabled(!active)
                    }
                    NavigationLink(value: Route.thread(id, name)) { Text(L("messages_title")) }.secondaryButton()
                }
                .controlSize(.small)
                .listRowBackground(Color.clear)
                if !active && state.isAdmin { Text(L("phones_not_active")).font(.footnote).foregroundStyle(Color.muted).listRowBackground(Color.clear) }
            }
        } header: {
            Header(L("phones_title"), note: phones.isEmpty ? nil : "\(phones.count)")
        }
    }

    private func phoneLine(_ phone: JSON) -> String {
        let when = Format.when(phone["created_at"].date)
        var line = phone["created_by"].string.map { L("phones_linked_by", $0, when) } ?? L("phones_linked_at", when)
        if let seen = phone["last_seen_at"].date { line += "\n" + L("phones_last_seen", Format.when(seen)) }
        return line
    }

    private func unlink(_ linkId: Int, device: String, name: String) {
        state.confirm(L("phones_unlink_title", device), message: L("phones_unlink_text", name), yes: L("phones_unlink"), destructive: true) {
            act({ try await API.shared.unlinkStudentPhone(id, linkId) }) { _ in
                state.toast(L("phones_unlinked", device))
                Task { await loader.load() }
            }
        }
    }

    private func recent(_ events: [JSON], name: String) -> some View {
        Section {
            if events.isEmpty { EmptyText(L("no_scans_person")).rowBackground() }
            ForEach(events.indices, id: \.self) { index in EventRow(event: events[index]).rowBackground() }
            if events.count >= 10 {
                NavigationLink(value: Route.log(id, name)) { Text(L("all_scans")).foregroundStyle(Color.accentFg) }.rowBackground()
            }
        } header: {
            Header(L("recent_scans"))
        }
    }

    private func delete(_ person: JSON) {
        let name = person["full_name"].text
        state.confirm(L("delete_person_title", name), message: P("delete_person_text", person["sample_count"].intValue),
                      yes: L("delete"), destructive: true) {
            act({ try await API.shared.deletePerson(id) }) { _ in
                state.toast(L("deleted_person", name))
                dismiss()
            }
        }
    }
}
