import SwiftUI

struct HomeView: View {
    @EnvironmentObject private var store: SherlockStore
    @State private var showSettings = false
    @State private var showSitePicker = false
    @FocusState private var targetFocused: Bool

    private var trimmedTarget: String {
        store.username.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private var mode: TargetMode { store.pickupMode }

    private var placeholderText: String {
        switch mode {
        case .username: return "Enter a username"
        case .email: return "Enter an email address"
        case .phone: return "Enter a phone number"
        case .address: return "Enter a street address or 'lat, lon'"
        case .ip: return "Enter an IPv4 or IPv6 address"
        }
    }

    private var fieldKeyboard: UIKeyboardType {
        switch mode {
        case .email: return .emailAddress
        case .phone: return .phonePad
        case .ip: return .numbersAndPunctuation
        default: return .asciiCapable
        }
    }

    private var historyLimit: Int { 8 }

    var body: some View {
        ScrollView {
            VStack(spacing: 18) {
                BrandHeader {
                    HStack(spacing: 8) {
                        Button {
                            store.openAI()
                        } label: {
                            HStack(spacing: 5) {
                                Image("Lawyer")
                                    .resizable()
                                    .interpolation(.high)
                                    .frame(width: 28, height: 28)
                                    .clipShape(RoundedRectangle(cornerRadius: 8, style: .continuous))
                                Text("AI Lawyer")
                                    .font(.system(size: 12.5, weight: .heavy, design: .rounded))
                                    .foregroundStyle(Color.textPrimary)
                            }
                            .padding(.leading, 4)
                            .padding(.trailing, 10)
                            .frame(height: 38)
                            .background(Capsule().fill(Color.surface))
                            .overlay(Capsule().stroke(Color.gold.opacity(0.55), lineWidth: 1))
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("Open AI Lawyer")
                        IconButton(systemName: "gearshape.fill") { showSettings = true }
                            .accessibilityLabel("Settings")
                    }
                }

                hero
                searchCard
                quickTools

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
            if store.username.isEmpty {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) {
                    if store.phase == .idle && store.username.isEmpty {
                        targetFocused = true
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
                .frame(width: 92, height: 92)
                .shadow(color: Color.gold.opacity(0.28), radius: 22, x: 0, y: 10)
                .padding(.top, 2)

            Text("Find accounts, contacts,\nplaces & records.")
                .font(.system(size: 28, weight: .heavy, design: .rounded))
                .multilineTextAlignment(.center)
                .foregroundStyle(Color.textPrimary)
                .lineSpacing(2)
                .lineLimit(2)
                .minimumScaleFactor(0.8)

            Text("Hunt a username across hundreds of sites or run live lookups for an email, phone, address or IP. Public records, property, deeds, courts, laws, burn permits and live radio live in the other tabs.")
                .font(.system(size: 13.5, weight: .regular, design: .rounded))
                .multilineTextAlignment(.center)
                .foregroundStyle(Color.textMuted)
                .padding(.horizontal, 4)
        }
        .padding(.top, 2)
    }

    // MARK: Search card

    private var searchCard: some View {
        VStack(spacing: 13) {
            HStack(spacing: 8) {
                Image(systemName: "slider.horizontal.3")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(Color.gold)
                Text("Look up as")
                    .font(.system(size: 13.5, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color.textSoft)
                Spacer(minLength: 6)
                Menu {
                    ForEach(InputType.allCases) { type in
                        Button {
                            store.inputType = type
                        } label: {
                            Label("\(type.title)\(type == .auto ? (detectedHint.isEmpty ? "" : " · \(detectedHint)") : "")", systemImage: symbol(for: type))
                        }
                    }
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: mode.symbol)
                            .font(.system(size: 12, weight: .bold))
                        Text(store.inputType.title)
                            .font(.system(size: 13.5, weight: .bold, design: .rounded))
                        Image(systemName: "chevron.down")
                            .font(.system(size: 10, weight: .bold))
                            .foregroundStyle(Color.textMuted)
                    }
                    .foregroundStyle(Color.gold)
                    .padding(.horizontal, 12)
                    .frame(height: 34)
                    .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color.gold.opacity(0.10)))
                    .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Color.gold.opacity(0.40), lineWidth: 1))
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Look up as \(store.inputType.title)")
            }
            .padding(.horizontal, 2)

            HStack(spacing: 10) {
                Image(systemName: mode.symbol)
                    .font(.system(size: 17, weight: .semibold))
                    .foregroundStyle(Color.gold)
                    .frame(width: 22)
                TextField(
                    placeholderText,
                    text: $store.username,
                    prompt: Text(placeholderText).foregroundColor(Color.textFaint)
                )
                .font(.system(size: 16.5, weight: .semibold, design: .rounded))
                .foregroundStyle(Color.textPrimary)
                .textInputAutocapitalization(mode == .username || mode == .email || mode == .ip ? .never : .words)
                .autocorrectionDisabled()
                .keyboardType(fieldKeyboard)
                .submitLabel(.search)
                .focused($targetFocused)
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
                    .accessibilityLabel("Clear target")
                }
            }
            .padding(.horizontal, 14)
            .frame(height: 52)
            .background(RoundedRectangle(cornerRadius: 13, style: .continuous).fill(Color.inkDeep))
            .overlay(
                RoundedRectangle(cornerRadius: 13, style: .continuous)
                    .stroke(targetFocused ? Color.gold : Color.strokeStrong, lineWidth: 1)
            )

            Button(action: start) {
                HStack(spacing: 8) {
                    Image(systemName: mode == .username ? "scope" : "magnifyingglass")
                    Text(mode == .username ? "Hunt" : "Look up")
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
                .shadow(color: Color.gold.opacity(trimmedTarget.isEmpty ? 0 : 0.25), radius: 14, x: 0, y: 6)
            }
            .buttonStyle(.plain)
            .disabled(trimmedTarget.isEmpty)
            .opacity(trimmedTarget.isEmpty ? 0.5 : 1)

            Rectangle().fill(Color.stroke).frame(height: 1)

            options
        }
        .padding(16)
        .card()
    }

    private func symbol(for type: InputType) -> String {
        switch type {
        case .auto: return "wand.and.stars"
        case .username: return "at"
        case .email: return "envelope"
        case .phone: return "phone"
        case .address: return "mappin.and.ellipse"
        case .ip: return "network"
        }
    }

    /// Short hint shown next to "Auto detect" in the menu when the current text already resolves to a type.
    private var detectedHint: String {
        let text = trimmedTarget
        guard !text.isEmpty else { return "" }
        switch TargetResolver.resolve(text, input: .auto) {
        case .username: return "username"
        case .email: return "email"
        case .phone: return "phone"
        case .address: return "address"
        case .ip: return "IP"
        }
    }

    private var options: some View {
        VStack(spacing: 13) {
            if mode == .username {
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

                Toggle(isOn: $store.includeNSFW) {
                    optionLabel("eye.slash", "Include NSFW sites")
                }
                .tint(Color.gold)
            } else {
                HStack(alignment: .top, spacing: 9) {
                    Image(systemName: "bolt.fill")
                        .font(.system(size: 11, weight: .bold))
                        .foregroundStyle(Color.gold)
                        .padding(.top, 3)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Live \(store.modeTitle.lowercased())")
                            .font(.system(size: 14, weight: .bold, design: .rounded))
                            .foregroundStyle(Color.textPrimary)
                        Text(store.plannedSummary)
                            .font(.system(size: 12.5, weight: .medium, design: .rounded))
                            .foregroundStyle(Color.textMuted)
                        Text("Real-time public data sources — no site scope needed.")
                            .font(.system(size: 11.5, weight: .regular, design: .rounded))
                            .foregroundStyle(Color.textFaint)
                    }
                    Spacer(minLength: 0)
                }
                .padding(11)
                .background(RoundedRectangle(cornerRadius: 12, style: .continuous).fill(Color.gold.opacity(0.07)))
                .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).stroke(Color.gold.opacity(0.25), lineWidth: 1))
            }

            HStack(spacing: 10) {
                optionLabel("timer", "Timeout per \(mode == .username ? "site" : "check")")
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

            HStack(spacing: 6) {
                Image(systemName: summaryWarning ? "exclamationmark.triangle.fill" : (mode == .username ? "bolt.fill" : "checkmark.shield.fill"))
                    .font(.system(size: 10, weight: .bold))
                    .foregroundStyle(summaryWarning ? Color.ember : Color.gold)
                Text(summaryText)
                    .font(.system(size: 12.5, weight: .medium, design: .rounded))
                    .foregroundStyle(summaryWarning ? Color.ember : Color.textMuted)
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

    private var summaryWarning: Bool {
        mode == .username && store.activeSiteCount == 0
    }

    private var summaryText: String {
        let mode = pickupMode
        if mode == .username {
            let count = store.activeSiteCount
            if count == 0 {
                return store.scope == .custom ? "No sites selected yet — pick some to start" : "No sites available"
            }
            return "\(count) site\(count == 1 ? "" : "s") + \(RelatedLookup.usernameCheckCount) related-people checks will run in parallel"
        }
        return store.plannedSummary
    }

    private var pickupMode: TargetMode { store.pickupMode }

    // MARK: Recent hunts / lookups

    private var recentCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("RECENT HUNTS & LOOKUPS")
                    .font(.system(size: 10.5, weight: .bold, design: .rounded))
                    .tracking(1.4)
                    .foregroundStyle(Color.textMuted)
                Spacer()
                Button("Clear") { store.clearHistory() }
                    .font(.system(size: 12, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color.textMuted)
                    .buttonStyle(.plain)
            }
            VStack(spacing: 8) {
                ForEach(Array(store.history.prefix(historyLimit))) { entry in
                    let entryMode = entry.targetMode
                    Button {
                        targetFocused = false
                        store.rerun(entry)
                    } label: {
                        HStack(spacing: 10) {
                            Image(systemName: entryMode.symbol)
                                .font(.system(size: 12, weight: .bold))
                                .foregroundStyle(Color.gold)
                                .frame(width: 32, height: 32)
                                .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color.gold.opacity(0.12)))
                            VStack(alignment: .leading, spacing: 2) {
                                Text(entry.username)
                                    .font(.system(size: 14.5, weight: .bold, design: .rounded))
                                    .foregroundStyle(Color.textPrimary)
                                    .lineLimit(1)
                                Text("\(entry.claimed) \(entryMode == .username ? "claimed" : "found") · \(entry.relativeText)")
                                    .font(.system(size: 11.5, weight: .medium, design: .rounded))
                                    .foregroundStyle(entry.claimed > 0 ? Color.mint : Color.textMuted)
                                    .lineLimit(1)
                            }
                            Spacer(minLength: 4)
                            Text(entryMode == .username ? "username" : entryMode.title.lowercased())
                                .font(.system(size: 9.5, weight: .heavy, design: .rounded))
                                .foregroundStyle(Color.gold)
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3)
                                .background(Capsule().fill(Color.gold.opacity(0.12)))
                                .lineLimit(1)
                            Image(systemName: "arrow.up.right")
                                .font(.system(size: 10, weight: .heavy))
                                .foregroundStyle(Color.textFaint)
                        }
                        .padding(11)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .card(radius: 13, fill: Color.surface2)
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .padding(16)
        .card()
    }

    // MARK: Quick tool jumps

    private var quickTools: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("JUMP TO A TOOL")
                .font(.system(size: 10.5, weight: .bold, design: .rounded))
                .tracking(1.4)
                .foregroundStyle(Color.textMuted)
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 8) {
                    quickToolButton("Crime & 911 Map", "map.fill", Color(hex: 0xF87171)) { store.openRecord(.incidents) }
                    quickToolButton("Court Cases", "building.columns.fill", Color(hex: 0x60A5FA)) { store.openRecord(.courts) }
                    quickToolButton("Saved Documents", "folder.fill", Color.mint) { store.openRecord(.savedDocuments) }
                    quickToolButton("All Records & Tools", "square.grid.2x2.fill", Color.gold) {
                        store.recordsRoute = nil
                        store.selectedTab = 1
                    }
                }
                .padding(.vertical, 2)
            }
        }
    }

    private func quickToolButton(_ title: String, _ symbol: String, _ tint: Color, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Image(systemName: symbol).font(.system(size: 11.5, weight: .bold)).foregroundStyle(tint)
                Text(title).font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary).lineLimit(1)
            }
            .padding(.horizontal, 11)
            .frame(height: 36)
            .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Color.surface))
            .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(tint.opacity(0.4), lineWidth: 1))
        }
        .buttonStyle(.plain)
    }

    private var disclaimer: some View {
        Text("Sherlock looks up publicly visible pages and public records only. Use it responsibly and respect each site's terms of service. Public records can lag — verify with the official source.")
            .font(.system(size: 11, weight: .regular, design: .rounded))
            .multilineTextAlignment(.center)
            .foregroundStyle(Color.textFaint)
            .padding(.horizontal, 10)
    }

    private func start() {
        targetFocused = false
        store.startHunt()
    }
}
