import SwiftUI

struct HomeView: View {
    @EnvironmentObject private var store: SherlockStore
    @State private var showSettings = false
    @State private var showSitePicker = false
    @FocusState private var usernameFocused: Bool

    private var trimmedUsername: String {
        store.username.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    var body: some View {
        ScrollView {
            VStack(spacing: 20) {
                BrandHeader {
                    IconButton(systemName: "gearshape.fill") { showSettings = true }
                        .accessibilityLabel("Settings")
                }

                hero
                searchCard

                if !store.history.isEmpty {
                    recentCard
                }

                disclaimer
            }
            .padding(.horizontal, 20)
            .padding(.top, 12)
            .padding(.bottom, 28)
            .frame(maxWidth: 560)
            .frame(maxWidth: .infinity)
        }
        .scrollDismissesKeyboard(.interactively)
        .onAppear {
            // Returning to the search screen after a hunt: let the user type right away.
            if store.username.isEmpty {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
                    if store.phase == .idle && store.username.isEmpty {
                        usernameFocused = true
                    }
                }
            }
        }
        .sheet(isPresented: $showSettings) {
            SettingsView().environmentObject(store)
        }
        .sheet(isPresented: $showSitePicker) {
            SitePickerView().environmentObject(store)
        }
    }

    // MARK: Hero

    private var hero: some View {
        VStack(spacing: 10) {
            Image("BrandMark")
                .resizable()
                .interpolation(.high)
                .frame(width: 100, height: 100)
                .shadow(color: Color.gold.opacity(0.28), radius: 22, x: 0, y: 10)
                .padding(.top, 2)

            Text("Find every account\nbehind a username.")
                .font(.system(size: 29, weight: .heavy, design: .rounded))
                .multilineTextAlignment(.center)
                .foregroundStyle(Color.textPrimary)
                .lineSpacing(2)
                .lineLimit(2)
                .minimumScaleFactor(0.8)

            Text("Sherlock checks one username across hundreds of sites in seconds and streams back every profile it finds.")
                .font(.system(size: 14, weight: .regular, design: .rounded))
                .multilineTextAlignment(.center)
                .foregroundStyle(Color.textMuted)
                .padding(.horizontal, 6)
        }
        .padding(.top, 2)
    }

    // MARK: Search card

    private var searchCard: some View {
        VStack(spacing: 14) {
            HStack(spacing: 10) {
                Image(systemName: "magnifyingglass")
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundStyle(Color.gold)
                TextField(
                    "Enter a username",
                    text: $store.username,
                    prompt: Text("Enter a username").foregroundColor(Color.textFaint)
                )
                .font(.system(size: 17, weight: .semibold, design: .rounded))
                .foregroundStyle(Color.textPrimary)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .keyboardType(.asciiCapable)
                .submitLabel(.search)
                .focused($usernameFocused)
                .onSubmit { start() }
                if !store.username.isEmpty {
                    Button {
                        store.username = ""
                    } label: {
                        Image(systemName: "xmark.circle.fill")
                            .font(.system(size: 16))
                            .foregroundStyle(Color.textFaint)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Clear username")
                }
            }
            .padding(.horizontal, 14)
            .frame(height: 52)
            .background(RoundedRectangle(cornerRadius: 13, style: .continuous).fill(Color.inkDeep))
            .overlay(
                RoundedRectangle(cornerRadius: 13, style: .continuous)
                    .stroke(usernameFocused ? Color.gold : Color.strokeStrong, lineWidth: 1)
            )

            Button(action: start) {
                HStack(spacing: 8) {
                    Image(systemName: "scope")
                    Text("Hunt")
                        .font(.system(size: 17, weight: .heavy, design: .rounded))
                }
                .foregroundStyle(Color.inkOnGold)
                .frame(maxWidth: .infinity)
                .frame(height: 52)
                .background(
                    LinearGradient(
                        colors: [Color.goldBright, Color.gold, Color.goldDeep],
                        startPoint: .topLeading,
                        endPoint: .bottomTrailing
                    )
                )
                .clipShape(RoundedRectangle(cornerRadius: 13, style: .continuous))
                .shadow(color: Color.gold.opacity(trimmedUsername.isEmpty ? 0 : 0.25), radius: 14, x: 0, y: 6)
            }
            .buttonStyle(.plain)
            .disabled(trimmedUsername.isEmpty)
            .opacity(trimmedUsername.isEmpty ? 0.5 : 1)

            Rectangle().fill(Color.stroke).frame(height: 1)

            options
        }
        .padding(16)
        .card()
    }

    private var options: some View {
        VStack(spacing: 13) {
            HStack(spacing: 10) {
                optionLabel("globe", "Sites")
                Spacer(minLength: 8)
                Picker("Sites", selection: $store.scope) {
                    ForEach(SiteScope.allCases) { scope in
                        Text(scope.title).tag(scope)
                    }
                }
                .pickerStyle(.segmented)
                .frame(width: 204)
            }

            if store.scope == .custom {
                Button {
                    showSitePicker = true
                } label: {
                    HStack(spacing: 8) {
                        Image(systemName: "checklist")
                        Text(store.customSites.isEmpty ? "Choose sites" : "\(store.customSites.count) sites selected — edit")
                        Spacer()
                        Image(systemName: "chevron.right").font(.system(size: 12, weight: .bold))
                    }
                    .font(.system(size: 13.5, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color.gold)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 11)
                    .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Color.gold.opacity(0.10)))
                    .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Color.gold.opacity(0.35), lineWidth: 1))
                }
                .buttonStyle(.plain)
            }

            HStack(spacing: 10) {
                optionLabel("timer", "Timeout per site")
                Spacer(minLength: 8)
                Stepper(value: $store.timeout, in: 5...180, step: 5) {
                    Text("\(store.timeout) s")
                        .font(.system(size: 14, weight: .bold, design: .rounded))
                        .foregroundStyle(Color.textPrimary)
                        .monospacedDigit()
                        .frame(minWidth: 46, alignment: .trailing)
                }
                .fixedSize()
            }

            Toggle(isOn: $store.includeNSFW) {
                optionLabel("eye.slash", "Include NSFW sites")
            }
            .tint(Color.gold)

            HStack(spacing: 6) {
                Image(systemName: store.activeSiteCount == 0 ? "exclamationmark.triangle.fill" : "bolt.fill")
                    .font(.system(size: 10, weight: .bold))
                    .foregroundStyle(store.activeSiteCount == 0 ? Color.ember : Color.gold)
                Text(summaryText)
                    .font(.system(size: 12.5, weight: .medium, design: .rounded))
                    .foregroundStyle(store.activeSiteCount == 0 ? Color.ember : Color.textMuted)
                Spacer(minLength: 0)
            }
        }
    }

    private func optionLabel(_ symbol: String, _ title: String) -> some View {
        HStack(spacing: 8) {
            Image(systemName: symbol)
                .font(.system(size: 13, weight: .semibold))
                .foregroundStyle(Color.gold)
                .frame(width: 18)
            Text(title)
                .font(.system(size: 14, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textSoft)
        }
    }

    private var summaryText: String {
        let count = store.activeSiteCount
        if count == 0 {
            return store.scope == .custom ? "No sites selected yet — pick some to start" : "No sites available"
        }
        return "\(count) site\(count == 1 ? "" : "s") will be checked in parallel"
    }

    // MARK: Recent hunts

    private var recentCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("RECENT HUNTS")
                    .font(.system(size: 10.5, weight: .bold, design: .rounded))
                    .tracking(1.4)
                    .foregroundStyle(Color.textMuted)
                Spacer()
                Button("Clear") { store.clearHistory() }
                    .font(.system(size: 12, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color.textMuted)
                    .buttonStyle(.plain)
            }
            LazyVGrid(
                columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)],
                spacing: 10
            ) {
                ForEach(Array(store.history.prefix(6))) { entry in
                    Button {
                        usernameFocused = false
                        store.startHunt(username: entry.username)
                    } label: {
                        VStack(alignment: .leading, spacing: 6) {
                            HStack(spacing: 6) {
                                Text(entry.username)
                                    .font(.system(size: 15, weight: .bold, design: .rounded))
                                    .foregroundStyle(Color.textPrimary)
                                    .lineLimit(1)
                                Spacer(minLength: 0)
                                Image(systemName: "arrow.up.right")
                                    .font(.system(size: 10, weight: .heavy))
                                    .foregroundStyle(Color.textFaint)
                            }
                            HStack(spacing: 5) {
                                Text(entry.claimed > 0 ? "\(entry.claimed) claimed" : "none claimed")
                                    .font(.system(size: 11.5, weight: .bold, design: .rounded))
                                    .foregroundStyle(entry.claimed > 0 ? Color.mint : Color.textMuted)
                                Text("· \(entry.relativeText)")
                                    .font(.system(size: 11.5, weight: .medium, design: .rounded))
                                    .foregroundStyle(Color.textFaint)
                                    .lineLimit(1)
                            }
                        }
                        .padding(12)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .card(radius: 14, fill: Color.surface2)
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .padding(16)
        .card()
    }

    private var disclaimer: some View {
        Text("Sherlock only looks up publicly visible profile pages. Use it responsibly and respect each site's terms of service.")
            .font(.system(size: 11, weight: .regular, design: .rounded))
            .multilineTextAlignment(.center)
            .foregroundStyle(Color.textFaint)
            .padding(.horizontal, 10)
    }

    private func start() {
        usernameFocused = false
        store.startHunt()
    }
}
