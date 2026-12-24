import SwiftUI

/// Shown while a hunt is running: progress, live stats and results streaming in.
struct HuntingView: View {
    @EnvironmentObject private var store: SherlockStore
    @State private var selectedResult: SiteResult?

    var body: some View {
        VStack(spacing: 0) {
            topBar

            ScrollView {
                VStack(spacing: 16) {
                    progressCard
                    statsRow
                    liveSection
                }
                .padding(.horizontal, 20)
                .padding(.top, 4)
                .padding(.bottom, 28)
                .frame(maxWidth: 560)
                .frame(maxWidth: .infinity)
            }
        }
        .sheet(item: $selectedResult) { result in
            ResultDetailView(result: result)
        }
    }

    // MARK: Top bar

    private var topBar: some View {
        HStack(spacing: 10) {
            Image("BrandMark")
                .resizable()
                .interpolation(.high)
                .frame(width: 36, height: 36)
            VStack(alignment: .leading, spacing: 0) {
                Text(store.isUsernameMode ? "HUNTING" : "LOOKING UP")
                    .font(.system(size: 10.5, weight: .heavy, design: .rounded))
                    .tracking(1.4)
                    .foregroundStyle(Color.gold)
                Text(store.isUsernameMode ? "@\(store.username)" : store.username)
                    .lineLimit(1)
                    .minimumScaleFactor(0.6)
                    .font(.system(size: 17, weight: .heavy, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                    .lineLimit(1)
            }
            Spacer(minLength: 8)
            Button {
                store.cancelHunt()
            } label: {
                Text(store.cancelRequested ? "Cancelling…" : "Cancel")
                    .font(.system(size: 13.5, weight: .bold, design: .rounded))
                    .foregroundStyle(store.cancelRequested ? Color.textFaint : Color(hex: 0xFCA5A5))
                    .padding(.horizontal, 15)
                    .padding(.vertical, 9)
                    .background(
                        Capsule().fill(Color(hex: 0xF87171, opacity: store.cancelRequested ? 0.05 : 0.10))
                    )
                    .overlay(
                        Capsule().stroke(
                            Color(hex: 0xB04141, opacity: store.cancelRequested ? 0.35 : 0.85),
                            lineWidth: 1
                        )
                    )
            }
            .buttonStyle(.plain)
            .disabled(store.cancelRequested)
        }
        .padding(.horizontal, 20)
        .padding(.top, 10)
        .padding(.bottom, 12)
        .frame(maxWidth: 600)
        .frame(maxWidth: .infinity)
    }

    // MARK: Progress

    private var progressFraction: Double {
        store.totalSites > 0 ? min(1, Double(store.results.count) / Double(store.totalSites)) : 0
    }

    private var progressCard: some View {
        VStack(spacing: 14) {
            HStack(alignment: .center, spacing: 10) {
                Text("\(store.results.count)")
                    .font(.system(size: 44, weight: .heavy, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                    .monospacedDigit()
                    .contentTransition(.numericText())
                VStack(alignment: .leading, spacing: 3) {
                    Text(store.isUsernameMode ? "of \(store.totalSites) checks (sites + related)" : "of \(store.totalSites) checks run")
                        .font(.system(size: 13, weight: .semibold, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                        .fixedSize(horizontal: false, vertical: true)
                    HStack(spacing: 4) {
                        Image(systemName: "clock").font(.system(size: 10, weight: .bold)).foregroundStyle(Color.gold)
                        Text("Elapsed \(clockText(store.elapsed))")
                            .font(.system(size: 12.5, weight: .bold, design: .rounded))
                            .foregroundStyle(Color.textSoft)
                            .monospacedDigit()
                    }
                }
                Spacer(minLength: 0)
            }

            GeometryReader { geometry in
                ZStack(alignment: .leading) {
                    Capsule().fill(Color.surface2)
                    Capsule()
                        .fill(
                            LinearGradient(
                                colors: [Color.goldDeep, Color.gold, Color.goldBright],
                                startPoint: .leading,
                                endPoint: .trailing
                            )
                        )
                        .frame(width: max(8, geometry.size.width * progressFraction))
                        .animation(.easeOut(duration: 0.25), value: progressFraction)
                }
            }
            .frame(height: 10)

            HStack(spacing: 8) {
                ProgressView()
                    .controlSize(.small)
                    .tint(Color.gold)
                Text(store.cancelRequested ? "Wrapping up collected results…" : (store.isUsernameMode ? "Probing sites in parallel — found profiles float to the top" : "Running live lookups in parallel — results stream in as they finish"))
                    .font(.system(size: 12.5, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textMuted)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
        }
        .padding(18)
        .card()
    }

    // MARK: Stats

    private var statsRow: some View {
        let counts = store.counts
        return LazyVGrid(
            columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)],
            spacing: 10
        ) {
            StatTile(value: "\(counts.claimed)", caption: store.claimedTitle, tint: .mint)
            StatTile(value: "\(counts.available)", caption: store.availableTitle, tint: .slate)
            StatTile(value: "\(counts.issues)", caption: store.issuesTitle, tint: .amber)
            StatTile(value: "\(counts.total)", caption: store.isUsernameMode ? "Done" : "Checks", tint: .textPrimary, suffix: "/ \(store.totalSites)")
        }
    }

    // MARK: Live feed

    private var liveSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("LIVE RESULTS")
                    .font(.system(size: 10.5, weight: .bold, design: .rounded))
                    .tracking(1.4)
                    .foregroundStyle(Color.textMuted)
                Spacer()
                if store.counts.claimed > 0 {
                    Text("\(store.counts.claimed) \(store.isUsernameMode ? "claimed" : "found") so far")
                        .font(.system(size: 12, weight: .bold, design: .rounded))
                        .foregroundStyle(Color.mint)
                }
            }
            .padding(.horizontal, 2)

            if store.results.isEmpty {
                VStack(spacing: 12) {
                    ProgressView().tint(Color.gold)
                    Text("Waiting for the first responses…")
                        .font(.system(size: 13, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 46)
                .card(radius: 16)
            } else {
                LazyVStack(spacing: 8) {
                    ForEach(store.visibleResults) { result in
                        ResultRow(result: result, showContext: !store.isUsernameMode || result.label != nil) {
                            selectedResult = result
                        }
                    }
                }
            }
        }
    }
}
