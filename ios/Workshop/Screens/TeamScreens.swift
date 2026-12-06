import SwiftUI

/// Notes from the mentors in the students' app (with a notification): to every team, or some.
struct AnnouncementsScreen: View {
    @EnvironmentObject private var state: AppState
    @StateObject private var loader = Loader { try await API.shared.announcements().array }
    @State private var writing = false

    var body: some View {
        Loaded(loader) { notes in
            List {
                Section {
                    Text(L("ios_announce_lede")).font(.subheadline).foregroundStyle(Color.muted).listRowBackground(Color.clear)
                }
                Section {
                    if notes.isEmpty { EmptyText(L("ios_announce_none")).rowBackground() }
                    ForEach(notes.indices, id: \.self) { index in
                        let note = notes[index]
                        VStack(alignment: .leading, spacing: 6) {
                            Text(note["body"].text).font(.body).foregroundStyle(Color.fg)
                                .fixedSize(horizontal: false, vertical: true)
                            let teams = note["subteams"].strings
                            Text(L("ios_announce_by", note["author_name"].text("—"), Format.when(note["created_at"].date))
                                 + " · " + (teams.isEmpty ? L("student_every_team") : Format.teams(teams)))
                                .font(.footnote).foregroundStyle(Color.muted)
                        }
                        .padding(.vertical, 4)
                        .rowBackground()
                        .swipeActions {
                            if state.canEdit {
                                Button(L("delete"), role: .destructive) { delete(note) }
                            }
                        }
                    }
                } header: {
                    Header(L("ios_announce_title"), note: notes.isEmpty ? nil : "\(notes.count)")
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("ios_announce_title"))
        .toolbar {
            if state.canEdit {
                ToolbarItem(placement: .primaryAction) {
                    Button { writing = true } label: { Image(systemName: "square.and.pencil") }
                        .accessibilityLabel(L("ios_announce_write"))
                }
            }
        }
        .sheet(isPresented: $writing) {
            AnnounceSheet { Task { await loader.load() } }
        }
    }

    private func delete(_ note: JSON) {
        state.confirm(L("ios_announce_delete_title"), message: L("ios_announce_delete_text"), yes: L("delete"), destructive: true) {
            act({ try await API.shared.deleteAnnouncement(note["id"].intValue) }) { _ in Task { await loader.load() } }
        }
    }
}

/// Write an announcement and choose which teams it is for.
struct AnnounceSheet: View {
    @Environment(\.dismiss) private var dismiss
    let sent: () -> Void
    @State private var text = ""
    @State private var teams: Set<String> = []
    @State private var sending = false

    private static let subteams = ["marketing", "engineering", "programming"]

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(L("ios_announce_placeholder"), text: $text, axis: .vertical)
                        .lineLimit(4...10)
                        .rowBackground()
                } header: {
                    Header(L("ios_announce_body"))
                }
                Section {
                    ForEach(Self.subteams, id: \.self) { team in
                        Toggle(Format.subteam(team), isOn: Binding(
                            get: { teams.contains(team) },
                            set: { on in if on { teams.insert(team) } else { teams.remove(team) } }))
                            .rowBackground()
                    }
                } header: {
                    Header(L("ios_announce_to"))
                } footer: {
                    Text(L("ios_announce_to_hint")).font(.footnote).foregroundStyle(Color.dim)
                }
            }
            .onBackdrop()
            .tint(.accent)
            .navigationTitle(L("ios_announce_write"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(L("cancel")) { dismiss() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button(L("ios_announce_send")) { send() }
                        .disabled(sending || text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                }
            }
        }
    }

    private func send() {
        sending = true
        let fields: [String: Any] = ["body": text.trimmingCharacters(in: .whitespacesAndNewlines),
                                     "subteams": Self.subteams.filter(teams.contains)]
        act({ try await API.shared.addAnnouncement(fields) }, done: { _ in
            AppState.shared.toast(L("ios_announce_sent"))
            sent()
            dismiss()
        }, failed: { sending = false })
    }
}

/// A QR code that signs another phone or iPad in as this account (the admin panel's "Link my
/// phone"): scanned by the Android or iOS app.
struct LinkPhoneScreen: View {
    @EnvironmentObject private var state: AppState

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                LinkQR(make: { try await API.shared.accountLinkCode() }) { device in
                    L("qr_linked", device, state.session?.name ?? "")
                }
                VStack(alignment: .leading, spacing: 10) {
                    step(1, L("ios_link_step_open"))
                    step(2, L("ios_link_step_scan"))
                    step(3, L("ios_link_step_done", state.session?.name ?? ""))
                }
                .padding(16)
                .glassCard(radius: 18)
            }
            .padding(16)
        }
        .background(Backdrop())
        .navigationTitle(L("ios_link_title"))
    }

    private func step(_ number: Int, _ text: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Text("\(number)").font(.system(size: 13, weight: .bold, design: .monospaced)).foregroundStyle(Color.accentFg)
            Text(text).font(.subheadline).foregroundStyle(Color.fg).fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// Link a student's phone: the app opens in student mode for them.
struct StudentQRSheet: View {
    @Environment(\.dismiss) private var dismiss
    let personId: Int
    let name: String
    let done: () -> Void

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    LinkQR(make: { try await API.shared.studentLinkCode(personId) }) { device in
                        done()
                        return L("qr_linked", device, name)
                    }
                    VStack(alignment: .leading, spacing: 10) {
                        Text("1  " + L("qr_step_open", name))
                        Text("2  " + L("qr_step_scan"))
                        Text("3  " + L("qr_step_done", name))
                    }
                    .font(.subheadline)
                    .foregroundStyle(Color.fg)
                    .padding(16)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .glassCard(radius: 18)
                }
                .padding(16)
            }
            .background(Backdrop())
            .navigationTitle(L("qr_title", name))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button(L("done")) { dismiss() } } }
        }
    }
}
