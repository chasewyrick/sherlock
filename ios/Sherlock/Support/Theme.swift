import SwiftUI

// MARK: - Palette

extension Color {
    init(hex: UInt32, opacity: Double = 1) {
        self.init(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255.0,
            green: Double((hex >> 8) & 0xFF) / 255.0,
            blue: Double(hex & 0xFF) / 255.0,
            opacity: opacity
        )
    }

    static let ink = Color(hex: 0x0B0F17)
    static let inkDeep = Color(hex: 0x080B11)
    static let inkTop = Color(hex: 0x101A2B)
    static let surface = Color(hex: 0x111827)
    static let surface2 = Color(hex: 0x161F31)
    static let surface3 = Color(hex: 0x1C273C)
    static let stroke = Color(hex: 0x222D42)
    static let strokeStrong = Color(hex: 0x2E3B55)
    static let textPrimary = Color(hex: 0xE8EDF7)
    static let textSoft = Color(hex: 0xC3CCDC)
    static let textMuted = Color(hex: 0x8A96AC)
    static let textFaint = Color(hex: 0x5C6880)
    static let gold = Color(hex: 0xF5B942)
    static let goldBright = Color(hex: 0xFFCB62)
    static let goldDeep = Color(hex: 0xE39B1F)
    static let inkOnGold = Color(hex: 0x1A1305)
    static let mint = Color(hex: 0x3DDC97)
    static let amber = Color(hex: 0xF5B942)
    static let ember = Color(hex: 0xFB923C)
    static let lilac = Color(hex: 0xB49BF5)
    static let slate = Color(hex: 0x94A3B8)
}

extension QueryStatus {
    var foreground: Color {
        switch self {
        case .claimed: return .mint
        case .available: return .slate
        case .unknown: return .amber
        case .waf: return .ember
        case .illegal: return .lilac
        case .info: return Color(hex: 0x60A5FA)
        }
    }

    var pillBackground: Color {
        switch self {
        case .claimed: return Color(hex: 0x123A2E)
        case .available: return Color(hex: 0x1A2334)
        case .unknown: return Color(hex: 0x3A2E12)
        case .waf: return Color(hex: 0x3B2513)
        case .illegal: return Color(hex: 0x2A2247)
        case .info: return Color(hex: 0x12243D)
        }
    }
}

// MARK: - Shared building blocks

/// Deep navy background with a soft warm glow near the top (matches the app icon).
struct AppBackground: View {
    var body: some View {
        ZStack {
            LinearGradient(
                colors: [Color.inkTop, Color.ink, Color.inkDeep],
                startPoint: .top,
                endPoint: .bottom
            )
            RadialGradient(
                colors: [Color.gold.opacity(0.10), Color.clear],
                center: UnitPoint(x: 0.5, y: 0.02),
                startRadius: 8,
                endRadius: 340
            )
        }
        .ignoresSafeArea()
    }
}

/// Rounded surface card used for search, stats and result rows.
struct CardBackground: ViewModifier {
    var radius: CGFloat = 18
    var fill: Color = .surface
    var stroke: Color = .stroke

    func body(content: Content) -> some View {
        content
            .background(RoundedRectangle(cornerRadius: radius, style: .continuous).fill(fill))
            .overlay(RoundedRectangle(cornerRadius: radius, style: .continuous).stroke(stroke, lineWidth: 1))
    }
}

extension View {
    func card(radius: CGFloat = 18, fill: Color = .surface, stroke: Color = .stroke) -> some View {
        modifier(CardBackground(radius: radius, fill: fill, stroke: stroke))
    }
}

/// Coloured capsule with a status dot, e.g. "● Claimed".
struct StatusPill: View {
    let status: QueryStatus
    var compact: Bool = false
    /// Optional per-row label override (lookup rows use "Found", "Not found", "Info", "Exposed", ...).
    var labelText: String? = nil

    var body: some View {
        HStack(spacing: 5) {
            Circle()
                .fill(status.foreground)
                .frame(width: compact ? 5 : 6, height: compact ? 5 : 6)
            Text(labelText ?? status.label)
                .font(.system(size: compact ? 11 : 12, weight: .bold, design: .rounded))
                .foregroundStyle(status.foreground)
                .lineLimit(1)
        }
        .padding(.horizontal, compact ? 8 : 10)
        .padding(.vertical, compact ? 3 : 4)
        .background(Capsule().fill(status.pillBackground))
    }
}

/// Filter chip used on the results screen.
struct FilterChip: View {
    let title: String
    let count: Int
    let isSelected: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Text(title)
                    .font(.system(size: 13, weight: .semibold, design: .rounded))
                Text("\(count)")
                    .font(.system(size: 11, weight: .bold, design: .rounded))
                    .padding(.horizontal, 6)
                    .padding(.vertical, 1)
                    .background(Capsule().fill(isSelected ? Color.gold.opacity(0.22) : Color.surface3))
                    .foregroundStyle(isSelected ? Color.gold : Color.textMuted)
            }
            .foregroundStyle(isSelected ? Color.gold : Color.textMuted)
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(
                Capsule().fill(isSelected ? Color.gold.opacity(0.12) : Color.surface)
            )
            .overlay(
                Capsule().stroke(isSelected ? Color.gold : Color.stroke, lineWidth: 1)
            )
        }
        .buttonStyle(.plain)
    }
}

/// Small metric tile (number + caption) used while hunting and on the results screen.
struct StatTile: View {
    let value: String
    let caption: String
    var tint: Color = .textPrimary
    var suffix: String? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(alignment: .firstTextBaseline, spacing: 3) {
                Text(value)
                    .font(.system(size: 24, weight: .heavy, design: .rounded))
                    .foregroundStyle(tint)
                    .minimumScaleFactor(0.7)
                    .lineLimit(1)
                if let suffix {
                    Text(suffix)
                        .font(.system(size: 12, weight: .semibold, design: .rounded))
                        .foregroundStyle(Color.textFaint)
                        .lineLimit(1)
                }
            }
            Text(caption.uppercased())
                .font(.system(size: 9, weight: .bold, design: .rounded))
                .tracking(1.1)
                .foregroundStyle(Color.textMuted)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 14)
        .padding(.vertical, 12)
        .card(radius: 14)
    }
}

/// "SHERLOCK" wordmark with the app mark.
struct BrandHeader<Accessory: View>: View {
    private let accessory: Accessory

    init(@ViewBuilder accessory: () -> Accessory) {
        self.accessory = accessory()
    }

    var body: some View {
        HStack(spacing: 11) {
            Image("BrandMark")
                .resizable()
                .interpolation(.high)
                .frame(width: 44, height: 44)
            VStack(alignment: .leading, spacing: 1) {
                Text("SHERLOCK")
                    .font(.system(size: 18, weight: .black, design: .rounded))
                    .tracking(3.0)
                    .foregroundStyle(Color.textPrimary)
                Text("OSINT & public records")
                    .font(.system(size: 12, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textMuted)
            }
            Spacer(minLength: 8)
            accessory
        }
    }
}

extension BrandHeader where Accessory == EmptyView {
    init() {
        self.init { EmptyView() }
    }
}

/// Small icon button used in header rows.
struct IconButton: View {
    let systemName: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: systemName)
                .font(.system(size: 15, weight: .semibold))
                .foregroundStyle(Color.textSoft)
                .frame(width: 38, height: 38)
                .background(Circle().fill(Color.surface))
                .overlay(Circle().stroke(Color.stroke, lineWidth: 1))
        }
        .buttonStyle(.plain)
    }
}

/// Formats seconds as m:ss.
func clockText(_ seconds: Double) -> String {
    let total = max(0, Int(seconds.rounded()))
    return String(format: "%d:%02d", total / 60, total % 60)
}

/// Formats a duration as "820 ms" / "10.4 s".
func durationText(_ seconds: Double) -> String {
    if seconds < 1 { return "\(Int((seconds * 1000).rounded())) ms" }
    return String(format: "%.1f s", seconds)
}
