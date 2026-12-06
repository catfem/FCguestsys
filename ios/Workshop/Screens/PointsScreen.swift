import SwiftUI

/// Attendance points: the leaderboard for the season, month or week, the rules, and points given
/// or taken by hand.
struct PointsScreen: View {
    @EnvironmentObject private var state: AppState
    @State private var period = "season"
    @State private var report: JSON?
    @State private var error: Error?
    @State private var giving = false

    var body: some View {
        Group {
            if let report {
                page(report)
            } else if let error {
                Failure(message: Errors.message(error)) { Task { await load() } }
            } else {
                ProgressView().tint(.muted).frame(maxWidth: .infinity, maxHeight: .infinity).background(Backdrop())
            }
        }
        .navigationTitle(L("points_title"))
        .task(id: period) { await load() }
        .toolbar {
            if state.canEdit {
                ToolbarItem(placement: .primaryAction) {
                    Button { giving = true } label: { Image(systemName: "plus.circle") }.accessibilityLabel(L("points_give"))
                        .disabled(report?["items"].array.isEmpty ?? true)
                }
            }
        }
        .sheet(isPresented: $giving) {
            GivePointsSheet(people: report?["items"].array ?? []) { Task { await load() } }
        }
    }

    private func load() async {
        do {
            report = try await API.shared.points(period: period)
            error = nil
        } catch is CancellationError {
        } catch {
            if report == nil { self.error = error } else { AppState.shared.toast(Errors.message(error)) }
        }
    }

    private func page(_ report: JSON) -> some View {
        let rows = report["items"].array
        let adjustments = report["adjustments"].array
        let rules = report["rules"]
        return List {
            Section {
                VStack(alignment: .leading, spacing: 10) {
                    HStack(spacing: 8) {
                        Chip(text: L("period_season"), selected: period == "season") { period = "season" }
                        Chip(text: L("period_month"), selected: period == "month") { period = "month" }
                        Chip(text: L("period_week"), selected: period == "week") { period = "week" }
                    }
                    if let since = report["since"].day {
                        Text(L("points_since", Format.day(since, withYear: true))).font(.footnote).foregroundStyle(Color.muted)
                    }
                }
                .listRowBackground(Color.clear)
            }
            Section {
                if rows.isEmpty { EmptyText(L("points_empty")).rowBackground() }
                ForEach(rows.indices, id: \.self) { index in
                    let row = rows[index]
                    NavigationLink(value: Route.person(row["id"].intValue)) { line(row) }.rowBackground()
                }
            } header: {
                Header(L("points_board"), note: P("members_count", rows.count))
            }
            if rules.isObject {
                Section {
                    Text(L("points_rules_text", rules["day"].intValue, rules["min_minutes"].intValue, rules["hour"].intValue,
                           rules["team_day"].intValue, abs(rules["no_sign_out"].intValue)))
                        .font(.footnote).foregroundStyle(Color.muted).rowBackground()
                } header: {
                    Header(L("points_rules"))
                }
            }
            Section {
                if adjustments.isEmpty { EmptyText(L("points_no_adjustments")).rowBackground() }
                ForEach(adjustments.indices, id: \.self) { index in
                    let adjustment = adjustments[index]
                    let points = adjustment["points"].intValue
                    Row(title: adjustment["person_name"].text("?"), subtitle: Self.adjustmentLine(adjustment), trailing: {
                        Text(Self.signed(points)).font(.system(size: 16, weight: .bold))
                            .foregroundStyle(points < 0 ? Color.dangerFg : Color.accentFg)
                    })
                    .rowBackground()
                    .swipeActions {
                        if state.canEdit {
                            Button(L("remove"), role: .destructive) { remove(adjustment) }
                        }
                    }
                }
            } header: {
                Header(L("points_adjustments"))
            }
        }
        .onBackdrop()
        .refreshable { await load() }
    }

    private func line(_ row: JSON) -> some View {
        let rank = row["rank"].intValue
        var under = L("points_breakdown", P("days_count", row["days"].intValue), row["hours"].intValue,
                      row["attendance"].intValue, row["team_days"].intValue)
        if row["penalties"].intValue != 0 { under += " · " + L("points_penalties", row["penalties"].intValue) }
        if row["adjustments"].intValue != 0 { under += " · " + L("points_by_hand", Self.signed(row["adjustments"].intValue)) }
        return HStack(spacing: 10) {
            Text("\(rank)").font(.system(size: 18, weight: .heavy, design: .rounded))
                .foregroundStyle(rank <= 3 ? Color.accentFg : Color.dim).frame(minWidth: 28)
            Avatar(row, size: 36)
            VStack(alignment: .leading, spacing: 2) {
                Text(row["full_name"].text("?")).font(.body.weight(.medium)).foregroundStyle(Color.fg).lineLimit(1)
                Text(under).font(.footnote).foregroundStyle(Color.muted)
            }
            Spacer(minLength: 4)
            Text("\(row["total"].intValue)").font(.system(size: 20, weight: .heavy, design: .rounded)).foregroundStyle(Color.fg)
        }
    }

    static func adjustmentLine(_ adjustment: JSON) -> String {
        let under = adjustment["reason"].text + "\n" + Format.when(adjustment["created_at"].date)
        return adjustment["awarded_by"].string.map { under + " · " + $0 } ?? under
    }

    static func signed(_ value: Int) -> String { (value > 0 ? "+" : "") + "\(value)" }

    private func remove(_ adjustment: JSON) {
        state.confirm(L("points_remove_title"),
                      message: L("points_remove_text", Self.signed(adjustment["points"].intValue), adjustment["person_name"].text("?")),
                      yes: L("remove"), destructive: true) {
            act({ try await API.shared.deleteAdjustment(adjustment["id"].intValue) }) { _ in Task { await load() } }
        }
    }
}

/// Give or take points by hand: who, how many (−500 to 500) and why.
private struct GivePointsSheet: View {
    @Environment(\.dismiss) private var dismiss
    let people: [JSON]
    let given: () -> Void
    @State private var personId: Int?
    @State private var amount = "5"
    @State private var reason = ""
    @State private var problem: String?
    @State private var saving = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Picker(L("points_who"), selection: $personId) {
                        ForEach(people.indices, id: \.self) { index in
                            Text(people[index]["full_name"].text("?")).tag(people[index]["id"].int)
                        }
                    }
                    .rowBackground()
                    TextField(L("points_amount"), text: $amount).keyboardType(.numbersAndPunctuation).rowBackground()
                    TextField(L("points_reason"), text: $reason, prompt: Text(L("points_reason_hint"))).rowBackground()
                } footer: {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(L("points_give_help"))
                        if let problem { Text(problem).foregroundStyle(Color.dangerFg) }
                    }
                    .font(.footnote).foregroundStyle(Color.dim)
                }
            }
            .onBackdrop()
            .navigationTitle(L("points_give"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button(L("cancel")) { dismiss() } }
                ToolbarItem(placement: .confirmationAction) { Button(L("save")) { save() }.disabled(saving) }
            }
        }
        .onAppear { if personId == nil { personId = people.first?["id"].int } }
    }

    private func save() {
        let value = Int(amount.trimmingCharacters(in: .whitespaces).replacingOccurrences(of: "−", with: "-")) ?? 0
        let why = reason.trimmingCharacters(in: .whitespaces)
        guard value != 0, abs(value) <= 500 else {
            problem = L("points_amount_invalid")
            return
        }
        guard !why.isEmpty else {
            problem = L("points_reason_missing")
            return
        }
        guard let personId else { return }
        saving = true
        act({ try await API.shared.addAdjustment(personId: personId, points: value, reason: why) }, done: { _ in
            AppState.shared.toast(L("points_given"))
            given()
            dismiss()
        }, failed: { saving = false })
    }
}
