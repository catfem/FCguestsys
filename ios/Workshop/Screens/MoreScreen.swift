import SwiftUI

/// Everything that is not a tab: students' messages, reports, the log, saved faces, accounts,
/// the server, settings.
struct MoreScreen: View {
    @EnvironmentObject private var state: AppState
    @State private var unread = 0

    var body: some View {
        List {
            if let session = state.session {
                Section {
                    VStack(alignment: .leading, spacing: 6) {
                        Eyebrow(text: API.shared.base)
                        Text(session.name).font(.system(size: 26, weight: .bold)).foregroundStyle(Color.fg)
                        Text(L("more_signed_in_as", Format.accountRole(session.role))).font(.footnote).foregroundStyle(Color.muted)
                    }
                    .listRowBackground(Color.clear)
                }
            }
            if state.canEdit {
                Section {
                    NavigationLink(value: Route.messages) {
                        Row(title: L("messages_title"), subtitle: unread > 0 ? P("messages_unread", unread) : L("more_messages"), trailing: {
                            if unread > 0 { Badge(text: "\(unread)", tone: .accent) }
                        })
                    }
                    .rowBackground()
                    link(.announcements, "ios_announce_title", "ios_more_announcements")
                } header: {
                    Header(L("ios_more_team"))
                }
            }
            Section {
                link(.hours, "hours_title", "more_hours")
                link(.calendar, "calendar_title", "more_calendar")
                link(.points, "points_title", "more_points")
                link(.log(nil, nil), "log_title", "more_log")
                link(.captures, "captures_title", "more_captures")
            } header: {
                Header(L("more_reports"))
            }
            Section {
                if state.isAdmin { link(.accounts, "accounts_title", "more_accounts") }
                link(.kiosks, "kiosks_title", "more_kiosks")
                link(.system, "system_title", "more_system")
            } header: {
                Header(L("more_admin"))
            }
            Section {
                Button { state.showSettings = true } label: {
                    Row(title: L("settings"), subtitle: L("more_settings"), trailing: { Chevron() })
                }
                .rowBackground()
                link(.linkPhone, "ios_link_title", "ios_more_link_phone")
                if state.canEdit { // mentors and admins sign the admin panel in by scanning its code
                    Button { state.scan() } label: {
                        Row(title: L("signin_computer"), subtitle: L("signin_computer_help"), trailing: { Chevron() })
                    }
                    .rowBackground()
                }
                Button { state.signOut() } label: {
                    Row(title: L("sign_out"), subtitle: L("more_sign_out"))
                }
                .rowBackground()
            } header: {
                Header(L("more_this_phone"))
            }
        }
        .onBackdrop()
        .navigationTitle(L("tab_more"))
        .task { await loadUnread() }
        .refreshable { await loadUnread() }
    }

    private func link(_ route: Route, _ title: String, _ text: String) -> some View {
        NavigationLink(value: route) { Row(title: L(title), subtitle: L(text)) }.rowBackground()
    }

    /// Students' messages no mentor has read (an older server, or offline: the list still works).
    private func loadUnread() async {
        guard state.canEdit, let alerts = try? await API.shared.alerts() else { return }
        unread = alerts["messages"]["unread"].intValue
    }
}

/// The arrow on a row that opens something that is not a pushed page.
struct Chevron: View {
    var body: some View {
        Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Color.dim)
    }
}
