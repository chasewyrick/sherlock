import SwiftUI

/// Live EMS / fire / police scanner streams: nearby discovery, search, favorites and custom stations.
struct RadioView: View {
    @StateObject private var controller = RadioController()
    @State private var stations: [RadioStation] = []
    @State private var favorites: [RadioStation] = []
    @State private var directory: [RadioStation] = []
    @State private var near: RadioLocation?
    @State private var locationLabel = "Not set yet — use your location or enter a city / ZIP"
    @State private var locationQuery = ""
    @State private var searchText = ""
    @State private var category = "All"
    @State private var segment = 0
    @State private var loading = false
    @State private var loadingText = "Finding live stations near you…"
    @State private var locationError = ""
    @State private var status = "Loading live scanner stations…"
    @State private var selected: RadioStation?
    @State private var showAdd = false
    @State private var showLocal = false
    @State private var localGroups: [LocalChannelGroup] = []
    @State private var directoryWarning = ""

    private func matches(_ st: RadioStation, query: String, category: String) -> Bool {
        if category != "All" {
            if category == "Fire & EMS" {
                if !["Fire & EMS", "Fire"].contains(st.category) { return false }
            } else if category == "Fire" {
                if !["Fire", "Fire & EMS"].contains(st.category) { return false }
            } else if st.category != category {
                return false
            }
        }
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !q.isEmpty {
            let hay = [st.name, st.city, st.state, st.country, st.tags, st.category, st.source, st.displayLocation].joined(separator: " ").lowercased()
            if !q.split(separator: " ").allSatisfy({ hay.contains($0) }) { return false }
        }
        return true
    }

    private var visibleStations: [RadioStation] {
        switch segment {
        case 0: return stations
        case 1: return favorites.filter { matches($0, query: searchText, category: category) }
        default: return localGroups.flatMap { $0.stations }.filter { matches($0, query: searchText, category: category) }
        }
    }

    private var localSummary: String {
        let total = localGroups.reduce(0) { $0 + $1.stations.count }
        if total == 0 { return "Find by city/ZIP" }
        return "\(localGroups.count) loc · \(total) ch"
    }

    private var playingStation: RadioStation? {
        guard let key = controller.playingKey else { return nil }
        return stations.first(where: { $0.key == key }) ?? favorites.first(where: { $0.key == key }) ?? selected
    }

    private var activeStation: RadioStation? { selected ?? playingStation ?? stations.first ?? favorites.first }

    var body: some View {
        ZStack {
            AppBackground()
            VStack(spacing: 8) {
                ScrollView {
                    VStack(alignment: .leading, spacing: 12) {
                        recordTitle("Live Scanner — Police, Fire & EMS", "Real live public-safety audio. Use your location or a city/ZIP to find nearby stations, play a stream, add your own station, and keep favorites.")
                        controlsCard
                        Picker("View", selection: $segment) {
                            Text("Near you").tag(0)
                            Text("Favorites (\(favorites.count))").tag(1)
                            Text("Local (\(localGroups.reduce(0) { $0 + $1.stations.count }))").tag(2)
                        }
                        .pickerStyle(.segmented)
                        if loading {
                            HStack(spacing: 8) {
                                ProgressView().controlSize(.small).tint(Color.gold)
                                Text(loadingText).font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        if !status.isEmpty {
                            Text(status).font(.system(size: 12, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted).fixedSize(horizontal: false, vertical: true)
                        }
                        if segment == 2 {
                            localContent
                        } else {
                            if visibleStations.isEmpty && !loading {
                                StatusBanner(kind: "info",
                                             title: segment == 1 ? (favorites.isEmpty ? "No favorites yet" : "No favorites match") : "No stations match",
                                             subtitle: segment == 1
                                                ? (favorites.isEmpty ? "Star any station — or add your own stream — and it will be saved here on this device." : "Clear the search or choose “All” categories to see all your saved favorites.")
                                                : "Try clearing the search / category, or change your location.")
                            }
                            ForEach(visibleStations) { st in stationCard(st) }
                        }
                        Text("Live streams are provided by open public sources (TrunkRelay.org, SomaFM, Bay County Scanner, RadioReference public stream, WARSUG and the Radio Browser community directory). Feeds can go offline or switch to music/ads — that's the provider, not the app. Only listen to public streams you are allowed to access; never use scanner traffic to commit crimes or endanger anyone.")
                            .font(.system(size: 10.5, weight: .regular, design: .rounded)).foregroundStyle(Color.textFaint)
                    }
                    .padding(.horizontal, 16)
                    .padding(.bottom, 18)
                }
                .scrollDismissesKeyboard(.interactively)
                playerBar
            }
        }
        .sheet(isPresented: $showAdd) {
            AddRadioStationView { newStation in
                selected = newStation
                segment = 0
                searchText = ""
                category = "All"
                reloadCatalog()
                favorites = RadioCatalog.loadFavorites()
                updateStatus()
            }
        }
        .sheet(isPresented: $showLocal) {
            LocalChannelsView { refreshLocalAfterChange() }
        }
        .onAppear {
            localGroups = RadioCatalog.loadLocalGroups()
            if stations.isEmpty && !loading { start() }
        }
        .onChange(of: searchText) { _, _ in
            reloadCatalog()
            updateStatus()
        }
        .onChange(of: category) { _, _ in
            reloadCatalog()
            updateStatus()
        }
        .onChange(of: segment) { _, _ in updateStatus() }
    }

    // MARK: controls

    private var controlsCard: some View {
        VStack(alignment: .leading, spacing: 9) {
            HStack(alignment: .top, spacing: 7) {
                Image(systemName: "location.fill").font(.system(size: 11, weight: .bold)).foregroundStyle(Color.gold).padding(.top, 2)
                Text(locationLabel).font(.system(size: 12.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
            }
            HStack(spacing: 7) {
                TextField("City, ST or ZIP", text: $locationQuery, prompt: Text("City, ST or ZIP").foregroundColor(Color.textFaint))
                    .font(.system(size: 13.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textPrimary)
                    .textInputAutocapitalization(.words).autocorrectionDisabled()
                    .onSubmit { setLocation() }
                    .padding(.horizontal, 10).frame(height: 36)
                    .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.inkDeep))
                    .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                Button { setLocation() } label: {
                    Text("Set").font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                        .padding(.horizontal, 14).frame(height: 36)
                        .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.gold.opacity(0.10)))
                        .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Color.gold.opacity(0.35), lineWidth: 1))
                }.buttonStyle(.plain).disabled(loading)
            }
            HStack(spacing: 8) {
                Button { useMyLocation() } label: {
                    Label("Use my location", systemImage: "location.circle.fill")
                        .font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                        .padding(.horizontal, 10).frame(height: 34)
                        .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.gold.opacity(0.10)))
                        .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Color.gold.opacity(0.35), lineWidth: 1))
                }.buttonStyle(.plain).disabled(loading)
                Spacer(minLength: 4)
                Button { showAdd = true } label: {
                    Label("Add station", systemImage: "plus.circle.fill").font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                }.buttonStyle(.plain)
                Button { refreshDirectory() } label: {
                    Image(systemName: "arrow.clockwise").font(.system(size: 13, weight: .bold)).foregroundStyle(Color.textSoft)
                        .frame(width: 34, height: 34).background(Circle().fill(Color.surface3))
                }.buttonStyle(.plain).disabled(loading).accessibilityLabel("Refresh station directory")
            }
            Button {
                showLocal = true
            } label: {
                HStack(spacing: 7) {
                    Image(systemName: "mappin.and.ellipse").font(.system(size: 12, weight: .bold)).foregroundStyle(Color(hex: 0x60A5FA))
                    Text("Add local channels").font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0xBFDBFE)).lineLimit(1)
                    Spacer(minLength: 4)
                    Text(localSummary).font(.system(size: 10.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textMuted).lineLimit(1)
                    Image(systemName: "chevron.right").font(.system(size: 10, weight: .bold)).foregroundStyle(Color.textFaint)
                }
                .padding(.horizontal, 10)
                .frame(height: 36)
                .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color(hex: 0x60A5FA).opacity(0.10)))
                .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous).stroke(Color(hex: 0x60A5FA).opacity(0.35), lineWidth: 1))
            }
            .buttonStyle(.plain)
            HStack(spacing: 7) {
                HStack(spacing: 6) {
                    Image(systemName: "magnifyingglass").font(.system(size: 12, weight: .semibold)).foregroundStyle(Color.textFaint)
                    TextField("Search stations — name, county, agency…", text: $searchText, prompt: Text("Search stations — name, county, agency…").foregroundColor(Color.textFaint))
                        .font(.system(size: 13.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textPrimary)
                        .autocorrectionDisabled()
                    if !searchText.isEmpty {
                        Button { searchText = "" } label: { Image(systemName: "xmark.circle.fill").font(.system(size: 13)).foregroundStyle(Color.textFaint) }.buttonStyle(.plain)
                    }
                }
                .padding(.horizontal, 10).frame(height: 36)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.inkDeep))
                .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Color.stroke, lineWidth: 1))
                Menu {
                    ForEach(RadioCatalog.categories, id: \.self) { cat in
                        Button(cat) { category = cat }
                    }
                } label: {
                    HStack(spacing: 4) {
                        Text(category).font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold).lineLimit(1)
                        Image(systemName: "chevron.down").font(.system(size: 9, weight: .bold)).foregroundStyle(Color.gold)
                    }
                    .padding(.horizontal, 10).frame(height: 36)
                    .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.gold.opacity(0.10)))
                    .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Color.gold.opacity(0.35), lineWidth: 1))
                }
            }
        }
        .padding(14).card(radius: 16)
    }

    private func stationCard(_ st: RadioStation, onRemoveLocal: (() -> Void)? = nil) -> some View {
        let isSelected = selected?.key == st.key
        let playing = controller.isPlaying(st)
        let fav = favorites.contains(where: { $0.key == st.key }) || RadioCatalog.isFavorite(st)
        return HStack(alignment: .top, spacing: 10) {
            Button {
                selected = st
                controller.toggle(st)
            } label: {
                Image(systemName: playing ? "stop.fill" : "play.fill")
                    .font(.system(size: 14, weight: .heavy))
                    .foregroundStyle(Color.inkOnGold)
                    .frame(width: 40, height: 40)
                    .background(Circle().fill(Color.gold))
            }
            .buttonStyle(.plain)
            .accessibilityLabel(playing ? "Stop \(st.name)" : "Play \(st.name)")

            VStack(alignment: .leading, spacing: 3) {
                Text(st.name)
                    .font(.system(size: 14.5, weight: .bold, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                Text([st.category, st.displayLocation, st.distanceText, st.source].filter { !$0.isEmpty }.joined(separator: " · "))
                    .font(.system(size: 11.5, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textMuted)
                    .fixedSize(horizontal: false, vertical: true)
                if playing && controller.isLive {
                    Text("● LIVE — audio playing").font(.system(size: 11, weight: .heavy, design: .rounded)).foregroundStyle(Color(hex: 0xF87171))
                }
                if isSelected, let url = URL(string: st.url) {
                    Link(destination: url) {
                        Label("Open stream / station page", systemImage: "arrow.up.right.square").font(.system(size: 11.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                    }
                }
            }
            Spacer(minLength: 4)
            Button {
                _ = RadioCatalog.toggleFavorite(st)
                favorites = RadioCatalog.loadFavorites()
                DispatchQueue.main.async { updateStatus() }
            } label: {
                Image(systemName: fav ? "star.fill" : "star")
                    .font(.system(size: 16, weight: .semibold))
                    .foregroundStyle(Color.gold)
                    .frame(width: 36, height: 36)
                    .background(Circle().fill(Color.surface3))
            }
            .buttonStyle(.plain)
            .accessibilityLabel(fav ? "Remove \(st.name) from favorites" : "Add \(st.name) to favorites")
            if let onRemoveLocal {
                Button {
                    onRemoveLocal()
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .font(.system(size: 15, weight: .semibold))
                        .foregroundStyle(Color.textFaint)
                        .frame(width: 26, height: 36)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Remove \(st.name) from this local location")
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 14, fill: playing ? Color(hex: 0x16243A) : Color.surface2, stroke: playing ? Color.gold.opacity(0.75) : Color.stroke)
        .onTapGesture { selected = st }
    }

    private var playerBar: some View {
        HStack(spacing: 9) {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 5) {
                    if controller.isLive {
                        Circle().fill(Color(hex: 0xF87171)).frame(width: 7, height: 7)
                        Text("LIVE").font(.system(size: 9.5, weight: .heavy, design: .rounded)).foregroundStyle(Color(hex: 0xF87171))
                    }
                    Text(activeStation?.name ?? "No station selected")
                        .font(.system(size: 13.5, weight: .bold, design: .rounded))
                        .foregroundStyle(Color.textPrimary)
                        .lineLimit(1)
                }
                Text(activeStation == nil ? "Pick a station from the list or favorites, or add your own stream." : controller.statusText)
                    .font(.system(size: 10.5, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textMuted)
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 4)
            if let st = activeStation {
                Button {
                    selected = st
                    controller.toggle(st)
                } label: {
                    Image(systemName: controller.isPlaying(st) ? "stop.fill" : "play.fill")
                        .font(.system(size: 17, weight: .heavy))
                        .foregroundStyle(Color.inkOnGold)
                        .frame(width: 44, height: 44)
                        .background(Circle().fill(Color.gold))
                }
                .buttonStyle(.plain)
                .accessibilityLabel(controller.isPlaying(st) ? "Stop" : "Play live")
            }
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 9)
        .background(RoundedRectangle(cornerRadius: 16, style: .continuous).fill(Color(hex: 0x0E1525)))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Color.strokeStrong, lineWidth: 1))
        .padding(.horizontal, 14)
        .padding(.bottom, 6)
    }

    // MARK: local channels

    private var localContent: some View {
        Group {
            if localGroups.isEmpty {
                StatusBanner(kind: "info", title: "No local channels saved yet",
                             subtitle: "Tap “Add local channels” in the card above, choose a city, ZIP/address or your area, then add the live police, fire, EMS or scanner streams you want saved for that location.")
            } else {
                ForEach(localGroups) { group in
                    let groupStations = group.stations.filter { matches($0, query: searchText, category: category) }
                    VStack(alignment: .leading, spacing: 8) {
                        HStack(spacing: 6) {
                            Image(systemName: "mappin.and.ellipse").font(.system(size: 11, weight: .bold)).foregroundStyle(Color.gold)
                            VStack(alignment: .leading, spacing: 1) {
                                Text(group.label).font(.system(size: 14, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary).lineLimit(1)
                                Text("\(groupStations.count) of \(group.stations.count) local channel(s)").font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted).lineLimit(1)
                            }
                            Spacer(minLength: 4)
                            Button {
                                removeGroup(group)
                            } label: {
                                Label("Remove", systemImage: "trash").font(.system(size: 11.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0xFCA5A5))
                            }
                            .buttonStyle(.plain)
                            .accessibilityLabel("Remove local channels for \(group.label)")
                        }
                        .padding(.horizontal, 2)
                        if groupStations.isEmpty {
                            Text("No saved channels here match the current search or category.")
                                .font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                                .fixedSize(horizontal: false, vertical: true)
                        } else {
                            ForEach(groupStations) { st in
                                stationCard(st, onRemoveLocal: {
                                    RadioCatalog.removeLocalStation(st, groupID: group.id)
                                    localGroups = RadioCatalog.loadLocalGroups()
                                    updateStatus()
                                })
                            }
                        }
                    }
                    .padding(.top, 4)
                }
            }
        }
    }

    private func removeGroup(_ group: LocalChannelGroup) {
        RadioCatalog.removeLocalGroup(group.id)
        localGroups = RadioCatalog.loadLocalGroups()
        updateStatus()
    }

    private func refreshLocalAfterChange() {
        localGroups = RadioCatalog.loadLocalGroups()
        favorites = RadioCatalog.loadFavorites()
        segment = 2
        searchText = ""
        category = "All"
        reloadCatalog()
        updateStatus()
    }

    // MARK: actions

    private func start() {
        guard !loading else { return }
        loading = true
        loadingText = "Detecting your approximate location…"
        locationError = ""
        status = ""
        Task { @MainActor in
            do {
                let loc = try await RadioCatalog.ipLocation()
                near = loc
                locationLabel = "📍 \(loc.label) · \(loc.source)"
                locationError = ""
            } catch {
                locationError = "Couldn't detect your approximate location automatically — enter a city or ZIP, or browse all stations."
            }
            let rb = await RadioCatalog.radioBrowserStations()
            directory = rb.stations
            directoryWarning = rb.error
            reloadCatalog()
            favorites = RadioCatalog.loadFavorites()
            loading = false
            updateStatus()
        }
    }

    private func useMyLocation() {
        guard !loading else { return }
        loading = true
        loadingText = "Detecting your approximate location…"
        locationError = ""
        status = ""
        Task { @MainActor in
            do {
                let loc = try await RadioCatalog.ipLocation()
                near = loc
                locationLabel = "📍 \(loc.label) · \(loc.source)"
                locationError = ""
                reloadCatalog()
            } catch {
                locationError = "Couldn't detect your location: \(error.localizedDescription). Enter a city or ZIP instead."
            }
            loading = false
            updateStatus()
        }
    }

    private func setLocation() {
        let text = locationQuery.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else {
            locationError = "Enter a city, state or ZIP code first (e.g. “Raleigh, NC” or “27601”)."
            updateStatus()
            return
        }
        guard !loading else { return }
        loading = true
        loadingText = "Locating “\(text)”…"
        locationError = ""
        status = ""
        Task { @MainActor in
            do {
                let loc = try await RadioCatalog.geocodeLocation(text)
                near = loc
                locationLabel = "📍 \(loc.label) · \(loc.source)"
                locationQuery = ""
                locationError = ""
                reloadCatalog()
            } catch {
                locationError = "Couldn't set location: \(error.localizedDescription)"
            }
            loading = false
            updateStatus()
        }
    }

    private func refreshDirectory() {
        guard !loading else { return }
        loading = true
        loadingText = "Refreshing the live station directory…"
        status = ""
        Task { @MainActor in
            let rb = await RadioCatalog.radioBrowserStations(force: true)
            directory = rb.stations
            directoryWarning = rb.error
            reloadCatalog()
            loading = false
            updateStatus()
        }
    }

    private func reloadCatalog() {
        stations = RadioCatalog.combined(near: near, query: searchText, category: category, directory: directory)
        if let sel = selected {
            if let match = stations.first(where: { $0.key == sel.key }) ?? RadioCatalog.loadFavorites().first(where: { $0.key == sel.key }) {
                selected = match
            } else if !controller.isPlaying(sel) {
                selected = stations.first ?? RadioCatalog.loadFavorites().first
            }
        } else if selected == nil && !stations.isEmpty {
            selected = stations.first
        }
        favorites = RadioCatalog.loadFavorites()
        localGroups = RadioCatalog.loadLocalGroups()
    }

    private func updateStatus() {
        guard !loading else { return }
        let suffix = locationError.isEmpty ? "" : " · \(locationError)"
        if segment == 2 {
            let total = localGroups.reduce(0) { $0 + $1.stations.count }
            let shown = visibleStations.count
            var msg: String
            if total == 0 {
                msg = "No local channels yet — tap “Add local channels” above to save live streams for a city or ZIP."
            } else {
                msg = shown == total ? "\(total) local channel(s) at \(localGroups.count) saved location(s)." : "\(shown) of \(total) local channel(s) shown across \(localGroups.count) location(s)."
            }
            status = msg + suffix
            return
        }
        if segment == 1 {
            var msg: String
            if favorites.isEmpty {
                msg = "No favorites yet — tap the star on any station to save it here on this device."
            } else {
                let shown = visibleStations.count
                msg = shown == favorites.count ? "\(favorites.count) favorite station(s) saved on this device." : "\(shown) of \(favorites.count) favorite station(s) shown."
            }
            if !directoryWarning.isEmpty { msg += " · \(directoryWarning)" }
            status = msg + suffix
            return
        }
        let count = stations.count
        let nearTxt = near == nil ? "add a location to sort by distance" : "nearest first to your location"
        var msg = count == 0 ? "No stations matched — try clearing the search/category or change your location." : "\(count) live station(s) · \(nearTxt)"
        if !directoryWarning.isEmpty { msg += " · \(directoryWarning)" }
        status = msg + suffix
    }
}

// MARK: - Add station sheet

struct AddRadioStationView: View {
    var onAdded: (RadioStation) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var name = ""
    @State private var url = ""
    @State private var location = ""
    @State private var category = "Fire & EMS"
    @State private var error: String?

    var body: some View {
        NavigationStack {
            Form {
                Section("Station") {
                    TextField("Station name (e.g. My county Fire & EMS)", text: $name)
                    TextField("Stream URL (https://… direct live audio)", text: $url)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    Picker("Category", selection: $category) {
                        ForEach(["Police", "Fire", "EMS", "Fire & EMS", "Multi-agency", "Scanner"], id: \.self) { c in Text(c).tag(c) }
                    }
                    TextField("Location (optional — City, ST)", text: $location)
                }
                Section {
                    Text("Add only public streams you are allowed to listen to or share. The station is saved on this device and automatically added to your Favorites.")
                        .font(.system(size: 12, weight: .regular, design: .rounded)).foregroundStyle(Color.textMuted)
                    if let error { Text(error).font(.system(size: 12.5, weight: .semibold, design: .rounded)).foregroundStyle(Color(hex: 0xFCA5A5)) }
                }
            }
            .scrollContentBackground(.hidden)
            .background(AppBackground())
            .navigationTitle("Add scanner station")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() }.foregroundStyle(Color.textMuted) }
                ToolbarItem(placement: .confirmationAction) {
                    Button("Add") {
                        let res = RadioCatalog.addCustom(name: name, url: url, category: category, location: location)
                        if !res.error.isEmpty { error = res.error } else if let st = res.station { onAdded(st); dismiss() }
                    }.font(.system(size: 16, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                }
            }
        }
        .preferredColorScheme(.dark)
    }
}
