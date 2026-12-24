import SwiftUI

/// Root of the app: 5-tab navigation (Search, Records, Laws, Radio, AI Lawyer) plus the
/// app-wide AI Lawyer sheet (used when any tool page attaches live research and asks the AI).
struct ContentView: View {
    @EnvironmentObject private var store: SherlockStore

    var body: some View {
        TabView(selection: $store.selectedTab) {
            SearchTab()
                .tabItem { Label("Search", systemImage: "magnifyingglass") }
                .tag(0)
            RecordsHomeView()
                .tabItem { Label("Records", systemImage: "building.columns.fill") }
                .tag(1)
            LegalHomeView()
                .tabItem { Label("Laws", systemImage: "book.closed.fill") }
                .tag(2)
            RadioView()
                .tabItem { Label("Radio", systemImage: "dot.radiowaves.left.and.right") }
                .tag(3)
            AIChatView(embedded: true)
                .tabItem {
                    Image("Lawyer")
                        .renderingMode(.original)
                        .resizable()
                        .frame(width: 26, height: 26)
                    Text("AI Lawyer")
                }
                .tag(4)
        }
        .tint(Color.gold)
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
