import SwiftUI
import UIKit

@main
struct SherlockApp: App {
    @StateObject private var store = SherlockStore()

    init() {
        let ink = UIColor(Color(hex: 0x0B0F17))
        let tab = UITabBarAppearance()
        tab.configureWithOpaqueBackground()
        tab.backgroundColor = ink
        tab.shadowColor = UIColor(Color(hex: 0x222D42))
        UITabBar.appearance().standardAppearance = tab
        UITabBar.appearance().scrollEdgeAppearance = tab
        let nav = UINavigationBarAppearance()
        nav.configureWithOpaqueBackground()
        nav.backgroundColor = ink
        nav.shadowColor = UIColor(Color(hex: 0x222D42))
        nav.titleTextAttributes = [.foregroundColor: UIColor(Color.textPrimary)]
        nav.largeTitleTextAttributes = [.foregroundColor: UIColor(Color.textPrimary)]
        UINavigationBar.appearance().standardAppearance = nav
        UINavigationBar.appearance().scrollEdgeAppearance = nav
        UINavigationBar.appearance().compactAppearance = nav
        UITabBarItem.appearance().setTitleTextAttributes([.foregroundColor: UIColor(Color.textMuted)], for: .normal)
        UITabBarItem.appearance().setTitleTextAttributes([.foregroundColor: UIColor(Color.gold)], for: .selected)
    }

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environmentObject(store)
                .preferredColorScheme(.dark)
                .tint(Color.gold)
        }
    }
}
