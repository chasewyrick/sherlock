import SwiftUI

struct SettingsView: View {
    @EnvironmentObject private var store: SherlockStore
    @Environment(\.dismiss) private var dismiss
    @State private var updateMessage: String?
    var showsDone: Bool = true

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Toggle(isOn: $store.includeNSFW) {
                        settingLabel("eye.slash", "Include NSFW sites")
                    }
                    Stepper(value: $store.timeout, in: 5...180, step: 5) {
                        HStack {
                            settingLabel("timer", "Request timeout")
                            Spacer()
                            Text("\(store.timeout) s")
                                .font(.system(size: 15, weight: .bold, design: .rounded))
                                .foregroundStyle(Color.gold)
                                .monospacedDigit()
                        }
                    }
                } header: {
                    sectionHeader("Search")
                } footer: {
                    footerText("NSFW sites are skipped unless enabled. The timeout is how long each site gets to answer before the result is marked Unknown.")
                }
                .listRowBackground(Color.surface)

                Section {
                    infoRow("Sites in manifest", value: "\(store.allSites.count)")
                    infoRow("Source", value: store.sourceNote)
                    infoRow("Active for next hunt", value: "\(store.activeSiteCount)")
                    Button {
                        updateMessage = nil
                        Task {
                            await store.updateSites()
                            if store.errorMessage == nil {
                                updateMessage = "Site list updated — \(store.allSites.count) sites"
                            }
                        }
                    } label: {
                        HStack(spacing: 8) {
                            Image(systemName: "arrow.triangle.2.circlepath")
                            Text(store.isUpdatingSites ? "Updating…" : "Update site list from GitHub")
                            Spacer()
                            if store.isUpdatingSites {
                                ProgressView().controlSize(.small)
                            }
                        }
                        .font(.system(size: 15, weight: .semibold, design: .rounded))
                        .foregroundStyle(Color.gold)
                    }
                    .disabled(store.isUpdatingSites || store.phase == .hunting)

                    if let updateMessage {
                        Label(updateMessage, systemImage: "checkmark.circle.fill")
                            .font(.system(size: 13, weight: .semibold, design: .rounded))
                            .foregroundStyle(Color.mint)
                    }

                    Button {
                        store.resetSitesToBundled()
                    } label: {
                        Label("Reset to bundled site list", systemImage: "arrow.uturn.backward")
                            .font(.system(size: 15, weight: .medium, design: .rounded))
                            .foregroundStyle(Color.textSoft)
                    }
                    .disabled(store.sourceNote == "Bundled with app")
                } header: {
                    sectionHeader("Site list")
                } footer: {
                    footerText("Site definitions come from the open-source sherlock-project on GitHub. Updating downloads the newest manifest; the bundled copy always works offline.")
                }
                .listRowBackground(Color.surface)

                Section {
                    Button(role: .destructive) {
                        store.clearHistory()
                    } label: {
                        Label("Clear recent hunts", systemImage: "trash")
                            .font(.system(size: 15, weight: .medium, design: .rounded))
                    }
                    .disabled(store.history.isEmpty)
                } header: {
                    sectionHeader("History")
                }
                .listRowBackground(Color.surface)

                Section {
                    infoRow("Version", value: "1.0.0")
                    VStack(alignment: .leading, spacing: 8) {
                        Label("On-device engine", systemImage: "cpu")
                            .font(.system(size: 14, weight: .semibold, design: .rounded))
                            .foregroundStyle(Color.textPrimary)
                        Text("Hunts run entirely on this iPhone: each site is probed directly, just like the Sherlock command-line tool. No account, server or API key is involved.")
                            .font(.system(size: 13, weight: .regular, design: .rounded))
                            .foregroundStyle(Color.textMuted)
                        Text("“Claimed” means a site answered as if the profile exists — always double-check manually. “Unknown” and “Blocked” results are inconclusive, not proof of absence. Use Sherlock responsibly and respect each site's terms of service.")
                            .font(.system(size: 13, weight: .regular, design: .rounded))
                            .foregroundStyle(Color.textMuted)
                        Text("Lookups (email, phone, address, IP) run live checks and show per-row labels such as Found, Not found, Info, Exposed, Disposable or Rate limited. Related-people rows come from public GitHub and Keybase data. Public records, property, deeds, courts, burn permits and law updates are fetched live from official or open sources; always verify with the official source.")
                            .font(.system(size: 13, weight: .regular, design: .rounded))
                            .foregroundStyle(Color.textMuted)
                    }
                    .padding(.vertical, 4)
                } header: {
                    sectionHeader("About")
                }
                .listRowBackground(Color.surface)
            }
            .scrollContentBackground(.hidden)
            .background(AppBackground())
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                if showsDone {
                    ToolbarItem(placement: .confirmationAction) {
                        Button("Done") { dismiss() }
                            .font(.system(size: 16, weight: .bold, design: .rounded))
                            .foregroundStyle(Color.gold)
                    }
                }
            }
        }
        .preferredColorScheme(.dark)
        // Errors raised while this sheet is up (e.g. a failed site-list update) must be
        // presented from inside the sheet — the alert on ContentView is covered by it.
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

    private func infoRow(_ title: String, value: String) -> some View {
        HStack {
            Text(title)
                .font(.system(size: 15, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textPrimary)
            Spacer(minLength: 8)
            Text(value)
                .font(.system(size: 14, weight: .semibold, design: .rounded))
                .foregroundStyle(Color.textSoft)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
        }
    }

    private func settingLabel(_ symbol: String, _ title: String) -> some View {
        HStack(spacing: 10) {
            Image(systemName: symbol)
                .font(.system(size: 14, weight: .semibold))
                .foregroundStyle(Color.gold)
                .frame(width: 20)
            Text(title)
                .font(.system(size: 15, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textPrimary)
        }
    }

    private func sectionHeader(_ title: String) -> some View {
        Text(title.uppercased())
            .font(.system(size: 10.5, weight: .bold, design: .rounded))
            .tracking(1.3)
            .foregroundStyle(Color.textMuted)
    }

    private func footerText(_ text: String) -> some View {
        Text(text)
            .font(.system(size: 12, weight: .regular, design: .rounded))
            .foregroundStyle(Color.textFaint)
    }
}
