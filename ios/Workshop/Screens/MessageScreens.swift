import SwiftUI

/// Students' messages to the mentors (mentors and admins): one conversation per student, the
/// newest first, with how many no mentor has read yet.
struct MessagesScreen: View {
    @StateObject private var loader = Loader { try await API.shared.conversations().array }
    @State private var picking = false
    @State private var path: Int?

    var body: some View {
        Loaded(loader, every: 20) { conversations in
            List {
                Section {
                    Text(L("messages_lede")).font(.subheadline).foregroundStyle(Color.muted).listRowBackground(Color.clear)
                }
                Section {
                    if conversations.isEmpty { EmptyText(L("messages_none")).rowBackground() }
                    ForEach(conversations.indices, id: \.self) { index in
                        let conversation = conversations[index]
                        let person = conversation["person"]
                        let last = conversation["last"]
                        if person.isObject && last.isObject {
                            NavigationLink(value: Route.thread(person["id"].intValue, person["full_name"].text("?"))) {
                                row(person: person, last: last, unread: conversation["unread"].intValue)
                            }
                            .rowBackground()
                        }
                    }
                } header: {
                    Header(L("messages_conversations"), note: "\(conversations.count)")
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("messages_title"))
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { picking = true } label: { Image(systemName: "square.and.pencil") }.accessibilityLabel(L("messages_write"))
            }
        }
        .sheet(isPresented: $picking) {
            PersonPicker(title: L("messages_write"), type: "user", suggested: nil) { person in path = person["id"].int }
        }
        .navigationDestination(item: $path) { id in ThreadScreen(personId: id, name: "") }
    }

    private func row(person: JSON, last: JSON, unread: Int) -> some View {
        var text = String(last["body"].text.split(separator: "\n", maxSplits: 1).first ?? "")
        if !last["from_student"].bool { text = L("messages_by", last["author_name"].text("?"), text) }
        return PersonRow(person: person, subtitle: text + "\n" + Format.when(last["created_at"].date), size: 40) {
            if unread > 0 { Badge(text: "\(unread)", tone: .accent) }
        }
    }
}

/// One student's conversation with the mentors, oldest first, and a box to answer in. Opening it
/// marks the student's messages read; the answer goes to the student's phone.
struct ThreadScreen: View {
    let personId: Int
    let name: String
    @StateObject private var loader: Loader<JSON>
    @State private var text = ""
    @State private var sending = false

    init(personId: Int, name: String) {
        self.personId = personId
        self.name = name
        _loader = StateObject(wrappedValue: Loader { try await API.shared.thread(personId) })
    }

    var body: some View {
        Loaded(loader, every: 15) { thread in
            let person = thread["person"]
            let shownName = person["full_name"].text(name.isEmpty ? "?" : name)
            let messages = thread["messages"].array
            ChatView(messages: messages, mine: { !$0["from_student"].bool },
                     author: { $0["from_student"].bool ? shownName : $0["author_name"].text("?") },
                     empty: L("chat_empty", shownName)) {
                NavigationLink(value: Route.person(personId)) {
                    PersonRow(person: person, subtitle: person["member_id"].string, size: 44) { Chevron() }
                        .padding(12)
                        .glassCard(radius: 18)
                }
                .buttonStyle(.plain)
                if !thread["has_phone"].bool {
                    Text(L("chat_no_phone", shownName)).font(.footnote).foregroundStyle(Color.muted)
                }
            } compose: {
                ComposeBar(text: $text, hint: L("chat_hint", shownName), sending: sending, send: send)
            }
        }
        .navigationTitle(L("messages_title"))
        .navigationBarTitleDisplayMode(.inline)
    }

    private func send() {
        let body = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !body.isEmpty, !sending else { return }
        sending = true
        act({ try await API.shared.sendMessage(personId, body) }, done: { _ in
            sending = false
            text = ""
            Task { await loader.load() }
        }, failed: { sending = false }) // what was typed stays, to send again
    }
}

/// Messages as bubbles (one's own on the right, with Seen or Sent), scrolled to the newest, and
/// the box to write in at the bottom.
struct ChatView<Top: View, Compose: View>: View {
    let messages: [JSON]
    let mine: (JSON) -> Bool
    let author: (JSON) -> String
    let empty: String
    /// Open at the newest message; else at the top, scrolling down only for a new one.
    var startAtEnd = true
    @ViewBuilder var header: () -> Top
    @ViewBuilder var compose: () -> Compose

    var body: some View {
        ScrollViewReader { reader in
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    header()
                    if messages.isEmpty {
                        Text(empty).font(.subheadline).foregroundStyle(Color.dim).padding(.top, 8)
                    }
                    ForEach(messages.indices, id: \.self) { index in
                        let message = messages[index]
                        ChatBubble(message: message, mine: mine(message), name: author(message))
                    }
                    Color.clear.frame(height: 1).id("end")
                }
                .padding(16)
            }
            .scrollDismissesKeyboard(.interactively)
            .background(Backdrop())
            .safeAreaInset(edge: .bottom) { compose() }
            .onAppear { if startAtEnd { reader.scrollTo("end", anchor: .bottom) } }
            .onChange(of: messages.last?["id"].int) { _, _ in
                withAnimation { reader.scrollTo("end", anchor: .bottom) }
            }
        }
    }
}

/// One message: who and when above, the text in a box.
struct ChatBubble: View {
    let message: JSON
    let mine: Bool
    let name: String

    var body: some View {
        VStack(alignment: mine ? .trailing : .leading, spacing: 4) {
            Text(name + " · " + Format.when(message["created_at"].date)).font(.caption).foregroundStyle(Color.muted)
            Text(message["body"].text)
                .font(.body)
                .foregroundStyle(Color.fg)
                .textSelection(.enabled)
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
                .glassCard(radius: 18, tint: mine ? .accent : nil)
                .frame(maxWidth: 520, alignment: mine ? .trailing : .leading)
            if mine {
                let seen = message["read_at"].string != nil
                Text(seen ? L("chat_seen") : L("chat_sent")).font(.caption2).foregroundStyle(seen ? Color.accentFg : Color.dim)
            }
        }
        .frame(maxWidth: .infinity, alignment: mine ? .trailing : .leading)
        .padding(mine ? .leading : .trailing, 40)
    }
}

/// The box to write in, with Send; what was typed stays until it is sent.
struct ComposeBar: View {
    @Binding var text: String
    let hint: String
    let sending: Bool
    let send: () -> Void

    var body: some View {
        HStack(alignment: .bottom, spacing: 10) {
            TextField(hint, text: $text, axis: .vertical)
                .lineLimit(1...6)
                .padding(.horizontal, 14)
                .padding(.vertical, 10)
                .glassCard(radius: 20)
                .onChange(of: text) { _, new in if new.count > 1000 { text = String(new.prefix(1000)) } }
            Button(action: send) {
                Image(systemName: "arrow.up").font(.body.weight(.bold)).frame(width: 22, height: 22)
            }
            .primaryButton()
            .buttonBorderShape(.circle)
            .disabled(sending || text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            .accessibilityLabel(L("chat_send"))
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(.ultraThinMaterial)
    }
}
