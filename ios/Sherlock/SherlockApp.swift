import SwiftUI

@main
struct SherlockApp: App {
    @StateObject private var store = SherlockStore()

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environmentObject(store)
                .preferredColorScheme(.dark)
                .tint(Color.gold)
        }
    }
}
