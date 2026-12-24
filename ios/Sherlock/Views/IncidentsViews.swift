import CoreLocation
import MapKit
import SwiftUI
import UIKit

private func incidentColor(_ category: String) -> Color {
    switch category {
    case "Violence": return Color(hex: 0xF87171)
    case "Property": return Color(hex: 0xF5B942)
    case "Fire & EMS": return Color(hex: 0xFB923C)
    case "Traffic": return Color(hex: 0x60A5FA)
    default: return Color(hex: 0x94A3B8)
    }
}

private func incidentIcon(_ category: String) -> String {
    switch category {
    case "Violence": return "exclamationmark.triangle.fill"
    case "Property": return "lock.open.fill"
    case "Fire & EMS": return "flame.fill"
    case "Traffic": return "car.fill"
    default: return "dot.radiowaves.left.and.right"
    }
}

private func shortClockNow() -> String {
    let f = DateFormatter()
    f.locale = Locale(identifier: "en_US_POSIX")
    f.dateFormat = "h:mm a"
    return f.string(from: Date())
}

// MARK: - Live crime / 911 calls / police reports map

struct IncidentsView: View {
    @State private var sourceID = IncidentsService.sources[0].id
    @State private var incidents: [Incident] = []
    @State private var camera: MapCameraPosition = .automatic
    @State private var loading = false
    @State private var loadingText = "Loading live records…"
    @State private var error: String?
    @State private var kindFilter = "All"
    @State private var category = "All"
    @State private var searchText = ""
    @State private var note = ""
    @State private var selected: Incident?
    @State private var loadedOnce = false
    @StateObject private var userLocation = UserLocationProvider()
    @Environment(\.openURL) private var openURL
    @State private var ipLocation: RadioLocation?
    @State private var locationSummary = ""
    @State private var waitingForLocation = false

    private var source: IncidentSource { IncidentsService.source(sourceID) }

    private var filtered: [Incident] {
        let q = searchText.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return incidents.filter { inc in
            if kindFilter != "All" && inc.kind != kindFilter { return false }
            if category != "All" && inc.category != category { return false }
            guard !q.isEmpty else { return true }
            let hay = ([inc.title, inc.detail, inc.address, inc.city, inc.state, inc.recordID, inc.sourceName, inc.kind, inc.category, inc.priority, inc.status]
                + inc.fields.map { "\($0.key) \($0.value)" }).joined(separator: " ").lowercased()
            return q.split(separator: " ").allSatisfy { hay.contains($0) }
        }
    }

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    recordTitle("Crime, 911 Calls & Police Reports — Live Map", "Live 911 calls, police dispatch calls and police reports from official city open-data feeds: Seattle Fire 911 calls, Cincinnati and New Orleans police calls, Montgomery County police dispatches, NYPD calls for service, Chicago crime reports and Dallas police incidents. Every incident also attaches nearby live public-safety scanner streams you can play or record and save as audio clips.")
                    sourceCard
                    filterCard
                    if loading {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small).tint(Color.gold)
                            Text(loadingText).font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    if let error { StatusBanner(kind: "warn", title: "Live feed problem", subtitle: error) }
                    if !incidents.isEmpty {
                        mapCard
                        listHeader
                        if filtered.isEmpty {
                            StatusBanner(kind: "info", title: "No incidents match these filters", subtitle: "Clear the search, choose “All” for the type/category, or refresh the feed.")
                        } else {
                            ForEach(filtered.prefix(120)) { inc in
                                incidentRow(inc)
                            }
                            if filtered.count > 120 {
                                Text("+ \(filtered.count - 120) more records — narrow the search or category to see specific incidents.")
                                    .font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textFaint)
                            }
                        }
                    } else if !loading && error == nil && loadedOnce {
                        StatusBanner(kind: "info", title: "No records loaded yet", subtitle: "Tap Refresh to fetch the live feed again.")
                    }
                    disclosure
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .navigationTitle("Crime & 911 Map")
        .navigationBarTitleDisplayMode(.inline)
        .navigationDestination(item: $selected) { inc in
            IncidentDetailView(incident: inc)
        }
        .task {
            guard !loadedOnce else { return }
            loadedOnce = true
            requestDeviceLocation()
            await startNearest()
        }
        .onChange(of: userLocation.location) { _, newValue in
            guard let loc = newValue else { return }
            waitingForLocation = false
            Task { await applyUserLocation(loc) }
        }
        .onChange(of: userLocation.errorMessage) { _, newValue in
            if newValue != nil { waitingForLocation = false }
        }
    }

    // MARK: Cards

    private var sourceCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("LIVE FEED").font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted)
            Menu {
                ForEach(IncidentsService.sources) { src in
                    Button {
                        switchSource(src)
                    } label: {
                        Text("\(src.name) — \(src.kind) · \(src.city), \(src.state)")
                    }
                }
            } label: {
                HStack(spacing: 9) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(source.name)
                            .font(.system(size: 14, weight: .bold, design: .rounded))
                            .foregroundStyle(Color.textPrimary)
                            .lineLimit(2)
                            .multilineTextAlignment(.leading)
                        Text("\(source.agency) · \(source.city), \(source.state) · \(source.kind)")
                            .font(.system(size: 11.5, weight: .medium, design: .rounded))
                            .foregroundStyle(Color.textMuted)
                            .lineLimit(2)
                            .multilineTextAlignment(.leading)
                    }
                    Spacer(minLength: 4)
                    Image(systemName: "chevron.up.chevron.down").font(.system(size: 12, weight: .bold)).foregroundStyle(Color.gold)
                }
                .padding(.horizontal, 11)
                .padding(.vertical, 9)
                .background(RoundedRectangle(cornerRadius: 11, style: .continuous).fill(Color.inkDeep))
                .overlay(RoundedRectangle(cornerRadius: 11, style: .continuous).stroke(Color.stroke, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .disabled(loading)
            HStack(spacing: 8) {
                if let url = URL(string: source.webURL) {
                    Link(destination: url) {
                        Label("Official dataset", systemImage: "arrow.up.right.square")
                            .font(.system(size: 12, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                    }
                }
                Spacer(minLength: 4)
                Button {
                    Task { await loadAsync(source) }
                } label: {
                    Label(loading ? "Loading…" : "Refresh live feed", systemImage: "arrow.clockwise")
                        .font(.system(size: 12, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                }
                .buttonStyle(.plain)
                .disabled(loading)
            }
            if !note.isEmpty {
                Text(note).font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textFaint).fixedSize(horizontal: false, vertical: true)
            }
            HStack(spacing: 8) {
                Button {
                    requestDeviceLocation()
                } label: {
                    Label(waitingForLocation ? "Locating you…" : (userLocation.location == nil ? "Center map on my location" : "Update my location"), systemImage: "location.fill")
                        .font(.system(size: 12, weight: .bold, design: .rounded))
                        .foregroundStyle(Color(hex: 0x38BDF8))
                }
                .buttonStyle(.plain)
                .disabled(waitingForLocation)
                Spacer(minLength: 4)
                if userLocation.location != nil {
                    Text("DEVICE LOCATION").font(.system(size: 9.5, weight: .heavy, design: .rounded))
                        .foregroundStyle(Color(hex: 0x38BDF8))
                        .padding(.horizontal, 7).padding(.vertical, 3)
                        .background(Capsule().fill(Color(hex: 0x38BDF8).opacity(0.14)))
                }
            }
            if !locationSummary.isEmpty {
                HStack(alignment: .top, spacing: 6) {
                    Image(systemName: "location.circle.fill").font(.system(size: 12, weight: .bold)).foregroundStyle(Color(hex: 0x38BDF8)).padding(.top, 1)
                    Text(locationSummary).font(.system(size: 11.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
                }
                .padding(8).frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color(hex: 0x38BDF8).opacity(0.08)))
            }
            if let msg = userLocation.errorMessage {
                StatusBanner(kind: "warn", title: "Device location unavailable", subtitle: msg)
                if userLocation.authorizationStatus == .denied || userLocation.authorizationStatus == .restricted {
                    Button {
                        if let url = URL(string: UIApplication.openSettingsURLString) { openURL(url) }
                    } label: {
                        Label("Open Location Settings", systemImage: "gearshape.fill")
                            .font(.system(size: 12, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }

    private var filterCard: some View {
        VStack(alignment: .leading, spacing: 9) {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 7) {
                    ForEach(IncidentsService.kindFilters, id: \.self) { k in
                        FilterChip(title: k, count: count(kind: k), isSelected: kindFilter == k) { kindFilter = k }
                    }
                }
                .padding(.vertical, 1)
            }
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 7) {
                    ForEach(IncidentsService.categories, id: \.self) { c in
                        FilterChip(title: c, count: count(category: c), isSelected: category == c) { category = c }
                    }
                }
                .padding(.vertical, 1)
            }
            HStack(spacing: 7) {
                Image(systemName: "magnifyingglass").font(.system(size: 12, weight: .semibold)).foregroundStyle(Color.textFaint)
                TextField("Filter by type, address, record #", text: $searchText, prompt: Text("Filter by type, address, record #").foregroundColor(Color.textFaint))
                    .font(.system(size: 13.5, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textPrimary)
                    .autocorrectionDisabled()
                    .textInputAutocapitalization(.never)
                if !searchText.isEmpty {
                    Button { searchText = "" } label: {
                        Image(systemName: "xmark.circle.fill").font(.system(size: 13)).foregroundStyle(Color.textFaint)
                    }.buttonStyle(.plain).accessibilityLabel("Clear incident filter")
                }
            }
            .padding(.horizontal, 10)
            .frame(height: 36)
            .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.inkDeep))
            .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Color.stroke, lineWidth: 1))
            if !incidents.isEmpty {
                Text("\(filtered.count) of \(incidents.count) live record(s) shown")
                    .font(.system(size: 11.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textMuted)
            }
        }
        .padding(12)
        .card(radius: 16)
    }

    private func count(kind: String) -> Int {
        kind == "All" ? incidents.count : incidents.filter { $0.kind == kind }.count
    }

    private func count(category c: String) -> Int {
        c == "All" ? incidents.count : incidents.filter { $0.category == c }.count
    }

    private var mapCard: some View {
        VStack(alignment: .leading, spacing: 7) {
            Map(position: $camera) {
                ForEach(filtered.prefix(220)) { inc in
                    Annotation("", coordinate: CLLocationCoordinate2D(latitude: inc.lat, longitude: inc.lon)) {
                        Button {
                            selected = inc
                        } label: {
                            ZStack {
                                Circle().fill(incidentColor(inc.category)).frame(width: 22, height: 22)
                                Image(systemName: incidentIcon(inc.category)).font(.system(size: 9, weight: .heavy)).foregroundStyle(Color.white)
                            }
                            .overlay(Circle().stroke(Color.white.opacity(0.9), lineWidth: 1.5))
                            .shadow(color: Color.black.opacity(0.35), radius: 2, y: 1)
                            .padding(3)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("\(inc.title), \(inc.kind)")
                    }
                    .annotationTitles(.hidden)
                }
                if let ul = userLocation.location {
                    Annotation("You", coordinate: ul.coordinate) {
                        ZStack {
                            Circle().fill(Color(hex: 0x38BDF8).opacity(0.24)).frame(width: 36, height: 36)
                            Circle().fill(Color(hex: 0x38BDF8)).frame(width: 15, height: 15)
                                .overlay(Circle().stroke(Color.white, lineWidth: 2))
                        }
                        .padding(4)
                    }
                    .annotationTitles(.hidden)
                }
            }
            .frame(height: 330)
            .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).stroke(Color.stroke, lineWidth: 1))
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 11) {
                    HStack(spacing: 4) {
                        Circle().fill(Color(hex: 0x38BDF8)).frame(width: 8, height: 8)
                        Text("You").font(.system(size: 10.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textMuted).lineLimit(1)
                    }
                    ForEach(IncidentsService.categories.filter { $0 != "All" }, id: \.self) { c in
                        HStack(spacing: 4) {
                            Circle().fill(incidentColor(c)).frame(width: 8, height: 8)
                            Text(c).font(.system(size: 10.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textMuted).lineLimit(1)
                        }
                    }
                }
                .padding(.vertical, 1)
            }
            Text("Blue target = your device location · tap a pin or a row for the full record, source links, nearby live scanner audio and downloadable audio clips. Reports can lag and locations may be rounded to a block or intersection.")
                .font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textFaint).fixedSize(horizontal: false, vertical: true)
        }
    }

    private var listHeader: some View {
        HStack {
            Text("LATEST INCIDENTS")
                .font(.system(size: 10.5, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color.textMuted)
            Spacer()
            if !note.isEmpty {
                Text(note).font(.system(size: 10.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textFaint).lineLimit(1)
            }
        }
        .padding(.horizontal, 2)
        .padding(.top, 2)
    }

    private func incidentRow(_ inc: Incident) -> some View {
        Button {
            selected = inc
        } label: {
            HStack(alignment: .top, spacing: 10) {
                Image(systemName: incidentIcon(inc.category))
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(incidentColor(inc.category))
                    .frame(width: 34, height: 34)
                    .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(incidentColor(inc.category).opacity(0.14)))
                VStack(alignment: .leading, spacing: 3) {
                    Text(inc.title)
                        .font(.system(size: 14.5, weight: .bold, design: .rounded))
                        .foregroundStyle(Color.textPrimary)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                    Text("\(inc.kind) · \(inc.sourceName)")
                        .font(.system(size: 11, weight: .semibold, design: .rounded))
                        .foregroundStyle(incidentColor(inc.category))
                        .lineLimit(1)
                    Text(inc.dateText)
                        .font(.system(size: 11.5, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                        .lineLimit(1)
                    if !inc.address.isEmpty {
                        Text(inc.address)
                            .font(.system(size: 11.5, weight: .medium, design: .rounded))
                            .foregroundStyle(Color.textSoft)
                            .lineLimit(2)
                            .multilineTextAlignment(.leading)
                    }
                }
                Spacer(minLength: 4)
                VStack(alignment: .trailing, spacing: 7) {
                    if !inc.priority.isEmpty {
                        Text(inc.priority.count > 18 ? String(inc.priority.prefix(17)) + "…" : inc.priority)
                            .font(.system(size: 9.5, weight: .heavy, design: .rounded))
                            .foregroundStyle(Color.amber)
                            .lineLimit(1)
                            .padding(.horizontal, 6).padding(.vertical, 2)
                            .background(Capsule().fill(Color.amber.opacity(0.14)))
                    }
                    Image(systemName: "chevron.right").font(.system(size: 11, weight: .bold)).foregroundStyle(Color.textFaint)
                }
            }
            .padding(11)
            .frame(maxWidth: .infinity, alignment: .leading)
            .card(radius: 13, fill: Color.surface2)
        }
        .buttonStyle(.plain)
    }

    private var disclosure: some View {
        Text("911 calls and police calls/reports are preliminary dispatch and incident data published by local agencies; they can be delayed, incomplete, corrected or unfounded, and an arrest or charge is not a conviction. Nearby scanner streams are live public-safety feeds from independent operators (not recordings of the specific 911 call). Record or download audio only where you are allowed to do so. In an emergency call 911.")
            .font(.system(size: 10.5, weight: .regular, design: .rounded))
            .foregroundStyle(Color.textFaint)
            .fixedSize(horizontal: false, vertical: true)
    }

    // MARK: Loading

    private func requestDeviceLocation() {
        waitingForLocation = true
        userLocation.requestLocation()
        let status = userLocation.authorizationStatus
        if status == .denied || status == .restricted {
            waitingForLocation = false
        } else if userLocation.authorizationStatus == .notDetermined {
            // Authorization prompt is showing; reading the stored status alone is not enough to know whether a request is possible.
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
                if waitingForLocation && (userLocation.authorizationStatus == .authorizedWhenInUse || userLocation.authorizationStatus == .authorizedAlways) && userLocation.location == nil {
                    userLocation.requestLocation()
                }
            }
        }
    }

    private func startNearest() async {
        var chosen = source
        var picked = ""
        if let ip = try? await RadioCatalog.ipLocation() {
            ipLocation = ip
            if let best = IncidentsService.nearest(toLat: ip.lat, lon: ip.lon) {
                chosen = best
                picked = "closest feed to your approximate IP location"
            }
        }
        // Device location may already have arrived while the IP lookup was running.
        if let loc = userLocation.location, let best = IncidentsService.nearest(toLat: loc.coordinate.latitude, lon: loc.coordinate.longitude) {
            chosen = best
            picked = String(format: "nearest live feed to your location (%.0f mi)", RadioCatalog.haversine(loc.coordinate.latitude, loc.coordinate.longitude, best.centerLat, best.centerLon))
        }
        if sourceID != chosen.id || incidents.isEmpty {
            sourceID = chosen.id
            await loadAsync(chosen, note: picked)
        }
    }

    private func switchSource(_ src: IncidentSource) {
        guard !loading else { return }
        sourceID = src.id
        incidents = []
        error = nil
        note = ""
        kindFilter = "All"
        category = "All"
        searchText = ""
        selected = nil
        Task { await loadAsync(src, centerOnSource: true) }
    }

    private func applyUserLocation(_ loc: CLLocation) async {
        let lat = loc.coordinate.latitude
        let lon = loc.coordinate.longitude
        guard let best = IncidentsService.nearest(toLat: lat, lon: lon) else { return }
        let dist = RadioCatalog.haversine(lat, lon, best.centerLat, best.centerLon)
        let accuracy = max(0, loc.horizontalAccuracy)
        let feedText = dist < 60 ? "nearest live feed: \(best.name)" : String(format: "nearest live feed: %@ (%.0f mi away)", best.name, dist)
        locationSummary = String(format: "Device location active (accuracy ±%.0f m) · %.4f, %.4f · ", accuracy, lat, lon) + feedText
        waitingForLocation = false
        // If a feed load is already in flight, let it finish first so the loaded incidents match the source ID.
        var waited = 0
        while loading && waited < 80 {
            try? await Task.sleep(nanoseconds: 100_000_000)
            waited += 1
        }
        if sourceID != best.id || incidents.isEmpty || error != nil {
            sourceID = best.id
            let noteText = String(format: "nearest to your location (%.0f mi)", dist)
            await loadAsync(best, note: noteText)
        } else {
            focusCamera(for: best, centerOnSource: false)
        }
    }

    private func focusCamera(for src: IncidentSource, centerOnSource: Bool) {
        let anchor: (lat: Double, lon: Double)?
        if centerOnSource {
            anchor = nil
        } else if let loc = userLocation.location {
            anchor = (loc.coordinate.latitude, loc.coordinate.longitude)
        } else if let ip = ipLocation {
            anchor = (ip.lat, ip.lon)
        } else {
            anchor = nil
        }
        guard let a = anchor else {
            camera = .region(MKCoordinateRegion(
                center: CLLocationCoordinate2D(latitude: src.centerLat, longitude: src.centerLon),
                span: MKCoordinateSpan(latitudeDelta: 0.42, longitudeDelta: 0.42)
            ))
            return
        }
        let dLat = abs(src.centerLat - a.lat)
        let dLon = abs(src.centerLon - a.lon)
        let spanLat = max(0.14, min(70, dLat * 1.8 + 0.14))
        let spanLon = max(0.14, min(70, dLon * 1.8 + 0.14))
        camera = .region(MKCoordinateRegion(
            center: CLLocationCoordinate2D(latitude: (a.lat + src.centerLat) / 2, longitude: (a.lon + src.centerLon) / 2),
            span: MKCoordinateSpan(latitudeDelta: spanLat, longitudeDelta: spanLon)
        ))
    }

    private func loadAsync(_ src: IncidentSource, note extraNote: String = "", centerOnSource: Bool = false) async {
        guard !loading else { return }
        loading = true
        error = nil
        note = ""
        loadingText = "Loading live \(src.kind) from \(src.agency)…"
        let res = await IncidentsService.fetch(src)
        if sourceID == src.id {
            incidents = res.incidents
            error = res.error
            selected = nil
            focusCamera(for: src, centerOnSource: centerOnSource)
            if !res.incidents.isEmpty {
                let parts = ["\(res.incidents.count) live record(s)", "updated \(shortClockNow())"]
                note = (parts + (extraNote.isEmpty ? [] : [extraNote])).joined(separator: " · ")
            }
        }
        loading = false
    }
}

// MARK: - Incident detail (pushed inside the Records navigation stack)

struct IncidentDetailView: View {
    let incident: Incident
    @EnvironmentObject private var store: SherlockStore
    @StateObject private var radio = RadioController()
    @State private var audio: [IncidentAudio] = []
    @State private var audioLoading = false
    @State private var audioError = ""
    @State private var audioLoaded = false
    @State private var recordingURL: String?
    @State private var clipMessage = ""
    @State private var localClips: [SavedDocument] = []
    @State private var previewTarget: URLBox?

    private let clipSeconds: TimeInterval = 20

    private var reportText: String { IncidentsService.reportText(incident) }

    var body: some View {
        ZStack {
            AppBackground()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    headerCard
                    detailsCard
                    audioCard
                    DocumentActions(title: "Save incident summary", text: reportText,
                                    filenameHint: "Incident \(incident.recordID.isEmpty ? incident.title : incident.recordID)")
                    AskAIButton(title: "Ask AI Lawyer about this incident") {
                        store.openAI(label: "Live incident — \(incident.title) · \(incident.city), \(incident.state)", context: reportText)
                    }
                    Text("This is preliminary public-safety data published by the agency. An arrest or charge is not a conviction — only a court decides guilt. Verify with the official agency or court record. Nearby streams are live public feeds from independent operators; clips you record are for your personal reference and must be used lawfully.")
                        .font(.system(size: 10.5, weight: .regular, design: .rounded))
                        .foregroundStyle(Color.textFaint)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, 18)
                .padding(.bottom, 28)
            }
        }
        .navigationTitle("Incident Details")
        .navigationBarTitleDisplayMode(.inline)
        .task { await loadAudio() }
        .onDisappear { radio.stop() }
        .sheet(item: $previewTarget) { box in
            QuickLookPreview(url: box.url).ignoresSafeArea()
        }
    }

    private var headerCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Text(incident.category.uppercased())
                    .font(.system(size: 9.5, weight: .heavy, design: .rounded))
                    .foregroundStyle(incidentColor(incident.category))
                    .padding(.horizontal, 7).padding(.vertical, 3)
                    .background(Capsule().fill(incidentColor(incident.category).opacity(0.16)))
                Text(incident.kind.uppercased())
                    .font(.system(size: 9.5, weight: .heavy, design: .rounded))
                    .foregroundStyle(Color(hex: 0xBFDBFE))
                    .padding(.horizontal, 7).padding(.vertical, 3)
                    .background(Capsule().fill(Color(hex: 0x60A5FA).opacity(0.16)))
                Spacer(minLength: 0)
            }
            Text(incident.title)
                .font(.system(size: 21, weight: .heavy, design: .rounded))
                .foregroundStyle(Color.textPrimary)
                .fixedSize(horizontal: false, vertical: true)
            Text("\(incident.sourceName) · \(incident.agency)")
                .font(.system(size: 12.5, weight: .semibold, design: .rounded))
                .foregroundStyle(Color(hex: 0x60A5FA))
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 6) {
                Image(systemName: "clock.fill").font(.system(size: 11)).foregroundStyle(Color.gold)
                Text(incident.dateText).font(.system(size: 12.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textSoft)
            }
            if !incident.address.isEmpty || !incident.city.isEmpty {
                HStack(alignment: .top, spacing: 6) {
                    Image(systemName: "mappin.and.ellipse").font(.system(size: 11)).foregroundStyle(Color.gold).padding(.top, 2)
                    VStack(alignment: .leading, spacing: 2) {
                        if !incident.address.isEmpty {
                            Text(incident.address).font(.system(size: 12.5, weight: .semibold, design: .rounded)).foregroundStyle(Color.textSoft).fixedSize(horizontal: false, vertical: true)
                        }
                        Text("[\(incident.city), \(incident.state)] · \(incident.coordinateText)")
                            .font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                    }
                }
            }
            if !incident.priority.isEmpty || !incident.status.isEmpty {
                HStack(spacing: 7) {
                    if !incident.priority.isEmpty {
                        Text("Priority \(incident.priority)")
                            .font(.system(size: 11, weight: .bold, design: .rounded)).foregroundStyle(Color.amber)
                            .padding(.horizontal, 8).padding(.vertical, 3).background(Capsule().fill(Color.amber.opacity(0.14)))
                    }
                    if !incident.status.isEmpty {
                        Text(incident.status)
                            .font(.system(size: 11, weight: .bold, design: .rounded)).foregroundStyle(Color.mint)
                            .lineLimit(2)
                            .padding(.horizontal, 8).padding(.vertical, 3).background(Capsule().fill(Color.mint.opacity(0.12)))
                    }
                }
            }
            if let url = URL(string: incident.webURL) {
                Link(destination: url) {
                    Label("Open official dataset / record page", systemImage: "arrow.up.right.square")
                        .font(.system(size: 12.5, weight: .bold, design: .rounded)).foregroundStyle(Color(hex: 0x60A5FA))
                }
            }
            Text("Data licence: \(incident.license)")
                .font(.system(size: 10.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textFaint)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }

    private var detailsCard: some View {
        VStack(alignment: .leading, spacing: 7) {
            Text("FULL RECORD DETAILS")
                .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0x60A5FA))
            if incident.fields.isEmpty {
                Text("No additional detail fields were published for this record.")
                    .font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
            } else {
                ForEach(Array(incident.fields.enumerated()), id: \.offset) { entry in
                    HStack(alignment: .top, spacing: 8) {
                        Text(entry.element.key)
                            .font(.system(size: 11.5, weight: .medium, design: .rounded))
                            .foregroundStyle(Color.textMuted)
                            .frame(width: 124, alignment: .leading)
                        Text(entry.element.value)
                            .font(.system(size: 12.5, weight: .semibold, design: .rounded))
                            .foregroundStyle(Color.textPrimary)
                            .fixedSize(horizontal: false, vertical: true)
                            .textSelection(.enabled)
                    }
                    if entry.offset < incident.fields.count - 1 {
                        Rectangle().fill(Color.stroke.opacity(0.6)).frame(height: 1)
                    }
                }
            }
            Text("Record ID: \(incident.recordID.isEmpty ? "not listed" : incident.recordID)")
                .font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textFaint)
        }
        .padding(13)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 14, fill: Color.surface2)
    }

    private var audioCard: some View {
        VStack(alignment: .leading, spacing: 9) {
            Text("SCANNER AUDIO NEARBY")
                .font(.system(size: 10, weight: .heavy, design: .rounded)).tracking(1.2).foregroundStyle(Color(hex: 0xB49BF5))
            Text("Nearby live public-safety scanner streams, so you can listen while following this incident. These are live feeds near the location — not a recording of this specific 911 call. Save a 20-second clip to turn the live stream into a downloadable audio file.")
                .font(.system(size: 11.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                .fixedSize(horizontal: false, vertical: true)
            if audioLoading {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small).tint(Color.gold)
                    Text("Finding nearby live scanner streams…").font(.system(size: 12.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                }
            }
            if !audioError.isEmpty {
                Text(audioError).font(.system(size: 11, weight: .medium, design: .rounded)).foregroundStyle(Color.textFaint).fixedSize(horizontal: false, vertical: true)
            }
            if !audioLoading && audio.isEmpty && audioError.isEmpty {
                Text("No public-safety scanner streams were returned right now. You can browse all live streams in the Radio tab.")
                    .font(.system(size: 12, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(audio) { item in
                audioRow(item)
            }
            if !clipMessage.isEmpty {
                Text(clipMessage)
                    .font(.system(size: 11.5, weight: .semibold, design: .rounded))
                    .foregroundStyle(clipMessage.hasPrefix("Saved") ? Color.mint : (clipMessage.hasPrefix("Clip failed") ? Color(hex: 0xFCA5A5) : Color.gold))
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !localClips.isEmpty {
                Text("RECORDED CLIPS (SAVED ON THIS DEVICE)")
                    .font(.system(size: 9.5, weight: .heavy, design: .rounded)).tracking(1.1).foregroundStyle(Color.textMuted)
                    .padding(.top, 2)
                ForEach(localClips) { doc in
                    HStack(spacing: 8) {
                        Image(systemName: "waveform").font(.system(size: 13, weight: .bold)).foregroundStyle(Color.lilac)
                            .frame(width: 30, height: 30).background(Circle().fill(Color.lilac.opacity(0.14)))
                        VStack(alignment: .leading, spacing: 1) {
                            Text(doc.name).font(.system(size: 12, weight: .bold, design: .rounded)).foregroundStyle(Color.textPrimary).lineLimit(2)
                            Text("\(doc.kind) · \(doc.sizeText)").font(.system(size: 10.5, weight: .medium, design: .rounded)).foregroundStyle(Color.textMuted)
                        }
                        Spacer(minLength: 4)
                        Button { previewTarget = URLBox(url: doc.url) } label: {
                            Image(systemName: "play.circle.fill").font(.system(size: 22)).foregroundStyle(Color.gold)
                        }.buttonStyle(.plain).accessibilityLabel("Preview \(doc.name)")
                        ShareLink(item: doc.url) {
                            Image(systemName: "square.and.arrow.up").font(.system(size: 13, weight: .bold)).foregroundStyle(Color.textSoft)
                                .frame(width: 32, height: 32).background(Circle().fill(Color.surface3))
                        }.accessibilityLabel("Share \(doc.name)")
                    }
                    .padding(9).frame(maxWidth: .infinity, alignment: .leading).card(radius: 11, fill: Color.inkDeep)
                }
            }
            Text("Live scanner audio is provided by independent public streams and Radio Browser. Streams can go offline or switch content; respect the operator's terms and local laws when recording or sharing.")
                .font(.system(size: 10.5, weight: .regular, design: .rounded)).foregroundStyle(Color.textFaint)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 16)
    }

    private func audioRow(_ item: IncidentAudio) -> some View {
        let station = item.station
        let playing = radio.isPlaying(station)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top, spacing: 9) {
                Button {
                    radio.toggle(station)
                } label: {
                    Image(systemName: playing ? "stop.fill" : "play.fill")
                        .font(.system(size: 12, weight: .heavy))
                        .foregroundStyle(Color.inkOnGold)
                        .frame(width: 34, height: 34)
                        .background(Circle().fill(Color.gold))
                }
                .buttonStyle(.plain)
                .accessibilityLabel(playing ? "Stop \(item.name)" : "Play \(item.name)")
                VStack(alignment: .leading, spacing: 2) {
                    Text(item.name)
                        .font(.system(size: 13, weight: .bold, design: .rounded))
                        .foregroundStyle(Color.textPrimary)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                    Text("\(item.location) · \(item.source)")
                        .font(.system(size: 11, weight: .medium, design: .rounded))
                        .foregroundStyle(Color.textMuted)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                    if playing && radio.isLive {
                        Text("● LIVE — audio playing")
                            .font(.system(size: 10.5, weight: .heavy, design: .rounded))
                            .foregroundStyle(Color(hex: 0xF87171))
                    }
                }
                Spacer(minLength: 4)
                if recordingURL == item.url {
                    HStack(spacing: 4) {
                        ProgressView().controlSize(.small).tint(Color.gold)
                        Text("Recording").font(.system(size: 10.5, weight: .bold, design: .rounded)).foregroundStyle(Color.gold)
                    }
                    .frame(height: 32)
                } else {
                    Button {
                        recordClip(item)
                    } label: {
                        Label("Save clip", systemImage: "arrow.down.circle")
                            .font(.system(size: 11, weight: .bold, design: .rounded))
                            .foregroundStyle(recordingURL == nil ? Color.gold : Color.textFaint)
                            .padding(.horizontal, 8)
                            .frame(height: 32)
                            .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(Color.gold.opacity(recordingURL == nil ? 0.12 : 0.04)))
                            .overlay(RoundedRectangle(cornerRadius: 9, style: .continuous).stroke(Color.gold.opacity(recordingURL == nil ? 0.4 : 0.15), lineWidth: 1))
                    }
                    .buttonStyle(.plain)
                    .disabled(recordingURL != nil)
                    .accessibilityLabel("Record a 20 second clip from \(item.name)")
                }
            }
            if playing && !radio.statusText.isEmpty {
                Text(radio.statusText)
                    .font(.system(size: 11, weight: .medium, design: .rounded))
                    .foregroundStyle(Color.textMuted)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .card(radius: 12, fill: Color.surface2)
    }

    // MARK: Actions

    private func loadAudio() async {
        guard !audioLoaded else { return }
        audioLoaded = true
        audioLoading = true
        audioError = ""
        let res = await IncidentsService.nearbyAudio(lat: incident.lat, lon: incident.lon, state: incident.state, city: incident.city)
        audio = res.audio
        audioError = res.error
        audioLoading = false
    }

    private func recordClip(_ item: IncidentAudio) {
        guard recordingURL == nil else { return }
        recordingURL = item.url
        clipMessage = "Recording \(Int(clipSeconds)) seconds of live audio from \(item.name)…"
        let itemURL = item.url
        let itemName = item.name
        Task { @MainActor in
            do {
                let data = try await IncidentsService.recordClip(urlString: itemURL, seconds: clipSeconds)
                let ext = IncidentsService.audioExtension(for: itemURL)
                let filename = DocumentStore.sanitize("Scanner clip - \(itemName) - \(DocumentStore.dateStamp()).\(ext)")
                if let url = DocumentStore.shared.save(data: data, filename: filename) {
                    let doc = SavedDocument(url: url)
                    localClips.insert(doc, at: 0)
                    clipMessage = "Saved \(doc.name) (\(doc.sizeText)) in Saved Documents."
                } else {
                    clipMessage = "Clip failed: could not write the audio file to Saved Documents."
                }
            } catch {
                clipMessage = "Clip failed: \(error.localizedDescription)"
            }
            recordingURL = nil
        }
    }
}
