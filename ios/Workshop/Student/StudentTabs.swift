import SwiftUI

/// A student's phone: Home, Calendar, Hours and Messages, each with only the student's own hours,
/// classes and messages (the server's /api/student/*, through the phone's student link).
struct StudentTabs: View {
    enum Tab: Hashable { case home, calendar, hours, messages }

    @EnvironmentObject private var state: AppState
    @State private var tab = Tab.home
    @State private var month = Day.today.firstOfMonth
    @State private var picked: Day?
    @State private var unread = 0

    var body: some View {
        TabView(selection: $tab) {
            NavigationStack { StudentHome(unread: $unread, select: { tab = $0 }, showDay: show) }
                .tabItem { Label(L("student_tab_home"), systemImage: "house.fill") }
                .tag(Tab.home)
            NavigationStack { StudentCalendar(month: $month, picked: $picked) }
                .tabItem { Label(L("student_tab_calendar"), systemImage: "calendar") }
                .tag(Tab.calendar)
            NavigationStack { StudentHours() }
                .tabItem { Label(L("student_tab_hours"), systemImage: "clock.fill") }
                .tag(Tab.hours)
            NavigationStack { StudentMessages(unread: $unread) }
                .tabItem { Label(L("student_tab_messages"), systemImage: "bubble.left.and.bubble.right.fill") }
                .tag(Tab.messages)
                .badge(tab == .messages ? 0 : unread)
        }
        .minimizingTabBar()
        .task { openRequested(state.launchScreen()) }
        .onChange(of: state.screenRequest) { _, _ in openRequested(nil) }
    }

    /// `-screen home|calendar|hours|messages|day:2026-12-03|settings`, or a notification's page.
    private func openRequested(_ launch: String?) {
        if let launch { open(launch) }
        if let screen = state.screenRequest {
            state.screenRequest = nil
            open(screen)
        }
    }

    private func open(_ screen: String) {
        let parts = screen.split(separator: ":", maxSplits: 1).map(String.init)
        switch parts.first ?? "" {
        case "home": tab = .home
        case "calendar": tab = .calendar
        case "hours": tab = .hours
        case "messages": tab = .messages
        case "day": if parts.count > 1, let day = Day(parts[1]) { show(day) }
        case "settings": state.showSettings = true
        default: break
        }
    }

    /// The calendar on one day (a class or a day they can't come, tapped on Home).
    private func show(_ day: Day) {
        month = day.firstOfMonth
        picked = day
        tab = .calendar
    }
}

// MARK: - Home

/// Who and where, how many are in, hours and points, the next classes, the days they said they
/// can't come, the latest announcements, their own login, and this phone (app updates, unlink).
struct StudentHome: View {
    @EnvironmentObject private var state: AppState
    @StateObject private var loader = Loader { try await StudentHome.fetch() }
    @Binding var unread: Int
    let select: (StudentTabs.Tab) -> Void
    let showDay: (Day) -> Void

    var body: some View {
        Loaded(loader, every: 30) { home in // how many are in changes
            ScrollView {
                page(home)
                    .padding(16)
                    .frame(maxWidth: 680, alignment: .leading)
                    .frame(maxWidth: .infinity)
            }
            .background(Backdrop())
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("student_tab_home"))
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { state.showSettings = true } label: { Image(systemName: "gearshape") }
                    .accessibilityLabel(L("settings"))
            }
        }
        .onChange(of: loader.value?["me"]["unread_messages"].intValue) { _, count in unread = count ?? 0 }
    }

    /// What is on screen needs no notification: only what comes after it does.
    static func fetch() async throws -> JSON {
        let home = try await API.shared.studentHome()
        Format.setZone(home["timezone"].string)
        let me = home["me"]
        if me.isObject { Store.setStudent(me) }
        Store.lastPassage = max(Store.lastPassage, me["last_passage"]["id"].intValue)
        Store.lastAnnouncement = max(Store.lastAnnouncement, me["latest_announcement"]["id"].intValue)
        // Their own login, for the bottom of the page (an older server has none: no section).
        guard var page = home.raw as? [String: Any] else { return home }
        if let login = try? await API.shared.studentLogin(), login.isObject { page["login"] = login.raw }
        return JSON(page)
    }

    @ViewBuilder
    private func page(_ home: JSON) -> some View {
        let me = home["me"]
        let workshop = home["workshop"]
        let hours = home["hours"]
        let classes = home["next_classes"].array
        let absences = home["absences"].array
        let news = home["announcements"].array
        VStack(alignment: .leading, spacing: 0) {
            // Who and where.
            Eyebrow(text: L("student_kicker"))
            Text(me["full_name"].text("?")).font(.system(size: 30, weight: .heavy)).foregroundStyle(Color.fg)
                .padding(.top, 6)
            let line = [me["member_id"].string, me["subteam"].string.map { Format.subteam($0) }].compactMap { $0 }
            if !line.isEmpty { Mono(line.joined(separator: " · "), color: .muted).padding(.top, 6) }
            let inside = me["is_inside"].bool
            Badge(text: inside ? L("student_inside") : L("student_outside"), tone: inside ? .accent : .neutral).padding(.top, 14)
            if let passage = StudentText.passage(me["last_passage"]) {
                Text(passage).font(.footnote).foregroundStyle(me["last_passage"]["auto"].bool ? Color.dangerFg : Color.muted)
                    .fixedSize(horizontal: false, vertical: true).padding(.top, 8)
            }

            // How many are in.
            StudentHeading(L("student_now_title"))
            HStack(spacing: 10) {
                StatCard(label: L("student_now_students"), value: "\(workshop["students_inside"].intValue)")
                StatCard(label: L("student_now_mentors"), value: "\(workshop["mentors_inside"].intValue)")
                StatCard(label: L("student_now_guests"), value: "\(workshop["guests_inside"].intValue)")
            }

            // Hours and points.
            StudentHeading(L("student_hours_title"))
            Button { select(.hours) } label: {
                Tiles {
                    StatCard(label: L("student_today"), value: StudentText.hours(hours["today"].intValue))
                    StatCard(label: L("student_week"), value: StudentText.hours(hours["week"].intValue))
                    StatCard(label: L("student_season"), value: StudentText.hours(hours["season"].intValue))
                    StatCard(label: L("student_points"), value: "\(home["points"].intValue)")
                }
            }
            .buttonStyle(.plain)

            // Next classes.
            StudentHeading(L("student_next_classes"))
            if classes.isEmpty { EmptyText(L("student_no_classes_soon")) }
            VStack(spacing: 10) {
                ForEach(classes.indices, id: \.self) { index in
                    let item = classes[index]
                    Button { if let day = item["day"].day { showDay(day) } } label: {
                        StudentClassRow(item: item, withDay: true, full: false, tappable: true)
                    }
                    .buttonStyle(.plain)
                }
            }

            // Days they can't come.
            if !absences.isEmpty {
                StudentHeading(L("student_cant_come_title"))
                VStack(alignment: .leading, spacing: 0) {
                    ForEach(absences.indices, id: \.self) { index in
                        let absence = absences[index]
                        if let day = absence["day"].day {
                            Button { showDay(day) } label: {
                                let reason = absence["reason"].text
                                Text(Format.longDay(day) + (reason.isEmpty ? "" : " · " + reason))
                                    .foregroundStyle(Color.fg)
                                    .frame(maxWidth: .infinity, alignment: .leading)
                                    .padding(.vertical, 8)
                                    .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
            }

            // Announcements.
            StudentHeading(L("student_announcements"))
            if news.isEmpty { EmptyText(L("student_no_announcements")) }
            VStack(spacing: 10) {
                ForEach(news.indices, id: \.self) { index in AnnouncementCard(item: news[index]) }
            }
            if !news.isEmpty {
                Button(L("student_all_messages")) { select(.messages) }.secondaryButton().padding(.top, 10)
            }

            // Their member card, when the server is linked to the team website.
            if home["member_card"].isObject {
                Divider().overlay(Color.rule).padding(.top, 32)
                StudentCardPanel(card: home["member_card"])
            }

            // Their own login.
            if home["login"].isObject {
                Divider().overlay(Color.rule).padding(.top, 32)
                StudentLoginPanel(login: home["login"]) { Task { await loader.load() } }
            }

            // This phone.
            Divider().overlay(Color.rule).padding(.top, 32)
            AppUpdatePanel().padding(.top, 20)
            PrivacyPanel().padding(.top, 16)
            Divider().overlay(Color.rule).padding(.top, 28)
            Button(L("student_unlink"), role: .destructive) { unlink() }.secondaryButton(.dangerFg).padding(.top, 20)
            Mono(Store.url ?? "").padding(.top, 20)
        }
    }

    private func unlink() {
        state.confirm(L("student_unlink_title"), message: L("student_unlink_text"), yes: L("student_unlink"), destructive: true) {
            act({ try await API.shared.studentUnlink() }) { _ in
                AppState.shared.studentUnlinked()
                AppState.shared.toast(L("student_unlinked"))
            }
        }
    }
}

// MARK: - pieces the student's tabs share

/// A heading over a part of a student's page.
struct StudentHeading: View {
    let text: String
    var top: CGFloat = 28
    init(_ text: String, top: CGFloat = 28) {
        self.text = text
        self.top = top
    }

    var body: some View {
        Text(text).font(.title3.weight(.bold)).foregroundStyle(Color.fg)
            .padding(.top, top).padding(.bottom, 12)
            .accessibilityAddTraits(.isHeader)
    }
}

/// Figures two to a row.
struct Tiles<Content: View>: View {
    @ViewBuilder var content: () -> Content
    var body: some View {
        LazyVGrid(columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)], spacing: 10) {
            content()
        }
    }
}

enum StudentText {
    /// "12.5 h".
    static func hours(_ seconds: Int) -> String { L("student_hours_value", Format.hours(seconds)) }

    /// "Signed in today, 6:02 PM · Front door", or how the last visit ended; nil before any.
    static func passage(_ passage: JSON) -> String? {
        guard passage.isObject else { return nil }
        let when = Format.when(passage["at"].date)
        let camera = passage["camera"].string
        if passage["direction"].string == "in" {
            let line = L("student_signed_in", when)
            return camera.map { line + " · " + $0 } ?? line
        }
        if passage["auto"].bool { return L("student_signed_out_auto", when) }
        if passage["by_mentor"].bool { return L("student_signed_out_mentor", when) }
        let line = L("student_signed_out", when)
        return camera.map { line + " · " + $0 } ?? line
    }

    /// Came, Missed, Can't come, Coming up or Cancelled.
    static func status(_ item: JSON) -> (String, Badge.Tone) {
        if item["skipped"].bool { return (L("class_cancelled"), .neutral) }
        switch item["status"].text("pending") {
        case "came": return (L("class_came"), .accent)
        case "missed": return (L("class_missed"), .danger)
        case "excused": return (L("class_excused"), .neutral)
        default: return (L("class_pending"), .neutral)
        }
    }

    /// A class's square on the calendar, coloured by whether they came.
    static func color(_ item: JSON) -> Color {
        if item["skipped"].bool { return .rule2 }
        switch item["status"].text("pending") {
        case "came": return .accent
        case "missed": return .danger
        case "excused": return .rule2
        default: return .muted
        }
    }
}

/// One class: its name, when and where, and whether the student came. `withDay` adds the date
/// (lists of several days); `full` adds when they were in, late, left early and the mentors' note.
struct StudentClassRow: View {
    let item: JSON
    var withDay = false
    var full = false
    var tappable = false

    var body: some View {
        let skipped = item["skipped"].bool
        let (status, tone) = StudentText.status(item)
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 10) {
                RoundedRectangle(cornerRadius: 2).fill(skipped ? Color.rule2 : Color.accent).frame(width: 3, height: 36)
                VStack(alignment: .leading, spacing: 2) {
                    Text(item["title"].text).font(.body.weight(.bold)).foregroundStyle(skipped ? Color.muted : Color.fg)
                        .strikethrough(skipped)
                    Mono(whenLine, color: .muted)
                }
                Spacer(minLength: 4)
                Badge(text: status, tone: tone)
                if tappable { Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Color.dim) }
            }
            if full {
                if let flags = flagLine {
                    Text(flags).font(.footnote).foregroundStyle(Color.muted).padding(.top, 8)
                }
                if let note = item["note"].string, !skipped {
                    Text(note).font(.footnote).foregroundStyle(Color.fg.opacity(0.8)).padding(.top, 6)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .glassCard(radius: 16)
        .contentShape(Rectangle())
    }

    private var whenLine: String {
        var line = ""
        if withDay, let day = item["day"].day { line = Format.day(day) + " · " }
        line += L("time_range", Format.clock(item["start_time"].string), Format.clock(item["end_time"].string))
        if let place = item["place"].string { line += " · " + place }
        return line
    }

    private var flagLine: String? {
        var flags: [String] = []
        if let arrived = item["arrived"].date {
            let left = item["left"].date
            flags.append(left == nil ? L("class_in_since", Format.time(arrived)) : L("time_range", Format.time(arrived), Format.time(left)))
        }
        if item["late"].bool { flags.append(L("class_late")) }
        if item["left_early"].bool { flags.append(L("class_left_early")) }
        return flags.isEmpty ? nil : flags.joined(separator: " · ")
    }
}

/// An announcement: the text, then for whom, by whom and when.
struct AnnouncementCard: View {
    let item: JSON

    var body: some View {
        let teams = item["subteams"].strings
        let meta = [teams.isEmpty ? L("student_every_team") : Format.teams(teams), item["author_name"].text,
                    Format.when(item["created_at"].date)].filter { !$0.isEmpty }.joined(separator: " · ")
        VStack(alignment: .leading, spacing: 8) {
            Text(item["body"].text).foregroundStyle(Color.fg).textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
            Mono(meta)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .glassCard(radius: 16)
    }
}

/// A mentor unlinked this phone, the student's password changed, or the student was deleted:
/// nothing can load any more. They sign in again, or scan a new QR code.
struct StudentGoneView: View {
    @EnvironmentObject private var state: AppState

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Spacer()
            Crest(size: 64)
            Eyebrow(text: L("student_kicker")).padding(.top, 24)
            Text(L("student_gone_title")).font(.system(size: 30, weight: .heavy)).foregroundStyle(Color.fg).padding(.top, 8)
            Text(L("student_gone")).foregroundStyle(Color.muted).fixedSize(horizontal: false, vertical: true).padding(.top, 12)
            HStack(spacing: 12) {
                Button(L("login_sign_in")) { state.phase = .login(notice: nil) }.primaryButton()
                Button(L("scan_qr")) { state.scan() }.secondaryButton()
            }
            .padding(.top, 24)
            Button(L("settings")) { state.showSettings = true }.secondaryButton().padding(.top, 12)
            Spacer()
        }
        .padding(28)
        .frame(maxWidth: 560, alignment: .leading)
    }
}
