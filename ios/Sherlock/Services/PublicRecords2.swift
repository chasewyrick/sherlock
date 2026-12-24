import CoreLocation
import Foundation

// MARK: - Offenders (NC SBI registry + NC DAC)

struct OffenseItem: Identifiable, Hashable, Sendable {
    let id = UUID()
    var description = ""
    var statute = ""
    var offenseDate = ""
    var convictionDate = ""
    var county = ""
    var releaseDate = ""
    var probation = ""
    var confinement = ""
    var victimAge = ""
    var offenderAge = ""
    var summary: String {
        var parts: [String] = [description.isEmpty ? "Offense" : description]
        if !statute.isEmpty { parts.append("NCGS \(statute)") }
        if !offenseDate.isEmpty { parts.append("offense \(offenseDate)") }
        if !convictionDate.isEmpty { parts.append("convicted \(convictionDate)") }
        if !county.isEmpty { parts.append(county) }
        return parts.joined(separator: " · ")
    }
}

struct OffenderDetail: Identifiable, Hashable, Sendable {
    let id = UUID()
    var srn = ""
    var name = ""
    var age = ""
    var birthDate = ""
    var sex = ""
    var race = ""
    var height = ""
    var weight = ""
    var hair = ""
    var eyes = ""
    var address = ""
    var city = ""
    var state = "NC"
    var zip = ""
    var registrationStatus = ""
    var registrationType = ""
    var registrationDate = ""
    var lastVerified = ""
    var sheriff = ""
    var minPeriod = ""
    var aliases = ""
    var marks = ""
    var violations = ""
    var offenses: [OffenseItem] = []
    var distanceMiles: Double? = nil
    var detailURL: String { srn.isEmpty ? "https://sexoffender.ncsbi.gov/" : "https://sexoffender.ncsbi.gov/details.aspx?SRN=\(srn)" }
    var photoURL: String { "https://sexoffender.ncsbi.gov/photo.aspx?srn=\(srn)" }
    var fullAddress: String {
        var bits: [String] = []
        if !address.isEmpty { bits.append(address) }
        let tail = [city, state].filter { !$0.isEmpty }.joined(separator: ", ") + (zip.isEmpty ? "" : " \(zip)")
        if !tail.trimmingCharacters(in: .whitespaces).isEmpty { bits.append(tail) }
        return bits.joined(separator: " ")
    }
    var mapURL: String {
        "https://www.google.com/maps/search/?api=1&query=\(fullAddress.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? "")"
    }
}

struct OffenderPin: Identifiable, Hashable, Sendable {
    let id = UUID()
    var srn: String
    var name: String
    var address: String
    var city: String
    var state: String
    var zip: String
    var lat: Double
    var lon: Double
    var distance: Double
    var predator: Bool
    var detail: OffenderDetail? = nil
    var coordinate: CLLocationCoordinate2D { CLLocationCoordinate2D(latitude: lat, longitude: lon) }
}

struct KeyValue: Identifiable, Hashable, Sendable {
    let id = UUID()
    let key: String
    let value: String
}

struct DacCharge: Identifiable, Hashable, Sendable {
    let id = UUID()
    var commitment: String
    var docket: String
    var offense: String
    var offenseDate: String
    var type: String
    var classCode: String
}

struct DacRecord: Identifiable, Sendable {
    let id = UUID()
    var offenderID = ""
    var name = ""
    var age = ""
    var birthDate = ""
    var sex = ""
    var race = ""
    var ethnicity = ""
    var inmateStatus = ""
    var supervisionStatus = ""
    var incarceration: [KeyValue] = []
    var charges: [DacCharge] = []
    var detailURL = ""
}

enum OffenderService {
    static let regBase = "https://sexoffender.ncsbi.gov"
    static let dacBase = "https://webapps.doc.state.nc.us/opi"

    static func hiddenFields(_ html: String) -> [String: String] {
        var out: [String: String] = [:]
        for m in html.allMatches("<input\\b[^>]*>") {
            let tag = m[0]
            guard (CottClient.attr(tag, "type") ?? "").lowercased() == "hidden", let n = CottClient.attr(tag, "name"), n.hasPrefix("__") else { continue }
            out[n] = AppHTTP.decodeEntities(CottClient.attr(tag, "value") ?? "")
        }
        return out
    }

    static func registrySession() async throws -> (URLSession, [String: String]) {
        let session = AppHTTP.makeSession(timeout: 22)
        let (code, data) = try await AppHTTP.get(regBase + "/", timeout: 22, session: session)
        guard code == 200 else {
            throw NSError(domain: "Offenders", code: 1, userInfo: [NSLocalizedDescriptionKey: "The NC registry answered HTTP \(code)."])
        }
        let html = String(data: data, encoding: .utf8) ?? ""
        var fields = hiddenFields(html)
        fields["agree"] = "Agree"
        let (_, data2, _) = try await AppHTTP.postForm(regBase + "/", fields: fields, timeout: 22, session: session, referer: regBase + "/")
        let html2 = String(data: data2, encoding: .utf8) ?? ""
        let page2 = hiddenFields(html2)
        return (session, page2.isEmpty ? fields : page2)
    }

    static func nearby(address: String, radius: Int) async throws -> (message: String, center: GeoPoint, pins: [OffenderPin]) {
        let center = try await GeoService.geocode(address, usOnly: true)
        let (session, _) = try await registrySession()
        let (code, data) = try await AppHTTP.get(regBase + "/locateoffenders.aspx",
                                                  query: [URLQueryItem(name: "centerlat", value: String(format: "%.6f", center.lat)),
                                                          URLQueryItem(name: "centerlon", value: String(format: "%.6f", center.lon)),
                                                          URLQueryItem(name: "radius", value: String(radius))], timeout: 25, session: session)
        guard code == 200 else { throw NSError(domain: "Offenders", code: code, userInfo: [NSLocalizedDescriptionKey: "The NC registry map answered HTTP \(code)."]) }
        let text = String(data: data, encoding: .utf8) ?? ""
        let message = text.firstMatch("innerText\\s*=\\s*'([^']*)'").map { AppHTTP.collapse($0[1]) } ?? ""
        let pattern = "createMarker\\(new Microsoft\\.Maps\\.Location\\(\\s*(-?\\d+(?:\\.\\d+)?)\\s*,\\s*(-?\\d+(?:\\.\\d+)?)\\s*\\),\\s*'([^']*)',\\s*'([^']*)',\\s*'([^']*)',\\s*'([^']*)',\\s*'([^']*)',\\s*'([^']*)',\\s*'([^']*)'\\s*\\)"
        var pins: [OffenderPin] = []
        var seen = Set<String>()
        for m in text.allMatches(pattern) where m.count >= 10 {
            let srn = AppHTTP.collapse(m[4])
            guard !srn.isEmpty, !seen.contains(srn), let lat = Double(m[1]), let lon = Double(m[2]) else { continue }
            seen.insert(srn)
            let pin = OffenderPin(srn: srn, name: AppHTTP.collapse(m[5]), address: AppHTTP.collapse(m[6]), city: AppHTTP.collapse(m[7]),
                                  state: AppHTTP.collapse(m[8]).isEmpty ? "NC" : AppHTTP.collapse(m[8]), zip: AppHTTP.collapse(m[9]),
                                  lat: lat, lon: lon, distance: RadioCatalog.haversine(center.lat, center.lon, lat, lon), predator: m[3].lowercased() == "pred")
            pins.append(pin)
        }
        pins.sort { $0.distance < $1.distance }
        let msg = message.isEmpty ? (pins.isEmpty ? "No registered offenders returned within \(radius) mile\(radius == 1 ? "" : "s")." : "\(pins.count) registered offender\(pins.count == 1 ? "" : "s") within \(radius) mile\(radius == 1 ? "" : "s")") : message
        return (msg, center, pins)
    }

    static func calcAge(_ birth: String) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        var date: Date?
        for fmt in ["MM-dd-yyyy", "MM/dd/yyyy"] {
            f.dateFormat = fmt
            if let d = f.date(from: birth) { date = d; break }
        }
        guard let d = date else { return "" }
        let age = Calendar.current.dateComponents([.year], from: d, to: Date()).year ?? -1
        return (0...120).contains(age) ? String(age) : ""
    }

    static func parseDetail(_ html: String, srn: String, fallbackName: String = "") -> OffenderDetail {
        var d = OffenderDetail()
        d.srn = srn
        func byId(_ id: String) -> String {
            guard let m = html.firstMatch("id=\"\(id)\"[^>]*>([\\s\\S]*?)</") else { return "" }
            return AppHTTP.htmlToText(m[1])
        }
        d.name = byId("name").isEmpty ? fallbackName : byId("name")
        let addr = byId("address")
        if let m = addr.firstMatch("^(.*?)\\s+([A-Za-z .'-]+),\\s*([A-Za-z]{2})\\s+(\\d{5}(?:-\\d{4})?)?$") {
            d.address = AppHTTP.collapse(m[1]); d.city = AppHTTP.collapse(m[2]); d.state = m[3].uppercased(); d.zip = m[4]
        } else {
            d.address = addr
        }
        let sex = byId("sex").uppercased()
        d.sex = sex.hasPrefix("M") ? "Male" : (sex.hasPrefix("F") ? "Female" : byId("sex"))
        let race = byId("race").uppercased()
        switch race.prefix(1) {
        case "B": d.race = "Black"
        case "W": d.race = "White"
        case "A": d.race = "Asian"
        case "I": d.race = "Native American"
        default: d.race = byId("race")
        }
        d.height = byId("height"); d.weight = byId("weight"); d.hair = byId("hair"); d.eyes = byId("eyes")
        d.birthDate = byId("birthdate"); d.age = calcAge(d.birthDate)
        d.registrationType = byId("photoReg_status"); d.sheriff = byId("regAuth"); d.minPeriod = byId("minimumRegistrationPeriod")
        d.aliases = byId("alias"); d.marks = byId("NCICScarMarkTattoo"); d.lastVerified = byId("add_var")
        d.registrationStatus = byId("reg_status"); d.registrationDate = byId("addressdate"); d.violations = byId("violations")
        // Conviction grid: each inner table starts with <tr class="offense"> and ends with its </table>.
        for block in html.allMatches("<tr[^>]*class=\"offense\"[^>]*>([\\s\\S]*?)</table>") {
            var off = OffenseItem()
            let pairs = block[0].allMatches("<td[^>]*class=\"convictheader\"[^>]*>([\\s\\S]*?)</td>\\s*<td[^>]*class=\"convictitem\"[^>]*>([\\s\\S]*?)</td>")
            for pair in pairs where pair.count >= 3 {
                let label = AppHTTP.htmlToText(pair[1]).lowercased().trimmingCharacters(in: CharacterSet(charactersIn: ": "))
                let value = AppHTTP.htmlToText(pair[2])
                switch label {
                case "offense date": off.offenseDate = value
                case "county - state": off.county = value
                case "conviction date": off.convictionDate = value
                case "release date": off.releaseDate = value
                case "probation": off.probation = value
                case "confinement": off.confinement = value
                case "statute": off.statute = value
                case "description": off.description = value
                case "victim's age": off.victimAge = value
                case "offender's age": off.offenderAge = value
                default: break
                }
            }
            if !off.description.isEmpty || !off.statute.isEmpty || !off.offenseDate.isEmpty { d.offenses.append(off) }
        }
        return d
    }

    static func detail(srn: String) async throws -> OffenderDetail {
        let clean = AppHTTP.collapse(srn)
        let (code, data) = try await AppHTTP.get("\(regBase)/details.aspx", query: [URLQueryItem(name: "SRN", value: clean)], timeout: 22)
        guard code == 200 else { throw NSError(domain: "Offenders", code: code, userInfo: [NSLocalizedDescriptionKey: "The registry detail page answered HTTP \(code)."]) }
        return parseDetail(String(data: data, encoding: .utf8) ?? "", srn: clean)
    }

    static func searchRegistry(first: String, last: String, limit: Int = 5) async throws -> (total: Int, records: [OffenderDetail]) {
        let (session, fields) = try await registrySession()
        var data = fields
        data["rs_street"] = ""; data["rs_city"] = ""; data["rs_zip"] = ""; data["age"] = ""; data["zip"] = ""; data["city"] = ""; data["county"] = ""; data["status"] = ""; data["rs_Srn"] = ""; data["LatBox"] = ""; data["LonBox"] = ""
        data["lname"] = AppHTTP.collapse(last).uppercased()
        data["fname"] = AppHTTP.collapse(first).uppercased()
        data["inclaliasnames"] = "on"; data["incaroffenders"] = "on"; data["searchbutton1"] = "Search the Registry"
        let (_, body, _) = try await AppHTTP.postForm("\(regBase)/search.aspx", fields: data, timeout: 24, session: session, referer: regBase + "/")
        let html = String(data: body, encoding: .utf8) ?? ""
        let text = AppHTTP.htmlToText(html)
        var total = 0
        if let m = text.firstMatch("([\\d,]+)\\s*matches") { total = Int(m[1].replacingOccurrences(of: ",", with: "")) ?? 0 }
        var srns: [String] = []
        for m in html.allMatches("details\\.aspx\\?SRN=([A-Za-z0-9]+)") where m.count > 1 {
            if !srns.contains(m[1]) { srns.append(m[1]) }
        }
        let chosen = Array(srns.prefix(limit))
        var records: [OffenderDetail] = []
        await withTaskGroup(of: OffenderDetail?.self) { group in
            for srn in chosen {
                group.addTask { try? await detail(srn: srn) }
            }
            for await rec in group { if let rec { records.append(rec) } }
        }
        // keep the registry order
        records.sort { (chosen.firstIndex(of: $0.srn) ?? 99) < (chosen.firstIndex(of: $1.srn) ?? 99) }
        return (total, records)
    }

    // MARK: NC DAC (sentences / incarceration)

    static func pipeText(_ html: String) -> String {
        var s = html.replacingOccurrences(of: "(?is)<(script|style)[^>]*>[\\s\\S]*?</\\1>", with: " ", options: .regularExpression)
        s = s.replacingOccurrences(of: "(?s)<[^>]+>", with: " | ", options: .regularExpression)
        s = AppHTTP.decodeEntities(s)
        return s.replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression)
    }

    private static func value(after label: String, in text: String) -> String {
        let esc = NSRegularExpression.escapedPattern(for: label)
        guard let m = text.firstMatch(esc + ":\\s*(?:\\|\\s*)?([^|]+)") else { return "" }
        return AppHTTP.collapse(m[1])
    }

    static func parseDAC(_ html: String, url: String) -> DacRecord {
        var rec = DacRecord()
        rec.detailURL = url
        let text = pipeText(html)
        if let m = text.firstMatch("Offender Information\\s*\\|?\\s*([A-Z][A-Za-z' .,-]+?)\\s*\\|\\s*Offender Number:") {
            rec.name = AppHTTP.collapse(m[1])
        }
        rec.offenderID = value(after: "Offender Number", in: text)
        if rec.offenderID.isEmpty, let m = url.firstMatch("offenderID=(\\d+)") { rec.offenderID = m[1] }
        rec.inmateStatus = value(after: "Inmate Status", in: text)
        rec.supervisionStatus = value(after: "Probation/Parole/Post Release Status", in: text)
        rec.sex = value(after: "Gender", in: text).capitalized
        rec.race = value(after: "Race", in: text).capitalized
        rec.ethnicity = value(after: "Ethnic Group", in: text).capitalized
        rec.birthDate = value(after: "Birth Date", in: text)
        rec.age = value(after: "Age", in: text)
        if rec.age.isEmpty { rec.age = calcAge(rec.birthDate) }
        for label in ["Incarceration Status", "Total Incarceration Term", "Conviction Date", "Projected Release Date", "Primary Crime", "Primary Crime Type", "Admission Date", "Admitting Location"] {
            let v = value(after: label, in: text)
            if !v.isEmpty, v.uppercased() != "N/A" { rec.incarceration.append(KeyValue(key: label, value: v)) }
        }
        var seen = Set<String>()
        let pattern = "(INITIAL|CONSOLIDATED[^|]*?|CONCURRENT[^|]*?)\\s*\\|\\s*(\\d{6,12})\\s*\\|\\s*([^|]+?)\\s*\\|\\s*(\\d{1,2}/\\d{1,2}/\\d{4})\\s*\\|\\s*([^|]+?)\\s*\\|\\s*([^|]+?)\\s*\\|"
        for m in text.allMatches(pattern) where m.count >= 7 {
            let charge = DacCharge(commitment: AppHTTP.collapse(m[1]), docket: AppHTTP.collapse(m[2]), offense: AppHTTP.collapse(m[3]),
                                   offenseDate: AppHTTP.collapse(m[4]), type: AppHTTP.collapse(m[5]), classCode: AppHTTP.collapse(m[6]))
            let key = "\(charge.docket)|\(charge.offense)|\(charge.offenseDate)"
            if seen.contains(key) { continue }
            seen.insert(key)
            rec.charges.append(charge)
            if rec.charges.count >= 60 { break }
        }
        return rec
    }

    static func searchDAC(first: String, last: String, limit: Int = 5) async throws -> (total: Int, records: [DacRecord]) {
        let session = AppHTTP.makeSession(timeout: 24)
        _ = try await AppHTTP.get("\(dacBase)/offendersearch.do", query: [URLQueryItem(name: "method", value: "view")], timeout: 24, session: session)
        let fields: [String: String] = [
            "activeFilter": "1", "searchLastName": AppHTTP.collapse(last).uppercased(), "searchFirstName": AppHTTP.collapse(first).uppercased(),
            "searchMiddleName": "", "searchSoundex": "", "searchOffenderId": "", "searchGender": "", "searchRace": "", "ethnicity": "",
            "searchDOB": "", "searchDOBRange": "", "ageMinimum": "", "ageMaximum": "",
        ]
        let (_, data, _) = try await AppHTTP.postForm("\(dacBase)/offendersearch.do?method=list", fields: fields, timeout: 28, session: session, referer: "\(dacBase)/offendersearch.do?method=view")
        let html = String(data: data, encoding: .utf8) ?? ""
        let text = AppHTTP.htmlToText(html)
        var total = 0
        if let m = text.firstMatch("([\\d,]+)\\s+offenders? found") { total = Int(m[1].replacingOccurrences(of: ",", with: "")) ?? 0 }
        var ids: [String] = []
        for m in html.allMatches("viewoffender\\.do\\?method=view(?:&amp;|&)offenderID=(\\d+)") where m.count > 1 {
            if !ids.contains(m[1]) { ids.append(m[1]) }
        }
        let chosen = Array(ids.prefix(limit))
        var records: [DacRecord] = []
        await withTaskGroup(of: DacRecord?.self) { group in
            for oid in chosen {
                group.addTask {
                    let url = "\(dacBase)/viewoffender.do?method=view&offenderID=\(oid)"
                    guard let (code, body) = try? await AppHTTP.get(url, timeout: 26), code == 200 else { return nil }
                    return parseDAC(String(data: body, encoding: .utf8) ?? "", url: url)
                }
            }
            for await rec in group { if let rec { records.append(rec) } }
        }
        records.sort { (chosen.firstIndex(of: $0.offenderID) ?? 99) < (chosen.firstIndex(of: $1.offenderID) ?? 99) }
        return (total, records)
    }
}

// MARK: - Property & utilities (NC OneMap parcels + OSM Overpass)

struct PropertyRow: Identifiable {
    let id = UUID()
    var title: String
    var detail: String
    var url: String? = nil
}

struct UtilityItem: Identifiable {
    let id = UUID()
    var name: String
    var text: String
    var kind: String   // "power" | "water"
    var lat: Double?
    var lon: Double?
}

struct PropertyReport {
    var location: GeoPoint? = nil
    var rows: [PropertyRow] = []
    var error: String? = nil
    var owner = ""
    var parcelID = ""
    var county = ""
    var siteAddress = ""
    var mailing = ""
    var totalValue = ""
    var rings: [[CLLocationCoordinate2D]] = []
    var utilities: [UtilityItem] = []
}

enum PropertyService {
    static let parcelURL = "https://services.nconemap.gov/secure/rest/services/NC1Map_Parcels/MapServer/1/query"
    static let overpassURLs = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]

    private static func text(_ v: Any?) -> String {
        if let s = v as? String {
            let t = s.trimmingCharacters(in: .whitespacesAndNewlines)
            return ["NONE", "NULL", "N/A"].contains(t.uppercased()) ? "" : t
        }
        if let n = v as? NSNumber { return n.stringValue }
        return ""
    }

    private static func money(_ v: Any?) -> String {
        var d: Double?
        if let n = v as? NSNumber { d = n.doubleValue }
        else if let s = v as? String { d = Double(s) }
        guard let d else { return "" }
        let f = NumberFormatter()
        f.numberStyle = .currency
        f.currencyCode = "USD"
        f.maximumFractionDigits = d == d.rounded() ? 0 : 2
        return f.string(from: NSNumber(value: d)) ?? "$\(Int(d))"
    }

    private static func dateFromMs(_ v: Any?) -> String {
        var d: Double?
        if let n = v as? NSNumber { d = n.doubleValue }
        else if let s = v as? String { d = Double(s) }
        guard let d, d > 1 else { return "" }
        let date = Date(timeIntervalSince1970: d > 1e11 ? d / 1000 : d)
        return AppHTTP.formatDate(date, "yyyy-MM-dd")
    }

    static func queryParcel(_ reportLocation: GeoPoint) async -> (attrs: [String: Any], rings: [[CLLocationCoordinate2D]])? {
        let q = [URLQueryItem(name: "geometry", value: String(format: "%.6f,%.6f", reportLocation.lon, reportLocation.lat)),
                 URLQueryItem(name: "geometryType", value: "esriGeometryPoint"), URLQueryItem(name: "inSR", value: "4326"),
                 URLQueryItem(name: "spatialRel", value: "esriSpatialRelIntersects"), URLQueryItem(name: "outFields", value: "*"),
                 URLQueryItem(name: "returnGeometry", value: "true"), URLQueryItem(name: "outSR", value: "4326"),
                 URLQueryItem(name: "geometryPrecision", value: "6"), URLQueryItem(name: "resultRecordCount", value: "1"), URLQueryItem(name: "f", value: "json")]
        guard let (status, data) = try? await AppHTTP.get(parcelURL, query: q, timeout: 45), status == 200 else { return nil }
        let obj = AppHTTP.json(data)
        guard let feature = (obj["features"] as? [[String: Any]])?.first else { return nil }
        let attrs = feature["attributes"] as? [String: Any] ?? [:]
        var rings: [[CLLocationCoordinate2D]] = []
        if let geom = feature["geometry"] as? [String: Any], let rawRings = geom["rings"] as? [[[Double]]] {
            for ring in rawRings {
                let pts = ring.compactMap { p -> CLLocationCoordinate2D? in
                    guard p.count >= 2 else { return nil }
                    return CLLocationCoordinate2D(latitude: p[1], longitude: p[0])
                }
                if pts.count >= 3 { rings.append(pts) }
            }
        }
        return (attrs, rings)
    }

    static func overpassQuery(lat: Double, lon: Double) -> String {
        let r = 1600
        return "[out:json][timeout:22];(way[\"power\"~\"^(line|minor_line|cable)$\"](around:\(r),\(String(format: "%.6f", lat)),\(String(format: "%.6f", lon)));way[\"man_made\"=\"pipeline\"](around:\(r),\(String(format: "%.6f", lat)),\(String(format: "%.6f", lon)));way[\"man_made\"~\"^(water_works|water_tower|reservoir_covered)$\"](around:\(r),\(String(format: "%.6f", lat)),\(String(format: "%.6f", lon)));node[\"man_made\"~\"^(water_tower|water_works|pumping_station)$\"](around:\(r),\(String(format: "%.6f", lat)),\(String(format: "%.6f", lon)));way[\"waterway\"~\"^(aqueduct|canal)$\"](around:\(r),\(String(format: "%.6f", lat)),\(String(format: "%.6f", lon))););out tags center 100;"
    }

    static func fetchUtilities(lat: Double, lon: Double) async -> [UtilityItem] {
        let query = overpassQuery(lat: lat, lon: lon)
        for base in overpassURLs {
            guard let url = URL(string: base) else { continue }
            var req = URLRequest(url: url)
            req.httpMethod = "POST"
            req.timeoutInterval = 38
            req.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
            req.setValue(AppHTTP.userAgent, forHTTPHeaderField: "User-Agent")
            req.httpBody = ("data=" + AppHTTP.formEncode(query)).data(using: .utf8)
            guard let (data, resp) = try? await URLSession.shared.data(for: req), (resp as? HTTPURLResponse)?.statusCode == 200,
                  let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  let elements = obj["elements"] as? [[String: Any]], !elements.isEmpty else { continue }
            return parseUtilities(elements, lat: lat, lon: lon)
        }
        return []
    }

    static func parseUtilities(_ elements: [[String: Any]], lat: Double, lon: Double) -> [UtilityItem] {
        var out: [UtilityItem] = []
        for el in elements {
            let tags = el["tags"] as? [String: Any] ?? [:]
            guard !tags.isEmpty else { continue }
            let center = el["center"] as? [String: Any] ?? [:]
            let elat = (center["lat"] as? NSNumber)?.doubleValue ?? (el["lat"] as? NSNumber)?.doubleValue
            let elon = (center["lon"] as? NSNumber)?.doubleValue ?? (el["lon"] as? NSNumber)?.doubleValue
            let dist = (elat != nil && elon != nil) ? RadioCatalog.haversine(lat, lon, elat!, elon!) : nil
            func tag(_ k: String) -> String { AppHTTP.collapse((tags[k] as? String) ?? "") }
            let power = tag("power")
            if ["line", "minor_line", "cable"].contains(power) {
                let volt = tag("voltage")
                var voltageText = volt
                if let kv = Double(volt) { voltageText = kv >= 1000 ? String(format: "%.0f kV", kv / 1000) : String(format: "%.0f V", kv) }
                var parts: [String] = [tag("name").isEmpty ? "\(voltageText.isEmpty ? "" : voltageText + " ")power line".trimmingCharacters(in: .whitespaces) : tag("name")]
                if !tag("operator").isEmpty { parts.append(tag("operator")) }
                if !voltageText.isEmpty { parts.append(voltageText) }
                if dist != nil { parts.append(String(format: "%.2f mi away", dist!)) }
                out.append(UtilityItem(name: tag("name").isEmpty ? "Power line" : tag("name"), text: parts.joined(separator: " · "), kind: "power", lat: elat, lon: elon))
            } else if tag("man_made") == "pipeline" {
                let substance = tag("substance").isEmpty ? tag("content") : tag("substance")
                let kindName = substance.lowercased().contains("water") ? "Water pipeline" : (substance.isEmpty ? "Pipeline" : "\(substance.capitalized) pipeline")
                var parts: [String] = [tag("name").isEmpty ? kindName : tag("name")]
                if !substance.isEmpty { parts.append(substance) }
                if !tag("operator").isEmpty { parts.append(tag("operator")) }
                if dist != nil { parts.append(String(format: "%.2f mi away", dist!)) }
                out.append(UtilityItem(name: tag("name").isEmpty ? kindName : tag("name"), text: parts.joined(separator: " · "), kind: "water", lat: elat, lon: elon))
            } else if ["water_works", "water_tower", "pumping_station"].contains(tag("man_made")) || ["aqueduct", "canal"].contains(tag("waterway")) {
                let kindName = ["water_works": "Water works", "water_tower": "Water tower", "pumping_station": "Pumping station", "aqueduct": "Aqueduct", "canal": "Canal"][tag("man_made").isEmpty ? tag("waterway") : tag("man_made")] ?? "Water feature"
                var parts: [String] = [tag("name").isEmpty ? kindName : tag("name")]
                if !tag("operator").isEmpty { parts.append(tag("operator")) }
                if dist != nil { parts.append(String(format: "%.2f mi away", dist!)) }
                out.append(UtilityItem(name: tag("name").isEmpty ? kindName : tag("name"), text: parts.joined(separator: " · "), kind: "water", lat: elat, lon: elon))
            }
        }
        return out.sorted { ($0.kind) < ($1.kind) }
    }

    static func lookup(_ raw: String) async -> PropertyReport {
        let text = AppHTTP.collapse(raw)
        guard !text.isEmpty else { return PropertyReport(error: "Enter a property address, city/ZIP, or 'lat, lon'.") }
        var loc: GeoPoint
        do { loc = try await GeoService.geocode(text) } catch { return PropertyReport(error: error.localizedDescription) }
        async let parcelTask = queryParcel(loc)
        async let utilTask = fetchUtilities(lat: loc.lat, lon: loc.lon)
        let (parcelRes, utils) = await (parcelTask, utilTask)
        var report = PropertyReport(location: loc, utilities: utils)
        let osmURL = String(format: "https://www.openstreetmap.org/?mlat=%.6f&mlon=%.6f#map=16/%.5f/%.5f", loc.lat, loc.lon, loc.lat, loc.lon)
        report.rows.append(PropertyRow(title: "Property location", detail: [loc.address, String(format: "coordinates %.5f, %.5f", loc.lat, loc.lon), "geocoder match \(Int(loc.score))%", "geocoded live via ArcGIS World Geocoder · map: OpenStreetMap"].joined(separator: " · "), url: osmURL))
        if let parcel = parcelRes {
            let a = parcel.attrs
            func g(_ k: String) -> String { PropertyService.text(a[k]) }
            let owner = [g("ownname"), g("ownname2")].filter { !$0.isEmpty }.joined(separator: " & ")
            let mailing = [g("mailadd"), g("maddstname")].filter { !$0.isEmpty }.joined(separator: " ") + (g("mcity").isEmpty ? "" : ", \(g("mcity"))") + " " + [g("mstate"), g("mzip")].filter { !$0.isEmpty }.joined(separator: " ")
            let site = [g("siteadd"), g("scity")].filter { !$0.isEmpty }.joined(separator: ", ")
            let use = [g("parusedsc2"), g("parusedesc")].filter { !$0.isEmpty && $0.uppercased() != "E" }.joined(separator: " — ")
            report.owner = owner; report.parcelID = g("parno"); report.county = g("cntyname"); report.siteAddress = site; report.mailing = AppHTTP.collapse(mailing); report.totalValue = money(a["parval"])
            report.rings = parcel.rings
            var bits: [String] = ["Owner: \(owner.isEmpty ? "not listed" : owner)", "Parcel ID: \(g("parno").isEmpty ? "—" : g("parno"))"]
            if !g("altparno").isEmpty { bits.append("alt ID \(g("altparno"))") }
            if !site.isEmpty { bits.append("site: \(site)") }
            if !g("cntyname").isEmpty { bits.append("\(g("cntyname")) County, \(g("sstate").isEmpty ? "NC" : g("sstate"))") }
            if let acres = a["gisacres"] as? NSNumber { bits.append(String(format: "%.2f acres", acres.doubleValue)) }
            if !use.isEmpty { bits.append("use: \(use)") }
            if !g("subdivisio").isEmpty { bits.append("subdivision: \(g("subdivisio"))") }
            report.rows.append(PropertyRow(title: "Parcel & owner", detail: bits.joined(separator: " · ") + " · live NC OneMap parcel record", url: osmURL))
            if !mailing.isEmpty {
                let mapMail = "https://www.google.com/maps/search/?api=1&query=\(AppHTTP.formEncode(AppHTTP.collapse(mailing)))"
                report.rows.append(PropertyRow(title: "Owner contact (public record)", detail: "Owner: \(owner) · Public mailing address: \(AppHTTP.collapse(mailing)) · Source: \(g("sourceagnt")) · public assessor record — use for lawful contact only", url: mapMail))
            }
            var tax: [String] = []
            let total = money(a["parval"]), land = money(a["landval"]), imp = money(a["improvval"]), assessed = money(a["presentval"])
            if !total.isEmpty { tax.append("Total value \(total)") }
            if !land.isEmpty { tax.append("land \(land)") }
            if !imp.isEmpty { tax.append("improvements \(imp)") }
            if !assessed.isEmpty { tax.append("assessed \(assessed)") }
            if !g("parvaltype").isEmpty { tax.append("(\(g("parvaltype")))") }
            let sale = g("saledatetx").isEmpty ? dateFromMs(a["saledate"]) : g("saledatetx")
            if !sale.isEmpty { tax.append("last sale \(sale)") }
            let transfer = dateFromMs(a["transfdate"]); if !transfer.isEmpty { tax.append("transfer \(transfer)") }
            if !g("sourceref").isEmpty { tax.append("deed \(g("sourceref"))") }
            if !g("sourceagnt").isEmpty { tax.append("source: \(g("sourceagnt"))") }
            if !tax.isEmpty { report.rows.append(PropertyRow(title: "Tax & assessed value", detail: tax.joined(separator: " · ") + " · from the county assessor's live parcel data")) }
            let srcDate = g("sourcedatx").isEmpty ? dateFromMs(a["sourcedate"]) : g("sourcedatx")
            var fresh: [String] = []
            if !srcDate.isEmpty { fresh.append("source data dated \(srcDate)") }
            if !g("reviseyear").isEmpty { fresh.append("assessment year \(g("reviseyear"))") }
            if !g("structyear").isEmpty { fresh.append("year built \(g("structyear"))") }
            fresh.append("pulled live from NC OneMap (county updates vary by county)")
            report.rows.append(PropertyRow(title: "Record freshness", detail: fresh.joined(separator: " · "), url: "https://www.nconemap.gov/"))
            if !parcel.rings.isEmpty {
                let pts = parcel.rings.reduce(0) { $0 + $1.count }
                report.rows.append(PropertyRow(title: "Parcel boundary", detail: "\(parcel.rings.count) boundary ring(s), \(pts) vertices returned with the parcel polygon — drawn live on the map", url: "https://www.nconemap.gov/"))
            }
        } else {
            report.rows.append(PropertyRow(title: "Parcel & owner", detail: "No NC OneMap parcel matched this point. NC OneMap covers North Carolina parcels only; for other states use the county appraisal district / assessor.", url: "https://www.nconemap.gov/"))
        }
        let power = utils.filter { $0.kind == "power" }
        let water = utils.filter { $0.kind == "water" }
        if power.isEmpty {
            report.rows.append(PropertyRow(title: "Power lines nearby", detail: "No power lines mapped in OpenStreetMap within 1 mile. Overhead/underground lines may still exist — check with the utility.", url: osmURL))
        } else {
            let names = power.prefix(4).map { $0.text }.joined(separator: " | ")
            report.rows.append(PropertyRow(title: "Power lines nearby", detail: "\(power.count) mapped power line(s) within 1 mi · \(names) · source: OpenStreetMap contributors", url: osmURL))
            for item in power.prefix(8) { report.rows.append(PropertyRow(title: "Power line", detail: item.text, url: osmURL)) }
        }
        if water.isEmpty {
            report.rows.append(PropertyRow(title: "Water & pipelines nearby", detail: "No water pipelines or water facilities mapped in OpenStreetMap within 1 mile. Water/sewer lines are usually unmapped — check with the local utility.", url: osmURL))
        } else {
            let names = water.prefix(4).map { $0.text }.joined(separator: " | ")
            report.rows.append(PropertyRow(title: "Water & pipelines nearby", detail: "\(water.count) water/pipeline feature(s) within 1 mi · \(names) · source: OpenStreetMap contributors", url: osmURL))
            for item in water.prefix(8) { report.rows.append(PropertyRow(title: "Water / pipeline", detail: item.text, url: osmURL)) }
        }
        report.rows.append(PropertyRow(title: "Dig records (811)", detail: "Before digging call or click NC 811 (8-1-1). Dig/locate tickets are filed with NC811 and are not published per address; request a free locate for underground power, water, gas and telecom lines.", url: "https://www.nc811.org/"))
        let street = String(format: "https://www.google.com/maps/@?api=1&map_action=pano&viewpoint=%.5f,%.5f", loc.lat, loc.lon)
        report.rows.append(PropertyRow(title: "Property imagery & street view", detail: "Owner photos are not public record; use Google Street View / satellite imagery to see the property. The live parcel boundary and owner/tax details come from NC OneMap.", url: street))
        let taxSearch = "https://www.google.com/search?q=\(AppHTTP.formEncode("\(loc.city) \(loc.state) county tax assessor property search"))"
        report.rows.append(PropertyRow(title: "Tax bills & county links", detail: "Tax bills, payment portals, permits and deed recordings are handled by the county tax office / Register of Deeds. Search for this county's official site.", url: taxSearch))
        return report
    }

    static func contextText(_ report: PropertyReport) -> String {
        var lines: [String] = []
        if let loc = report.location { lines.append("Live property & utilities report for \(loc.address) — parcel found: \(report.rows.first(where: { $0.title == "Parcel & owner" })?.detail.contains("Found") == true ? "yes" : "see rows").") }
        for r in report.rows { lines.append("- \(r.title): \(r.detail)" + (r.url.map { " (\($0))" } ?? "")) }
        return String(lines.joined(separator: "\n").prefix(7000))
    }
}

// MARK: - IMEI / TAC lookup

struct ImeiRow: Identifiable, Hashable {
    let id = UUID()
    var title: String
    var detail: String
    var label: String
    var url: String? = nil
    var claimed: Bool = false
}

enum ImeiService {
    static let tacCSV = "https://raw.githubusercontent.com/MoazEb/tac-database/main/tac_full.csv"
    static let backupCSV = "https://raw.githubusercontent.com/rotaryhack/simtel_random_imei/master/tacdb.csv"
    static let ttl: TimeInterval = 7 * 24 * 3600

    static func luhnCheckDigit(_ first14: String) -> String {
        let digits = first14.compactMap { $0.wholeNumberValue }
        guard digits.count == 14 else { return "" }
        var total = 0
        for (i, d) in digits.enumerated() {
            var v = d
            if (14 - i) % 2 == 1 {
                v *= 2
                if v > 9 { v -= 9 }
            }
            total += v
        }
        return String((10 - (total % 10)) % 10)
    }

    static func normalize(_ raw: String) -> (digits: String, kind: String, error: String) {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if text.isEmpty { return ("", "", "Enter an IMEI number (15 digits — dial *#06# on the phone, check the box or SIM tray).") }
        let cleaned = text.replacingOccurrences(of: "[\\s\\-\\.]", with: "", options: .regularExpression)
        guard !cleaned.isEmpty, cleaned.allSatisfy({ $0.isNumber }) else {
            return ("", "", "IMEI can only contain digits (spaces, hyphens and dots are ignored).")
        }
        if cleaned.count == 14 { return (cleaned, "imei14", "") }
        if cleaned.count == 15 { return (cleaned, "imei15", "") }
        if cleaned.count == 16 { return (cleaned, "imeisv", "") }
        return ("", "", "An IMEI has 15 digits (you entered \(cleaned.count)). 14 digits (without the check digit) or a 16-digit IMEISV are also accepted.")
    }

    static func mask(_ digits: String) -> String {
        guard digits.count >= 8 else { return String(repeating: "•", count: digits.count) }
        let prefix = String(digits.prefix(8))
        let suffix = String(digits.suffix(3))
        return prefix + String(repeating: "•", count: max(0, digits.count - 11)) + suffix
    }

    private static func cacheURL() -> URL {
        let dir = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask).first ?? URL(fileURLWithPath: NSTemporaryDirectory())
        return dir.appendingPathComponent("sherlock_tac_full.csv")
    }

    static func tacDatabase() async throws -> URL {
        let url = cacheURL()
        if let attrs = try? FileManager.default.attributesOfItem(atPath: url.path), let mod = attrs[.modificationDate] as? Date,
           Date().timeIntervalSince(mod) < ttl, (attrs[.size] as? NSNumber)?.intValue ?? 0 > 5000 {
            return url
        }
        for remote in [tacCSV, backupCSV] {
            if let (data, resp) = try? await URLSession.shared.data(from: URL(string: remote)!), (resp as? HTTPURLResponse)?.statusCode == 200, data.count > 5000 {
                try? data.write(to: url, options: .atomic)
                return url
            }
        }
        if FileManager.default.fileExists(atPath: url.path) { return url }
        throw NSError(domain: "IMEI", code: 1, userInfo: [NSLocalizedDescriptionKey: "Could not download the open TAC database. Check your internet connection and try again."])
    }

    static func lookup(_ raw: String) async -> [ImeiRow] {
        var rows: [ImeiRow] = []
        let (digits, kind, error) = normalize(raw)
        let link = "https://www.imei.info/"
        if !error.isEmpty {
            rows.append(ImeiRow(title: "IMEI validity", detail: error, label: "Invalid"))
            return rows
        }
        let tac = String(digits.prefix(8))
        let serial = String(digits.dropFirst(8).prefix(6))
        if kind == "imei15" {
            let expected = luhnCheckDigit(String(digits.prefix(14)))
            let check = String(digits.suffix(1))
            if expected == check {
                rows.append(ImeiRow(title: "IMEI validity", detail: "15-digit IMEI passes the Luhn check digit (expected \(expected), got \(check)). TAC \(tac) · serial \(serial.prefix(2))•••• · check digit \(check).", label: "Valid", claimed: true))
            } else {
                rows.append(ImeiRow(title: "IMEI validity", detail: "Check digit fails: the 15th digit should be \(expected) for this IMEI (you entered \(check)). Double-check the number printed on the device/box.", label: "Invalid"))
            }
        } else if kind == "imei14" {
            rows.append(ImeiRow(title: "IMEI validity", detail: "14 digits supplied — the valid 15th check digit would be \(luhnCheckDigit(digits)). TAC \(tac) · serial \(serial.prefix(2))••••.", label: "Missing check digit"))
        } else {
            rows.append(ImeiRow(title: "IMEI validity", detail: "16-digit IMEISV: TAC \(tac) · serial \(serial.prefix(2))•••• · software version \(digits.dropFirst(14)) (IMEISV has no check digit).", label: "IMEISV format"))
        }
        var modelRow: ImeiRow
        do {
            let file = try await tacDatabase()
            let started = Date()
            let content = try String(contentsOf: file, encoding: .utf8)
            let needle = ",\(tac),"
            var found: (brand: String, specs: String)? = nil
            content.enumerateLines { line, stop in
                guard !line.isEmpty else { return }
                if line.hasPrefix("Brand,TAC,SPECS") || line.hasPrefix("Osmocom") { return }
                if line.contains(needle) || line.hasPrefix(tac + ",") {
                    let parts = line.split(separator: ",", maxSplits: 2, omittingEmptySubsequences: false)
                    if parts.count >= 2, parts[1].trimmingCharacters(in: .whitespaces) == tac {
                        let brand = parts[0].trimmingCharacters(in: CharacterSet(charactersIn: "\" "))
                        let specs = parts.count > 2 ? parts[2].trimmingCharacters(in: CharacterSet(charactersIn: "\" ")) : ""
                        found = (brand: brand, specs: specs)
                        stop = true
                    }
                }
            }
            let searchURL = "https://www.google.com/search?q=\(AppHTTP.formEncode((found?.specs.isEmpty == false ? (found!.brand + " " + found!.specs) : tac) + " specs"))"
            if let f = found {
                let desc = [f.brand, f.specs].filter { !$0.isEmpty }.joined(separator: " ")
                modelRow = ImeiRow(title: "Device model", detail: "\(desc) · TAC \(tac) · brand \(f.brand.isEmpty ? "unknown" : f.brand) · open TAC database (GitHub MoazEb/tac-database)", label: "Found", url: searchURL, claimed: true)
            } else {
                modelRow = ImeiRow(title: "Device model", detail: "TAC \(tac) is not in the open TAC database. The device may be newer, regional or use an unallocated TAC. Try the manual check links below.", label: "Not listed")
            }
            rows.append(modelRow)
            rows.append(ImeiRow(title: "Device specs & phone details", detail: "Search specifications, release date, bands and photos for this device (Google / GSMArena).", label: "Search link", url: searchURL))
            _ = started
        } catch {
            rows.append(ImeiRow(title: "Device model", detail: "TAC database unavailable: \((error as NSError).localizedDescription)", label: "Unavailable"))
        }
        rows.append(ImeiRow(title: "TAC breakdown", detail: "TAC \(tac) (first 8 digits = Type Allocation Code / brand+model) · serial \(serial.prefix(2))•••• (6 digits, masked) · full IMEI \(mask(digits)). IMEIs do not reveal the owner's name or phone number.", label: "Info"))
        rows.append(ImeiRow(title: "Manual IMEI check", detail: "Open imei.info for carrier/blacklist/status checks and model confirmation (third-party service; some checks require its own account).", label: "Check link", url: "https://www.imei.info/?imei=\(digits.prefix(15))"))
        rows.append(ImeiRow(title: "Carrier & blacklist status", detail: "Carrier blacklist / activation-lock status is not available from public keyless APIs. Check with the carrier, Swappa's IMEI checker, Apple/Google activation-lock pages, or a GSMA-authorised service before buying a used phone.", label: "Manual check", url: "https://swappa.com/imei/check"))
        return rows
    }
}

// MARK: - N.C. Forest Service burn permits

struct BurnLocation: Equatable {
    var address: String
    var city: String
    var state: String
    var zip: String
    var lat: Double
    var lon: Double
    var county: String
    var inNC: Bool
    var isRowan: Bool
    var note: String
}

struct BurnPermitResult {
    var ok = false
    var status = "error"   // issued | review | rejected | error
    var message = ""
    var permitNumber = ""
    var responseURL = ""
    var responseText = ""
    var links: [(label: String, url: String)] = []
    var errors: [String] = []
}

enum BurnPermitService {
    static let base = "https://apps.ncagr.gov/burnpermits"
    static let ncCounties = ["Alamance", "Alexander", "Alleghany", "Anson", "Ashe", "Avery", "Beaufort", "Bertie", "Bladen", "Brunswick", "Buncombe", "Burke", "Cabarrus", "Caldwell", "Camden", "Carteret", "Caswell", "Catawba", "Chatham", "Cherokee", "Chowan", "Clay", "Cleveland", "Columbus", "Craven", "Cumberland", "Currituck", "Dare", "Davidson", "Davie", "Duplin", "Durham", "Edgecombe", "Forsyth", "Franklin", "Gaston", "Gates", "Graham", "Granville", "Greene", "Guilford", "Halifax", "Harnett", "Haywood", "Henderson", "Hertford", "Hoke", "Hyde", "Iredell", "Jackson", "Johnston", "Jones", "Lee", "Lenoir", "Lincoln", "Macon", "Madison", "Martin", "McDowell", "Mecklenburg", "Mitchell", "Montgomery", "Moore", "Nash", "New Hanover", "Northampton", "Onslow", "Orange", "Pamlico", "Pasquotank", "Pender", "Perquimans", "Person", "Pitt", "Polk", "Randolph", "Richmond", "Robeson", "Rockingham", "Rowan", "Rutherford", "Sampson", "Scotland", "Stanly", "Stokes", "Surry", "Swain", "Transylvania", "Union", "Vance", "Wake", "Warren", "Washington", "Watauga", "Wayne", "Wilkes", "Wilson", "Yadkin", "Yancey"]
    static let materials: [(key: String, label: String)] = [
        ("leaves", "Leaves & yard trimmings"), ("grass", "Grass, weeds & clippings"), ("ground", "Ground cover / forest litter"),
        ("branches", "Branches, limbs & pine straw"), ("other", "Other plant growth only (explain in comments)"),
    ]

    static func materialsText() -> String { materials.map { "• \($0.label)" }.joined(separator: "\n") }

    static func portalDate(_ d: Date) -> String {
        let c = Calendar.current.dateComponents([.month, .day, .year], from: d)
        return "\(c.month ?? 1)/\(c.day ?? 1)/\(c.year ?? 2026)"
    }

    static func availableDates(from base: Date = Date()) -> [String] {
        (0..<30).compactMap { Calendar.current.date(byAdding: .day, value: $0, to: base) }.map { portalDate($0) }
    }

    static func parseMDY(_ text: String) -> Date? {
        let m = text.trimmingCharacters(in: .whitespaces).components(separatedBy: "/")
        guard m.count == 3, let mo = Int(m[0]), let d = Int(m[1]), let y = Int(m[2]) else { return nil }
        var comps = DateComponents(); comps.month = mo; comps.day = d; comps.year = y
        return Calendar.current.date(from: comps)
    }

    static func locate(_ address: String) async throws -> BurnLocation {
        let g = try await GeoService.geocode(address, usOnly: true)
        let c = try await GeoService.county(lat: g.lat, lon: g.lon)
        let inNC = c.stateFips == "37"
        let rowan = c.county.lowercased() == "rowan" && inNC
        let note: String
        if !inNC { note = "This address is outside North Carolina — the N.C. Forest Service online permit system only issues North Carolina permits." }
        else if rowan { note = "Rowan County, NC — you can apply here with the N.C. Forest Service online permit. If you are inside a city or town, also check local municipal requirements with the Rowan County Fire Marshal or your town office." }
        else { note = "\(c.county) County, NC — N.C. Forest Service permits are issued statewide; you can continue with this county." }
        return BurnLocation(address: g.address, city: g.city, state: g.state.isEmpty ? "NC" : g.state, zip: g.zip, lat: g.lat, lon: g.lon, county: c.county, inNC: inNC, isRowan: rowan, note: note)
    }

    static func fetchFormDates(county: String) async -> [String] {
        let session = AppHTTP.makeSession(timeout: 22)
        guard let (code, data) = try? await AppHTTP.get(base + "/", timeout: 20, session: session), code == 200 else { return [] }
        _ = data
        guard let (_, body, _) = try? await AppHTTP.postForm(base + "/processcounty.asp", fields: ["county": county, "Submit": "Go!"], timeout: 22, session: session, referer: base + "/") else { return [] }
        let html = String(data: body, encoding: .utf8) ?? ""
        guard let sel = html.firstMatch("<select[^>]+name=\"datestart\"[^>]*>([\\s\\S]*?)</select>") else { return [] }
        return sel[1].allMatches("<option[^>]*value=\"([^\"]+)\"").map { AppHTTP.collapse($0[1]) }.filter { !$0.isEmpty }
    }

    static func validate(fields: [String: String], materials selected: Set<String>, allowedDates: [String]?) -> [String] {
        var errors: [String] = []
        func g(_ k: String) -> String { AppHTTP.collapse(fields[k] ?? "") }
        if g("first_name").isEmpty { errors.append("First name is required.") }
        if g("last_name").isEmpty { errors.append("Last name is required.") }
        if g("community").count < 2 { errors.append("Nearest community (city / town / village) is required.") }
        if g("landmark").count < 3 { errors.append("Enter an easily identifiable landmark or road intersection near the burn site.") }
        if g("street").count < 3 { errors.append("Street address of the burn site is required.") }
        if g("town").count < 2 { errors.append("Town / city of the burn site is required.") }
        if g("zipcode").range(of: "^\\d{5}$", options: .regularExpression) == nil { errors.append("Enter a valid 5-digit ZIP code.") }
        if g("email").range(of: "^[A-Za-z0-9._%+\\-]+@[A-Za-z0-9.\\-]+\\.[A-Za-z]{2,}$", options: .regularExpression) == nil { errors.append("Enter a valid email address.") }
        let phone = g("phone").filter { $0.isNumber }
        if phone.count < 10 { errors.append("Enter a 10-digit phone number.") }
        guard let miles = Double(g("miles")), miles > 0, miles <= 60 else { errors.append("Enter the number of miles from the landmark (0–60, e.g. 1.5)."); return errors }
        guard let acres = Double(g("acres")), acres > 0, acres <= 2000 else { errors.append("Enter the number of acres to be burned (e.g. 0.25)."); return errors }
        guard let start = parseMDY(g("datestart")), let end = parseMDY(g("dateend")) else { errors.append("Choose valid start and end dates."); return errors }
        if end < start { errors.append("The end date must be on or after the start date.") }
        let today = Calendar.current.startOfDay(for: Date())
        if start < today { errors.append("The start date cannot be in the past.") }
        if let days = Calendar.current.dateComponents([.day], from: today, to: end).day, days > 30 { errors.append("Online permits are valid for up to 30 days from today — choose a date within 30 days.") }
        if let allowedDates {
            if !allowedDates.contains(g("datestart")) { errors.append("The official form is not offering \(g("datestart")) as a start date right now.") }
            if !allowedDates.contains(g("dateend")) { errors.append("The official form is not offering \(g("dateend")) as an end date right now.") }
        }
        if selected.isEmpty { errors.append("Select at least one thing you will burn (only plant growth is allowed).") }
        return errors
    }

    static func submit(fields rawFields: [String: String], county: String, materials selected: Set<String>, certification: Bool, allowedDates: [String]?) async -> BurnPermitResult {
        var result = BurnPermitResult()
        guard certification else {
            result.message = "You must certify that the information is true and that you will follow the burning rules before submitting."
            result.errors = [result.message]
            return result
        }
        let slug = ncCounties.first(where: { $0.lowercased() == county.lowercased().replacingOccurrences(of: " County", with: "") }) ?? ""
        guard !slug.isEmpty else { result.message = "Choose a North Carolina county where you will burn."; result.errors = [result.message]; return result }
        let errors = validate(fields: rawFields, materials: selected, allowedDates: allowedDates)
        if !errors.isEmpty { result.errors = errors; result.message = errors.joined(separator: " "); return result }
        let session = AppHTTP.makeSession(timeout: 32)
        guard let (code, _) = try? await AppHTTP.get(base + "/", timeout: 22, session: session), code == 200 else {
            result.message = "Could not reach the N.C. Forest Service burning-permit service."; result.errors = [result.message]; return result
        }
        guard let (_, body1, _) = try? await AppHTTP.postForm(base + "/processcounty.asp", fields: ["county": slug, "Submit": "Go!"], timeout: 25, session: session, referer: base + "/") else {
            result.message = "Could not open the N.C. Forest Service permit form."; result.errors = [result.message]; return result
        }
        let formHTML = String(data: body1, encoding: .utf8) ?? ""
        guard formHTML.contains("permit_process") else {
            result.message = "The N.C. Forest Service did not return its permit form right now."; result.errors = [result.message]; return result
        }
        if let sel = formHTML.firstMatch("<select[^>]+name=\"datestart\"[^>]*>([\\s\\S]*?)</select>") {
            let dates = sel[1].allMatches("<option[^>]*value=\"([^\"]+)\"").map { AppHTTP.collapse($0[1]) }
            if !dates.isEmpty {
                if !dates.contains(AppHTTP.collapse(rawFields["datestart"] ?? "")) || !dates.contains(AppHTTP.collapse(rawFields["dateend"] ?? "")) {
                    result.message = "The official form is currently offering \(dates.first ?? "") – \(dates.last ?? ""). Update your start and end dates and try again."
                    result.errors = [result.message]; return result
                }
            }
        }
        var payload: [String: String] = ["county": slug]
        for key in ["first_name", "last_name", "community", "miles", "landmark", "datestart", "dateend", "acres", "comments", "street", "town", "zipcode", "email", "phone"] {
            payload[key] = AppHTTP.collapse(rawFields[key] ?? "")
        }
        payload["phone"] = AppHTTP.collapse(rawFields["phone"] ?? "").filter { $0.isNumber }
        payload["zipcode"] = String(AppHTTP.collapse(rawFields["zipcode"] ?? "").prefix(5))
        for item in BurnPermitService.materials where selected.contains(item.key) { payload[item.key] = item.key }
        guard let (httpStatus, body2, finalURL) = try? await AppHTTP.postForm(base + "/permit_process.asp", fields: payload, timeout: 35, session: session, referer: base + "/burn_standard.asp") else {
            result.message = "Submitting to the N.C. Forest Service failed. Check your connection and try again."; result.errors = [result.message]; return result
        }
        let html = String(data: body2, encoding: .utf8) ?? ""
        let text = AppHTTP.htmlToText(html)
        let low = text.lowercased()
        result.responseURL = finalURL?.absoluteString ?? (base + "/permit_process.asp")
        result.responseText = String(text.prefix(2400))
        for m in html.allMatches("<a[^>]+href=\"([^\"]+)\"[^>]*>([\\s\\S]*?)</a>") where result.links.count < 8 {
            let href = AppHTTP.decodeEntities(m[1]); let label = AppHTTP.htmlToText(m[2])
            if !label.isEmpty, !result.links.contains(where: { $0.url == href }) { result.links.append((label: String(label.prefix(70)), url: href)) }
        }
        for pat in ["permit\\s*(?:number|no\\.?|#|id)\\s*[:#]?\\s*([A-Z0-9][A-Z0-9\\-]{2,})", "(?:authorization|confirmation)\\s*(?:number|no\\.?|#|code)\\s*[:#]?\\s*([A-Z0-9][A-Z0-9\\-]{2,})", "permit\\s+([A-Z0-9]{6,})"] {
            if let m = text.firstMatch(pat) { result.permitNumber = m[1].trimmingCharacters(in: .whitespaces); break }
        }
        let successKeys = ["permit number", "permit no", "permit #", "permit has been issued", "permit is issued", "your permit has", "print your permit", "burn permit number", "authorization number"]
        let errorKeys = ["not valid", "invalid", "error", "please enter", "please provide", "is required", "denied", "could not", "try again", "not allowed", "must be", "failed", "outside the"]
        let hasSuccess = successKeys.contains(where: { low.contains($0) })
        let hasError = errorKeys.contains(where: { low.contains($0) })
        if hasSuccess && !hasError {
            result.ok = true; result.status = "issued"; result.message = "Permit issued by the N.C. Forest Service" + (result.permitNumber.isEmpty ? "" : " — permit #\(result.permitNumber)") + "."
        } else if hasError && !hasSuccess {
            result.ok = false; result.status = "rejected"; result.message = String(text.prefix(900))
            if result.message.isEmpty { result.message = "The N.C. Forest Service did not accept the application (HTTP \(httpStatus))." }
        } else if hasSuccess {
            result.ok = true; result.status = "issued"; result.message = "Permit issued" + (result.permitNumber.isEmpty ? "" : " — permit #\(result.permitNumber)") + "."
        } else {
            result.ok = false; result.status = "review"; result.message = "Application submitted — review the official N.C. Forest Service response below."
        }
        return result
    }
}
