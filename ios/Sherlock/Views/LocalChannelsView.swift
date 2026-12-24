import SwiftUI

/// Find live police/fire/EMS/scanner streams near a city, ZIP or address and save them as "Local" channels.
/// Also lets the user add their own stream URL for that location.
struct LocalChannelsView: View {
    var onChanged: () -> Void
    @Environment(\.dismiss) private var dismiss

    @State private var query = ""
    @State private var searching = false
    @State private var location: RadioLocation?
    @State private var candidates: [RadioStation] = []
    @State private var directory: [RadioStation] = []
    @State private var directoryLoaded = false
    @State private var error = ""
    @State private var info = ""
    @State private var addedKeys: Set<String> = []
    @State private var savedGroupCount = 0

    @State private var customName = ""
    @State private var customURL = ""
    @State private var customCategory = "Fire & EMS"
    @State private var customError = ""
    @State private var customInfo = ""
    @FocusState private var focusedField: Field?

    private enum Field: Hashable { case query, customName, customURL }
    private let customCategories = ["Police", "Fire", "EMS", "Fire & EMS", "Multi-agency", "Scanner"]

    var body: some View {
        NavigationStack {
            ZStack {
                AppBackground()
                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        recordTitle("Add Local Channels by Location", "Enter a city, state, ZIP or address (or use your current area) to find live police, fire, EMS and scanner streams near that place. Add the channels you want to your local list — they are saved on this device for quick listening in the Radio tab.")
                        locationCard
                        if let location {
                            candidatesCard(location)
                            customCard(location)
                        }
                        Text("Public-safety streams come from the Radio Browser community directory and curated public feeds; coverage, language and availability vary by place. Only listen to or share public streams you are allowed to access. If a stream is offline, try Refresh directory in the Radio tab.")
                            .font(.system(size: 10.5, weight: .regular, design: .rounded))
                            .foregroundStyle(Color.textFaint)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.horizontal, 18)
                    .padding(.bottom, 28)
                }
                .scrollDismissesKeyboard(.interactively)
            }
            .navigationTitle("Local Channels")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }.foregroundStyle(Color.textMuted)
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                        .font(.system(size: 16, weight: .bold, design: .rounded))
                        .foregroundStyle(Color.gold)
                }
            }
        }
        .preferredColorScheme(.dark)
        .onAppear { savedGroupCount = RadioCatalog.loadLocalGroups().count }
    }

    // MARK: 1. Location

    private var locationCard: some View {
        VStack(alignment: .leading, spacing: 9) {
            Text("1 · CHOOSE A LOCATION")
                .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted)
            HStack(spacing: 7) {
                Image(systemName: "magnifyingglass").font(.system(size: 12, weight: .semibold)).foregroundStyle(Color.textFaint)
                TextField("City, ST, ZIP or address", text: $query, prompt: Text("e.g. Austin, TX · 27601 · Rowan County, NC").foregroundColor(Color.textFaint))
                    .font(.system(size: 13.5, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                    .autocorrectionDisabled()
                    .focused($focusedField, equals: .query)
                    .onSubmit { find() }
                if !query.isEmpty {
                    Button {
                        query = ""
                    } label: {
                        Image(systemName: "xmark.circle.fill").font(.system(size: 13)).foregroundStyle(Color.textFaint)
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Clear location")
                }
            }
            .padding(.horizontal, 10)
            .frame(height: 38)
            .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color.inkDeep))
            .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Color.stroke, lineWidth: 1))

            HStack(spacing: 8) {
                Button {
                    find()
                } label: {
                    HStack(spacing: 6) {
                        if searching { ProgressView().controlSize(.small).tint(Color.inkOnGold) }
                        Text(searching ? "Searching…" : "Find local channels")
                            .font(.system(size: 13.5, weight: .heavy, design: .rounded))
                    }
                    .foregroundStyle(Color.inkOnGold)
                    .frame(maxWidth: .infinity)
                    .frame(height: 40)
                    .background(
                        RoundedRectangle(cornerRadius: 11, style: .continuous)
                            .fill(LinearGradient(colors: [Color.goldBright, Color.gold], startPoint: .topLeading, endPoint: .bottomTrailing))
                    )
                    .opacity(searching || query.trimmingCharacters(in: .whitespaces).isEmpty ? 0.45 : 1)
                }
                .buttonStyle(.plain)
                .disabled(searching || query.trimmingCharacters(in: .whitespaces).isEmpty)

                Button {
                    useApproxLocation()
                } label: {
                    Label("Use my area", systemImage: "location.fill")
                        .font(.system(size: 12.5, weight: .bold, design: .rounded))
                        .foregroundStyle(Color(hex: 0x38BDF8))
                        .padding(.horizontal, 10)
                        .frame(height: 40)
                        .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Color(hex: 0x38BDF8).opacity(0.12)))
                        .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Color(hex: 0x38BDF8).opacity(0.4), lineWidth: 1))
                }
                .buttonStyle(.plain)
                .disabled(searching)
            }
            if !error.isEmpty {
                Text(error).font(.system(size: 12, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color(hex: 0xFCA5A5)).fixedSize(horizontal: false, vertical: true)
            }
            if !info.isEmpty {
                Text(info).font(.system(size: 11.5, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color.mint).fixedSize(horizontal: false, vertical: true)
            }
            Text("\(savedGroupCount) saved location\(savedGroupCount == 1 ? "" : "s") on this device")
                .font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textFaint)
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }

    // MARK: 2. Nearby public-safety channels

    private func candidatesCard(_ loc: RadioLocation) -> some View {
        let label = RadioCatalog.localChannelLabel(loc)
        return VStack(alignment: .leading, spacing: 9) {
            Text("2 · PUBLIC-SAFETY CHANNELS NEAR \(label.uppercased())")
                .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0xF5B942))
                .fixedSize(horizontal: false, vertical: true)
            Text("Tap Add to save a channel to this location's local list. \(addedKeys.count) of \(candidates.count) shown already saved here. Distances are straight-line from the location centre.")
                .font(.system(size: 11.5, weight: .medium, design: .rounded))
                .foregroundStyle(Color.textMuted)
                .fixedSize(horizontal: false, vertical: true)
            if searching && candidates.isEmpty {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small).tint(Color.gold)
                    Text("Searching the live station directory for public-safety streams…")
                        .font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            } else if candidates.isEmpty {
                Text("No live public-safety channels matched this location. Try a nearby larger city, or add your own channel below.")
                    .font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                ForEach(candidates) { st in
                    candidateRow(st, loc: loc)
                }
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }

    private func candidateRow(_ st: RadioStation, loc: RadioLocation) -> some View {
        let added = addedKeys.contains(st.key)
        let bits = [st.category, st.displayLocation, distanceLabel(st), st.source].filter { !$0.isEmpty && $0 != "Location not listed" }
        return HStack(alignment: .top, spacing: 9) {
            Image(systemName: added ? "checkmark.circle.fill" : "dot.radiowaves.left.and.right")
                .font(.system(size: 13, weight: .bold))
                .foregroundStyle(added ? Color.mint : Color.gold)
                .frame(width: 32, height: 32)
                .background(Circle().fill((added ? Color.mint : Color.gold).opacity(0.12)))
            VStack(alignment: .leading, spacing: 2) {
                Text(st.name)
                    .font(.system(size: 13.5, weight: .bold, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                if !bits.isEmpty {
                    Text(bits.joined(separator: " · "))
                        .font(.system(size: 11, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 4)
            Button {
                addCandidate(st, loc: loc)
            } label: {
                Label(added ? "Added" : "Add", systemImage: added ? "checkmark" : "plus")
                    .font(.system(size: 11.5, weight: .bold, design: .rounded))
                    .foregroundStyle(added ? Color.mint : Color.inkOnGold)
                    .padding(.horizontal, 9)
                    .frame(height: 32)
                    .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(added ? Color.mint.opacity(0.12) : Color.gold))
                    .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(added ? Color.mint.opacity(0.35) : Color.clear, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .disabled(added)
            .accessibilityLabel(added ? "\(st.name) already added" : "Add \(st.name) to local channels")
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 12, fill: Color.surface2)
    }

    // MARK: 3. Add your own channel for this location

    private func customCard(_ loc: RadioLocation) -> some View {
        let label = RadioCatalog.localChannelLabel(loc)
        return VStack(alignment: .leading, spacing: 9) {
            Text("3 · ADD YOUR OWN CHANNEL FOR \(label.uppercased())")
                .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0x60A5FA))
                .fixedSize(horizontal: false, vertical: true)
            Text("Know a local police/fire/EMS stream URL that isn't listed? Add its direct live audio URL and it will be saved with this location (and in your Favorites).")
                .font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                .fixedSize(horizontal: false, vertical: true)
            FormField(title: "Channel name", placeholder: "e.g. My county Fire & EMS", text: $customName, capitalization: .words)
            FormField(title: "Stream URL (direct live audio)", placeholder: "https://example.org/stream.mp3", text: $customURL, keyboard: .URL, capitalization: .never)
            HStack {
                Text("Category").font(.system(size: 11, weight: .bold, design: .rounded)).foregroundStyle(Color.textMuted)
                Spacer()
                Picker("Category", selection: $customCategory) {
                    ForEach(customCategories, id: \.self) { c in Text(c).tag(c) }
                }
                .tint(Color.gold)
            }
            if !customError.isEmpty {
                Text(customError).font(.system(size: 12, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color(hex: 0xFCA5A5)).fixedSize(horizontal: false, vertical: true)
            }
            if !customInfo.isEmpty {
                Text(customInfo).font(.system(size: 12, weight: .semibold, design: .rounded))
                    .foregroundStyle(Color.mint).fixedSize(horizontal: false, vertical: true)
            }
            Button {
                addCustom(loc: loc)
            } label: {
                PrimaryButtonLabel(title: "Add channel for this location", icon: "plus.circle.fill",
                                   enabled: !customName.trimmingCharacters(in: .whitespaces).isEmpty && !customURL.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            .buttonStyle(.plain)
            .disabled(customName.trimmingCharacters(in: .whitespaces).isEmpty || customURL.trimmingCharacters(in: .whitespaces).isEmpty)
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }

    // MARK: Actions

    private func distanceLabel(_ st: RadioStation) -> String {
        guard let d = st.distanceMiles else { return "" }
        if d < 0.2 { return String(format: "%.0f ft away", d * 5280) }
        if d < 1000 { return String(format: "%.1f mi away", d) }
        return String(format: "%.0f mi away", d)
    }

    private func find() {
        dismissKeyboard()
        let text = query.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else {
            error = "Enter a city, state, ZIP or address first."
            return
        }
        guard !searching else { return }
        error = ""
        info = ""
        searching = true
        Task { @MainActor in
            do {
                let loc = try await RadioCatalog.geocodeLocation(text)
                location = loc
                query = RadioCatalog.localChannelLabel(loc)
                await prepare(for: loc)
            } catch {
                self.error = "Could not find “\(text)”: \(error.localizedDescription)"
                location = nil
                candidates = []
            }
            searching = false
        }
    }

    private func useApproxLocation() {
        dismissKeyboard()
        guard !searching else { return }
        error = ""
        info = ""
        searching = true
        Task { @MainActor in
            do {
                let loc = try await RadioCatalog.ipLocation()
                location = loc
                query = RadioCatalog.localChannelLabel(loc)
                await prepare(for: loc)
            } catch {
                self.error = "Could not detect your approximate area: \(error.localizedDescription). Enter a city or ZIP instead."
                location = nil
                candidates = []
            }
            searching = false
        }
    }

    private func prepare(for loc: RadioLocation) async {
        if !directoryLoaded {
            let rb = await RadioCatalog.radioBrowserStations()
            directory = rb.stations
            directoryLoaded = true
            if directory.isEmpty, !rb.error.isEmpty, info.isEmpty { info = rb.error }
        }
        let result = RadioCatalog.localChannels(near: loc, directory: directory)
        candidates = result.stations
        if !result.note.isEmpty { info = result.note }
        let groups = RadioCatalog.loadLocalGroups()
        savedGroupCount = groups.count
        let gid = RadioCatalog.localChannelID(loc)
        addedKeys = Set(groups.first(where: { $0.id == gid })?.stations.map { $0.key } ?? [])
    }

    private func addCandidate(_ st: RadioStation, loc: RadioLocation) {
        let added = RadioCatalog.addLocalStation(st, to: loc)
        if added {
            addedKeys.insert(st.key)
            savedGroupCount = RadioCatalog.loadLocalGroups().count
            info = "Added “\(st.name)” to \(RadioCatalog.localChannelLabel(loc)) — it now appears under Local in the Radio tab."
            onChanged()
        } else {
            info = "“\(st.name)” is already saved for this location."
        }
    }

    private func addCustom(loc: RadioLocation) {
        dismissKeyboard()
        customError = ""
        customInfo = ""
        let n = customName.trimmingCharacters(in: .whitespacesAndNewlines)
        let u = customURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !n.isEmpty else { customError = "Give the channel a name."; return }
        guard !u.isEmpty else { customError = "Enter the stream URL."; return }
        let label = RadioCatalog.localChannelLabel(loc)
        let res = RadioCatalog.addCustom(name: n, url: u, category: customCategory, location: label)
        guard let st = res.station else {
            customError = res.error.isEmpty ? "Could not add that channel." : res.error
            return
        }
        let added = RadioCatalog.addLocalStation(st, to: loc)
        if added {
            addedKeys.insert(st.key)
            savedGroupCount = RadioCatalog.loadLocalGroups().count
            customName = ""
            customURL = ""
            customInfo = "Added “\(st.name)” to local channels for \(label)."
            info = customInfo
            onChanged()
        } else {
            customInfo = "That channel is already saved for \(label)."
        }
    }
}
