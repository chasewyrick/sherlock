import SwiftUI

/// One result row — used by the live hunting feed and the finished results list.
/// The row body opens the detail sheet; the trailing "Open" control is a separate real button
/// (no nested buttons) that opens the found profile/source in the browser.
struct ResultRow: View {
    let result: SiteResult
    var showContext: Bool = false
    var onSelect: (() -> Void)? = nil
    @Environment(\.openURL) private var openURL

    private var isHighlighted: Bool { result.status == .claimed || result.status == .info }

    var body: some View {
        HStack(alignment: .center, spacing: 8) {
            if let onSelect {
                Button(action: onSelect) { mainContent }
                    .buttonStyle(.plain)
                    .accessibilityHint("Shows full details and a live page preview")
            } else {
                mainContent
            }
            trailing
        }
        .padding(.vertical, 11)
        .padding(.leading, 16)
        .padding(.trailing, 12)
        .background(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .fill(result.status == .claimed ? Color.mint.opacity(0.055) : (result.status == .info ? result.status.foreground.opacity(0.045) : Color.surface))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 14, style: .continuous)
                .stroke(isHighlighted ? result.status.foreground.opacity(0.30) : Color.stroke, lineWidth: 1)
        )
        .overlay(alignment: .leading) {
            if isHighlighted {
                Capsule()
                    .fill(result.status.foreground)
                    .frame(width: 3, height: 30)
                    .padding(.leading, 6)
            }
        }
    }

    private var mainContent: some View {
        HStack(alignment: .center, spacing: 8) {
            VStack(alignment: .leading, spacing: 3) {
                Text(result.site)
                    .font(.system(size: 15.5, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                    .lineLimit(1)
                HStack(spacing: 5) {
                    Text(result.domain.isEmpty ? "—" : result.domain)
                        .lineLimit(1)
                    if result.timeText != "—" {
                        Text("· \(result.timeText)")
                            .monospacedDigit()
                    }
                }
                .font(.system(size: 11.5, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textMuted)
                if showContext, let context = result.context, !context.isEmpty {
                    Text(context)
                        .font(.system(size: 11.5, weight: .regular, design: .rounded))
                        .foregroundStyle(Color.textSoft)
                        .lineLimit(2)
                        .multilineTextAlignment(.leading)
                        .padding(.top, 1)
                }
            }
            Spacer(minLength: 6)
            StatusPill(status: result.status, compact: true, labelText: result.displayLabel)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
    }

    @ViewBuilder
    private var trailing: some View {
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
                .padding(.horizontal, 8)
                .frame(height: 30)
                .background(Capsule().fill(Color.gold.opacity(0.12)))
                .overlay(Capsule().stroke(Color.gold.opacity(0.35), lineWidth: 1))
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Open \(result.site) link in browser")
        }
    }
}
