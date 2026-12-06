import SwiftUI

/// Who came each day, team days and late nights, a month at a time.
struct CalendarScreen: View {
    @State private var month = Day.today.firstOfMonth
    @State private var data: JSON?
    @State private var error: Error?

    var body: some View {
        Group {
            if let data {
                page(data)
            } else if let error {
                Failure(message: Errors.message(error)) { Task { await load() } }
            } else {
                ProgressView().tint(.muted).frame(maxWidth: .infinity, maxHeight: .infinity).background(Backdrop())
            }
        }
        .navigationTitle(L("calendar_title"))
        .task(id: month) { await load() }
    }

    private func load() async {
        do {
            data = try await API.shared.calendar(month: month.monthKey)
            error = nil
        } catch is CancellationError {
        } catch {
            if data == nil { self.error = error } else { AppState.shared.toast(Errors.message(error)) }
        }
    }

    private func page(_ data: JSON) -> some View {
        let today = data["today"].day ?? Day.today
        let members = max(1, data["members"].intValue)
        var days: [String: JSON] = [:]
        for day in data["days"].array { days[day["date"].text] = day }
        let lead = (month.weekday + 5) % 7 // Monday first
        let cells = Int((Double(lead + month.daysInMonth) / 7).rounded(.up)) * 7
        let shown = days.values.filter { Day($0["date"].text)?.monthKey == month.monthKey }
        let teamDays = shown.filter { $0["team_day"].string != nil }.count
        let lateNights = shown.reduce(0) { $0 + $1["late_nights"].intValue }
        let letters = Format.weekdayLetters
        let names = Array(letters[1...] + letters[..<1])
        return ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                HStack {
                    Button { month = month.adding(months: -1) } label: { Image(systemName: "chevron.left") }
                        .secondaryButton().accessibilityLabel(L("previous_month"))
                    Spacer()
                    Text(Format.month(month)).font(.system(size: 22, weight: .bold)).foregroundStyle(Color.fg)
                    Spacer()
                    Button { month = month.adding(months: 1) } label: { Image(systemName: "chevron.right") }
                        .secondaryButton().accessibilityLabel(L("next_month"))
                }
                LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 4), count: 7), spacing: 4) {
                    ForEach(names.indices, id: \.self) { index in
                        Text(names[index]).font(.caption.weight(.semibold)).foregroundStyle(Color.dim).frame(maxWidth: .infinity)
                    }
                    ForEach(0..<cells, id: \.self) { index in
                        let number = index - lead + 1
                        if number >= 1 && number <= month.daysInMonth {
                            let date = Day(year: month.year, month: month.month, day: number)
                            NavigationLink(value: Route.day(date.iso)) {
                                DayCell(date: date, day: days[date.iso], members: members, today: today)
                            }
                            .buttonStyle(.plain)
                        } else {
                            Color.clear.frame(height: 60)
                        }
                    }
                }
                VStack(alignment: .leading, spacing: 6) {
                    legend(.accent, L("calendar_legend_bar"))
                    legend(.fg, L("calendar_legend_team_day"))
                    legend(.danger, L("calendar_legend_late"))
                }
                .padding(.top, 6)
                Text(L("calendar_summary", P("team_days", teamDays), P("late_nights_count", lateNights)))
                    .font(.footnote).foregroundStyle(Color.muted)
            }
            .padding(16)
        }
        .background(Backdrop())
        .refreshable { await load() }
    }

    private func legend(_ color: Color, _ text: String) -> some View {
        HStack(spacing: 8) {
            Circle().fill(color).frame(width: 8, height: 8)
            Text(text).font(.footnote).foregroundStyle(Color.muted)
        }
    }
}

/// One day in the month: its number, how many came (and a bar for the share of members), a red
/// dot for late nights and a white one for a team day.
private struct DayCell: View {
    let date: Day
    let day: JSON?
    let members: Int
    let today: Day

    var body: some View {
        let present = day?["present"].intValue ?? 0
        let teamDay = day?["team_day"].string
        let isToday = date == today
        VStack(alignment: .leading, spacing: 2) {
            Text("\(date.day)")
                .font(.system(size: 13, weight: isToday ? .bold : .medium))
                .foregroundStyle(isToday ? Color.accentFg : today < date ? Color.dim : Color.fg)
            if present > 0 { Text("\(present)").font(.system(size: 15, weight: .bold)).foregroundStyle(Color.fg) }
            Spacer(minLength: 0)
            GeometryReader { geometry in
                if present > 0 {
                    Capsule().fill(Color.accent)
                        .frame(width: max(3, geometry.size.width * min(1, CGFloat(present) / CGFloat(members))), height: 3)
                }
            }
            .frame(height: 3)
        }
        .padding(5)
        .frame(maxWidth: .infinity, minHeight: 60, maxHeight: 60, alignment: .topLeading)
        .background(teamDay != nil ? Color.surface2 : Color.surface, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(isToday ? Color.accent : Color.rule, lineWidth: 1))
        .overlay(alignment: .topTrailing) {
            if (day?["late_nights"].intValue ?? 0) > 0 { Circle().fill(Color.danger).frame(width: 7, height: 7).padding(5) }
        }
        .overlay(alignment: .bottomTrailing) {
            if teamDay != nil { Circle().fill(Color.fg).frame(width: 7, height: 7).padding(5) }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel([Format.longDay(date), present > 0 ? P("people_count", present) : nil, teamDay]
            .compactMap { $0 }.joined(separator: ", "))
    }
}

/// One day: its classes, who can't come, who came (from when to when, their points) and who did not.
struct DayScreen: View {
    @EnvironmentObject private var state: AppState
    let date: String
    @StateObject private var loader: Loader<JSON>
    @State private var naming = false
    @State private var teamDayName = ""

    init(date: String) {
        let day = Day(date) ?? Day.today
        self.date = day.iso
        _loader = StateObject(wrappedValue: Loader { try await API.shared.calendarDay(day.iso) })
    }

    private var day: Day { Day(date) ?? Day.today }

    var body: some View {
        Loaded(loader) { data in
            let future = data["is_future"].bool
            let present = data["present"].array
            let absent = data["absent"].array
            let guests = data["guests"].intValue
            List {
                Section {
                    VStack(alignment: .leading, spacing: 12) {
                        Text(Format.longDay(day)).font(.system(size: 26, weight: .bold)).foregroundStyle(Color.fg)
                        if let teamDay = data["team_day"].string {
                            Banner(title: L("team_day_title", teamDay), text: L("team_day_text"),
                                   action: state.canEdit ? L("team_day_clear") : nil, onAction: clearTeamDay)
                        } else if state.canEdit {
                            Button(L("team_day_set")) {
                                teamDayName = ""
                                naming = true
                            }
                            .secondaryButton()
                            .controlSize(.small)
                        }
                    }
                    .listRowBackground(Color.clear)
                }
                classes(data["classes"].array, future: future)
                cantCome(data["absences"].array)
                Section {
                    if present.isEmpty { EmptyText(future ? L("day_future") : L("day_nobody")).rowBackground() }
                    ForEach(present.indices, id: \.self) { index in
                        let member = present[index]
                        NavigationLink(value: Route.person(member["id"].intValue)) { presentRow(member) }.rowBackground()
                    }
                } header: {
                    Header(L("day_present"), note: guests > 0
                           ? P("people_count", present.count) + " · " + P("guests", guests) : P("people_count", present.count))
                }
                if !future {
                    Section {
                        if absent.isEmpty { EmptyText(L("day_everyone")).rowBackground() }
                        ForEach(absent.indices, id: \.self) { index in
                            let member = absent[index]
                            let last = member["last_seen_at"].date
                            let when = last == nil ? L("never_in") : L("last_in", Format.when(last))
                            let role = Format.roleLine(member)
                            NavigationLink(value: Route.person(member["id"].intValue)) {
                                PersonRow(person: member, subtitle: role.isEmpty ? when : role + "\n" + when, size: 36)
                            }
                            .rowBackground()
                        }
                    } header: {
                        Header(L("day_absent"), note: P("people_count", absent.count))
                    }
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .navigationTitle(Format.day(day, withYear: true))
        .navigationBarTitleDisplayMode(.inline)
        .alert(L("team_day_set"), isPresented: $naming) {
            TextField(L("team_day_hint"), text: $teamDayName)
            Button(L("cancel"), role: .cancel) {}
            Button(L("save")) { setTeamDay() }
        } message: {
            Text(L("team_day_text"))
        }
    }

    /// The day's classes: who of their teams came, who can't come, who was late (or, ahead, how
    /// many are expected). A class opens its attendance; mentors can cancel it for the day.
    @ViewBuilder
    private func classes(_ classes: [JSON], future: Bool) -> some View {
        if !classes.isEmpty {
            Section {
                ForEach(classes.indices, id: \.self) { index in
                    let item = classes[index]
                    let id = item["class_id"].int ?? item["id"].intValue
                    NavigationLink(value: Route.classOn(id, date, item["title"].text)) { classRow(item, future: future) }
                        .rowBackground()
                        .swipeActions {
                            if state.canEdit {
                                if item["skipped"].bool {
                                    Button(L("ios_class_restore")) { skip(id, false) }.tint(.accent)
                                } else {
                                    Button(L("ios_class_cancel_day"), role: .destructive) { skip(id, true) }
                                }
                            }
                        }
                        .contextMenu {
                            if state.canEdit {
                                if item["skipped"].bool {
                                    Button(L("ios_class_restore")) { skip(id, false) }
                                } else {
                                    Button(L("ios_class_cancel_day"), role: .destructive) { skip(id, true) }
                                }
                            }
                        }
                }
            } header: {
                Header(L("day_classes"), note: P("classes_count", classes.count))
            }
        }
    }

    private func classRow(_ item: JSON, future: Bool) -> some View {
        let skipped = item["skipped"].bool
        var under = L("time_range", item["start_time"].text, item["end_time"].text)
        if let place = item["place"].string { under += " · " + place }
        let teams = item["subteams"].strings
        under += "\n" + (teams.isEmpty ? L("student_every_team") : Format.teams(teams))
        var counts: [String] = []
        if !skipped {
            if item["excused"].intValue > 0 { counts.append(L("day_class_excused", item["excused"].intValue)) }
            if item["late"].intValue > 0 { counts.append(L("day_class_late", item["late"].intValue)) }
            if item["others"].intValue > 0 { counts.append(L("day_class_others", item["others"].intValue)) }
        }
        if !counts.isEmpty { under += "\n" + counts.joined(separator: " · ") }
        return HStack(spacing: 12) {
            RoundedRectangle(cornerRadius: 2).fill(skipped ? Color.rule2 : Color.accent).frame(width: 3, height: 40)
            VStack(alignment: .leading, spacing: 2) {
                Text(item["title"].text).font(.body.weight(.medium)).foregroundStyle(Color.fg)
                Text(under).font(.footnote).foregroundStyle(Color.muted)
            }
            Spacer(minLength: 4)
            if skipped {
                Badge(text: L("class_cancelled"))
            } else if future {
                Mono(P("people_count", item["expected"].intValue))
            } else {
                Text(L("day_class_came", item["came"].intValue, item["expected"].intValue))
                    .font(.system(size: 15, weight: .bold)).foregroundStyle(Color.accentFg)
            }
        }
    }

    /// Students who said they can't come this day, and why.
    @ViewBuilder
    private func cantCome(_ absences: [JSON]) -> some View {
        if !absences.isEmpty {
            Section {
                ForEach(absences.indices, id: \.self) { index in
                    let absence = absences[index]
                    let team = Format.subteam(absence["subteam"].string)
                    let reason = absence["reason"].text
                    let under = [team, reason].filter { !$0.isEmpty }.joined(separator: " · ")
                    NavigationLink(value: Route.person(absence["person_id"].intValue)) {
                        Row(title: absence["full_name"].text("?"), subtitle: under)
                    }
                    .rowBackground()
                }
            } header: {
                Header(L("day_cant_come"), note: P("people_count", absences.count))
            }
        }
    }

    private func presentRow(_ member: JSON) -> some View {
        let first = member["first_in"].date
        let last = member["last_out"].date
        let span = (first.map { Format.time($0) } ?? "—") + " – " + (last.map { Format.time($0) } ?? L("still_in"))
        var under = span + " · " + Format.duration(member["seconds"].intValue)
        let role = Format.roleLine(member)
        if !role.isEmpty { under = role + "\n" + under }
        return HStack(spacing: 12) {
            Avatar(member, size: 40)
            VStack(alignment: .leading, spacing: 2) {
                Text(member["full_name"].text("?")).font(.body.weight(.medium)).foregroundStyle(Color.fg).lineLimit(1)
                Text(under).font(.footnote).foregroundStyle(Color.muted)
                HStack(spacing: 6) {
                    if member["late_night"].bool { Badge(text: L("flag_late"), tone: .danger) }
                    if member["auto_signed_out"].bool { Badge(text: L("flag_auto_out")) }
                }
            }
            Spacer(minLength: 4)
            Text(L("points_short", member["points"].intValue)).font(.system(size: 15, weight: .bold)).foregroundStyle(Color.accentFg)
        }
    }

    private func setTeamDay() {
        let title = teamDayName.trimmingCharacters(in: .whitespaces)
        guard !title.isEmpty else {
            state.toast(L("team_day_missing"))
            return
        }
        act({ try await API.shared.setTeamDay(date, title: title) }) { _ in Task { await loader.load() } }
    }

    private func clearTeamDay() {
        state.confirm(L("team_day_clear_title"), yes: L("team_day_clear")) {
            act({ try await API.shared.clearTeamDay(date) }) { _ in Task { await loader.load() } }
        }
    }

    private func skip(_ id: Int, _ cancel: Bool) {
        if cancel {
            act({ try await API.shared.skipClass(id, day: date) }) { _ in
                state.toast(L("ios_class_cancelled_toast"))
                Task { await loader.load() }
            }
        } else {
            act({ try await API.shared.unskipClass(id, day: date) }) { _ in
                state.toast(L("ios_class_restored"))
                Task { await loader.load() }
            }
        }
    }
}

/// One class on one day: who of its teams came, was late, left early or can't come, and who of
/// other teams was in.
struct ClassDayScreen: View {
    let id: Int
    let date: String
    let title: String
    @StateObject private var loader: Loader<JSON>

    init(id: Int, date: String, title: String) {
        self.id = id
        self.date = date
        self.title = title
        _loader = StateObject(wrappedValue: Loader { try await API.shared.classAttendance(id, day: date) })
    }

    var body: some View {
        Loaded(loader) { data in
            let occurrence = data["occurrence"]
            let expected = data["expected"].array
            let others = data["others"].array
            List {
                Section {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(occurrence["title"].text(title)).font(.system(size: 24, weight: .bold)).foregroundStyle(Color.fg)
                        let teams = occurrence["subteams"].strings
                        Text([Day(date).map { Format.longDay($0) } ?? date,
                              L("time_range", occurrence["start_time"].text, occurrence["end_time"].text),
                              occurrence["place"].string, teams.isEmpty ? L("student_every_team") : Format.teams(teams)]
                            .compactMap { $0 }.joined(separator: " · "))
                            .font(.footnote).foregroundStyle(Color.muted)
                        if occurrence["skipped"].bool {
                            Badge(text: L("class_cancelled")).padding(.top, 4)
                        } else {
                            Text(L("day_class_came", occurrence["came"].intValue, occurrence["expected"].intValue))
                                .font(.system(size: 20, weight: .heavy)).foregroundStyle(Color.accentFg).padding(.top, 4)
                        }
                        if let note = occurrence["note"].string {
                            Text(note).font(.subheadline).foregroundStyle(Color.fg).padding(.top, 4)
                        }
                    }
                    .listRowBackground(Color.clear)
                }
                Section {
                    if expected.isEmpty { EmptyText(L("ios_class_no_members")).rowBackground() }
                    ForEach(expected.indices, id: \.self) { index in attendee(expected[index]) }
                } header: {
                    Header(L("ios_class_members"), note: "\(expected.count)")
                }
                if !others.isEmpty {
                    Section {
                        ForEach(others.indices, id: \.self) { index in attendee(others[index]) }
                    } header: {
                        Header(L("ios_class_others"), note: "\(others.count)")
                    }
                }
            }
            .onBackdrop()
            .refreshable { await loader.load() }
        }
        .navigationTitle(L("ios_class_open"))
        .navigationBarTitleDisplayMode(.inline)
    }

    static func statusName(_ status: String) -> String {
        switch status {
        case "came": return L("class_came")
        case "missed": return L("class_missed")
        case "excused": return L("class_excused")
        default: return L("class_pending")
        }
    }

    private func attendee(_ person: JSON) -> some View {
        let status = person["status"].text("pending")
        var lines: [String] = []
        if let arrived = person["arrived"].date {
            let left = person["left"].date.map { Format.time($0) } ?? L("still_in")
            lines.append(Format.time(arrived) + " – " + left + " · " + Format.duration(person["seconds"].intValue))
        }
        if let reason = person["reason"].string { lines.append(reason) }
        let tone: Badge.Tone = status == "came" ? .good : status == "missed" ? .danger : .neutral
        return NavigationLink(value: Route.person(person["id"].intValue)) {
            PersonRow(person: person, subtitle: ([Format.roleLine(person)] + lines).filter { !$0.isEmpty }.joined(separator: "\n"),
                      size: 36) {
                VStack(alignment: .trailing, spacing: 4) {
                    Badge(text: Self.statusName(status), tone: tone)
                    if person["late"].bool { Badge(text: L("class_late"), tone: .danger) }
                    if person["left_early"].bool { Badge(text: L("class_left_early")) }
                }
            }
        }
        .rowBackground()
    }
}
