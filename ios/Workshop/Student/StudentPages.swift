import SwiftUI

// MARK: - Calendar

/// A month: a square per class (blue: came, red: missed), a bar on the days they were in, a dashed
/// day when they said they can't come; the picked day under it, with "I can't come"; then how they
/// did at their classes this season.
struct StudentCalendar: View {
    /// As far ahead as the server takes "I can't come".
    private static let aheadDays = 90
    private static let recent = 8

    @Binding var month: Day
    @Binding var picked: Day?
    @State private var calendar: JSON?
    @State private var classes: JSON?
    @State private var error: Error?
    @State private var cantCome: Day?

    var body: some View {
        Group {
            if let calendar, let classes {
                page(calendar, classes)
            } else if let error {
                Failure(message: Errors.message(error)) { Task { await load() } }
            } else {
                ProgressView().controlSize(.large).tint(.muted).frame(maxWidth: .infinity, maxHeight: .infinity)
                    .background(Backdrop())
            }
        }
        .navigationTitle(L("student_tab_calendar"))
        .navigationBarTitleDisplayMode(.inline)
        .task(id: month) { await load() }
        .sheet(item: $cantCome) { day in
            CantComeSheet(day: day) { Task { await load() } }
        }
    }

    private func load() async {
        let key = month.monthKey
        do {
            async let monthly = API.shared.studentCalendar(month: key)
            async let season = API.shared.studentClasses()
            let (shown, summary) = try await (monthly, season)
            calendar = shown
            classes = summary
            error = nil
        } catch is CancellationError {
        } catch {
            if let api = error as? APIError, api.signedOut { return } // this phone was unlinked
            if calendar == nil { self.error = error } else { AppState.shared.toast(Errors.message(error)) }
        }
    }

    private func page(_ data: JSON, _ summary: JSON) -> some View {
        let shown = Day(data["month"].text + "-01") ?? month
        let today = data["today"].day ?? Day.today
        var days: [String: JSON] = [:]
        for day in data["days"].array { days[day["date"].text] = day }
        let selected = picked.flatMap { $0.monthKey == shown.monthKey ? $0 : nil }
            ?? (today.monthKey == shown.monthKey ? today : shown.firstOfMonth)
        let lead = (shown.weekday + 5) % 7 // Monday first
        let cells = Int((Double(lead + shown.daysInMonth) / 7).rounded(.up)) * 7
        let letters = Format.weekdayLetters
        let names = Array(letters[1...] + letters[..<1])
        return ScrollViewReader { reader in
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    HStack {
                        Button { step(-1) } label: { Image(systemName: "chevron.left") }
                            .secondaryButton().accessibilityLabel(L("previous_month"))
                        Spacer()
                        Text(Format.month(shown)).font(.system(size: 22, weight: .bold)).foregroundStyle(Color.fg)
                        Spacer()
                        Button { step(1) } label: { Image(systemName: "chevron.right") }
                            .secondaryButton().accessibilityLabel(L("next_month"))
                    }
                    .id("top")
                    LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 4), count: 7), spacing: 4) {
                        ForEach(names.indices, id: \.self) { index in
                            Text(names[index]).font(.caption.weight(.semibold)).foregroundStyle(Color.dim)
                                .frame(maxWidth: .infinity)
                        }
                        ForEach(0..<cells, id: \.self) { index in
                            let number = index - lead + 1
                            if number >= 1 && number <= shown.daysInMonth {
                                let date = Day(year: shown.year, month: shown.month, day: number)
                                Button { picked = date } label: {
                                    StudentDayCell(date: date, day: days[date.iso], today: today, picked: date == selected)
                                }
                                .buttonStyle(.plain)
                            } else {
                                Color.clear.frame(height: 56)
                            }
                        }
                    }
                    .padding(.top, 14)

                    VStack(alignment: .leading, spacing: 6) {
                        legend(Color.accent, L("student_legend_came"))
                        legend(Color.danger, L("student_legend_missed"))
                        legend(Color.muted, L("student_legend_class"))
                        legend(Color.rule2, L("student_legend_cant_come"))
                        HStack(spacing: 8) {
                            RoundedRectangle(cornerRadius: 2).fill(Color.surface2)
                                .overlay(RoundedRectangle(cornerRadius: 2).stroke(Color.rule2, lineWidth: 1))
                                .frame(width: 8, height: 8)
                            Text(L("student_legend_team_day")).font(.footnote).foregroundStyle(Color.muted)
                        }
                    }
                    .padding(.top, 14)

                    if let day = days[selected.iso] {
                        dayPanel(day, date: selected, today: today).padding(.top, 20)
                    }

                    seasonClasses(summary) { day in
                        month = day.firstOfMonth
                        picked = day
                        withAnimation { reader.scrollTo("top", anchor: .top) }
                    }
                }
                .padding(16)
                .frame(maxWidth: 680, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .background(Backdrop())
            .refreshable { await load() }
        }
    }

    private func step(_ months: Int) {
        month = month.adding(months: months)
        picked = nil
    }

    private func legend(_ color: Color, _ text: String) -> some View {
        HStack(spacing: 8) {
            RoundedRectangle(cornerRadius: 2).fill(color).frame(width: 8, height: 8)
            Text(text).font(.footnote).foregroundStyle(Color.muted).fixedSize(horizontal: false, vertical: true)
        }
    }

    /// The picked day: when they were in, its classes, and "I can't come".
    private func dayPanel(_ day: JSON, date: Day, today: Day) -> some View {
        let seconds = day["seconds"].intValue
        let classes = day["classes"].array
        let absence = day["absence"]
        let open = !(date < today) && !(today.adding(days: Self.aheadDays) < date)
        return VStack(alignment: .leading, spacing: 0) {
            Eyebrow(text: Format.longDay(date))
            if let team = day["team_day"].string { Badge(text: team, tone: .accent).padding(.top, 8) }
            if seconds > 0 {
                Text(L("student_day_in", Format.duration(seconds))).foregroundStyle(Color.fg).padding(.top, 8)
            } else if !(today < date) {
                Text(L("student_day_not_in")).font(.footnote).foregroundStyle(Color.muted).padding(.top, 8)
            }
            ForEach(classes.indices, id: \.self) { index in
                StudentClassRow(item: classes[index], full: true).padding(.top, 10)
            }
            if classes.isEmpty {
                Text(L("student_day_no_classes")).font(.footnote).foregroundStyle(Color.muted).padding(.top, 6)
            }
            if absence.isObject {
                let reason = absence["reason"].text
                Text(reason.isEmpty ? L("student_you_cant_come") : L("student_you_cant_come_because", reason))
                    .foregroundStyle(Color.fg.opacity(0.8)).fixedSize(horizontal: false, vertical: true).padding(.top, 14)
                if open {
                    Button(L("student_can_come")) { canCome(absence["id"].intValue) }.secondaryButton().padding(.top, 10)
                }
            } else if open {
                Button(L("student_cant_come")) { cantCome = date }.secondaryButton().padding(.top, 14)
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .glassCard(radius: 18)
    }

    private func canCome(_ id: Int) {
        act({ try await API.shared.studentRemoveAbsence(id) }) { _ in
            AppState.shared.toast(L("student_can_come_done"))
            Task { await load() }
        }
    }

    /// How they did at their classes this season, and the latest ones.
    @ViewBuilder
    private func seasonClasses(_ summary: JSON, show: @escaping (Day) -> Void) -> some View {
        let past = summary["past"].array
        StudentHeading(L("student_my_classes"))
        Tiles {
            StatCard(label: L("student_classes_came"), value: "\(summary["came"].intValue)")
            StatCard(label: L("student_classes_missed"), value: "\(summary["missed"].intValue)",
                     danger: summary["missed"].intValue > 0)
            StatCard(label: L("student_classes_excused"), value: "\(summary["excused"].intValue)")
            StatCard(label: L("student_classes_late"), value: "\(summary["late"].intValue)")
        }
        if past.isEmpty {
            EmptyText(L("student_no_past_classes")).padding(.top, 8)
        } else {
            Eyebrow(text: L("student_recent_classes")).padding(.top, 20)
            VStack(spacing: 10) {
                ForEach(0..<min(Self.recent, past.count), id: \.self) { index in
                    let item = past[index]
                    Button { if let day = item["day"].day { show(day) } } label: {
                        StudentClassRow(item: item, withDay: true, tappable: true)
                    }
                    .buttonStyle(.plain)
                }
            }
            .padding(.top, 10)
        }
    }
}

/// A day of the student's month.
private struct StudentDayCell: View {
    let date: Day
    let day: JSON?
    let today: Day
    let picked: Bool

    var body: some View {
        let classes = day?["classes"].array ?? []
        let seconds = day?["seconds"].intValue ?? 0
        let away = day?["absence"].isObject ?? false
        let teamDay = day?["team_day"].string
        let isToday = date == today
        let shape = RoundedRectangle(cornerRadius: 10, style: .continuous)
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .top, spacing: 0) {
                Text("\(date.day)")
                    .font(.system(size: 13, weight: isToday ? .bold : .medium))
                    .foregroundStyle(isToday ? Color.accentFg : today < date ? Color.dim : Color.fg)
                Spacer(minLength: 0)
                HStack(spacing: 3) {
                    ForEach(0..<min(3, classes.count), id: \.self) { index in
                        RoundedRectangle(cornerRadius: 1.5).fill(StudentText.color(classes[index])).frame(width: 7, height: 7)
                    }
                }
                .padding(.top, 3)
            }
            Spacer(minLength: 0)
            if seconds > 0 { Capsule().fill(Color.accent).frame(height: 3) }
        }
        .padding(5)
        .frame(maxWidth: .infinity, minHeight: 56, maxHeight: 56, alignment: .topLeading)
        .background(teamDay != nil ? Color.surface2 : Color.surface, in: shape)
        .overlay(shape.stroke(picked ? Color.fg : isToday ? Color.accent : away ? Color.rule2 : Color.rule,
                              style: StrokeStyle(lineWidth: picked ? 2 : 1, dash: away && !picked && !isToday ? [4, 3] : [])))
        .contentShape(shape)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(description(classes: classes.count, seconds: seconds, away: away, teamDay: teamDay))
        .accessibilityAddTraits(picked ? .isSelected : [])
    }

    private func description(classes: Int, seconds: Int, away: Bool, teamDay: String?) -> String {
        var parts = [Format.longDay(date)]
        if seconds > 0 { parts.append(Format.duration(seconds)) }
        if classes > 0 { parts.append(P("classes_count", classes)) }
        if away { parts.append(L("student_cant_come_short")) }
        if let teamDay { parts.append(teamDay) }
        return parts.joined(separator: ", ")
    }
}

/// "I can't come" on a day, with a reason the mentors see.
private struct CantComeSheet: View {
    @Environment(\.dismiss) private var dismiss
    let day: Day
    let saved: () -> Void
    @State private var reason = ""
    @State private var saving = false
    @State private var problem: String?

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField(L("student_reason"), text: $reason, prompt: Text(L("student_reason_hint")))
                        .onChange(of: reason) { _, new in if new.count > 200 { reason = String(new.prefix(200)) } }
                        .submitLabel(.send)
                        .onSubmit(save)
                        .rowBackground()
                } header: {
                    Text(L("student_reason"))
                } footer: {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(L("student_cant_come_text", Format.longDay(day)))
                        if let problem { Text(problem).foregroundStyle(Color.dangerFg) }
                    }
                    .font(.footnote)
                }
                Section {
                    Button(L("student_cant_come_save"), action: save)
                        .primaryButton()
                        .frame(maxWidth: .infinity)
                        .disabled(saving)
                        .listRowBackground(Color.clear)
                }
            }
            .onBackdrop()
            .navigationTitle(L("student_cant_come"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(L("cancel")) { dismiss() } }
            }
        }
        .presentationDetents([.medium, .large])
    }

    private func save() {
        guard !saving else { return }
        saving = true
        problem = nil
        let why = reason.trimmingCharacters(in: .whitespacesAndNewlines)
        Task {
            do {
                _ = try await API.shared.studentAddAbsence(day: day.iso, reason: why.isEmpty ? nil : why)
                AppState.shared.toast(L("student_cant_come_done"))
                saved()
                dismiss()
            } catch {
                saving = false
                problem = Errors.message(error)
            }
        }
    }
}

// MARK: - Hours

/// What the Hours tab loads at once; `stamp` tells a new answer from a redraw.
struct StudentHoursPage {
    let hours: JSON
    let points: JSON
    let visits: JSON
    let stamp = UUID()
}

/// Their hours this season (today, week, season, days, by week), their points (how they add up,
/// the mentors' awards, by day) and their visits, a page at a time.
struct StudentHours: View {
    private static let weeks = 10
    private static let pointDays = 10

    @StateObject private var loader = Loader { try await StudentHours.fetch() }
    /// Visits loaded with "Show older visits", after the first page.
    @State private var older: [JSON] = []
    @State private var olderMore: Bool?
    @State private var loadingMore = false

    static func fetch() async throws -> StudentHoursPage {
        async let hours = API.shared.studentHours()
        async let points = API.shared.studentPoints()
        async let visits = API.shared.studentVisits(before: nil)
        return try await StudentHoursPage(hours: hours, points: points, visits: visits)
    }

    var body: some View {
        Loaded(loader) { data in
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    hours(data.hours)
                    points(data.points)
                    visits(data.visits)
                }
                .padding(16)
                .frame(maxWidth: 680, alignment: .leading)
                .frame(maxWidth: .infinity)
            }
            .background(Backdrop())
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("student_tab_hours"))
        .navigationBarTitleDisplayMode(.inline)
        .onChange(of: loader.value?.stamp) { _, _ in
            // A new answer starts again from the newest visits.
            older = []
            olderMore = nil
        }
    }

    @ViewBuilder
    private func hours(_ hours: JSON) -> some View {
        let weeks = hours["weeks"].array
        let most = max(1, weeks.map { $0["seconds"].intValue }.max() ?? 1)
        Eyebrow(text: L("student_since", Format.day(hours["season_start"].day ?? Day.today, withYear: true)))
            .padding(.top, 4)
        Tiles {
            StatCard(label: L("student_today"), value: StudentText.hours(hours["today"].intValue))
            StatCard(label: L("student_week"), value: StudentText.hours(hours["week"].intValue))
            StatCard(label: L("student_season"), value: StudentText.hours(hours["season"].intValue))
            StatCard(label: L("student_days_in"), value: "\(hours["days"].intValue)")
        }
        .padding(.top, 12)
        StudentHeading(L("student_by_week"))
        VStack(spacing: 8) {
            ForEach(Array(weeks.suffix(Self.weeks).reversed().enumerated()), id: \.offset) { _, week in
                weekBar(week, most: most)
            }
        }
    }

    private func weekBar(_ week: JSON, most: Int) -> some View {
        let seconds = week["seconds"].intValue
        let monday = week["week"].day.map { Format.day($0) } ?? ""
        return HStack(spacing: 8) {
            Mono(monday, color: .muted).frame(width: 64, alignment: .leading)
            GeometryReader { geometry in
                ZStack(alignment: .leading) {
                    Capsule().fill(Color.rule)
                    if seconds > 0 {
                        Capsule().fill(Color.accent)
                            .frame(width: max(3, geometry.size.width * CGFloat(seconds) / CGFloat(most)))
                    }
                }
            }
            .frame(height: 10)
            Mono(StudentText.hours(seconds), color: seconds > 0 ? .fg : .dim).frame(width: 72, alignment: .trailing)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(L("student_week_of", monday, Format.duration(seconds)))
    }

    @ViewBuilder
    private func points(_ points: JSON) -> some View {
        let rules = points["rules"]
        let awards = points["awards"].array
        let days = points["days"].array
        StudentHeading(L("student_points_title"), top: 32)
        StatCard(label: L("student_points"), value: "\(points["total"].intValue)")
        VStack(spacing: 6) {
            line(L("student_points_attendance"), points["attendance"].intValue)
            line(L("student_points_team_days"), points["team_days"].intValue)
            line(L("student_points_penalties"), points["penalties"].intValue)
            line(L("student_points_mentors"), points["adjustments"].intValue)
        }
        .padding(.top, 12)
        if rules.isObject {
            Text(L("student_points_rules", rules["min_minutes"].intValue, rules["day"].intValue, rules["hour"].intValue,
                   rules["team_day"].intValue, abs(rules["no_sign_out"].intValue)))
                .font(.footnote).foregroundStyle(Color.muted).fixedSize(horizontal: false, vertical: true).padding(.top, 10)
        }
        if !awards.isEmpty {
            Eyebrow(text: L("student_points_awards")).padding(.top, 20)
            ForEach(awards.indices, id: \.self) { index in
                let award = awards[index]
                let meta = [Format.when(award["created_at"].date), award["awarded_by"].text].filter { !$0.isEmpty }
                pointRow(award["reason"].text, meta.joined(separator: " · "), award["points"].intValue).padding(.top, 8)
            }
        }
        if !days.isEmpty {
            Eyebrow(text: L("student_points_days")).padding(.top, 20)
            ForEach(0..<min(Self.pointDays, days.count), id: \.self) { index in
                let day = days[index]
                pointRow(day["day"].day.map { Format.longDay($0) } ?? "", Self.dayParts(day), day["total"].intValue)
                    .padding(.top, 8)
            }
        }
    }

    private static func dayParts(_ day: JSON) -> String {
        var parts: [String] = []
        if day["seconds"].intValue > 0 { parts.append(Format.duration(day["seconds"].intValue)) }
        if day["team_day"].intValue > 0 { parts.append(L("student_points_team_day")) }
        if day["penalty"].intValue < 0 { parts.append(L("student_points_no_sign_out")) }
        return parts.joined(separator: " · ")
    }

    private func line(_ label: String, _ value: Int) -> some View {
        HStack {
            Text(label).foregroundStyle(Color.fg)
            Spacer()
            Text(PointsScreen.signed(value)).font(.system(size: 15, design: .monospaced))
                .foregroundStyle(value < 0 ? Color.dangerFg : Color.fg)
        }
    }

    private func pointRow(_ title: String, _ meta: String, _ value: Int) -> some View {
        HStack(spacing: 8) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title).foregroundStyle(Color.fg)
                if !meta.isEmpty { Mono(meta) }
            }
            Spacer(minLength: 4)
            Badge(text: PointsScreen.signed(value), tone: value < 0 ? .danger : .neutral)
        }
    }

    @ViewBuilder
    private func visits(_ page: JSON) -> some View {
        let items = page["items"].array + older
        let more = olderMore ?? page["more"].bool
        StudentHeading(L("student_visits"), top: 32)
        if items.isEmpty { EmptyText(L("student_no_visits")) }
        ForEach(items.indices, id: \.self) { index in visit(items[index]) }
        if more, let oldest = items.last {
            Button(L("student_more_visits")) { loadMore(oldest) }
                .secondaryButton().disabled(loadingMore).padding(.top, 14)
        }
    }

    private func visit(_ visit: JSON) -> some View {
        let start = visit["start"].date
        let end = visit["end"].date
        let times = end == nil ? L("class_in_since", Format.time(start)) : L("time_range", Format.time(start), Format.time(end))
        let doors = [visit["camera_in"].string.map { L("student_door_in", $0) },
                     visit["camera_out"].string.map { L("student_door_out", $0) }].compactMap { $0 }
        let auto = visit["auto_signed_out"].bool
        return VStack(alignment: .leading, spacing: 2) {
            Text(visit["day"].day.map { Format.longDay($0) } ?? "").font(.body.weight(.medium)).foregroundStyle(Color.fg)
            Mono(times + " · " + Format.duration(visit["seconds"].intValue), color: .muted)
            if !doors.isEmpty { Text(doors.joined(separator: " · ")).font(.footnote).foregroundStyle(Color.muted) }
            if auto || visit["signed_out_by_mentor"].bool {
                Badge(text: auto ? L("student_visit_auto") : L("student_visit_mentor"), tone: auto ? .danger : .neutral)
                    .padding(.top, 4)
            }
            Divider().overlay(Color.rule).padding(.top, 10)
        }
        .padding(.top, 10)
    }

    private func loadMore(_ oldest: JSON) {
        guard !loadingMore else { return }
        loadingMore = true
        act({ try await API.shared.studentVisits(before: oldest["start"].string) }, done: { page in
            loadingMore = false
            older += page["items"].array
            olderMore = page["more"].bool
        }, failed: { loadingMore = false })
    }
}

// MARK: - Messages

/// What the Messages tab loads at once.
struct StudentChat {
    let messages: [JSON]
    let news: [JSON]
    let stamp = UUID()
}

/// The mentors' announcements for this student, and their own conversation with the mentors:
/// they write, any mentor answers, and the phone tells them when one does.
struct StudentMessages: View {
    private static let announcements = 5

    @StateObject private var loader = Loader { try await StudentMessages.fetch() }
    @Binding var unread: Int
    @State private var text = ""
    @State private var sending = false
    @State private var allNews = false

    static func fetch() async throws -> StudentChat {
        let me = try await API.shared.studentMe()
        async let list = API.shared.studentMessages() // marks the mentors' answers read
        async let news = API.shared.studentAnnouncements()
        let (messages, announcements) = try await (list, news)
        Store.setStudent(me)
        Alerts.sawReply(me)
        Store.lastAnnouncement = max(Store.lastAnnouncement, announcements.array.first?["id"].intValue ?? 0)
        return StudentChat(messages: messages["messages"].array, news: announcements.array)
    }

    var body: some View {
        Loaded(loader, every: 15) { chat in
            ChatView(messages: chat.messages, mine: { $0["from_student"].bool },
                     author: { $0["from_student"].bool ? L("student_you") : $0["author_name"].text(L("student_mentors")) },
                     empty: L("student_messages_empty"), startAtEnd: false) {
                news(chat.news)
                VStack(alignment: .leading, spacing: 4) {
                    Text(L("student_messages_title")).font(.title3.weight(.bold)).foregroundStyle(Color.fg)
                        .accessibilityAddTraits(.isHeader)
                    Text(L("student_messages_text")).font(.footnote).foregroundStyle(Color.muted)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.top, 18)
            } compose: {
                ComposeBar(text: $text, hint: L("student_hint"), sending: sending, send: send)
            }
        }
        .navigationTitle(L("student_tab_messages"))
        .navigationBarTitleDisplayMode(.inline)
        .onAppear { unread = 0 }
        .onChange(of: loader.value?.stamp) { _, _ in unread = 0 }
    }

    @ViewBuilder
    private func news(_ news: [JSON]) -> some View {
        let count = allNews ? news.count : min(Self.announcements, news.count)
        Text(L("student_announcements")).font(.title3.weight(.bold)).foregroundStyle(Color.fg)
            .accessibilityAddTraits(.isHeader)
        if news.isEmpty { EmptyText(L("student_no_announcements")) }
        ForEach(0..<count, id: \.self) { index in AnnouncementCard(item: news[index]) }
        if count < news.count {
            Button(L("student_more_announcements", news.count - count)) { allNews = true }.secondaryButton()
        }
    }

    private func send() {
        let body = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !body.isEmpty, !sending else { return }
        sending = true
        act({ try await API.shared.studentSend(body) }, done: { _ in
            sending = false
            text = ""
            Task { await loader.load() }
        }, failed: { sending = false }) // what was typed stays, to send again
    }
}
