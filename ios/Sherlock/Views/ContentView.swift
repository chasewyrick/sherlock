import SwiftUI

struct ContentView: View {
    @EnvironmentObject private var store: SherlockStore

    var body: some View {
        ZStack {
            AppBackground()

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
        .animation(.easeInOut(duration: 0.25), value: store.phase)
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
