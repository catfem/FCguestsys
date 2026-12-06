import SwiftUI

/// Pages pushed onto a tab's stack.
enum Route: Hashable {
    case person(Int)
    case messages
    case thread(Int, String)
    case hours
    case calendar
    case day(String)
    case classOn(Int, String, String)
    case points
    case log(Int?, String?)
    case captures
    case accounts
    case kiosks
    case system
    case announcements
    case linkPhone
}

extension Route {
    @MainActor @ViewBuilder
    var view: some View {
        switch self {
        case let .person(id): PersonScreen(id: id)
        case .messages: MessagesScreen()
        case let .thread(id, name): ThreadScreen(personId: id, name: name)
        case .hours: HoursScreen()
        case .calendar: CalendarScreen()
        case let .day(date): DayScreen(date: date)
        case let .classOn(id, date, title): ClassDayScreen(id: id, date: date, title: title)
        case .points: PointsScreen()
        case let .log(personId, name): LogScreen(personId: personId, personName: name)
        case .captures: CapturesScreen()
        case .accounts: AccountsScreen()
        case .kiosks: KiosksScreen()
        case .system: SystemScreen()
        case .announcements: AnnouncementsScreen()
        case .linkPhone: LinkPhoneScreen()
        }
    }
}

/// The app's home: Overview, In & out, People and More as tabs.
struct MainTabs: View {
    @EnvironmentObject private var state: AppState
    @State private var paths: [MainTab: NavigationPath] = [:]

    var body: some View {
        TabView(selection: $state.tab) {
            stack(.overview) { OverviewScreen() }
                .tabItem { Label(L("tab_overview"), systemImage: "square.grid.2x2.fill") }
                .tag(MainTab.overview)
            stack(.presence) { PresenceScreen() }
                .tabItem { Label(L("tab_presence"), systemImage: "door.left.hand.open") }
                .tag(MainTab.presence)
            stack(.people) { PeopleScreen() }
                .tabItem { Label(L("tab_people"), systemImage: "person.2.fill") }
                .tag(MainTab.people)
            stack(.more) { MoreScreen() }
                .tabItem { Label(L("tab_more"), systemImage: "ellipsis.circle.fill") }
                .tag(MainTab.more)
        }
        .minimizingTabBar()
        .task { openFromLaunch() }
        .onChange(of: state.screenRequest) { _, _ in openRequested() }
    }

    private func stack<Content: View>(_ tab: MainTab, @ViewBuilder content: () -> Content) -> some View {
        NavigationStack(path: Binding(get: { paths[tab] ?? NavigationPath() }, set: { paths[tab] = $0 })) {
            content().navigationDestination(for: Route.self) { $0.view }
        }
    }

    /// For screenshots and notifications: `-screen people`, `-screen hours`, `-screen person:3`.
    private func openFromLaunch() {
        if let screen = state.launchScreen() { open(screen) }
        openRequested()
    }

    /// A notification's page: `presence`, `thread:<person id>`.
    private func openRequested() {
        guard let screen = state.screenRequest else { return }
        state.screenRequest = nil
        open(screen)
    }

    func open(_ screen: String) {
        let parts = screen.split(separator: ":", maxSplits: 1).map(String.init)
        let id = parts.count > 1 ? Int(parts[1]) : nil
        switch parts[0] {
        case "overview": state.tab = .overview
        case "presence": state.tab = .presence
        case "people": state.tab = .people
        case "more": state.tab = .more
        case "person": push(.people, id.map(Route.person))
        case "messages": push(.more, .messages)
        case "thread": push(.more, id.map { .thread($0, "") })
        case "hours": push(.more, .hours)
        case "calendar": push(.more, .calendar)
        case "day": push(.more, parts.count > 1 ? .day(parts[1]) : nil)
        case "points": push(.more, .points)
        case "log": push(.more, .log(nil, nil))
        case "captures": push(.more, .captures)
        case "accounts": push(.more, .accounts)
        case "kiosks": push(.more, .kiosks)
        case "system": push(.more, .system)
        case "announcements": push(.more, .announcements)
        case "settings": state.showSettings = true
        default: break
        }
    }

    private func push(_ tab: MainTab, _ route: Route?) {
        state.tab = tab
        guard let route else { return }
        var path = NavigationPath()
        path.append(route)
        paths[tab] = path
    }
}

/// A row of the access log: entry, exit or refusal, with the match.
struct EventRow: View {
    let event: JSON

    var body: some View {
        let granted = event["granted"].bool
        let entering = event["direction"].string == "in"
        Row(title: Format.eventName(event), subtitle: subtitle, dimmed: !granted) {
            Mark(color: !granted ? .danger : entering ? .accent : .rule2)
        } trailing: {
            if let similarity = event["similarity"].double { Mono(Format.percent(similarity)) }
        }
    }

    private var subtitle: String {
        let granted = event["granted"].bool
        let entering = event["direction"].string == "in"
        var under = (!granted ? L("event_refused") : entering ? L("event_in") : L("event_out"))
            + " · " + Format.when(event["created_at"].date)
        if let camera = event["camera"].string { under += " · " + camera }
        let reason = event["reason_code"].string
        if !granted || reason != nil {
            let text = Format.reason(reason, fallback: event["reason"].string)
            if !text.isEmpty { under += "\n" + text }
        }
        if event["source"].string == "admin" { under += " · " + L("source_admin") }
        return under
    }
}

/// A person in a list: photo, name, role line.
struct PersonRow<Trailing: View>: View {
    let person: JSON
    var subtitle: String?
    var size: CGFloat = 44
    @ViewBuilder var trailing: () -> Trailing

    var body: some View {
        Row(title: person["full_name"].text("?"), subtitle: subtitle ?? Format.roleLine(person)) {
            Avatar(person, size: size)
        } trailing: {
            trailing()
        }
    }
}

extension PersonRow where Trailing == EmptyView {
    init(person: JSON, subtitle: String? = nil, size: CGFloat = 44) {
        self.init(person: person, subtitle: subtitle, size: size, trailing: { EmptyView() })
    }
}
