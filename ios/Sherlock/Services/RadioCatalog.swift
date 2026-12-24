import AVFoundation
import Combine
import Foundation

// MARK: - Model

struct RadioStation: Identifiable, Hashable, Codable {
    var id: String
    var name: String
    var category: String
    var city: String
    var state: String
    var country: String
    var lat: Double?
    var lon: Double?
    var url: String
    var homepage: String
    var source: String
    var tags: String
    var location: String?
    var custom: Bool?
    var distanceMiles: Double?

    var key: String { url.trimmingCharacters(in: .whitespacesAndNewlines).lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "/")) }
    var displayLocation: String {
        if let location, !location.isEmpty { return location }
        return RadioCatalog.stationLocation(self)
    }
    var distanceText: String {
        guard let d = distanceMiles else { return "" }
        if d < 0.2 { return String(format: "%.0f ft away", d * 5280) }
        if d < 1000 { return String(format: "%.1f mi away", d) }
        return String(format: "%.0f mi away", d)
    }
}

struct RadioLocation: Equatable {
    var label: String
    var city: String
    var state: String
    var country: String
    var lat: Double
    var lon: Double
    var source: String
}

/// A user-created list of local scanner channels for one city/ZIP/address.
struct LocalChannelGroup: Identifiable, Codable, Hashable {
    var id: String
    var label: String
    var city: String
    var state: String
    var lat: Double
    var lon: Double
    var stations: [RadioStation]
}

// MARK: - Catalog

/// Sendable projection of one Radio Browser station (safe to return from task-group child tasks).
private struct RBStation: Sendable {
    let name: String
    let tags: String
    let url: String
    let uuid: String
    let state: String
    let country: String
    let lat: Double?
    let lon: Double?
    let homepage: String

    init?(_ obj: [String: Any]) {
        let name = AppHTTP.collapse((obj["name"] as? String) ?? "")
        let url = AppHTTP.collapse((obj["url_resolved"] as? String) ?? (obj["url"] as? String) ?? "")
        guard !name.isEmpty, url.hasPrefix("http://") || url.hasPrefix("https://") else { return nil }
        func optDouble(_ v: Any?) -> Double? {
            if let n = v as? NSNumber { return n.doubleValue }
            if let s = v as? String, !s.isEmpty, s != "null" { return Double(s) }
            return nil
        }
        self.name = name
        self.tags = AppHTTP.collapse((obj["tags"] as? String) ?? "")
        self.url = url
        self.uuid = (obj["stationuuid"] as? String) ?? url
        self.state = AppHTTP.collapse((obj["state"] as? String) ?? "")
        self.country = (obj["countrycode"] as? String) ?? ""
        self.lat = optDouble(obj["geo_lat"]).flatMap { (-90...90).contains($0) ? $0 : nil }
        self.lon = optDouble(obj["geo_long"]).flatMap { (-180...180).contains($0) ? $0 : nil }
        self.homepage = (obj["homepage"] as? String) ?? ""
    }
}

enum RadioCatalog {
    static let categories = ["All", "Police", "Fire", "EMS", "Multi-agency", "Scanner"]

    static let curated: [RadioStation] = [
        RadioStation(id: "trunkrelay-flagler", name: "Flagler County Fire & EMS (P25)", category: "Fire & EMS", city: "Palm Coast", state: "FL", country: "US", lat: 29.47, lon: -81.25, url: "https://trunkrelay.org/stream/flagler-county-fl.mp3", homepage: "https://trunkrelay.org/county/flagler-county-fl", source: "TrunkRelay.org", tags: "fire, ems, p25, public safety, scanner, flagler county, florida, dispatch"),
        RadioStation(id: "trunkrelay-fl-fire-ems", name: "Florida Fire & EMS P25 Dispatch", category: "Fire & EMS", city: "Florida", state: "FL", country: "US", lat: 29.58, lon: -81.21, url: "https://trunkrelay.org/stream/florida-fire-ems.mp3", homepage: "https://trunkrelay.org/", source: "TrunkRelay.org", tags: "fire, ems, p25, public safety, scanner, florida, dispatch"),
        RadioStation(id: "trunkrelay-volusia", name: "Volusia County Fire Rescue (VHF)", category: "Fire", city: "Daytona Beach", state: "FL", country: "US", lat: 29.21, lon: -81.02, url: "https://trunkrelay.org/stream/volusia-county-fl.mp3", homepage: "https://trunkrelay.org/county/volusia-county-fl", source: "TrunkRelay.org", tags: "fire, rescue, vhf, public safety, scanner, volusia county, florida"),
        RadioStation(id: "trunkrelay-stjohns", name: "St. Johns County Fire Rescue (P25)", category: "Fire & EMS", city: "St. Augustine", state: "FL", country: "US", lat: 29.89, lon: -81.31, url: "https://trunkrelay.org/stream/st-johns-county-fl.mp3", homepage: "https://trunkrelay.org/county/st-johns-county-fl", source: "TrunkRelay.org", tags: "fire, ems, p25, public safety, scanner, st johns county, florida"),
        RadioStation(id: "bay-county-scanner", name: "Bay County Scanner LIVE (Police / Fire / EMS)", category: "Multi-agency", city: "Panama City", state: "FL", country: "US", lat: 30.1588, lon: -85.6602, url: "http://feeds.baycountyscanner.org:8010/scanner.mp3", homepage: "http://feeds.baycountyscanner.org:8010/", source: "Bay County Scanner", tags: "police, fire, ems, scanner, public safety, bay county, florida, dispatch"),
        RadioStation(id: "travis-county-le", name: "Travis County Law Enforcement (Austin)", category: "Police", city: "Austin", state: "TX", country: "US", lat: 30.2672, lon: -97.7431, url: "http://audio1.radioreference.com/907330774", homepage: "https://www.radioreference.com/", source: "RadioReference public stream", tags: "police, law enforcement, sheriff, travis county, austin, texas, scanner"),
        RadioStation(id: "perth-fire-rescue", name: "Perth Fire and Rescue Service Command", category: "Fire", city: "Perth", state: "WA", country: "AU", lat: -31.9523, lon: 115.8613, url: "https://stream.warsug.info/WARSUG", homepage: "https://stream.warsug.info/", source: "WARSUG", tags: "fire, rescue, fire scanner, perth, western australia, emergency"),
        RadioStation(id: "somafm-sf-police", name: "SomaFM SF Police Scanner", category: "Police", city: "San Francisco", state: "CA", country: "US", lat: 37.7749, lon: -122.4194, url: "https://ice2.somafm.com/scanner-128-mp3", homepage: "https://somafm.com/scanner/", source: "SomaFM", tags: "police scanner, san francisco, public safety, scanner, california"),
        RadioStation(id: "somafm-sf-1033", name: "SomaFM SF 10-33 (fire scanner mix)", category: "Fire", city: "San Francisco", state: "CA", country: "US", lat: 37.7749, lon: -122.4194, url: "https://ice2.somafm.com/sf1033-128-mp3", homepage: "https://somafm.com/sf1033/", source: "SomaFM", tags: "fire scanner, fire, san francisco, public safety, scanner, california"),
    ]

    private static let positive = ["scanner", "police", "sheriff", "fire & ems", "fire and ems", "fire/ems", "fire-ems", "fire rescue", "fire dispatch", "fire dept", "fire department", "ems dispatch", "dispatch", "public safety", "law enforcement", "emergency services", "fire scanner", "police scanner", "p25", "fire-em", "fire ems"]
    private static let negative = ["gospel", "worship", "sermon", "church", "dance", "techno", "house music", "rock", "k-pop", "sports", "sport talk", "gaming", "old time radio", "old-time radio", "crime incorporated", "exclusively", "anthems", "bbc radio", "radio mitology", "fire vibes", "shouting fire", "wildfire radio", "fireside", "firenze", "the police", "police band", "sting", "reggae", "jazz", "classical", "country music", "top 40", "hits", "news talk", "talk radio", "christian", "bhajan", "quran", "bible"]

    static func stationLocation(_ st: RadioStation) -> String {
        var bits: [String] = []
        if !st.city.isEmpty { bits.append(st.city) }
        if !st.state.isEmpty { bits.append(st.state) }
        var text = bits.joined(separator: ", ")
        if !st.country.isEmpty && !["US", "USA"].contains(st.country.uppercased()) && !text.contains(st.country) {
            text = text.isEmpty ? st.country : text + ", " + st.country
        }
        return text.isEmpty ? "Location not listed" : text
    }

    static func classifyCategory(name: String, tags: String) -> String {
        let text = (name + " " + tags).lowercased()
        let fire = text.contains("fire")
        let ems = ["ems", "ambulance", "medical", "rescue"].contains(where: { text.contains($0) })
        let police = ["police", "sheriff", "law enforcement", "trooper", "highway patrol"].contains(where: { text.contains($0) })
        if fire && ems { return "Fire & EMS" }
        if fire { return "Fire" }
        if ems { return "EMS" }
        if police { return "Police" }
        if text.contains("multi") { return "Multi-agency" }
        return "Scanner"
    }

    static func looksPublicSafety(name: String, tags: String) -> Bool {
        let text = (name + " " + tags).lowercased()
        if negative.contains(where: { text.contains($0) }) {
            if !text.contains("scanner") && !text.contains("dispatch") { return false }
            if ["gospel", "worship", "church", "sermon", "dance", "techno", "sports", "k-pop", "firenze"].contains(where: { text.contains($0) }) { return false }
        }
        return positive.contains(where: { text.contains($0) })
    }

    static func haversine(_ lat1: Double, _ lon1: Double, _ lat2: Double, _ lon2: Double) -> Double {
        let r = 3958.7613
        let p1 = lat1 * .pi / 180, p2 = lat2 * .pi / 180
        let dp = (lat2 - lat1) * .pi / 180, dl = (lon2 - lon1) * .pi / 180
        let a = sin(dp / 2) * sin(dp / 2) + cos(p1) * cos(p2) * sin(dl / 2) * sin(dl / 2)
        return 2 * r * asin(min(1, sqrt(a)))
    }

    // MARK: location

    static func ipLocation() async throws -> RadioLocation {
        let (status, data) = try await AppHTTP.get("https://ipwho.is/", timeout: 10)
        guard status == 200 else { throw URLError(.badServerResponse) }
        let obj = AppHTTP.json(data)
        guard (obj["success"] as? Bool ?? true), let lat = (obj["latitude"] as? NSNumber)?.doubleValue, let lon = (obj["longitude"] as? NSNumber)?.doubleValue else {
            throw NSError(domain: "Radio", code: 1, userInfo: [NSLocalizedDescriptionKey: "IP geolocation did not return a location"])
        }
        let city = (obj["city"] as? String) ?? ""
        let region = (obj["region"] as? String) ?? ""
        let cc = (obj["country_code"] as? String) ?? ""
        let label = [city, region].filter { !$0.isEmpty }.joined(separator: ", ") + (cc.isEmpty ? "" : (cc == "US" ? ", USA" : ", \(cc)"))
        return RadioLocation(label: label, city: city, state: region, country: cc, lat: lat, lon: lon, source: "Approximate location from your public IP (ipwho.is)")
    }

    static func geocodeLocation(_ raw: String) async throws -> RadioLocation {
        let text = AppHTTP.collapse(raw)
        guard !text.isEmpty else { throw NSError(domain: "Radio", code: 2, userInfo: [NSLocalizedDescriptionKey: "Enter a city, ZIP code or address."]) }
        let (status, data) = try await AppHTTP.get("https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates",
                                                    query: [URLQueryItem(name: "SingleLine", value: text), URLQueryItem(name: "f", value: "json"), URLQueryItem(name: "maxLocations", value: "1"),
                                                           URLQueryItem(name: "outFields", value: "City,RegionAbbr,CountryCode,Match_addr")], timeout: 15)
        guard status == 200, let cand = (AppHTTP.json(data)["candidates"] as? [[String: Any]])?.first,
              let loc = cand["location"] as? [String: Any],
              let x = (loc["x"] as? NSNumber)?.doubleValue, let y = (loc["y"] as? NSNumber)?.doubleValue else {
            throw NSError(domain: "Radio", code: 3, userInfo: [NSLocalizedDescriptionKey: "Could not find “\(text)”. Try “City, ST” or a ZIP code."])
        }
        let attrs = cand["attributes"] as? [String: Any] ?? [:]
        let addr = (cand["address"] as? String) ?? text
        let city = (attrs["City"] as? String) ?? addr.split(separator: ",").first.map(String.init) ?? text
        return RadioLocation(label: addr, city: AppHTTP.collapse(city), state: (attrs["RegionAbbr"] as? String) ?? "", country: (attrs["CountryCode"] as? String) ?? "",
                             lat: y, lon: x, source: "Location geocoded via ArcGIS World Geocoder")
    }

    // MARK: Radio Browser (open-source community directory)

    private static var rbCache: (at: Date, stations: [RadioStation]) = (.distantPast, [])
    private static let rbQueries: [[String: String]] = [
        ["tag": "scanner"], ["tag": "police"], ["tag": "dispatch"], ["tag": "public safety"], ["tag": "ems"],
        ["name": "scanner"], ["name": "police"], ["name": "dispatch"], ["name": "fire rescue"], ["name": "sheriff"], ["name": "fire ems"],
    ]

    private static func fetchRBQuery(_ params: [String: String]) async -> [[String: Any]] {
        for base in ["https://de1.api.radio-browser.info", "https://fi1.api.radio-browser.info"] {
            var comps = URLComponents(string: base + "/json/stations/search")
            var q = params.map { URLQueryItem(name: $0.key, value: $0.value) }
            q += [URLQueryItem(name: "limit", value: "40"), URLQueryItem(name: "hidebroken", value: "true"),
                  URLQueryItem(name: "order", value: "clickcount"), URLQueryItem(name: "reverse", value: "true")]
            comps?.queryItems = q
            guard let url = comps?.url else { continue }
            var req = URLRequest(url: url)
            req.timeoutInterval = 15
            req.setValue(AppHTTP.userAgent, forHTTPHeaderField: "User-Agent")
            if let (data, resp) = try? await URLSession.shared.data(for: req), (resp as? HTTPURLResponse)?.statusCode == 200,
               let arr = try? JSONSerialization.jsonObject(with: data) as? [[String: Any]] {
                return arr
            }
        }
        return []
    }

    static func radioBrowserStations(force: Bool = false) async -> (stations: [RadioStation], error: String) {
        if !force, !rbCache.stations.isEmpty, Date().timeIntervalSince(rbCache.at) < 600 {
            return (rbCache.stations, "")
        }
        var raw: [RBStation] = []
        await withTaskGroup(of: [RBStation].self) { group in
            for q in rbQueries {
                group.addTask {
                    let rows = await fetchRBQuery(q)
                    return rows.compactMap { RBStation($0) }
                }
            }
            for await rows in group { raw.append(contentsOf: rows) }
        }
        var seen = Set<String>()
        var out: [RadioStation] = []
        for obj in raw where looksPublicSafety(name: obj.name, tags: obj.tags) {
            let st = RadioStation(id: "rb-" + obj.uuid, name: String(obj.name.prefix(110)),
                                  category: classifyCategory(name: obj.name, tags: obj.tags), city: "", state: obj.state,
                                  country: obj.country, lat: obj.lat, lon: obj.lon, url: obj.url,
                                  homepage: obj.homepage, source: "Radio Browser", tags: String(obj.tags.prefix(160)))
            let key = st.key
            if seen.contains(key) { continue }
            seen.insert(key)
            out.append(st)
        }
        if out.isEmpty {
            if !rbCache.stations.isEmpty { return (rbCache.stations, "Radio Browser did not answer — showing the last directory results.") }
            return ([], "Radio Browser returned no scanner stations right now.")
        }
        out.sort { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
        rbCache = (Date(), out)
        return (out, "")
    }

    // MARK: combined list

    static func allStations(near: RadioLocation?, query: String, category: String, includeDirectory: Bool = true) -> (stations: [RadioStation], warning: String) {
        return ([], "")
    }

    static func combined(near: RadioLocation?, query: String, category: String, directory: [RadioStation]) -> [RadioStation] {
        var stations: [RadioStation] = []
        var seen = Set<String>()
        func add(_ st: RadioStation) {
            let k = st.key
            if !k.isEmpty, !seen.contains(k) {
                seen.insert(k)
                stations.append(st)
            }
        }
        curated.forEach(add)
        directory.forEach(add)
        loadCustom().forEach(add)
        let q = AppHTTP.collapse(query).lowercased()
        var out: [RadioStation] = []
        for var st in stations {
            if category != "All" {
                if category == "Fire & EMS" {
                    if !["Fire & EMS", "Fire"].contains(st.category) { continue }
                } else if category == "Fire" {
                    if !["Fire", "Fire & EMS"].contains(st.category) { continue }
                } else if st.category != category {
                    continue
                }
            }
            if !q.isEmpty {
                let hay = [st.name, st.city, st.state, st.country, st.tags, st.category, st.source, st.displayLocation].joined(separator: " ").lowercased()
                if !q.split(separator: " ").allSatisfy({ hay.contains($0) }) { continue }
            }
            st.location = st.displayLocation
            if let near, let lat = st.lat, let lon = st.lon {
                st.distanceMiles = haversine(near.lat, near.lon, lat, lon)
            } else {
                st.distanceMiles = nil
            }
            out.append(st)
        }
        if near != nil {
            out.sort { a, b in
                switch (a.distanceMiles, b.distanceMiles) {
                case let (x?, y?): return x < y
                case (_?, nil): return true
                case (nil, _?): return false
                default: return a.name.localizedCaseInsensitiveCompare(b.name) == .orderedAscending
                }
            }
        } else {
            out.sort { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
        }
        return out
    }

    // MARK: favorites + custom stations (UserDefaults)

    private static let favKey = "sherlock.radio.favorites"
    private static let customKey = "sherlock.radio.custom"

    static func loadFavorites() -> [RadioStation] {
        guard let data = UserDefaults.standard.data(forKey: favKey), let list = try? JSONDecoder().decode([RadioStation].self, from: data) else { return [] }
        return list
    }

    static func loadCustom() -> [RadioStation] {
        guard let data = UserDefaults.standard.data(forKey: customKey), let list = try? JSONDecoder().decode([RadioStation].self, from: data) else { return [] }
        return list.map { var s = $0; s.custom = true; return s }
    }

    private static func saveFavorites(_ list: [RadioStation]) {
        if let data = try? JSONEncoder().encode(Array(list.prefix(200))) { UserDefaults.standard.set(data, forKey: favKey) }
    }

    private static func saveCustom(_ list: [RadioStation]) {
        if let data = try? JSONEncoder().encode(Array(list.prefix(80))) { UserDefaults.standard.set(data, forKey: customKey) }
    }

    static func isFavorite(_ st: RadioStation) -> Bool {
        loadFavorites().contains { $0.key == st.key }
    }

    /// Toggle favorite; returns true when the station is now a favorite.
    @discardableResult
    static func toggleFavorite(_ st: RadioStation) -> Bool {
        var favs = loadFavorites()
        if favs.contains(where: { $0.key == st.key }) {
            favs.removeAll { $0.key == st.key }
            saveFavorites(favs)
            return false
        }
        favs.insert(st, at: 0)
        saveFavorites(favs)
        return true
    }

    static func addCustom(name: String, url: String, category: String, location: String) -> (station: RadioStation?, error: String) {
        let n = AppHTTP.collapse(name)
        var u = AppHTTP.collapse(url)
        guard !n.isEmpty else { return (nil, "Give the station a name.") }
        if !u.lowercased().hasPrefix("http://") && !u.lowercased().hasPrefix("https://") { u = "https://" + u }
        guard let comps = URLComponents(string: u), let host = comps.host, !host.isEmpty else {
            return (nil, "Enter a full stream URL starting with http:// or https://")
        }
        let key = u.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        if (curated + loadCustom()).contains(where: { $0.key == key }) {
            return (nil, "That stream URL is already in the catalog.")
        }
        let loc = AppHTTP.collapse(location)
        var city = "", state = ""
        if loc.contains(",") {
            let parts = loc.split(separator: ",", maxSplits: 1).map { $0.trimmingCharacters(in: .whitespaces) }
            city = parts.first ?? ""
            state = parts.count > 1 ? parts[1] : ""
        } else {
            city = loc
        }
        let cat = ["Police", "Fire", "EMS", "Fire & EMS", "Multi-agency", "Scanner"].contains(category) ? category : "Scanner"
        let st = RadioStation(id: "custom-" + String(UUID().uuidString.prefix(8)), name: String(n.prefix(110)), category: cat, city: city, state: state, country: "",
                              lat: nil, lon: nil, url: u, homepage: "", source: "Added by you", tags: "custom, user added", location: loc.isEmpty ? nil : loc, custom: true)
        var custom = loadCustom()
        custom.insert(st, at: 0)
        saveCustom(custom)
        if !isFavorite(st) { _ = toggleFavorite(st) }
        return (st, "")
    }

    static func removeCustom(_ st: RadioStation) {
        saveCustom(loadCustom().filter { $0.key != st.key })
        saveFavorites(loadFavorites().filter { $0.key != st.key })
    }

    // MARK: local channels by location

    private static let localChannelsKey = "sherlock.radio.localChannels"

    /// Two-letter state code from either "NC" or "North Carolina".
    static func stateCode(_ raw: String) -> String {
        let t = AppHTTP.collapse(raw)
        if t.count == 2 { return t.uppercased() }
        if let match = USStates.all.first(where: { $0.name.caseInsensitiveCompare(t) == .orderedSame }) { return match.code }
        return t
    }

    static func localChannelLabel(_ loc: RadioLocation) -> String {
        let city = AppHTTP.collapse(loc.city)
        let state = stateCode(loc.state)
        if !city.isEmpty { return state.isEmpty ? city : "\(city), \(state)" }
        let label = AppHTTP.collapse(loc.label)
        return label.isEmpty ? String(format: "%.3f, %.3f", loc.lat, loc.lon) : label
    }

    static func localChannelID(_ loc: RadioLocation) -> String {
        "\(AppHTTP.collapse(loc.city).lowercased())|\(stateCode(loc.state).lowercased())|\(String(format: "%.3f", loc.lat))|\(String(format: "%.3f", loc.lon))"
    }

    static func loadLocalGroups() -> [LocalChannelGroup] {
        guard let data = UserDefaults.standard.data(forKey: localChannelsKey),
              let list = try? JSONDecoder().decode([LocalChannelGroup].self, from: data) else { return [] }
        return list
    }

    private static func saveLocalGroups(_ list: [LocalChannelGroup]) {
        if let data = try? JSONEncoder().encode(Array(list.prefix(30))) {
            UserDefaults.standard.set(data, forKey: localChannelsKey)
        }
    }

    /// Adds a channel to the saved local list for a location. Returns false when that stream is already saved there.
    @discardableResult
    static func addLocalStation(_ raw: RadioStation, to loc: RadioLocation) -> Bool {
        var st = raw
        st.location = localChannelLabel(loc)
        st.distanceMiles = nil
        var groups = loadLocalGroups()
        let gid = localChannelID(loc)
        if let i = groups.firstIndex(where: { $0.id == gid }) {
            if groups[i].stations.contains(where: { $0.key == st.key }) { return false }
            groups[i].stations.append(st)
        } else {
            let group = LocalChannelGroup(id: gid, label: localChannelLabel(loc), city: loc.city, state: loc.state,
                                          lat: loc.lat, lon: loc.lon, stations: [st])
            groups.insert(group, at: 0)
        }
        saveLocalGroups(groups)
        return true
    }

    static func removeLocalStation(_ st: RadioStation, groupID: String) {
        var groups = loadLocalGroups()
        guard let i = groups.firstIndex(where: { $0.id == groupID }) else { return }
        groups[i].stations.removeAll { $0.key == st.key }
        if groups[i].stations.isEmpty { groups.remove(at: i) }
        saveLocalGroups(groups)
    }

    static func removeLocalGroup(_ id: String) {
        saveLocalGroups(loadLocalGroups().filter { $0.id != id })
    }

    /// Public-safety streams near a location: within ~160 miles, then matching state/city, then nearest available.
    static func localChannels(near loc: RadioLocation, directory: [RadioStation]) -> (stations: [RadioStation], note: String) {
        let all = combined(near: loc, query: "", category: "All", directory: directory)
            .filter { !$0.url.lowercased().contains(".m3u8") }
        var local: [RadioStation] = []
        var seen = Set<String>()
        func add(_ st: RadioStation) {
            if !seen.contains(st.key) { seen.insert(st.key); local.append(st) }
        }
        for st in all where (st.distanceMiles ?? 99999) <= 160 { add(st) }
        if local.count < 3 {
            let abbr = stateCode(loc.state).lowercased()
            let fullState = USStates.name(abbr).lowercased()
            for st in all {
                if local.count >= 16 { break }
                let s = st.state.lowercased()
                let sameState = !s.isEmpty && ((!fullState.isEmpty && (s == fullState || s.contains(fullState) || fullState.contains(s))) || (!abbr.isEmpty && stateCode(st.state).lowercased() == abbr))
                let sameCity = !loc.city.isEmpty && (st.city.lowercased() == loc.city.lowercased() || st.displayLocation.lowercased().contains(loc.city.lowercased()))
                if sameState || sameCity { add(st) }
            }
        }
        if local.isEmpty {
            let nearest = all.filter { $0.distanceMiles != nil }.sorted { ($0.distanceMiles ?? 0) < ($1.distanceMiles ?? 0) }
            if nearest.isEmpty {
                return ([], "No public-safety streams with a matching state, city or coordinates were returned by the directory right now. Try a nearby larger city, or add your own channel below.")
            }
            return (Array(nearest.prefix(5)), "No public-safety streams were listed within 160 miles or in the same state/city — showing the nearest available streams instead.")
        }
        local.sort { a, b in
            switch (a.distanceMiles, b.distanceMiles) {
            case let (x?, y?): return x < y
            case (_?, nil): return true
            case (nil, _?): return false
            default: return a.name.localizedCaseInsensitiveCompare(b.name) == .orderedAscending
            }
        }
        return (Array(local.prefix(25)), "")
    }
}

// MARK: - Playback controller (AVPlayer)

@MainActor
final class RadioController: ObservableObject {
    @Published private(set) var playingKey: String?
    @Published private(set) var statusText: String = "Pick a station and press Play."
    @Published private(set) var isLive: Bool = false
    private var player: AVPlayer?
    private var cancellables: Set<AnyCancellable> = []
    private var currentStation: RadioStation?

    func isPlaying(_ st: RadioStation) -> Bool { playingKey == st.key }

    func play(_ st: RadioStation) {
        stopInternal()
        guard let url = URL(string: st.url) else {
            statusText = "That stream URL is not valid."
            return
        }
        currentStation = st
        playingKey = st.key
        isLive = false
        statusText = "Connecting to \(st.name)…"
        let item = AVPlayerItem(url: url)
        let av = AVPlayer(playerItem: item)
        av.automaticallyWaitsToMinimizeStalling = true
        player = av
        item.publisher(for: \.status)
            .receive(on: DispatchQueue.main)
            .sink { [weak self] status in
                Task { @MainActor in
                    guard let self else { return }
                    switch status {
                    case .readyToPlay:
                        self.isLive = true
                        self.statusText = "LIVE — now playing \(st.name) (\(st.source))"
                    case .failed:
                        let msg = item.error?.localizedDescription ?? "stream unavailable"
                        self.statusText = "Couldn't play \(st.name): \(msg). The stream may be offline or full — try another station."
                        self.isLive = false
                        self.playingKey = nil
                    default:
                        break
                    }
                }
            }
            .store(in: &cancellables)
        av.play()
    }

    func toggle(_ st: RadioStation) {
        if playingKey == st.key {
            stop()
        } else {
            play(st)
        }
    }

    func stop() {
        stopInternal()
        statusText = "Stopped."
    }

    private func stopInternal() {
        player?.pause()
        player = nil
        cancellables.removeAll()
        playingKey = nil
        isLive = false
        currentStation = nil
    }
}
