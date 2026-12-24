import SwiftUI
import UIKit

/// Finished (or cancelled) hunt or lookup: summary, filters and the full result list.
struct ResultsView: View {
    @EnvironmentObject private var store: SherlockStore
    @State private var copied = false
    @State private var selectedResult: SiteResult?

    var body: some View {
        ScrollView {
            VStack(spacing: 16) {
                header
                statsGrid
                controls
                list
            }
            .padding(.horizontal, 20)
            .padding(.top, 14)
            .padding(.bottom, 24)
            .frame(maxWidth: 620)
            .frame(maxWidth: .infinity)
        }
        .scrollDismissesKeyboard(.interactively)
        .safeAreaInset(edge: .bottom, spacing: 0) {
            bottomBar
        }
        .sheet(item: $selectedResult) { result in
            ResultDetailView(result: result)
        }
    }

    // MARK: Header

    private var summaryLine: String {
        let counts = store.counts
        if store.isUsernameMode {
            if store.wasCancelled {
                return "Cancelled after \(store.results.count) of \(store.totalSites) checks · \(durationText(store.elapsed))"
            }
            return "\(counts.claimed) claimed across \(store.baseSites) sites (+ related people) · \(durationText(store.elapsed))"
        }
        if store.wasCancelled {
            return "Cancelled after \(store.results.count) of \(store.totalSites) checks · \(durationText(store.elapsed))"
        }
        return "\(counts.claimed) found · \(counts.available) not found · \(store.infoCount) info · \(store.totalSites) checks · \(durationText(store.elapsed))"
    }

    private var header: some View {
        HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 8) {
                    Text("RESULTS FOR")
                        .font(.system(size: 10.5, weight: .heavy, design: .rounded))
                        .tracking(1.4)
                        .foregroundStyle(Color.gold)
                    if store.wasCancelled {
                        Text("PARTIAL")
                            .font(.system(size: 9.5, weight: .heavy, design: .rounded))
                            .tracking(0.8)
                            .foregroundStyle(Color.ember)
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(Capsule().fill(Color.ember.opacity(0.14)))
                    }
                    if !store.isUsernameMode {
                        Label(store.modeTitle, systemImage: store.modeIcon)
                            .font(.system(size: 9.5, weight: .heavy, design: .rounded))
                            .foregroundStyle(Color(hex: 0xBFDBFE))
                            .padding(.horizontal, 7)
                            .padding(.vertical, 2)
                            .background(Capsule().fill(Color(hex: 0x60A5FA).opacity(0.16)))
                    }
                }
                Text(store.username)
                    .font(.system(size: 29, weight: .heavy, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.55)
                Text(summaryLine)
                    .font(.system(size: 12.5, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textMuted)
                    .lineLimit(2)
                    .minimumScaleFactor(0.8)
            }
            Spacer(minLength: 6)
            Button {
                store.reset()
            } label: {
                HStack(spacing: 6) {
                    Image(systemName: "plus")
                    Text("New")
                }
                .font(.system(size: 13.5, weight: .heavy, design: .rounded))
                .foregroundStyle(Color.inkOnGold)
                .padding(.horizontal, 14)
                .padding(.vertical, 11)
                .background(
                    Capsule().fill(
                        LinearGradient(
                            colors: [Color.goldBright, Color.gold],
                            startPoint: .topLeading,
                            endPoint: .bottomTrailing
                        )
                    )
                )
            }
            .buttonStyle(.plain)
            .accessibilityLabel("New search")
        }
        .padding(.top, 4)
    }

    // MARK: Stats

    private var statsGrid: some View {
        let counts = store.counts
        return LazyVGrid(
            columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)],
            spacing: 10
        ) {
            StatTile(value: "\(counts.claimed)", caption: store.claimedTitle, tint: .mint)
            StatTile(value: "\(counts.available)", caption: store.availableTitle, tint: .slate)
            StatTile(value: "\(counts.issues)", caption: store.issuesTitle, tint: .amber)
            StatTile(value: "\(counts.total)", caption: store.totalTitle, tint: .textPrimary, suffix: "/ \(store.totalSites)")
        }
    }

    // MARK: Controls

    private var controls: some View {
        VStack(spacing: 10) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    ForEach(ResultFilter.allCases) { item in
                        FilterChip(title: store.filterTitle(item), count: count(for: item), isSelected: store.filter == item) {
                            withAnimation(.easeInOut(duration: 0.15)) {
                                store.filter = item
                            }
                        }
                    }
                }
                .padding(.horizontal, 1)
                .padding(.vertical, 2)
            }

            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(Color.textFaint)
                TextField(
                    store.isUsernameMode ? "Filter sites or details" : "Filter checks or details",
                    text: $store.searchText,
                    prompt: Text(store.isUsernameMode ? "Filter sites or details" : "Filter checks or details").foregroundColor(Color.textFaint)
                )
                .font(.system(size: 14, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textPrimary)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                if !store.searchText.isEmpty {
                    Button {
                        store.searchText = ""
                    } label: {
                        Image(systemName: "xmark.circle.fill")
                            .font(.system(size: 14))
                            .foregroundStyle(Color.textFaint)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Clear filter")
                }
            }
            .padding(.horizontal, 12)
            .frame(height: 40)
            .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.inkDeep))
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Color.stroke, lineWidth: 1))
        }
    }

    private func count(for filter: ResultFilter) -> Int {
        let counts = store.counts
        switch filter {
        case .all: return counts.total
        case .claimed: return counts.claimed
        case .available: return counts.available
        case .issues: return counts.issues
        }
    }

    // MARK: List

    private var list: some View {
        let rows = store.visibleResults
        return Group {
            if rows.isEmpty {
                VStack(spacing: 10) {
                    Image(systemName: emptyIcon)
                        .font(.system(size: 26, weight: .semibold))
                        .foregroundStyle(Color.textFaint)
                    Text(emptyMessage)
                        .font(.system(size: 13.5, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 18)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 40)
                .card(radius: 16)
            } else {
                LazyVStack(spacing: 8) {
                    ForEach(rows) { result in
                        Button {
                            selectedResult = result
                        } label: {
                            ResultRow(result: result, showContext: !store.isUsernameMode || result.label != nil)
                        }
                        .buttonStyle(.plain)
                        .accessibilityHint("Shows full details and a live page preview")
                    }
                    Text(store.isUsernameMode ? "Tap any row for full details and a live page preview." : "Tap any row for full details, its link and a live page preview.")
                        .font(.system(size: 11, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textFaint)
                        .padding(.top, 4)
                }
            }
        }
    }

    private var emptyIcon: String {
        if store.results.isEmpty {
            return store.wasCancelled ? "xmark.circle" : "wifi.exclamationmark"
        }
        return "line.3.horizontal.decrease.circle"
    }

    private var emptyMessage: String {
        if store.results.isEmpty {
            if store.wasCancelled {
                return "Cancelled before any checks answered. Try again when you're ready."
            }
            if store.isUsernameMode {
                return "No site answered in this hunt. Check your connection and try again with a longer timeout."
            }
            return "No lookup checks answered. Check your connection and try again with a longer timeout."
        }
        return "Nothing matches the current filter."
    }

    // MARK: Bottom bar

    private var bottomBar: some View {
        HStack(spacing: 10) {
            Button {
                copyLinks()
            } label: {
                HStack(spacing: 7) {
                    Image(systemName: copied ? "checkmark" : "link")
                    Text(copied ? "Copied" : "Copy links")
                }
                .font(.system(size: 14, weight: .bold, design: .rounded))
                .foregroundStyle(copied ? Color.mint : Color.textPrimary)
                .frame(maxWidth: .infinity)
                .frame(height: 46)
                .background(RoundedRectangle(cornerRadius: 13, style: .continuous).fill(Color.surface2))
                .overlay(
                    RoundedRectangle(cornerRadius: 13, style: .continuous)
                        .stroke(copied ? Color.mint.opacity(0.5) : Color.strokeStrong, lineWidth: 1)
                )
            }
            .buttonStyle(.plain)
            .disabled(store.claimedResults.isEmpty)
            .opacity(store.claimedResults.isEmpty ? 0.5 : 1)

            if let exportURL = store.exportURL {
                ShareLink(item: exportURL) {
                    exportLabel(active: true)
                }
            } else {
                exportLabel(active: false)
            }
        }
        .padding(.horizontal, 20)
        .padding(.top, 10)
        .padding(.bottom, 6)
        .frame(maxWidth: 620)
        .frame(maxWidth: .infinity)
        .background(Color.ink.opacity(0.94).ignoresSafeArea(edges: .bottom))
        .overlay(alignment: .top) {
            Rectangle().fill(Color.stroke.opacity(0.8)).frame(height: 1)
        }
    }

    private func exportLabel(active: Bool) -> some View {
        HStack(spacing: 7) {
            Image(systemName: "square.and.arrow.up")
            Text("Export CSV")
        }
        .font(.system(size: 14, weight: .heavy, design: .rounded))
        .foregroundStyle(active ? Color.inkOnGold : Color.textFaint)
        .frame(maxWidth: .infinity)
        .frame(height: 46)
        .background(
            RoundedRectangle(cornerRadius: 13, style: .continuous)
                .fill(
                    active
                        ? AnyShapeStyle(
                            LinearGradient(
                                colors: [Color.goldBright, Color.gold],
                                startPoint: .topLeading,
                                endPoint: .bottomTrailing
                            )
                        )
                        : AnyShapeStyle(Color.surface2.opacity(0.6))
                )
        )
        .overlay(
            RoundedRectangle(cornerRadius: 13, style: .continuous)
                .stroke(active ? Color.clear : Color.stroke, lineWidth: 1)
        )
    }

    private func copyLinks() {
        let links = store.claimedLinksText
        guard !links.isEmpty else { return }
        UIPasteboard.general.string = links
        withAnimation(.easeInOut(duration: 0.15)) {
            copied = true
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.6) {
            withAnimation(.easeInOut(duration: 0.15)) {
                copied = false
            }
        }
    }
}
