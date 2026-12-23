import SwiftUI

/// One result row — used both by the live hunting feed and the finished results list.
struct ResultRow: View {
    let result: SiteResult
    @Environment(\.openURL) private var openURL

    var body: some View {
        HStack(alignment: .center, spacing: 10) {
            VStack(alignment: .leading, spacing: 3) {
                Text(result.site)
                    .font(.system(size: 16, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                    .lineLimit(1)
                Text(result.domain)
                    .font(.system(size: 12, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textMuted)
                    .lineLimit(1)
            }
            Spacer(minLength: 8)
            VStack(alignment: .trailing, spacing: 6) {
                StatusPill(status: result.status, compact: true)
                HStack(spacing: 8) {
                    Text(result.timeText)
                        .font(.system(size: 11.5, weight: .semibold, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                        .monospacedDigit()
                    if let url = result.profileURL {
                        Button {
                            openURL(url)
                        } label: {
                            HStack(spacing: 3) {
                                Text("Open")
                                Image(systemName: "arrow.up.right").font(.system(size: 9, weight: .heavy))
                            }
                            .font(.system(size: 12, weight: .bold, design: .rounded))
                            .foregroundStyle(Color.gold)
                            .padding(.vertical, 5)
                            .padding(.leading, 10)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
        }
        .padding(.vertical, 12)
        .padding(.leading, 16)
        .padding(.trailing, 14)
        .background(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .fill(result.status == .claimed ? Color.mint.opacity(0.055) : Color.surface)
        )
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .stroke(result.status == .claimed ? Color.mint.opacity(0.32) : Color.stroke, lineWidth: 1)
        )
        .overlay(alignment: .leading) {
            if result.status == .claimed {
                Capsule()
                    .fill(Color.mint)
                    .frame(width: 3, height: 30)
                    .padding(.leading, 6)
            }
        }
    }
}
