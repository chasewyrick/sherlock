import Foundation

// MARK: - Geocoding (ArcGIS World Geocoder + U.S. Census county lookup)

struct GeoPoint: Equatable {
    var address: String
    var lat: Double
    var lon: Double
    var city: String
    var state: String
    var zip: String
    var score: Double
    var type: String
    var county: String = ""
    var stateFips: String = ""
}

enum GeoService {
    static func geocode(_ raw: String, usOnly: Bool = false) async throws -> GeoPoint {
        let text = AppHTTP.collapse(raw)
        guard !text.isEmpty else { throw NSError(domain: "Geo", code: 1, userInfo: [NSLocalizedDescriptionKey: "Enter an address, city or ZIP code."]) }
        var q = [URLQueryItem(name: "SingleLine", value: text), URLQueryItem(name: "f", value: "json"),
                 URLQueryItem(name: "maxLocations", value: "1"),
                 URLQueryItem(name: "outFields", value: "Match_addr,Addr_type,City,RegionAbbr,Postal,CountryCode")]
        if usOnly { q.append(URLQueryItem(name: "countryCode", value: "USA")) }
        let (status, data) = try await AppHTTP.get("https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates", query: q, timeout: 18)
        guard status == 200, let cand = (AppHTTP.json(data)["candidates"] as? [[String: Any]])?.first,
              let loc = cand["location"] as? [String: Any],
              let x = (loc["x"] as? NSNumber)?.doubleValue, let y = (loc["y"] as? NSNumber)?.doubleValue else {
            throw NSError(domain: "Geo", code: 2, userInfo: [NSLocalizedDescriptionKey: "Could not locate “\(text)”. Try a full street address, city and state, or ZIP code."])
        }
        let attrs = cand["attributes"] as? [String: Any] ?? [:]
        return GeoPoint(address: AppHTTP.collapse((cand["address"] as? String) ?? (attrs["Match_addr"] as? String) ?? text),
                        lat: y, lon: x, city: AppHTTP.collapse((attrs["City"] as? String) ?? ""),
                        state: AppHTTP.collapse((attrs["RegionAbbr"] as? String) ?? ""), zip: AppHTTP.collapse((attrs["Postal"] as? String) ?? ""),
                        score: (cand["score"] as? NSNumber)?.doubleValue ?? 0, type: AppHTTP.collapse((attrs["Addr_type"] as? String) ?? ""))
    }

    static func county(lat: Double, lon: Double) async throws -> (county: String, stateFips: String) {
        let q = [URLQueryItem(name: "x", value: String(format: "%.6f", lon)), URLQueryItem(name: "y", value: String(format: "%.6f", lat)),
                 URLQueryItem(name: "benchmark", value: "Public_AR_Current"), URLQueryItem(name: "vintage", value: "Current_Current"),
                 URLQueryItem(name: "layers", value: "Counties"), URLQueryItem(name: "format", value: "json")]
        let (status, data) = try await AppHTTP.get("https://geocoding.geo.census.gov/geocoder/geographies/coordinates", query: q, timeout: 15)
        guard status == 200 else { throw URLError(.badServerResponse) }
        let result = AppHTTP.json(data)["result"] as? [String: Any] ?? [:]
        let geos = (result["geographies"] as? [String: Any])?["Counties"] as? [[String: Any]] ?? []
        guard let g = geos.first else {
            throw NSError(domain: "Geo", code: 3, userInfo: [NSLocalizedDescriptionKey: "Could not determine the county for that location (U.S. addresses only)."])
        }
        let county = AppHTTP.collapse((g["NAME"] as? String) ?? "").replacingOccurrences(of: " County", with: "")
        return (county, (g["STATE"] as? String) ?? "")
    }
}

// MARK: - Courts (CourtListener + NC Appellate Courts)

struct CourtHit: Identifiable, Hashable {
    let id = UUID()
    var title: String
    var snippet: String
    var source: String
    var kind: String
    var date: String
    var url: String
    var docket: String
    var status: String
    var citation: String
    var docketSheetURL: String = ""
    var ordersURL: String = ""
    var extraLinks: [String] = []
}

struct CourtResult {
    var query: String
    var docketMode: Bool
    var ncAppellate: [CourtHit] = []
    var ncTotal: Int = 0
    var opinions: [CourtHit] = []
    var dockets: [CourtHit] = []
    var errors: [String] = []
    var elapsed: Double = 0
    var allHits: [CourtHit] { ncAppellate + opinions + dockets }

    func contextText() -> String {
        var lines = ["Court case lookup for: \(query)" + (docketMode ? " (docket/case number)" : " (name / keyword)")]
        if !errors.isEmpty { lines.append("Source errors: " + errors.joined(separator: "; ")) }
        func add(_ label: String, _ items: [CourtHit], _ note: String = "") {
            guard !items.isEmpty else { return }
            lines.append("\n\(label) (\(items.count) shown\(note.isEmpty ? "" : ", " + note)):")
            for h in items.prefix(8) {
                var bits = [h.title]
                if !h.docket.isEmpty { bits.append("docket \(h.docket)") }
                if !h.date.isEmpty { bits.append(h.date) }
                if !h.citation.isEmpty { bits.append(h.citation) }
                if !h.status.isEmpty { bits.append(h.status) }
                lines.append("- " + bits.joined(separator: " · ") + (h.url.isEmpty ? "" : " — \(h.url)"))
                if !h.snippet.isEmpty { lines.append("  " + String(h.snippet.prefix(220))) }
            }
        }
        add("NC Appellate Courts", ncAppellate, "\(ncTotal) total results")
        add("CourtListener opinions", opinions)
        add("CourtListener dockets / RECAP", dockets)
        lines.append("\nTrial-court case files (criminal, civil, estates) live in the NC eCourts Portal (https://portal-nc.tylertech.cloud/Portal/) and county Clerk of Superior Court offices; criminal sentences are also on the Offenders page (NC DAC).")
        return String(lines.joined(separator: "\n").prefix(7500))
    }
}

enum CourtService {
    static let clBase = "https://www.courtlistener.com/"
    static let ncBase = "https://www.ncappellatecourts.org"
    /// CourtListener's CDN rejects non-browser user agents (HTTP 403), so public page/search requests use a Safari UA.
    static let webHeaders = ["User-Agent": SherlockEngine.userAgent, "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"]

    static func looksLikeDocket(_ raw: String) -> Bool {
        let q = AppHTTP.collapse(raw).uppercased().replacingOccurrences(of: " ", with: "")
        let patterns = ["^[A-Z]{1,4}\\d{2,4}-\\d{1,6}$", "^\\d{1,2}[-:][A-Z]{2,4}-\\d{1,6}$", "^\\d{1,2}-\\d{1,6}$",
                        "^\\d:\\d{2}-(?:CV|CR|BK|MJ|MD|MC|AP|CIV|CRIM)-\\d+$", "^[A-Z]{2,5}-\\d{2}-\\d{1,6}$"]
        return patterns.contains { q.range(of: $0, options: .regularExpression) != nil }
    }

    static func parseCourtListener(_ html: String) -> [CourtHit] {
        var hits: [CourtHit] = []
        for m in html.allMatches("<article[^>]*>([\\s\\S]*?)</article>") {
            let block = m[1]
            var href = "", title = ""
            if let a = block.firstMatch("<a[^>]+class=\"visitable\"[^>]+href=\"([^\"]+)\"[^>]*>([\\s\\S]*?)</a>") {
                href = AppHTTP.decodeEntities(a[1]); title = AppHTTP.htmlToText(a[2])
            } else if let a = block.firstMatch("<a[^>]+href=\"((?:https?://[^\"]*)?/(?:opinion|docket|oral-argument|recap)/[^\"]+)\"[^>]*>([\\s\\S]*?)</a>") {
                href = AppHTTP.decodeEntities(a[1]); title = AppHTTP.htmlToText(a[2])
            }
            guard !title.isEmpty, !href.isEmpty else { continue }
            var url = href.hasPrefix("http") ? href : clBase + href.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
            if let qi = url.firstIndex(of: "?") { url = String(url[..<qi]) }
            let date = block.firstMatch("Date Filed:</span>\\s*(?:<time[^>]*>)?\\s*([\\s\\S]*?)</(?:time|span)>").map { AppHTTP.htmlToText($0[1]) } ?? ""
            let status = block.firstMatch("Status:</span>\\s*<span[^>]*>([\\s\\S]*?)</span>").map { AppHTTP.htmlToText($0[1]) } ?? ""
            let citation = block.firstMatch("Citations:\\s*</span>\\s*<span[^>]*>([\\s\\S]*?)</span>").map { AppHTTP.htmlToText($0[1]) } ?? ""
            let docket = block.firstMatch("Docket Number:</span>\\s*<span[^>]*>([\\s\\S]*?)</span>").map { AppHTTP.htmlToText($0[1]) } ?? ""
            var snippet = ""
            if let p = block.firstMatch("<p[^>]*>([\\s\\S]*?)</p>") { snippet = AppHTTP.clip(AppHTTP.htmlToText(p[1]), 360) }
            if snippet.isEmpty { snippet = AppHTTP.collapse([citation, status].filter { !$0.isEmpty }.joined(separator: " · ")) }
            let kind: String
            if href.contains("/opinion/") { kind = "Opinion" }
            else if href.contains("/docket/") || href.contains("/recap/") { kind = "Docket / case documents" }
            else if href.contains("/oral-argument/") { kind = "Oral argument" }
            else { kind = "Case" }
            hits.append(CourtHit(title: title, snippet: snippet, source: "CourtListener", kind: kind, date: date, url: url,
                                 docket: docket, status: status, citation: citation))
        }
        return hits
    }

    static func searchCourtListener(_ query: String, type: String) async throws -> [CourtHit] {
        let (status, data) = try await AppHTTP.get(clBase, query: [URLQueryItem(name: "q", value: query), URLQueryItem(name: "type", value: type)], headers: webHeaders, timeout: 26)
        guard status == 200 else { throw NSError(domain: "Courts", code: status, userInfo: [NSLocalizedDescriptionKey: "CourtListener answered HTTP \(status)"]) }
        let html = String(data: data, encoding: .utf8) ?? ""
        return Array(parseCourtListener(html).prefix(10))
    }

    static func parseNCAppellate(_ html: String) -> (Int, [CourtHit]) {
        let text = AppHTTP.htmlToText(html)
        var total = 0
        if let m = text.firstMatch("([\\d,]+)\\s+results?\\b"), let n = Int(m[1].replacingOccurrences(of: ",", with: "")) { total = n }
        var hits: [CourtHit] = []
        let headings = html.allMatches("<h4[^>]*>([\\s\\S]*?)</h4>")
        for (i, h) in headings.enumerated() {
            let htxt = AppHTTP.htmlToText(h[1])
            guard let mm = htxt.firstMatch("^([A-Za-z0-9]+(?:-[A-Za-z0-9]+)+)\\s*:\\s*(.+)$") else { continue }
            let docket = mm[1]
            let title = AppHTTP.collapse(mm[2])
            let restricted = title.lowercased().contains("restricted case")
            let url = "\(ncBase)/search-results.php?sDocketSearch=\(docket.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? docket)&exact=1"
            // slice from this heading to the next heading to find links
            let ns = html as NSString
            let start = h[0].utf16.count > 0 ? 0 : 0
            _ = start
            let blockEnd = i + 1 < headings.count ? headings[i + 1][0] : ""
            _ = blockEnd
            var hit = CourtHit(title: "\(docket) — \(title)", snippet: "", source: "NC Appellate Courts eFiling", kind: "Appellate case", date: "", url: url,
                               docket: docket, status: restricted ? "Restricted (not available online)" : "Public docket", citation: "")
            _ = ns
            hits.append(hit)
        }
        // Extract docket-sheet / orders / filed-document links in document order, assigning them to the preceding case heading.
        var current = -1
        let tokenPattern = "(<h4[^>]*>[\\s\\S]*?</h4>)|<a[^>]+href=\"([^\"]+)\"[^>]*>([\\s\\S]*?)</a>"
        if let regex = try? NSRegularExpression(pattern: tokenPattern, options: [.caseInsensitive]) {
            let ns = html as NSString
            for m in regex.matches(in: html, range: NSRange(location: 0, length: ns.length)) {
                if m.range(at: 1).location != NSNotFound {
                    current = hits.firstIndex(where: { !$0.docket.isEmpty && AppHTTP.htmlToText(ns.substring(with: m.range(at: 1))).hasPrefix($0.docket + " ") }) ?? current
                    if current == -1 {
                        // fall back: find next matching case by order
                        let textH = AppHTTP.htmlToText(ns.substring(with: m.range(at: 1)))
                        current = hits.firstIndex(where: { textH.contains($0.docket) }) ?? current
                    }
                    continue
                }
                guard current >= 0, current < hits.count, m.range(at: 2).location != NSNotFound else { continue }
                let href = AppHTTP.decodeEntities(ns.substring(with: m.range(at: 2)))
                let label = AppHTTP.htmlToText(ns.substring(with: m.range(at: 3)))
                let abs = href.hasPrefix("http") ? href : ncBase + "/" + href.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
                if href.contains("dockets.php") && hits[current].docketSheetURL.isEmpty {
                    hits[current].docketSheetURL = abs
                } else if href.contains("orders.php") && hits[current].ordersURL.isEmpty {
                    hits[current].ordersURL = abs
                } else if href.contains("show-file.php") && hits[current].extraLinks.count < 8 && !label.isEmpty {
                    hits[current].extraLinks.append("\(String(label.prefix(70))) — \(abs)")
                }
            }
        }
        return (total, hits)
    }

    static func searchNCAppellate(_ query: String) async throws -> (Int, [CourtHit]) {
        let q = AppHTTP.collapse(query)
        var params: [URLQueryItem] = []
        if looksLikeDocket(q) {
            params = [URLQueryItem(name: "sDocketSearch", value: q.uppercased()), URLQueryItem(name: "exact", value: "1")]
        } else {
            params = [URLQueryItem(name: "party", value: q), URLQueryItem(name: "exact", value: "0")]
        }
        let (status, data) = try await AppHTTP.get("\(ncBase)/search-results.php", query: params, timeout: 42)
        guard status == 200 else { throw NSError(domain: "Courts", code: status, userInfo: [NSLocalizedDescriptionKey: "NC Appellate Courts answered HTTP \(status)"]) }
        let html = String(data: data, encoding: .utf8) ?? ""
        if html.contains("Just a moment") && !html.contains("Search Results") {
            throw NSError(domain: "Courts", code: 403, userInfo: [NSLocalizedDescriptionKey: "NC Appellate Courts site is behind a browser challenge right now"])
        }
        let (total, hits) = parseNCAppellate(html)
        return (total, Array(hits.prefix(12)))
    }

    static func lookup(_ raw: String) async -> CourtResult {
        let q = AppHTTP.collapse(raw)
        var result = CourtResult(query: q, docketMode: looksLikeDocket(q))
        guard !q.isEmpty else { result.errors.append("Enter a case number or name."); return result }
        let t0 = Date()
        async let ncTask: (Int, [CourtHit], String) = {
            do { let (t, h) = try await searchNCAppellate(q); return (t, h, "") }
            catch { return (0, [], "NC Appellate Courts: \(error.localizedDescription)") }
        }()
        async let opTask: ([CourtHit], String) = {
            do { return (try await searchCourtListener(q, type: "o"), "") }
            catch { return ([], "CourtListener opinions: \(error.localizedDescription)") }
        }()
        async let dkTask: ([CourtHit], String) = {
            do { return (try await searchCourtListener(q, type: "r"), "") }
            catch { return ([], "CourtListener dockets: \(error.localizedDescription)") }
        }()
        let (ncTotal, ncHits, ncErr) = await ncTask
        let (ops, opErr) = await opTask
        let (dks, dkErr) = await dkTask
        result.ncTotal = ncTotal; result.ncAppellate = ncHits; result.opinions = ops; result.dockets = dks
        for e in [ncErr, opErr, dkErr] where !e.isEmpty { result.errors.append(e) }
        result.elapsed = Date().timeIntervalSince(t0)
        return result
    }
}

// MARK: - Register of Deeds (Rowan County Cott eSearch + user portals)

struct DeedPortal: Identifiable, Codable, Hashable {
    var id: String
    var name: String
    var state: String
    var county: String
    var city: String
    var url: String
    var cottBase: String
    var note: String
    var custom: Bool?
    var live: Bool { !cottBase.isEmpty && !cottBase.contains("google.com") }
    var subtitle: String { [county.isEmpty ? "" : "\(county) County", state].filter { !$0.isEmpty }.joined(separator: ", ") }
}

struct DeedRow: Identifiable, Hashable {
    let id = UUID()
    var date: String
    var index: String
    var kind: String
    var grantors: [String]
    var grantees: [String]
    var description: String
    var bookPage: String
    var ref: String
    var amount: String
    var flagged: Bool
    var title: String { "\(kind.isEmpty ? "Document" : kind) · \(date.isEmpty ? "n.d." : date)" + (bookPage.isEmpty ? "" : " · Book/Page \(bookPage)") }
    var detail: String {
        var parts: [String] = []
        if !grantors.isEmpty { parts.append("Grantor: " + grantors.prefix(4).joined(separator: "; ")) }
        if !grantees.isEmpty { parts.append("Grantee: " + grantees.prefix(4).joined(separator: "; ")) }
        if !description.isEmpty { parts.append("Description: " + description) }
        if !bookPage.isEmpty { parts.append("Book/Page: " + bookPage) }
        if !ref.isEmpty { parts.append("Ref: " + ref) }
        if !amount.isEmpty { parts.append("Consideration: " + amount) }
        if flagged { parts.append("Flagged: living will / advance directive / POA match") }
        return parts.joined(separator: " · ")
    }
}

struct DeedSearchResult {
    var ok = false
    var rows: [DeedRow] = []
    var allRows: [DeedRow] = []
    var total = 0
    var message = ""
    var elapsed: Double = 0
    var portal: DeedPortal
    var query = ""
    var nameLast = ""
    var nameFirst = ""
    var filterAdvance = true

    func contextText() -> String {
        var lines = ["Register of Deeds search — \(portal.name) (\(portal.subtitle)). Query: \(query) (first name: \(nameFirst)); filter living wills/advance directives: \(filterAdvance ? "on" : "off"); total index matches: \(total); shown: \(rows.count)."]
        if !message.isEmpty { lines.append("Portal message: " + String(message.prefix(300))) }
        for (i, r) in rows.prefix(12).enumerated() { lines.append("\(i + 1). \(r.title) — \(r.detail)") }
        if filterAdvance { lines.append("Note: the advance-directive filter flags rows whose index kind is P/A, DECL or WILL, or whose description mentions living will / advance directive / health care / physician / life support.") }
        lines.append("Recorded index entries are not the full document text; certified copies come from the Register of Deeds. A living will is a healthcare document — confirm current wishes and any revocation with the family/attending physician and the Register of Deeds.")
        return String(lines.joined(separator: "\n").prefix(7000))
    }
}

enum DeedsService {
    static let cottPath = "/external/LandRecords/protected/v4"
    static let advanceKeywords = ["LIVING WILL", "ADVANCE", "ADV DIR", "HEALTH CARE", "HEALTHCARE", "PHYSICIAN", "LIFE SUPPORT", "RIGHT TO DIE", "DECLARATION", "HCPOA", "MEDICAL", "COMFORT CARE", "DNR"]
    static let builtin: [DeedPortal] = [
        DeedPortal(id: "rowan-nc", name: "Rowan County Register of Deeds (NC)", state: "NC", county: "Rowan", city: "Salisbury",
                   url: "https://rod.rowancountync.gov/", cottBase: "https://rod.rowancountync.gov",
                   note: "Cott eSearch guest access · live in-app name, date-range and index search · deeds, deeds of trust, powers of attorney, declarations and other recorded documents. Document images may require a paid copy from the Register of Deeds."),
        DeedPortal(id: "nc-statutes-advance", name: "NC Advance Directives statutes (Ch. 32A)", state: "NC", county: "", city: "",
                   url: "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_32A.html", cottBase: "",
                   note: "Official text of North Carolina's advance directives laws (living wills, health care powers of attorney, natural death). Reference only — opens in your browser."),
        DeedPortal(id: "nc-county-rod-finder", name: "Find another NC county Register of Deeds", state: "NC", county: "", city: "",
                   url: "https://www.google.com/search?q=North+Carolina+county+Register+of+Deeds+online+records+search", cottBase: "",
                   note: "Directory search for the 100 NC county Register of Deeds offices. Add your county's portal with “＋ Add your own” to keep it here."),
        DeedPortal(id: "us-recorder-finder", name: "Find your county recorder (any U.S. state)", state: "US", county: "", city: "",
                   url: "https://www.google.com/search?q=county+recorder+of+deeds+official+records+search", cottBase: "",
                   note: "Use this to locate your county's official recorded-documents portal, then add it with its state, city/county and URL."),
    ]
    private static let customKey = "sherlock.deeds.customPortals"
    private static let selectedKey = "sherlock.deeds.selectedPortal"

    static func loadCustom() -> [DeedPortal] {
        guard let data = UserDefaults.standard.data(forKey: customKey), let list = try? JSONDecoder().decode([DeedPortal].self, from: data) else { return [] }
        return list.map { var p = $0; p.custom = true; return p }
    }

    private static func saveCustom(_ list: [DeedPortal]) {
        if let data = try? JSONEncoder().encode(Array(list.prefix(80))) { UserDefaults.standard.set(data, forKey: customKey) }
    }

    static func allPortals() -> [DeedPortal] { builtin + loadCustom() }

    static func selectedPortal() -> DeedPortal {
        let id = UserDefaults.standard.string(forKey: selectedKey) ?? "rowan-nc"
        return allPortals().first(where: { $0.id == id }) ?? builtin[0]
    }

    static func saveSelected(_ id: String) { UserDefaults.standard.set(id, forKey: selectedKey) }

    static func addCustom(name: String, state: String, county: String, city: String, url: String, cottBase: String, note: String) -> (portal: DeedPortal?, error: String) {
        let n = AppHTTP.collapse(name)
        guard !n.isEmpty else { return (nil, "Give the portal a name (e.g. “Wake County Register of Deeds”).") }
        guard USStates.all.contains(where: { $0.code == state.uppercased() }) else { return (nil, "Choose a U.S. state.") }
        func norm(_ raw: String) -> String {
            let u = AppHTTP.collapse(raw)
            guard !u.isEmpty else { return "" }
            return (u.hasPrefix("http://") || u.hasPrefix("https://")) ? u : "https://" + u
        }
        let u = norm(url)
        guard let comps = URLComponents(string: u), let host = comps.host, !host.isEmpty else { return (nil, "Enter the official search URL starting with http:// or https://") }
        let cb = norm(cottBase)
        if !cb.isEmpty, URLComponents(string: cb)?.host == nil { return (nil, "The Cott eSearch base URL must be a valid http(s) URL (leave it blank if unsure).") }
        let cty = AppHTTP.collapse(county).replacingOccurrences(of: " County", with: "")
        let ctyCity = AppHTTP.collapse(city)
        let pid = "custom-" + String(UUID().uuidString.prefix(8)).lowercased()
        var existing = loadCustom()
        if existing.contains(where: { $0.url == u }) { return (nil, "That portal URL is already in your directory.") }
        let p = DeedPortal(id: pid, name: String(n.prefix(110)), state: state.uppercased(), county: cty, city: ctyCity, url: u, cottBase: cb,
                           note: AppHTTP.collapse(note).isEmpty ? (cb.isEmpty ? "Opens the official portal in your browser." : "Cott eSearch portal — live in-app search enabled.") : String(AppHTTP.collapse(note).prefix(300)), custom: true)
        existing.insert(p, at: 0)
        saveCustom(existing)
        return (p, "")
    }

    static func removeCustom(_ id: String) {
        saveCustom(loadCustom().filter { $0.id != id })
        if selectedPortal().id == id { UserDefaults.standard.removeObject(forKey: selectedKey) }
    }

    static func isAdvance(kind: String, description: String) -> Bool {
        let hay = (kind + " " + description).uppercased()
        if advanceKeywords.contains(where: { hay.contains($0) }) { return true }
        let k = kind.uppercased().trimmingCharacters(in: .whitespaces)
        return ["P/A", "DECL", "WILL"].contains(k)
    }

    static func parseName(_ query: String, first: String) -> (last: String, first: String) {
        let q = AppHTTP.collapse(query)
        let f = AppHTTP.collapse(first)
        if !f.isEmpty { return (q.trimmingCharacters(in: CharacterSet(charactersIn: ",")), f) }
        if let comma = q.firstIndex(of: ",") {
            let last = String(q[..<comma]).trimmingCharacters(in: .whitespaces)
            let firstPart = String(q[q.index(after: comma)...]).trimmingCharacters(in: .whitespaces)
            return (last, firstPart.split(separator: " ").first.map(String.init) ?? "")
        }
        let parts = q.split(separator: " ")
        if parts.count <= 1 { return (q, "") }
        return (String(parts.last ?? ""), parts.dropLast().joined(separator: " "))
    }

    static func search(portal: DeedPortal, query: String, first: String, filterAdvance: Bool, dateFrom: String, dateTo: String, indexType: String = "CRP") async -> DeedSearchResult {
        var base = DeedSearchResult(portal: portal, query: query, filterAdvance: filterAdvance)
        guard portal.live else { base.message = "Live in-app search is not enabled for this portal — press “Open official site” to search there."; return base }
        guard !AppHTTP.collapse(query).isEmpty else { base.message = "Enter a person's name (e.g. “Smith, John” or “John Smith”)."; return base }
        let nm = parseName(query, first: first)
        base.nameLast = nm.last; base.nameFirst = nm.first
        let t0 = Date()
        do {
            let client = CottClient(base: portal.cottBase)
            let raw = try await client.quickSearch(last: nm.last, first: nm.first, dateFrom: dateFrom, dateTo: dateTo, indexType: indexType)
            base.elapsed = Date().timeIntervalSince(t0)
            base.allRows = raw.rows
            base.total = raw.total == 0 ? raw.rows.count : raw.total
            let rows = filterAdvance ? raw.rows.filter { $0.flagged } : raw.rows
            base.rows = rows
            base.ok = true
            base.message = raw.message
            if filterAdvance && rows.isEmpty && !raw.rows.isEmpty && raw.message.isEmpty {
                base.message = "\(raw.rows.count) document(s) matched that name, but none are indexed as a living will / power of attorney / declaration in the public index. Turn off “Living wills only” to see every recorded document, or contact the Register of Deeds."
            }
            if base.message.isEmpty && rows.isEmpty { base.message = "No recorded documents matched that search." }
        } catch {
            base.elapsed = Date().timeIntervalSince(t0)
            base.message = (error as NSError).localizedDescription
        }
        return base
    }
}

final class CottClient {
    let base: String
    let timeout: TimeInterval
    let session: URLSession
    private var guestDone = false

    init(base raw: String, timeout: TimeInterval = 35) {
        var b = AppHTTP.collapse(raw)
        if !b.hasPrefix("http") { b = "https://" + b }
        while b.hasSuffix("/") { b.removeLast() }
        self.base = b
        self.timeout = max(10, min(60, timeout))
        self.session = AppHTTP.makeSession(timeout: max(15, timeout))
    }

    static func attr(_ tag: String, _ name: String) -> String? {
        tag.firstMatch("\\b" + name + "\\s*=\\s*[\"']([^\"']*)[\"']")?[1]
    }

    static func formFields(from html: String) -> [String: String] {
        let cleaned = html.replacingOccurrences(of: "(?is)<(script|style)[^>]*>[\\s\\S]*?</\\1>", with: " ", options: .regularExpression)
        var data: [String: String] = [:]
        for m in cleaned.allMatches("<input\\b[^>]*>") {
            let tag = m[0]
            let type = (attr(tag, "type") ?? "text").lowercased()
            guard let name = attr(tag, "name"), !name.isEmpty else { continue }
            if ["submit", "image", "button", "reset"].contains(type) { continue }
            if type == "checkbox" || type == "radio" {
                if tag.lowercased().contains("checked") { data[name] = attr(tag, "value") ?? "on" }
                continue
            }
            data[name] = AppHTTP.decodeEntities(attr(tag, "value") ?? "")
        }
        for m in cleaned.allMatches("<select\\b[^>]*>([\\s\\S]*?)</select>") {
            guard let name = attr(m[0], "name"), !name.isEmpty else { continue }
            var chosen: String? = nil
            var firstVal: String? = nil
            for o in m[1].allMatches("<option\\b([^>]*)>([\\s\\S]*?)</option>") {
                let val = attr("<option " + o[1] + ">", "value") ?? AppHTTP.htmlToText(o[2])
                if firstVal == nil { firstVal = val }
                if o[1].lowercased().contains("selected") { chosen = val; break }
            }
            data[name] = chosen ?? firstVal ?? ""
        }
        return data
    }

    private func hiddenOrAllFields(_ html: String) -> [String: String] {
        // ASP.NET postbacks need every hidden field plus the current input values.
        Self.formFields(from: html)
    }

    private func isGuestPage(_ html: String) -> Bool {
        html.contains("Quick Name Search")
    }

    func guestLogin() async throws {
        if guestDone { return }
        let (code, data) = try await AppHTTP.get(base + "/", timeout: min(timeout, 25), session: session)
        guard code == 200 else { throw NSError(domain: "Deeds", code: 1, userInfo: [NSLocalizedDescriptionKey: "Could not reach \(base) (HTTP \(code))."]) }
        let html = String(data: data, encoding: .utf8) ?? ""
        var fields = Self.formFields(from: html)
        var guestName = ""
        for m in html.allMatches("<input\\b[^>]*>") {
            let tag = m[0]
            if (Self.attr(tag, "type") ?? "").lowercased() == "submit", let n = Self.attr(tag, "name"), n.lowercased().contains("guestlogin") {
                guestName = n
                fields[n] = Self.attr(tag, "value") ?? "Guest Login"
            }
        }
        guard !guestName.isEmpty else {
            throw NSError(domain: "Deeds", code: 2, userInfo: [NSLocalizedDescriptionKey: "This portal does not offer a guest login — open its official search site in your browser instead."])
        }
        var action = "/external/User/Login.aspx?ReturnUrl=%2FExternal%2F"
        if let a = html.firstMatch("<form[^>]+action=\"([^\"]*)\"") { action = AppHTTP.decodeEntities(a[1]) }
        let actionURL = URL(string: action, relativeTo: URL(string: base + "/"))?.absoluteURL.absoluteString ?? (base + "/")
        let (_, data2, finalURL) = try await AppHTTP.postForm(actionURL, fields: fields, timeout: min(timeout, 30), session: session, referer: base + "/")
        let html2 = String(data: data2, encoding: .utf8) ?? ""
        if !isGuestPage(html2) && !(finalURL?.absoluteString.lowercased().contains("srchname.aspx") ?? false) {
            throw NSError(domain: "Deeds", code: 3, userInfo: [NSLocalizedDescriptionKey: "The portal did not accept guest access right now — open its official site instead."])
        }
        guestDone = true
    }

    func quickSearch(last: String, first: String, dateFrom: String, dateTo: String, indexType: String) async throws -> (total: Int, rows: [DeedRow], message: String) {
        try await guestLogin()
        let url = base + DeedsService.cottPath + "/SrchName.aspx"
        let (code, data) = try await AppHTTP.get(url, timeout: timeout, session: session)
        guard code == 200 else { throw NSError(domain: "Deeds", code: 4, userInfo: [NSLocalizedDescriptionKey: "Could not open the portal's Quick Name Search (HTTP \(code))."]) }
        let html = String(data: data, encoding: .utf8) ?? ""
        var fields = Self.formFields(from: html)
        let overrides: [(String, String)] = [
            ("txtFirmSurname", last.uppercased()), ("txtGivenName", first.uppercased()),
            ("ddlWildcardLast", "0"), ("ddlWildcardFirst", "0"), ("ddlSide", "-1"), ("ddlType", "-1"),
            ("ddlIndexType", indexType), ("txtFiledFrom", dateFrom), ("txtFiledThru", dateTo), ("ddlSortDir", "Date Descending"),
        ]
        for (suffix, value) in overrides {
            if let key = fields.keys.first(where: { $0.hasSuffix(suffix) }) { fields[key] = value }
        }
        for m in html.allMatches("<input\\b[^>]*>") {
            let tag = m[0]
            if let n = Self.attr(tag, "name"), n.hasSuffix("ucSrchNames$btnInstruments") {
                fields[n] = Self.attr(tag, "value") ?? "Search (All Matches)"
            }
        }
        let (_, data2, _) = try await AppHTTP.postForm(url, fields: fields, timeout: max(timeout, 45), session: session, referer: url)
        let html2 = String(data: data2, encoding: .utf8) ?? ""
        return Self.parseResults(html2)
    }

    static func topLevelCells(_ block: String) -> [String] {
        let ns = block as NSString
        guard let tagRegex = try? NSRegularExpression(pattern: "<(/?)td\\b[^>]*>", options: [.caseInsensitive]) else { return [] }
        let all = tagRegex.matches(in: block, range: NSRange(location: 0, length: ns.length))
        var cells: [String] = []
        var depth = 0
        var contentStart = 0
        for m in all {
            let closing = ns.substring(with: m.range(at: 1)) == "/"
            if !closing {
                if depth == 0 { contentStart = m.range.location + m.range.length }
                depth += 1
            } else {
                depth -= 1
                if depth == 0 {
                    cells.append(ns.substring(with: NSRange(location: contentStart, length: m.range.location - contentStart)))
                }
                if depth < 0 { break }
            }
        }
        return cells
    }

    static func parseResults(_ html: String) -> (total: Int, rows: [DeedRow], message: String) {
        let text = AppHTTP.htmlToText(html)
        var total = 0
        if let m = text.firstMatch("returned\\s+([\\d,]+)\\s+results?"), let n = Int(m[1].replacingOccurrences(of: ",", with: "")) { total = n }
        var message = ""
        let low = text.lowercased()
        if low.contains("more than the maximum") {
            message = "Too many results — the county portal limits result counts. Add a first name, choose an index type or set a filed-date range."
        } else if low.contains("returned 0 results") || low.contains("no records") || low.contains("no results") {
            message = "No recorded documents matched that search on the county portal."
        }
        var rows: [DeedRow] = []
        guard let idRange = html.range(of: "id=\"[^\"]*cpgvInstruments[^\"]*\"", options: .regularExpression) else { return (total, rows, message) }
        let gridHTML = String(html[idRange.lowerBound...])
        guard let markerRegex = try? NSRegularExpression(pattern: "<tr[^>]*class=\"[^\"]*cottPagedGridView[^\"]*\"[^>]*>", options: [.caseInsensitive]) else { return (total, rows, message) }
        let gridNS = gridHTML as NSString
        let markers = markerRegex.matches(in: gridHTML, range: NSRange(location: 0, length: gridNS.length))
        for (i, marker) in markers.enumerated() {
            let startLoc = marker.range.location + marker.range.length
            let endLoc = i + 1 < markers.count ? markers[i + 1].range.location : gridNS.length
            guard endLoc > startLoc else { continue }
            let block = gridNS.substring(with: NSRange(location: startLoc, length: endLoc - startLoc))
            let cells = topLevelCells(block)
            guard cells.count >= 10 else { continue }
            let date = AppHTTP.htmlToText(cells[1])
            guard date.range(of: "^\\d{1,2}/\\d{1,2}/\\d{4}$", options: .regularExpression) != nil else { continue }
            let kind = AppHTTP.htmlToText(cells[3])
            let desc = AppHTTP.htmlToText(cells[6])
            func multi(_ cell: String) -> [String] {
                var vals: [String] = []
                for r in cell.allMatches("<tr[^>]*>([\\s\\S]*?)</tr>") {
                    let v = AppHTTP.htmlToText(r[1])
                    if !v.isEmpty && !vals.contains(v) { vals.append(v) }
                }
                if vals.isEmpty {
                    let v = AppHTTP.htmlToText(cell)
                    if !v.isEmpty { vals.append(v) }
                }
                return vals
            }
            rows.append(DeedRow(date: date, index: AppHTTP.htmlToText(cells[2]), kind: kind, grantors: multi(cells[4]), grantees: multi(cells[5]),
                                description: desc, bookPage: AppHTTP.htmlToText(cells[8]), ref: AppHTTP.htmlToText(cells[9]),
                                amount: cells.count > 10 ? AppHTTP.htmlToText(cells[10]) : "", flagged: DeedsService.isAdvance(kind: kind, description: desc)))
        }
        return (total, rows, message)
    }
}
