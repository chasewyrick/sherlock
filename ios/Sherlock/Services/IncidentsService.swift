import Foundation

// MARK: - Live police reports, 911 calls & scanner audio

struct IncidentSource: Identifiable, Hashable {
    let id: String
    let name: String
    let agency: String
    let city: String
    let state: String
    let centerLat: Double
    let centerLon: Double
    let domain: String
    let dataset: String
    /// "911 calls", "Police calls" or "Police reports"
    let kind: String
    let timeField: String
    let license: String

    var datasetURL: String { "https://\(domain)/resource/\(dataset).json" }
    var webURL: String { "https://\(domain)/d/\(dataset)" }
    var subtitle: String { "\(city), \(state) · \(kind)" }
}

struct Incident: Identifiable, Hashable {
    let id: String
    let sourceID: String
    let sourceName: String
    let agency: String
    let kind: String
    let category: String
    let title: String
    let detail: String
    let dateText: String
    let timestamp: Double
    let address: String
    let city: String
    let state: String
    let lat: Double
    let lon: Double
    let priority: String
    let status: String
    let recordID: String
    let fields: [KeyValue]
    let datasetURL: String
    let webURL: String
    let license: String

    var coordinateText: String { String(format: "%.5f, %.5f", lat, lon) }
}

struct IncidentAudio: Identifiable, Hashable {
    let id: String
    let name: String
    let url: String
    let source: String
    let location: String
    let category: String
    let tags: String
    let state: String
    let distanceMiles: Double?

    var station: RadioStation {
        RadioStation(id: "incident-audio-" + id, name: name, category: category, city: "", state: state, country: "US",
                     lat: nil, lon: nil, url: url, homepage: "", source: source, tags: tags, location: location, custom: nil, distanceMiles: distanceMiles)
    }
}

enum IncidentsService {
    static let categories = ["All", "Violence", "Property", "Fire & EMS", "Traffic", "Other"]
    static let kindFilters = ["All", "911 calls", "Police calls", "Police reports"]

    static let sources: [IncidentSource] = [
        IncidentSource(id: "seattle-fire", name: "Seattle Fire 911 Calls", agency: "Seattle Fire Department", city: "Seattle", state: "WA",
                       centerLat: 47.6062, centerLon: -122.3321, domain: "cos-data.seattle.gov", dataset: "kzjm-xkqj",
                       kind: "911 calls", timeField: "datetime", license: "Public domain · City of Seattle Open Data"),
        IncidentSource(id: "cincinnati-police", name: "Cincinnati Police Calls for Service", agency: "Cincinnati Police Department", city: "Cincinnati", state: "OH",
                       centerLat: 39.1031, centerLon: -84.5120, domain: "data.cincinnati-oh.gov", dataset: "y8vb-stgi",
                       kind: "Police calls", timeField: "calldatetime", license: "Public domain · City of Cincinnati Open Data"),
        IncidentSource(id: "montgomery-police", name: "Montgomery County Police Dispatched Incidents", agency: "Montgomery County Police Department", city: "Silver Spring", state: "MD",
                       centerLat: 39.0840, centerLon: -77.1528, domain: "data.montgomerycountymd.gov", dataset: "98cc-bc7d",
                       kind: "Police calls", timeField: "start_time", license: "Public domain · dataMontgomery"),
        IncidentSource(id: "nola-police", name: "New Orleans Police Calls for Service 2026", agency: "New Orleans Police Department", city: "New Orleans", state: "LA",
                       centerLat: 29.9511, centerLon: -90.0715, domain: "data.nola.gov", dataset: "es9j-6y5d",
                       kind: "Police calls", timeField: "timecreate", license: "Public domain · City of New Orleans Open Data"),
        IncidentSource(id: "chicago-crimes", name: "Chicago Police Crime Reports", agency: "Chicago Police Department", city: "Chicago", state: "IL",
                       centerLat: 41.8781, centerLon: -87.6298, domain: "data.cityofchicago.org", dataset: "ijzp-q8t2",
                       kind: "Police reports", timeField: "date", license: "Public domain · City of Chicago Data Portal"),
        IncidentSource(id: "dallas-incidents", name: "Dallas Police Incidents", agency: "Dallas Police Department", city: "Dallas", state: "TX",
                       centerLat: 32.7767, centerLon: -96.7970, domain: "www.dallasopendata.com", dataset: "qv6i-rri7",
                       kind: "Police reports", timeField: "date1", license: "Public domain · City of Dallas Open Data"),
        IncidentSource(id: "nypd-calls", name: "NYPD Calls for Service (Year to Date)", agency: "New York City Police Department", city: "New York", state: "NY",
                       centerLat: 40.7128, centerLon: -74.0060, domain: "data.cityofnewyork.us", dataset: "n2zq-pubd",
                       kind: "Police calls", timeField: "create_date", license: "NYC Open Data terms · City of New York"),
    ]

    static func source(_ id: String) -> IncidentSource { sources.first(where: { $0.id == id }) ?? sources[0] }

    static func nearest(toLat lat: Double, lon: Double) -> IncidentSource? {
        sources.min { a, b in
            RadioCatalog.haversine(lat, lon, a.centerLat, a.centerLon) < RadioCatalog.haversine(lat, lon, b.centerLat, b.centerLon)
        }
    }

    // MARK: JSON helpers

    private static func asDouble(_ value: Any?) -> Double? {
        if let n = value as? NSNumber { return n.doubleValue }
        if let s = value as? String { return Double(s.trimmingCharacters(in: .whitespacesAndNewlines)) }
        return nil
    }

    private static func text(_ row: [String: Any], _ keys: String...) -> String {
        for k in keys {
            if let v = row[k] {
                if let s = v as? String {
                    let c = AppHTTP.collapse(s)
                    if !c.isEmpty && c.lowercased() != "null" && c.lowercased() != "n/a" { return c }
                } else if let n = v as? NSNumber {
                    return n.stringValue
                }
            }
        }
        return ""
    }

    private static func flag(_ row: [String: Any], _ key: String) -> String {
        guard let v = row[key] else { return "" }
        if let b = v as? Bool { return b ? "Yes" : "No" }
        if let n = v as? NSNumber { return n.boolValue ? "Yes" : "No" }
        if let s = v as? String {
            switch s.lowercased() {
            case "true", "yes", "1", "y": return "Yes"
            case "false", "no", "0", "n": return "No"
            default: return AppHTTP.collapse(s)
            }
        }
        return ""
    }

    private static func number(_ row: [String: Any], _ keys: String...) -> Double? {
        for k in keys {
            if let d = asDouble(row[k]) { return d }
        }
        return nil
    }

    private static func point(_ row: [String: Any], _ keys: String...) -> (lat: Double, lon: Double)? {
        for k in keys {
            guard let v = row[k] else { continue }
            if let d = v as? [String: Any] {
                if let lat = asDouble(d["latitude"]), let lon = asDouble(d["longitude"]), lat != 0 || lon != 0 { return (lat, lon) }
                if let coords = d["coordinates"] as? [Any], coords.count >= 2,
                   let lon = asDouble(coords[0]), let lat = asDouble(coords[1]), lat != 0 || lon != 0 { return (lat, lon) }
            }
            if let s = v as? String, s.contains(",") {
                let parts = s.split(separator: ",")
                if parts.count == 2, let lat = Double(parts[0].trimmingCharacters(in: .whitespaces)), let lon = Double(parts[1].trimmingCharacters(in: .whitespaces)) { return (lat, lon) }
            }
        }
        return nil
    }

    private static func add(_ fields: inout [KeyValue], _ key: String, _ value: String) {
        let v = AppHTTP.collapse(value)
        if !v.isEmpty { fields.append(KeyValue(key: key, value: v)) }
    }

    /// Combines a Socrata timestamp into a readable local time (and a sortable epoch).
    static func formatTime(_ raw: String) -> (text: String, stamp: Double) {
        let cleaned = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cleaned.isEmpty else { return ("", 0) }
        let norm = cleaned.replacingOccurrences(of: "T", with: " ").replacingOccurrences(of: "/", with: "-")
        let base = String(norm.prefix(19))
        let hasTime = norm.count > 10 && !base.hasSuffix("00:00:00") && !base.hasSuffix("00:00")
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = .current
        f.dateFormat = hasTime ? "yyyy-MM-dd HH:mm:ss" : "yyyy-MM-dd"
        var date = f.date(from: hasTime ? base : String(norm.prefix(10)))
        if date == nil, hasTime {
            f.dateFormat = "yyyy-MM-dd HH:mm"
            date = f.date(from: String(norm.prefix(16)))
        }
        guard let d = date else { return (cleaned, 0) }
        let out = DateFormatter()
        out.locale = Locale(identifier: "en_US_POSIX")
        out.timeZone = .current
        out.dateFormat = hasTime ? "MMM d, yyyy · h:mm a" : "MMM d, yyyy"
        return (out.string(from: d), d.timeIntervalSince1970)
    }

    /// Bucket a call type / offense text into a simple category for filtering and pin colours.
    static func classify(_ raw: String) -> String {
        let t = raw.lowercased()
        let violent = ["homicide", "murder", "shoot", "shots fired", "shot", "stab", "assault", "battery", "robbery", "rape", "sexual", "sex offense",
                       "kidnap", "abduct", "weapon", "gun", "armed", "threat", "terror", "fight", "domestic", "strang", "carjack", "hate crime", "criminal sexual"]
        let fireEMS = ["fire", "medic", "aid response", "ems", "rescue", "smoke", "hazmat", "hazardous", "burn", "explosion", "gas leak", "carbon monoxide",
                       "overdose", "medical", "injur", "ambulance", "aid ", "bls", "als"]
        let traffic = ["traffic", "accident", "collision", "crash", "hit and run", "hit & run", "dui", "dwi", "drunk driv", "reckless driv",
                       "road", "highway", "street race", "mva", "mvc", "tow", "parking", "pedestrian", "vehicle fire", "stalled", "disabled vehicle", "debris"]
        let property = ["theft", "burglar", "larceny", "vandal", "criminal damage", "criminal trespass", "trespass", "fraud", "deceptive", "stolen",
                        "shoplift", "arson", "property", "damage", "burgl", "robbery", "motor vehicle theft", "bicycle", "wallet", "identity"]
        if violent.contains(where: { t.contains($0) }) { return "Violence" }
        if fireEMS.contains(where: { t.contains($0) }) { return "Fire & EMS" }
        if traffic.contains(where: { t.contains($0) }) { return "Traffic" }
        if property.contains(where: { t.contains($0) }) { return "Property" }
        return "Other"
    }

    // MARK: Fetching

    static func fetch(_ source: IncidentSource, limit: Int = 140) async -> (incidents: [Incident], error: String?) {
        let url = "https://\(source.domain)/resource/\(source.dataset).json"
        let query = [URLQueryItem(name: "$limit", value: String(limit)), URLQueryItem(name: "$order", value: "\(source.timeField) DESC")]
        do {
            let (status, data) = try await AppHTTP.get(url, query: query, timeout: 30)
            guard status == 200 else {
                return ([], "\(source.name) answered HTTP \(status).")
            }
            let rows = AppHTTP.jsonArray(data)
            var out: [Incident] = []
            for (index, row) in rows.enumerated() {
                if let inc = incident(from: row, source: source, index: index) { out.append(inc) }
            }
            if out.isEmpty {
                return ([], rows.isEmpty ? "No rows were returned by \(source.name) right now." : "\(rows.count) rows returned, but none included map coordinates.")
            }
            out.sort { $0.timestamp > $1.timestamp }
            return (out, nil)
        } catch {
            return ([], "\(source.name): \(error.localizedDescription)")
        }
    }

    // swiftlint:disable:next function_body_length cyclomatic_complexity
    private static func incident(from row: [String: Any], source: IncidentSource, index: Int) -> Incident? {
        var fields: [KeyValue] = []
        var title = "", detail = "", dateRaw = "", address = "", city = source.city, state = source.state
        var recordID = "", priority = "", status = ""
        var lat = 0.0, lon = 0.0

        switch source.id {
        case "seattle-fire":
            guard let la = number(row, "latitude"), let lo = number(row, "longitude") else { return nil }
            lat = la; lon = lo
            let type = text(row, "type")
            title = type.isEmpty ? "Seattle Fire 911 call" : type
            detail = "Live Seattle Fire Department 911 call at \(text(row, "address"))."
            dateRaw = text(row, "datetime")
            address = text(row, "address")
            recordID = text(row, "incident_number")
            add(&fields, "Incident number", recordID)
            add(&fields, "Call type", type)
            add(&fields, "Address", address)
            add(&fields, "Received", formatTime(dateRaw).text)
            add(&fields, "Report location", text(row, "report_location"))

        case "cincinnati-police":
            guard let la = number(row, "lat_x"), let lo = number(row, "lon_x") else { return nil }
            lat = la; lon = lo
            title = text(row, "problemtypedescription", "responsetype")
            if title.isEmpty { title = "Cincinnati police call" }
            dateRaw = text(row, "calldatetime")
            address = text(row, "addressx")
            recordID = text(row, "cadnumber")
            priority = text(row, "priority")
            status = text(row, "responsetype")
            detail = "Live Cincinnati police call for service at \(address)\(text(row, "snaneighborhood").isEmpty ? "" : " · \(text(row, "snaneighborhood"))")."
            add(&fields, "CAD number", recordID)
            add(&fields, "Problem type", text(row, "problemtypedescription"))
            add(&fields, "Response type", text(row, "responsetype"))
            add(&fields, "Call time", formatTime(dateRaw).text)
            add(&fields, "Address", address)
            add(&fields, "Neighborhood", text(row, "snaneighborhood"))
            add(&fields, "Police district", text(row, "policedistrict"))

        case "montgomery-police":
            guard let la = number(row, "latitude"), let lo = number(row, "longitude") else { return nil }
            lat = la; lon = lo
            let initial = text(row, "initial_type"), closeType = text(row, "close_type")
            title = initial.isEmpty ? (closeType.isEmpty ? "Montgomery County police call" : closeType) : initial
            dateRaw = text(row, "start_time")
            address = [text(row, "address"), text(row, "city"), text(row, "state"), text(row, "zip")].filter { !$0.isEmpty }.joined(separator: ", ")
            recordID = text(row, "incident_id")
            priority = text(row, "priority")
            status = text(row, "disposition_desc")
            let mcity = text(row, "city"); if !mcity.isEmpty { city = mcity }
            detail = "Live Montgomery County police dispatched incident. Priority \(priority.isEmpty ? "n/a" : priority)\(status.isEmpty ? "" : " · \(status)")."
            add(&fields, "Incident ID", recordID)
            add(&fields, "Initial type", initial)
            add(&fields, "Close type", closeType)
            add(&fields, "Priority", priority)
            add(&fields, "Disposition", status)
            add(&fields, "Start time", formatTime(dateRaw).text)
            add(&fields, "End time", formatTime(text(row, "end_time")).text)
            add(&fields, "Address", address)
            add(&fields, "Police district", text(row, "police_district_number"))
            add(&fields, "Sector", text(row, "sector"))

        case "nola-police":
            guard let pt = point(row, "location") else { return nil }
            lat = pt.lat; lon = pt.lon
            title = text(row, "typetext", "initialtypetext")
            if title.isEmpty { title = "New Orleans police call" }
            dateRaw = text(row, "timecreate")
            address = text(row, "block_address")
            recordID = text(row, "nopd_item")
            priority = text(row, "priority")
            status = text(row, "dispositiontext")
            detail = "Live New Orleans police call for service at \(address)\(text(row, "zip").isEmpty ? "" : " \(text(row, "zip"))")."
            add(&fields, "NOPD item", recordID)
            add(&fields, "Initial type", text(row, "initialtypetext"))
            add(&fields, "Final type", text(row, "typetext"))
            add(&fields, "Priority", [text(row, "priority"), text(row, "initialpriority")].filter { !$0.isEmpty }.joined(separator: " / "))
            add(&fields, "Created", formatTime(dateRaw).text)
            add(&fields, "Closed", formatTime(text(row, "timeclosed")).text)
            add(&fields, "Address", address)
            add(&fields, "ZIP", text(row, "zip"))
            add(&fields, "Police district", text(row, "policedistrict"))
            add(&fields, "Beat", text(row, "beat"))
            add(&fields, "Disposition", text(row, "dispositiontext"))
            add(&fields, "Self-initiated", flag(row, "selfinitiated"))

        case "chicago-crimes":
            guard let la = number(row, "latitude"), let lo = number(row, "longitude") else { return nil }
            lat = la; lon = lo
            let primary = text(row, "primary_type"), desc = text(row, "description")
            title = [primary, desc].filter { !$0.isEmpty }.joined(separator: " — ")
            if title.isEmpty { title = "Chicago police report" }
            dateRaw = text(row, "date")
            address = text(row, "block")
            recordID = text(row, "case_number")
            if recordID.isEmpty { recordID = text(row, "id") }
            status = flag(row, "arrest").isEmpty ? "" : "Arrest: \(flag(row, "arrest"))"
            detail = "Chicago Police crime report at \(address)\(text(row, "location_description").isEmpty ? "" : " · \(text(row, "location_description"))")."
            add(&fields, "Case number", recordID)
            add(&fields, "Record ID", text(row, "id"))
            add(&fields, "Date", formatTime(dateRaw).text)
            add(&fields, "Primary type", primary)
            add(&fields, "Description", desc)
            add(&fields, "FBI code", text(row, "fbi_code"))
            add(&fields, "IUCR", text(row, "iucr"))
            add(&fields, "Arrest", flag(row, "arrest"))
            add(&fields, "Domestic", flag(row, "domestic"))
            add(&fields, "Location description", text(row, "location_description"))
            add(&fields, "Block", address)
            add(&fields, "District", text(row, "district"))
            add(&fields, "Beat", text(row, "beat"))
            add(&fields, "Ward", text(row, "ward"))
            add(&fields, "Community area", text(row, "community_area"))
            add(&fields, "Updated", text(row, "updated_on"))

        case "dallas-incidents":
            guard let pt = point(row, "geocoded_column") else { return nil }
            lat = pt.lat; lon = pt.lon
            let type = text(row, "type"), offIncident = text(row, "offincident")
            title = offIncident.isEmpty ? (type.isEmpty ? "Dallas police incident" : type) : offIncident
            dateRaw = text(row, "date1")
            address = text(row, "incident_address")
            recordID = text(row, "incidentnum")
            priority = text(row, "signal")
            status = text(row, "status")
            let dcity = text(row, "city"); if !dcity.isEmpty { city = dcity }
            let dstate = text(row, "state"); if !dstate.isEmpty { state = dstate }
            detail = "Dallas Police incident \(text(row, "signal")) at \(address)."
            add(&fields, "Incident number", recordID)
            add(&fields, "Service number", text(row, "servnumid"))
            add(&fields, "Signal / call type", text(row, "signal"))
            add(&fields, "Type", type)
            add(&fields, "Offense", offIncident)
            add(&fields, "Date", formatTime(dateRaw).text)
            add(&fields, "Address", address)
            add(&fields, "Premise", text(row, "premise"))
            add(&fields, "Division", text(row, "division"))
            add(&fields, "Sector / district / beat", [text(row, "sector"), text(row, "district"), text(row, "beat")].filter { !$0.isEmpty }.joined(separator: " / "))
            add(&fields, "Status", status)
            add(&fields, "UCR disposition", text(row, "ucr_disp"))
            add(&fields, "UCR offense", text(row, "ucr_offense"))
            add(&fields, "Weapon / attack", text(row, "objattack"))
            add(&fields, "Gang", text(row, "gang"))
            add(&fields, "Drug", text(row, "drug"))
            add(&fields, "Family violence", text(row, "family"))
            add(&fields, "Hate crime", text(row, "hatecrimedescriptn"))
            add(&fields, "Reported", text(row, "reporteddate"))

        case "nypd-calls":
            guard let la = number(row, "latitude"), let lo = number(row, "longitude") else { return nil }
            lat = la; lon = lo
            title = text(row, "typ_desc")
            if title.isEmpty { title = "NYPD call for service" }
            dateRaw = text(row, "incident_date")
            let incTime = text(row, "incident_time")
            if !incTime.isEmpty { dateRaw = dateRaw + " " + incTime }
            address = [text(row, "boro_nm"), text(row, "nypd_pct_cd").isEmpty ? "" : "Precinct \(text(row, "nypd_pct_cd"))"].filter { !$0.isEmpty }.joined(separator: " · ")
            recordID = text(row, "cad_evnt_id")
            priority = text(row, "radio_code")
            let boro = text(row, "boro_nm"); if !boro.isEmpty { city = boro.capitalized }
            detail = "NYPD call for service — \(title)\(address.isEmpty ? "" : " · \(address)")."
            add(&fields, "CAD event ID", recordID)
            add(&fields, "Call type", title)
            add(&fields, "Radio code", text(row, "radio_code"))
            add(&fields, "Borough", text(row, "boro_nm"))
            add(&fields, "Patrol borough", text(row, "patrl_boro_nm"))
            add(&fields, "Precinct", text(row, "nypd_pct_cd"))
            add(&fields, "Incident", formatTime(dateRaw).text)
            add(&fields, "Created", formatTime(text(row, "create_date")).text)
            add(&fields, "Dispatched", formatTime(text(row, "disp_ts")).text)
            add(&fields, "Closed", formatTime(text(row, "closng_ts")).text)
            add(&fields, "CIP jobs", text(row, "cip_jobs"))

        default:
            return nil
        }

        let tt = formatTime(dateRaw)
        if title.isEmpty { title = "\(source.kind) incident" }
        let cat = classify([title, detail, fields.map { "\($0.key) \($0.value)" }.joined(separator: " ")].joined(separator: " "))
        let id = "\(source.id)-\(index)-\(recordID.isEmpty ? String(format: "%.0f", tt.stamp) : recordID)"
        return Incident(id: id, sourceID: source.id, sourceName: source.name, agency: source.agency, kind: source.kind, category: cat,
                        title: title, detail: detail, dateText: tt.text.isEmpty ? "Time not listed" : tt.text, timestamp: tt.stamp,
                        address: address, city: city, state: state, lat: lat, lon: lon, priority: priority, status: status,
                        recordID: recordID, fields: fields, datasetURL: source.datasetURL, webURL: source.webURL, license: source.license)
    }

    /// Plain-text report used for saving, sharing and AI grounding.
    static func reportText(_ inc: Incident) -> String {
        var lines: [String] = []
        lines.append(inc.title)
        lines.append("Source: \(inc.sourceName) — \(inc.agency)")
        lines.append("Type: \(inc.kind) · Category: \(inc.category)")
        lines.append("Time: \(inc.dateText)")
        if !inc.address.isEmpty { lines.append("Address: \(inc.address)") }
        if !inc.city.isEmpty || !inc.state.isEmpty {
            lines.append("Location: " + [inc.city, inc.state].filter { !$0.isEmpty }.joined(separator: ", ") + " (\(inc.coordinateText))")
        }
        for f in inc.fields {
            lines.append("\(f.key): \(f.value)")
        }
        lines.append("Official dataset: \(inc.webURL)")
        lines.append("Data licence: \(inc.license)")
        lines.append("Initial police reports and dispatch calls are preliminary and may be corrected or found unfounded; charges are not convictions. Verify with the official agency. In an emergency call 911.")
        return lines.joined(separator: "\n")
    }

    // MARK: Nearby live scanner audio

    /// Finds public-safety live streams near an incident. These are nearby live feeds, not a recording of the specific call.
    static func nearbyAudio(lat: Double, lon: Double, state: String, city: String) async -> (audio: [IncidentAudio], error: String) {
        let rb = await RadioCatalog.radioBrowserStations()
        let near = RadioLocation(label: city, city: city, state: state, country: "US", lat: lat, lon: lon, source: "Incident location")
        let combined = RadioCatalog.combined(near: near, query: "", category: "All", directory: rb.stations)
        let pool = combined.filter { !$0.url.lowercased().contains(".m3u8") }
        var picked: [RadioStation] = []
        var seen = Set<String>()
        func add(_ st: RadioStation) {
            if !seen.contains(st.key), picked.count < 6 {
                seen.insert(st.key)
                picked.append(st)
            }
        }
        for st in pool.filter({ ($0.distanceMiles ?? 99999) <= 120 }).sorted(by: { ($0.distanceMiles ?? 0) < ($1.distanceMiles ?? 0) }) {
            add(st)
            if picked.count >= 4 { break }
        }
        if picked.count < 3 {
            let fullState = USStates.name(state).lowercased()
            for st in pool {
                let s = st.state.lowercased()
                let sameState = !s.isEmpty && !fullState.isEmpty && (s == state.lowercased() || s == fullState || s.contains(fullState) || fullState.contains(s))
                let sameCity = !city.isEmpty && st.displayLocation.lowercased().contains(city.lowercased())
                if sameState || sameCity { add(st) }
                if picked.count >= 4 { break }
            }
        }
        if picked.count < 3 {
            for st in pool.filter({ $0.distanceMiles != nil }).sorted(by: { ($0.distanceMiles ?? 0) < ($1.distanceMiles ?? 0) }) {
                add(st)
                if picked.count >= 3 { break }
            }
        }
        if picked.isEmpty {
            for st in RadioCatalog.curated.prefix(3) { add(st) }
        }
        let audio: [IncidentAudio] = picked.map { st in
            let loc: String
            if let d = st.distanceMiles {
                loc = d <= 999 ? String(format: "%.1f mi from incident", d) : String(format: "%.0f mi away · nearest available", d)
            } else if !st.displayLocation.isEmpty && st.displayLocation != "Location not listed" {
                loc = st.displayLocation
            } else {
                loc = "Featured public-safety stream"
            }
            return IncidentAudio(id: st.key, name: st.name, url: st.url, source: st.source, location: loc,
                                 category: st.category, tags: st.tags, state: st.state, distanceMiles: st.distanceMiles)
        }
        return (Array(audio.prefix(6)), rb.error)
    }

    // MARK: Live audio clip recording

    static func audioExtension(for urlString: String) -> String {
        let lower = urlString.lowercased()
        if lower.contains(".aac") || lower.contains("aac") { return "aac" }
        if lower.contains(".m4a") { return "m4a" }
        if lower.contains(".ogg") || lower.contains(".opus") { return "ogg" }
        return "mp3"
    }

    /// Records real audio bytes from a live stream for `seconds` so the clip can be saved, shared and replayed.
    static func recordClip(urlString: String, seconds: TimeInterval = 20, maxBytes: Int = 6_000_000) async throws -> Data {
        guard let url = URL(string: urlString) else {
            throw NSError(domain: "ScannerAudio", code: 1, userInfo: [NSLocalizedDescriptionKey: "That stream URL is not valid."])
        }
        if urlString.lowercased().contains(".m3u8") {
            throw NSError(domain: "ScannerAudio", code: 2, userInfo: [NSLocalizedDescriptionKey: "This stream uses HLS playlists and cannot be saved as a single audio file. Try another station."])
        }
        var request = URLRequest(url: url)
        request.timeoutInterval = 20
        request.setValue(AppHTTP.userAgent, forHTTPHeaderField: "User-Agent")
        request.setValue("*/*", forHTTPHeaderField: "Accept")
        let recorder = StreamClipRecorder()
        return try await recorder.record(request: request, seconds: seconds, maxBytes: maxBytes)
    }
}

/// Collects raw audio bytes from a streaming HTTP response for a fixed duration, then returns what was received.
private final class StreamClipRecorder: NSObject, URLSessionDataDelegate, @unchecked Sendable {
    private let queue = DispatchQueue(label: "com.chasewyrick.sherlock.cliprecorder")
    private var data = Data()
    private var session: URLSession?
    private var task: URLSessionDataTask?
    private var continuation: CheckedContinuation<Data, Error>?
    private var done = false
    private var maxBytes = 6_000_000
    private var lastError: Error?

    func record(request: URLRequest, seconds: TimeInterval, maxBytes: Int) async throws -> Data {
        self.maxBytes = maxBytes
        return try await withCheckedThrowingContinuation { (cont: CheckedContinuation<Data, Error>) in
            queue.async {
                self.continuation = cont
                let config = URLSessionConfiguration.ephemeral
                config.timeoutIntervalForRequest = 20
                config.timeoutIntervalForResource = seconds + 25
                config.requestCachePolicy = .reloadIgnoringLocalCacheData
                let op = OperationQueue()
                op.underlyingQueue = self.queue
                op.maxConcurrentOperationCount = 1
                let s = URLSession(configuration: config, delegate: self, delegateQueue: op)
                self.session = s
                let t = s.dataTask(with: request)
                self.task = t
                t.resume()
                self.queue.asyncAfter(deadline: .now() + seconds) { [weak self] in
                    self?.finishLocked(nil)
                }
            }
        }
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        guard !done else { return }
        self.data.append(data)
        if self.data.count >= maxBytes { finishLocked(nil) }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        finishLocked(error)
    }

    private func finishLocked(_ error: Error?) {
        guard !done else { return }
        done = true
        lastError = error
        task?.cancel()
        session?.invalidateAndCancel()
        task = nil
        session = nil
        guard let cont = continuation else { return }
        continuation = nil
        if !data.isEmpty {
            cont.resume(returning: data)
        } else if let error {
            cont.resume(throwing: error)
        } else {
            cont.resume(throwing: NSError(domain: "ScannerAudio", code: 3, userInfo: [NSLocalizedDescriptionKey: "The stream sent no audio before the recording time ran out. It may be offline or require a browser."]))
        }
    }
}
