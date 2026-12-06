import SwiftUI

/// The same palette as the web pages and the Android app (web/assets/css/base.css).
extension Color {
    init(hex: UInt32, alpha: Double = 1) {
        self.init(.sRGB, red: Double((hex >> 16) & 0xFF) / 255, green: Double((hex >> 8) & 0xFF) / 255,
                  blue: Double(hex & 0xFF) / 255, opacity: alpha)
    }

    static let bg = Color(hex: 0x121316)
    static let surface = Color(hex: 0x17191D)
    static let surface2 = Color(hex: 0x1D2025)
    static let well = Color(hex: 0x0B0C0E)
    static let rule = Color(hex: 0x2C2E33)
    static let rule2 = Color(hex: 0x3A3D44)
    static let fg = Color(hex: 0xF2F2F3)
    static let muted = Color(hex: 0xA8AAB1)
    static let dim = Color(hex: 0x868991)
    static let accent = Color(hex: 0x2A6DF4)
    static let accentFg = Color(hex: 0x6AA5FF)
    static let danger = Color(hex: 0xE5534B)
    static let dangerFg = Color(hex: 0xFF8A80)
    static let navy = Color(hex: 0x1F2C5C)
    static let good = Color(hex: 0x3FB950)
}

/// The page behind everything: the team's navy fading into the dark background, so the glass
/// on top has something to show.
struct Backdrop: View {
    var body: some View {
        ZStack {
            Color.bg
            LinearGradient(colors: [Color.navy.opacity(0.55), Color.bg.opacity(0)], startPoint: .top, endPoint: .center)
            RadialGradient(colors: [Color.accent.opacity(0.16), .clear], center: .topTrailing, startRadius: 10, endRadius: 420)
        }
        .ignoresSafeArea()
    }
}

/// Liquid Glass on iOS 26 and later; a dark frosted card before that.
struct GlassCard: ViewModifier {
    var radius: CGFloat = 20
    var tint: Color?

    func body(content: Content) -> some View {
        #if compiler(>=6.2)
        if #available(iOS 26.0, *) {
            content.glassEffect(tint.map { Glass.regular.tint($0.opacity(0.35)) } ?? .regular,
                                in: RoundedRectangle(cornerRadius: radius, style: .continuous))
        } else {
            fallback(content)
        }
        #else
        fallback(content)
        #endif
    }

    private func fallback(_ content: Content) -> some View {
        content
            .background((tint ?? Color.surface).opacity(tint == nil ? 0.92 : 0.25),
                        in: RoundedRectangle(cornerRadius: radius, style: .continuous))
            .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: radius, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: radius, style: .continuous).stroke(Color.rule, lineWidth: 1))
    }
}

extension View {
    func glassCard(radius: CGFloat = 20, tint: Color? = nil) -> some View {
        modifier(GlassCard(radius: radius, tint: tint))
    }

    /// The main button of a screen: prominent glass on iOS 26, filled before.
    @ViewBuilder
    func primaryButton() -> some View {
        #if compiler(>=6.2)
        if #available(iOS 26.0, *) {
            buttonStyle(.glassProminent).tint(.accent)
        } else {
            buttonStyle(.borderedProminent).tint(.accent)
        }
        #else
        buttonStyle(.borderedProminent).tint(.accent)
        #endif
    }

    /// Other buttons: clear glass on iOS 26, bordered before.
    @ViewBuilder
    func secondaryButton(_ tint: Color = .fg) -> some View {
        #if compiler(>=6.2)
        if #available(iOS 26.0, *) {
            buttonStyle(.glass).tint(tint)
        } else {
            buttonStyle(.bordered).tint(tint)
        }
        #else
        buttonStyle(.bordered).tint(tint)
        #endif
    }

    /// iOS 26: the Liquid Glass tab bar shrinks while a page scrolls down.
    @ViewBuilder
    func minimizingTabBar() -> some View {
        #if compiler(>=6.2)
        if #available(iOS 26.0, *) {
            tabBarMinimizeBehavior(.onScrollDown)
        } else {
            self
        }
        #else
        self
        #endif
    }

    /// A list or form on the app's backdrop instead of the system's grey.
    func onBackdrop() -> some View {
        scrollContentBackground(.hidden).background(Backdrop())
    }

    /// Rows of a list: a little lighter than the page.
    func rowBackground() -> some View {
        listRowBackground(Color.surface.opacity(0.82))
    }
}

/// Small capitals above a title: the server's address, "SETTINGS".
struct Eyebrow: View {
    let text: String
    /// One line cuts the middle out of a long address; a card's label may take two.
    var lines = 1
    var body: some View {
        Text(text.uppercased())
            .font(.system(size: 11, weight: .semibold, design: .monospaced))
            .tracking(1.2)
            .foregroundStyle(Color.muted)
            .lineLimit(lines)
            .truncationMode(lines == 1 ? .middle : .tail)
            .fixedSize(horizontal: false, vertical: lines > 1)
    }
}

/// The team crest.
struct Crest: View {
    var size: CGFloat = 64
    var body: some View {
        Image("Crest").resizable().interpolation(.high).frame(width: size, height: size)
            .accessibilityLabel(L("app_name"))
    }
}

/// A coloured tag: LATE, PENDING, KIOSK.
struct Badge: View {
    enum Tone { case accent, danger, neutral, good }
    let text: String
    var tone: Tone = .neutral

    var body: some View {
        Text(text.uppercased())
            .font(.system(size: 10, weight: .bold, design: .monospaced))
            .tracking(0.6)
            .padding(.horizontal, 7)
            .padding(.vertical, 3)
            .foregroundStyle(foreground)
            .background(background, in: Capsule())
            .overlay(Capsule().stroke(foreground.opacity(0.35), lineWidth: 0.5))
    }

    private var foreground: Color {
        switch tone {
        case .accent: return .accentFg
        case .danger: return .dangerFg
        case .neutral: return .muted
        case .good: return .good
        }
    }

    private var background: Color {
        switch tone {
        case .accent: return .accent.opacity(0.18)
        case .danger: return .danger.opacity(0.18)
        case .neutral: return .rule.opacity(0.6)
        case .good: return .good.opacity(0.16)
        }
    }
}

/// A dot in front of a log row: blue in, grey out, red refused.
struct Mark: View {
    let color: Color
    var size: CGFloat = 10
    var body: some View {
        Circle().fill(color).frame(width: size, height: size).frame(width: 28)
    }
}

/// A figure with its label and a note: "In the workshop 12".
struct StatCard: View {
    let label: String
    let value: String
    var note: String?
    var danger = false

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Eyebrow(text: label, lines: 2)
            Text(value)
                .font(.system(size: 34, weight: .heavy, design: .rounded))
                .foregroundStyle(danger ? Color.dangerFg : Color.fg)
                .minimumScaleFactor(0.6)
                .lineLimit(1)
            if let note, !note.isEmpty {
                Text(note).font(.footnote).foregroundStyle(Color.muted).fixedSize(horizontal: false, vertical: true)
            }
        }
        .frame(maxWidth: .infinity, minHeight: 104, alignment: .topLeading)
        .padding(14)
        .glassCard(radius: 18)
    }
}

/// A notice across the page: red for warnings, plain for information.
struct Banner: View {
    let title: String
    var text: String?
    var danger = false
    var action: String?
    var onAction: (() -> Void)?

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Label {
                Text(title).font(.subheadline.weight(.bold)).foregroundStyle(danger ? Color.dangerFg : Color.fg)
            } icon: {
                Image(systemName: danger ? "exclamationmark.triangle.fill" : "info.circle.fill")
                    .foregroundStyle(danger ? Color.dangerFg : Color.accentFg)
            }
            if let text, !text.isEmpty {
                Text(text).font(.footnote).foregroundStyle(Color.muted).fixedSize(horizontal: false, vertical: true)
            }
            if let action, let onAction {
                Button(action, action: onAction).secondaryButton(danger ? .dangerFg : .fg).controlSize(.small).padding(.top, 4)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14)
        .glassCard(radius: 16, tint: danger ? .danger : nil)
    }
}

/// A list row: a photo or mark, a name, a line under it, and something on the right.
struct Row<Lead: View, Trailing: View>: View {
    let title: String
    var subtitle: String?
    var dimmed = false
    @ViewBuilder var lead: () -> Lead
    @ViewBuilder var trailing: () -> Trailing

    var body: some View {
        HStack(spacing: 12) {
            lead()
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.body.weight(.medium)).foregroundStyle(Color.fg).lineLimit(1)
                if let subtitle, !subtitle.isEmpty {
                    Text(subtitle).font(.footnote).foregroundStyle(dimmed ? Color.dim : Color.muted).lineLimit(3)
                }
            }
            Spacer(minLength: 4)
            trailing()
        }
        .padding(.vertical, 2)
        .contentShape(Rectangle())
    }
}

extension Row where Lead == EmptyView {
    init(title: String, subtitle: String? = nil, dimmed: Bool = false, @ViewBuilder trailing: @escaping () -> Trailing) {
        self.init(title: title, subtitle: subtitle, dimmed: dimmed, lead: { EmptyView() }, trailing: trailing)
    }
}

extension Row where Trailing == EmptyView {
    init(title: String, subtitle: String? = nil, dimmed: Bool = false, @ViewBuilder lead: @escaping () -> Lead) {
        self.init(title: title, subtitle: subtitle, dimmed: dimmed, lead: lead, trailing: { EmptyView() })
    }
}

extension Row where Lead == EmptyView, Trailing == EmptyView {
    init(title: String, subtitle: String? = nil, dimmed: Bool = false) {
        self.init(title: title, subtitle: subtitle, dimmed: dimmed, lead: { EmptyView() }, trailing: { EmptyView() })
    }
}

/// "Nobody is in." in a list.
struct EmptyText: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View {
        Text(text).font(.subheadline).foregroundStyle(Color.dim).frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// A section header with an optional note on the right.
struct Header: View {
    let title: String
    var note: String?
    init(_ title: String, note: String? = nil) {
        self.title = title
        self.note = note
    }

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title).font(.system(size: 13, weight: .semibold)).foregroundStyle(Color.muted)
            Spacer()
            if let note, !note.isEmpty {
                Text(note).font(.system(size: 12, design: .monospaced)).foregroundStyle(Color.dim).textCase(nil)
            }
        }
    }
}

/// Monospaced small text on the right of a row: times, percentages.
struct Mono: View {
    let text: String
    var color: Color = .dim
    init(_ text: String, color: Color = .dim) {
        self.text = text
        self.color = color
    }

    var body: some View {
        Text(text).font(.system(size: 13, design: .monospaced)).foregroundStyle(color).lineLimit(1)
    }
}

/// Lays out views in rows, wrapping like words (chips, buttons).
struct Flow: Layout {
    var spacing: CGFloat = 8

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let width = proposal.width ?? .infinity
        var x: CGFloat = 0, y: CGFloat = 0, line: CGFloat = 0, widest: CGFloat = 0
        for view in subviews {
            let size = view.sizeThatFits(.unspecified)
            if x > 0, x + size.width > width {
                y += line + spacing
                x = 0
                line = 0
            }
            x += size.width + spacing
            widest = max(widest, x - spacing)
            line = max(line, size.height)
        }
        return CGSize(width: proposal.width ?? widest, height: y + line)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var x = bounds.minX, y = bounds.minY, line: CGFloat = 0
        for view in subviews {
            let size = view.sizeThatFits(.unspecified)
            if x > bounds.minX, x + size.width > bounds.maxX {
                y += line + spacing
                x = bounds.minX
                line = 0
            }
            view.place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(size))
            x += size.width + spacing
            line = max(line, size.height)
        }
    }
}
