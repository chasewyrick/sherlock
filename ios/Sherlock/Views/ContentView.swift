import SwiftUI

/// Root of the app: 5-tab navigation (Search, Records, Laws, Radio, AI Lawyer) plus the
/// app-wide AI Lawyer sheet (used when any tool page attaches live research and asks the AI).
///
/// The system tab bar is hidden and replaced by `AppTabBar` so the bottom navigation bar always
/// fits the screen width, respects the home indicator, and keeps every tab's label readable on
/// every iPhone size.
struct ContentView: View {
    @EnvironmentObject private var store: SherlockStore

    var body: some View {
        VStack(spacing: 0) {
            TabView(selection: $store.selectedTab) {
                SearchTab()
                    .tabItem { Label("Search", systemImage: "magnifyingglass") }
                    .tag(0)
                    .toolbar(.hidden, for: .tabBar)
                RecordsHomeView()
                    .tabItem { Label("Records", systemImage: "building.columns.fill") }
                    .tag(1)
                    .toolbar(.hidden, for: .tabBar)
                LegalHomeView()
                    .tabItem { Label("Laws", systemImage: "book.closed.fill") }
                    .tag(2)
                    .toolbar(.hidden, for: .tabBar)
                RadioView()
                    .tabItem { Label("Radio", systemImage: "dot.radiowaves.left.and.right") }
                    .tag(3)
                    .toolbar(.hidden, for: .tabBar)
                AIChatView(embedded: true)
                    .tabItem { Label("AI Lawyer", image: "Lawyer") }
                    .tag(4)
                    .toolbar(.hidden, for: .tabBar)
            }
            .tint(Color.gold)
            AppTabBar(selection: $store.selectedTab)
        }
        .background(Color.ink)
        .sheet(isPresented: $store.aiSheetVisible) {
            AIChatView(embedded: false).environmentObject(store)
        }
        .task { await store.loadExclusionsIfNeeded() }
        .alert("Sherlock", isPresented: errorBinding) {
            Button("OK", role: .cancel) { store.replaceError(nil) }
        } message: {
            Text(store.errorMessage ?? "")
        }
    }

    private var errorBinding: Binding<Bool> {
        Binding(
            get: { store.errorMessage != nil },
            set: { isPresented in
                if !isPresented { store.replaceError(nil) }
            }
        )
    }
}

/// Custom bottom tab bar: five equal-width items that always fit the screen width, sit above the
/// home indicator, and extend their background to the very bottom edge.
struct AppTabBar: View {
    @Binding var selection: Int

    private struct Item {
        let index: Int
        let title: String
        let symbol: String?
    }

    private let items: [Item] = [
        Item(index: 0, title: "Search", symbol: "magnifyingglass"),
        Item(index: 1, title: "Records", symbol: "building.columns.fill"),
        Item(index: 2, title: "Laws", symbol: "book.closed.fill"),
        Item(index: 3, title: "Radio", symbol: "dot.radiowaves.left.and.right"),
        Item(index: 4, title: "AI Lawyer", symbol: nil),
    ]

    var body: some View {
        VStack(spacing: 0) {
            Rectangle()
                .fill(Color.stroke)
                .frame(height: 1)
            HStack(spacing: 0) {
                ForEach(items, id: \.index) { item in
                    Button {
                        if selection != item.index { selection = item.index }
                    } label: {
                        itemLabel(item)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(item.title)
                    .accessibilityAddTraits(selection == item.index ? .isSelected : [])
                }
            }
            .padding(.horizontal, 6)
            .padding(.top, 5)
            .padding(.bottom, 3)
        }
        .background(Color.ink.ignoresSafeArea(edges: .bottom))
    }

    private func itemLabel(_ item: Item) -> some View {
        let selected = selection == item.index
        return VStack(spacing: 2) {
            Group {
                if let symbol = item.symbol {
                    Image(systemName: symbol)
                        .font(.system(size: 18, weight: .semibold))
                } else {
                    Image("Lawyer")
                        .renderingMode(.original)
                        .resizable()
                        .interpolation(.high)
                        .aspectRatio(contentMode: .fit)
                        .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                }
            }
            .frame(width: 26, height: 25)
            Text(item.title)
                .font(.system(size: 10, weight: .bold, design: .rounded))
                .lineLimit(1)
                .minimumScaleFactor(0.7)
        }
        .foregroundStyle(selected ? Color.gold : Color.textMuted)
        .frame(maxWidth: .infinity)
        .frame(height: 50)
        .background(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .fill(selected ? Color.gold.opacity(0.12) : Color.clear)
        )
        .contentShape(Rectangle())
    }
}

/// The original Sherlock search / lookup flow (Home → Hunting → Results).
struct SearchTab: View {
    @EnvironmentObject private var store: SherlockStore

    var body: some View {
        ZStack {
            AppBackground()
            Group {
                switch store.phase {
                case .idle:
                    HomeView()
                        .transition(.opacity.combined(with: .move(edge: .bottom)))
                case .hunting:
                    HuntingView()
                        .transition(.opacity)
                case .finished:
                    ResultsView()
                        .transition(.opacity.combined(with: .move(edge: .bottom)))
                }
            }
        }
        .animation(.easeInOut(duration: 0.25), value: store.phase)
    }
}
