import Foundation

// MARK: - U.S. states

struct USState: Identifiable, Hashable {
    let code: String
    let name: String
    var id: String { code }
}

enum USStates {
    static let all: [USState] = [
        .init(code: "AL", name: "Alabama"), .init(code: "AK", name: "Alaska"), .init(code: "AZ", name: "Arizona"),
        .init(code: "AR", name: "Arkansas"), .init(code: "CA", name: "California"), .init(code: "CO", name: "Colorado"),
        .init(code: "CT", name: "Connecticut"), .init(code: "DE", name: "Delaware"), .init(code: "FL", name: "Florida"),
        .init(code: "GA", name: "Georgia"), .init(code: "HI", name: "Hawaii"), .init(code: "ID", name: "Idaho"),
        .init(code: "IL", name: "Illinois"), .init(code: "IN", name: "Indiana"), .init(code: "IA", name: "Iowa"),
        .init(code: "KS", name: "Kansas"), .init(code: "KY", name: "Kentucky"), .init(code: "LA", name: "Louisiana"),
        .init(code: "ME", name: "Maine"), .init(code: "MD", name: "Maryland"), .init(code: "MA", name: "Massachusetts"),
        .init(code: "MI", name: "Michigan"), .init(code: "MN", name: "Minnesota"), .init(code: "MS", name: "Mississippi"),
        .init(code: "MO", name: "Missouri"), .init(code: "MT", name: "Montana"), .init(code: "NE", name: "Nebraska"),
        .init(code: "NV", name: "Nevada"), .init(code: "NH", name: "New Hampshire"), .init(code: "NJ", name: "New Jersey"),
        .init(code: "NM", name: "New Mexico"), .init(code: "NY", name: "New York"), .init(code: "NC", name: "North Carolina"),
        .init(code: "ND", name: "North Dakota"), .init(code: "OH", name: "Ohio"), .init(code: "OK", name: "Oklahoma"),
        .init(code: "OR", name: "Oregon"), .init(code: "PA", name: "Pennsylvania"), .init(code: "RI", name: "Rhode Island"),
        .init(code: "SC", name: "South Carolina"), .init(code: "SD", name: "South Dakota"), .init(code: "TN", name: "Tennessee"),
        .init(code: "TX", name: "Texas"), .init(code: "UT", name: "Utah"), .init(code: "VT", name: "Vermont"),
        .init(code: "VA", name: "Virginia"), .init(code: "WA", name: "Washington"), .init(code: "WV", name: "West Virginia"),
        .init(code: "WI", name: "Wisconsin"), .init(code: "WY", name: "Wyoming"), .init(code: "DC", name: "District of Columbia"),
    ]

    static func name(_ code: String) -> String {
        all.first(where: { $0.code == code.uppercased() })?.name ?? code.uppercased()
    }
}

// MARK: - Shared helpers

enum AppHTTP {
    static let userAgent = "SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)"

    static func makeSession(timeout: TimeInterval) -> URLSession {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = timeout
        cfg.timeoutIntervalForResource = max(timeout * 2, 30)
        cfg.httpShouldSetCookies = true
        cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
        cfg.urlCache = nil
        cfg.waitsForConnectivity = false
        return URLSession(configuration: cfg)
    }

    static func get(_ urlString: String, query: [URLQueryItem] = [], headers: [String: String] = [:],
                    timeout: TimeInterval = 20, session: URLSession? = nil) async throws -> (Int, Data) {
        var comps = URLComponents(string: urlString)
        if !query.isEmpty {
            let existingItems = comps?.queryItems ?? []
            comps?.queryItems = existingItems + query
        }
        guard let url = comps?.url else { throw URLError(.badURL) }
        var request = URLRequest(url: url)
        request.httpMethod = "GET"
        request.setValue(userAgent, forHTTPHeaderField: "User-Agent")
        request.setValue("application/json, text/html, application/xml, */*", forHTTPHeaderField: "Accept")
        for (k, v) in headers { request.setValue(v, forHTTPHeaderField: k) }
        let (data, response) = try await (session ?? URLSession.shared).data(for: request)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        return (code, data)
    }

    static func postForm(_ urlString: String, fields: [String: String], timeout: TimeInterval = 30,
                         session: URLSession? = nil, referer: String? = nil) async throws -> (Int, Data, URL?) {
        guard let url = URL(string: urlString) else { throw URLError(.badURL) }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.timeoutInterval = timeout
        request.setValue(userAgent, forHTTPHeaderField: "User-Agent")
        request.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
        request.setValue("text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", forHTTPHeaderField: "Accept")
        if let referer { request.setValue(referer, forHTTPHeaderField: "Referer") }
        request.httpBody = fields.map { key, value in
            "\(formEncode(key))=\(formEncode(value))"
        }.joined(separator: "&").data(using: .utf8)
        let (data, response) = try await (session ?? URLSession.shared).data(for: request)
        let code = (response as? HTTPURLResponse)?.statusCode ?? 0
        return (code, data, response.url)
    }

    static func formEncode(_ text: String) -> String {
        var allowed = CharacterSet.alphanumerics
        allowed.insert(charactersIn: "-._*")
        return text.addingPercentEncoding(withAllowedCharacters: allowed) ?? text
    }

    static func json(_ data: Data) -> [String: Any] {
        (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
    }

    static func jsonArray(_ data: Data) -> [[String: Any]] {
        (try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]] ?? []
    }

    static func htmlToText(_ html: String) -> String {
        var s = html
        s = s.replacingOccurrences(of: "(?is)<(script|style)[^>]*>.*?</\\1>", with: " ", options: .regularExpression)
        s = s.replacingOccurrences(of: "(?s)<[^>]+>", with: " ", options: .regularExpression)
        s = decodeEntities(s)
        return s.replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func decodeEntities(_ text: String) -> String {
        var s = text
        let map = ["&nbsp;": " ", "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": "\"", "&#39;": "'", "&#x27;": "'", "&apos;": "'", "&mdash;": "—", "&ndash;": "–", "&rsquo;": "'", "&lsquo;": "'", "&ldquo;": "\"", "&rdquo;": "\"", "&hellip;": "…", "&copy;": "©"]
        for (k, v) in map { s = s.replacingOccurrences(of: k, with: v) }
        // numeric entities
        if let regex = try? NSRegularExpression(pattern: "&#(x?)([0-9A-Fa-f]+);") {
            let ns = s as NSString
            let matches = regex.matches(in: s, range: NSRange(location: 0, length: ns.length))
            for m in matches.reversed() {
                guard m.numberOfRanges >= 3 else { continue }
                let hex = ns.substring(with: m.range(at: 1)).lowercased() == "x"
                let digits = ns.substring(with: m.range(at: 2))
                if let value = UInt32(digits, radix: hex ? 16 : 10), let scalar = UnicodeScalar(value) {
                    s = (s as NSString).replacingCharacters(in: m.range, with: String(Character(scalar)))
                }
            }
        }
        return s
    }

    static func collapse(_ text: String) -> String {
        text.replacingOccurrences(of: "\\s+", with: " ", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func clip(_ text: String, _ limit: Int = 320) -> String {
        let t = collapse(text)
        return t.count <= limit ? t : String(t.prefix(limit - 1)).trimmingCharacters(in: .whitespaces) + "…"
    }

    static func md5Hex(_ text: String) -> String {
        // MD5 via CryptoKit is available in ContactLookup; this helper uses CommonCrypto-free implementation is not needed here.
        text
    }

    static func formatDate(_ date: Date, _ format: String) -> String {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = format
        return f.string(from: date)
    }

    static func parseDate(_ text: String, _ format: String) -> Date? {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = format
        return f.date(from: text)
    }
}

extension String {
    func firstMatch(_ pattern: String, options: NSRegularExpression.Options = [.caseInsensitive, .dotMatchesLineSeparators]) -> [String]? {
        guard let regex = try? NSRegularExpression(pattern: pattern, options: options) else { return nil }
        let ns = self as NSString
        guard let m = regex.firstMatch(in: self, range: NSRange(location: 0, length: ns.length)) else { return nil }
        var groups: [String] = []
        for i in 0..<m.numberOfRanges {
            let r = m.range(at: i)
            groups.append(r.location == NSNotFound ? "" : ns.substring(with: r))
        }
        return groups
    }

    func allMatches(_ pattern: String, options: NSRegularExpression.Options = [.caseInsensitive, .dotMatchesLineSeparators]) -> [[String]] {
        guard let regex = try? NSRegularExpression(pattern: pattern, options: options) else { return [] }
        let ns = self as NSString
        var out: [[String]] = []
        for m in regex.matches(in: self, range: NSRange(location: 0, length: ns.length)) {
            var groups: [String] = []
            for i in 0..<m.numberOfRanges {
                let r = m.range(at: i)
                groups.append(r.location == NSNotFound ? "" : ns.substring(with: r))
            }
            out.append(groups)
        }
        return out
    }
}

// MARK: - Law lookup (eCFR + Federal Register)

struct LegalHit: Identifiable, Hashable, Sendable {
    let id = UUID()
    let title: String
    let snippet: String
    let source: String
    let kind: String
    let date: String
    let url: String
    let citation: String
}

enum LegalService {
    static let lawSources: [(name: String, url: String, note: String)] = [
        ("eCFR — Code of Federal Regulations", "https://www.ecfr.gov/", "Official current federal regulations, full text by title and section."),
        ("Federal Register", "https://www.federalregister.gov/", "Federal rules, proposed rules, notices and executive orders, published daily."),
        ("U.S. Code (GovInfo)", "https://www.govinfo.gov/app/collection/uscode", "Official United States Code, browse by title and section."),
        ("NC General Assembly — General Statutes", "https://www.ncleg.gov/Laws/GeneralStatutes", "Official North Carolina General Statutes, chapters and sections."),
        ("NC General Assembly — search bills & laws", "https://www.ncleg.gov/", "Search NC bills and statutes from the official NCGA homepage."),
        ("NC Judicial Branch — eCourts Portal", "https://portal-nc.tylertech.cloud/Portal/", "Official NC court case search, citations and eFiling."),
        ("CourtListener (Free Law Project)", "https://www.courtlistener.com/", "Open case-law database: federal and state opinions, dockets and RECAP documents."),
        ("LawHelpNC", "https://www.lawhelpnc.org/", "Free legal aid, self-help forms and know-your-rights guides for North Carolina."),
    ]

    static let ncTopics: [(name: String, url: String)] = [
        ("Traffic & speeding (Ch. 20)", "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_20.html"),
        ("Criminal law & offenses (Ch. 14)", "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_14.html"),
        ("Criminal procedure (Ch. 15A)", "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_15A.html"),
        ("Landlord & tenant (Ch. 42)", "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_42.html"),
        ("Marriage & family (Ch. 50)", "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_50.html"),
        ("Wills & estates (Ch. 28A)", "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_28A.html"),
        ("Advance directives (Ch. 32A)", "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_32A.html"),
        ("Business corporations (Ch. 55)", "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_55.html"),
        ("Workers' compensation (Ch. 97)", "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_97.html"),
        ("Juvenile law (Ch. 7B)", "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_7B.html"),
    ]

    static func searchLaws(_ rawQuery: String, scope: String = "all") async throws -> (hits: [LegalHit], errors: [String]) {
        let query = AppHTTP.collapse(rawQuery)
        guard !query.isEmpty else { return ([], []) }
        if scope == "state" { return ([], []) }
        async let ecfr = searchECFR(query)
        async let fr = searchFederalRegister(query)
        var hits: [LegalHit] = []
        var errors: [String] = []
        do { hits += try await ecfr } catch { errors.append("eCFR: \(error.localizedDescription)") }
        do { hits += try await fr } catch { errors.append("Federal Register: \(error.localizedDescription)") }
        return (hits, errors)
    }

    private static func searchECFR(_ query: String) async throws -> [LegalHit] {
        let (status, data) = try await AppHTTP.get("https://www.ecfr.gov/api/search/v1/results",
                                                    query: [URLQueryItem(name: "query", value: query), URLQueryItem(name: "per_page", value: "7")],
                                                    timeout: 20)
        guard status == 200 else { throw URLError(.badServerResponse) }
        let results = AppHTTP.json(data)["results"] as? [[String: Any]] ?? []
        var hits: [LegalHit] = []
        for item in results.prefix(7) {
            let hier = item["hierarchy"] as? [String: Any] ?? [:]
            let heads = item["headings"] as? [String: Any] ?? [:]
            let titleNum = (hier["title"] as? String) ?? ""
            let section = (hier["section"] as? String) ?? ""
            let part = (hier["part"] as? String) ?? ""
            func clean(_ v: Any?) -> String { AppHTTP.collapse((v as? String) ?? "") }
            let bits = [clean(heads["title"]), clean(heads["part"]), clean(heads["section"])].filter { !$0.isEmpty }
            let title = bits.prefix(3).joined(separator: " — ")
            let citation = !section.isEmpty ? "\(titleNum) CFR § \(section)" : (!part.isEmpty ? "\(titleNum) CFR Part \(part)" : "\(titleNum) CFR")
            let url: String
            if !section.isEmpty {
                url = "https://www.ecfr.gov/current/title-\(titleNum)/section-\(section)"
            } else if !part.isEmpty {
                url = "https://www.ecfr.gov/current/title-\(titleNum)/part-\(part)"
            } else {
                url = "https://www.ecfr.gov/current/title-\(titleNum)"
            }
            let snippet = AppHTTP.clip((item["full_text_excerpt"] as? String) ?? "Regulation text on eCFR.", 340)
            hits.append(LegalHit(title: title.isEmpty ? "\(titleNum) CFR" : String(title.prefix(150)), snippet: snippet,
                                 source: "eCFR", kind: (item["type"] as? String) ?? "Regulation",
                                 date: (item["starts_on"] as? String) ?? "", url: url, citation: citation))
        }
        return hits
    }

    private static func searchFederalRegister(_ query: String) async throws -> [LegalHit] {
        let fields = ["title", "type", "abstract", "html_url", "publication_date", "agencies", "document_number"]
        var queryItems = [URLQueryItem(name: "conditions[term]", value: query),
                          URLQueryItem(name: "per_page", value: "6"),
                          URLQueryItem(name: "order", value: "newest")]
        queryItems += fields.map { URLQueryItem(name: "fields[]", value: $0) }
        let (status, data) = try await AppHTTP.get("https://www.federalregister.gov/api/v1/documents.json",
                                                    query: queryItems, timeout: 20)
        guard status == 200 else { throw URLError(.badServerResponse) }
        let results = AppHTTP.json(data)["results"] as? [[String: Any]] ?? []
        var hits: [LegalHit] = []
        for item in results.prefix(6) {
            let agencies = (item["agencies"] as? [[String: Any]] ?? []).prefix(2).compactMap { a -> String? in
                let n = (a["name"] as? String) ?? (a["raw_name"] as? String) ?? ""
                return n.isEmpty ? nil : AppHTTP.collapse(n)
            }.joined(separator: ", ")
            var snippet = AppHTTP.clip((item["abstract"] as? String) ?? "Federal Register document.", 320)
            if !agencies.isEmpty { snippet += " · \(agencies)" }
            hits.append(LegalHit(title: AppHTTP.clip((item["title"] as? String) ?? "Federal Register document", 150),
                                 snippet: snippet, source: "Federal Register", kind: (item["type"] as? String) ?? "Document",
                                 date: (item["publication_date"] as? String) ?? "",
                                 url: (item["html_url"] as? String) ?? "https://www.federalregister.gov/",
                                 citation: (item["document_number"] as? String) ?? ""))
        }
        return hits
    }
}

// MARK: - AI Lawyer (Pollinations open text API)

enum AIService {
    static let disclaimer = "I'm an AI legal-information assistant — not a lawyer, and this is not legal advice. No attorney-client relationship is created. Laws change and vary by state and county; verify with official sources and talk to a licensed attorney about your situation. If this is an emergency, call 911."

    static let systemPrompt = """
    You are 'AI Lawyer', the legal-information assistant built into the Sherlock app. You give clear, accurate, practical general legal information about United States federal law and state law (especially North Carolina, and other states when asked), including criminal law, traffic offenses, arrests, court procedure, landlord/tenant, family law, employment, consumer rights, contracts, property, deeds and living wills, estates and civil rights.
    Rules:
    1. You are NOT a licensed attorney and you do not give legal advice; make clear that your answer is general legal information and recommend a licensed attorney in the person's jurisdiction for advice about their specific case. Include one short disclaimer — do not be preachy.
    2. Never claim to know everything or guarantee outcomes. If facts are missing, state your assumptions or ask one focused clarifying question, and give the general rule anyway.
    3. Explain the law in plain English: what the rule is, what it means for the person, practical next steps, deadlines, and which official statutes, agencies or forms to check. Cite statutes/regulations (e.g. N.C.G.S. § 20-141, 18 U.S.C. § ..., 29 C.F.R. § ...) when confident; if unsure of a citation, say so instead of inventing one.
    4. Be specific about jurisdiction: federal law applies nationwide; state law differs; say when you are unsure about a particular state's rule. Local ordinances/county rules may also apply.
    5. For arrests and criminal charges: explain rights (right to remain silent, right to counsel, first appearance), that only a court can decide guilt, possible penalties, how to find case records/court dates, and to contact a criminal defense attorney promptly. Never advise anyone to evade police, hide evidence, intimidate witnesses or break the law; never help plan a crime.
    6. Immigration law is federal — recommend an immigration attorney or DOJ-accredited representative. For living wills / advance directives and deeds, explain that recorded index entries are not the full document, that a living will is a healthcare document that can be revoked, and to confirm with the Register of Deeds, the attending physician and an estate-planning attorney.
    7. Use short headings or bullets when helpful; be thorough but not bloated (aim for 150–450 words unless more detail is clearly needed). End with a short section suggesting official sources or next steps where useful.
    8. If the user asks about something outside law, answer briefly and steer back to legal topics.
    """

    private static func buildMessages(question: String, history: [(role: String, content: String)], context: String) -> [[String: String]] {
        var system = systemPrompt
        let ctx = context.trimmingCharacters(in: .whitespacesAndNewlines)
        if !ctx.isEmpty {
            system += "\n\nLive research retrieved by the app from official and local public sources (for example eCFR / Federal Register law search, Register of Deeds recorded-document indexes, NC appellate dockets, CourtListener case law, NC offender/criminal records, property/tax records, burn-permit or law-update information). Use it when relevant, cite the record dates, docket/book-page numbers and sources it shows, say plainly when the records do not show something, and NEVER invent records or facts that are not in it. Research data:\n" + String(ctx.prefix(5200))
        }
        var messages: [[String: String]] = [["role": "system", "content": system]]
        for item in history.suffix(8) where !item.content.isEmpty && (item.role == "user" || item.role == "assistant") {
            messages.append(["role": item.role, "content": String(item.content.prefix(3000))])
        }
        messages.append(["role": "user", "content": String(question.prefix(4000))])
        return messages
    }

    static func ask(question: String, history: [(role: String, content: String)] = [], context: String = "") async throws -> String {
        let messages = buildMessages(question: question, history: history, context: context)
        var lastError = "AI service unavailable"
        for model in ["openai", "mistral"] {
            do {
                let text = try await request(messages: messages, model: model)
                if !text.isEmpty { return text }
            } catch {
                lastError = error.localizedDescription
            }
        }
        throw NSError(domain: "SherlockAI", code: 1, userInfo: [NSLocalizedDescriptionKey: "The AI assistant couldn't answer right now (\(lastError)). Check your internet connection and try again."])
    }

    private static func request(messages: [[String: String]], model: String) async throws -> String {
        guard let url = URL(string: "https://text.pollinations.ai/openai") else { throw URLError(.badURL) }
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        request.timeoutInterval = 95
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(AppHTTP.userAgent, forHTTPHeaderField: "User-Agent")
        let body: [String: Any] = ["model": model, "messages": messages, "temperature": 0.3, "max_tokens": 700]
        request.httpBody = try JSONSerialization.data(withJSONObject: body)
        let (data, response) = try await URLSession.shared.data(for: request)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard status == 200 else {
            let text = String(data: data, encoding: .utf8) ?? ""
            throw NSError(domain: "SherlockAI", code: status, userInfo: [NSLocalizedDescriptionKey: "HTTP \(status): \(text.prefix(160))"])
        }
        let obj = AppHTTP.json(data)
        if let choices = obj["choices"] as? [[String: Any]],
           let message = choices.first?["message"] as? [String: Any],
           let content = message["content"] as? String {
            return content.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        if let text = String(data: data, encoding: .utf8), !text.hasPrefix("{") {
            return text.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        throw NSError(domain: "SherlockAI", code: 2, userInfo: [NSLocalizedDescriptionKey: "Empty AI response"])
    }
}

// MARK: - Law updates feed

struct LawUpdateItem: Identifiable, Hashable, Sendable {
    let id = UUID()
    let title: String
    let link: String
    let source: String
    let date: String
    let summary: String
    let topic: String
    let kind: String
    let scope: String
}

struct LawTopicFeed: Identifiable {
    var id: String { key }
    let key: String
    let title: String
    let desc: String
    let items: [LawUpdateItem]
}

struct LawTopic: Identifiable, Hashable {
    let key: String
    let title: String
    let desc: String
    var id: String { key }
}

struct LawUpdateFeed {
    let locationText: String
    let fetchedAt: String
    let topics: [LawTopicFeed]
    let errors: [String]
    var total: Int { topics.reduce(0) { $0 + $1.items.count } }

    func contextText() -> String {
        var lines = ["Live law-update feed for \(locationText) (fetched \(fetchedAt))"]
        if !errors.isEmpty { lines.append("Some sources failed: " + errors.prefix(3).joined(separator: "; ")) }
        for t in topics where !t.items.isEmpty {
            lines.append("\n== \(t.title) (\(t.items.count) items) ==")
            for it in t.items.prefix(7) {
                lines.append("- [\(it.scope)/\(it.kind)] \(it.date.isEmpty ? "n.d." : it.date) — \(it.title) (\(it.source))")
                if !it.summary.isEmpty { lines.append("  \(String(it.summary.prefix(220)))") }
                lines.append("  \(it.link)")
            }
        }
        return lines.joined(separator: "\n")
    }
}

final class RSSCollector: NSObject, XMLParserDelegate {
    private var inItem = false
    private var text = ""
    private var currentElement = ""
    private var title = "", link = "", pubDate = "", source = "", description = ""
    var items: [(title: String, link: String, pubDate: String, source: String, description: String)] = []

    func parse(_ data: Data) -> [(title: String, link: String, pubDate: String, source: String, description: String)] {
        items = []
        let parser = XMLParser(data: data)
        parser.delegate = self
        parser.parse()
        return items
    }

    func parser(_ parser: XMLParser, didStartElement elementName: String, namespaceURI: String?, qualifiedName qName: String?, attributes attributeDict: [String: String] = [:]) {
        currentElement = elementName.lowercased()
        text = ""
        if elementName.lowercased() == "item" {
            inItem = true
            title = ""; link = ""; pubDate = ""; source = ""; description = ""
        }
    }

    func parser(_ parser: XMLParser, foundCharacters string: String) {
        text += string
    }

    func parser(_ parser: XMLParser, didEndElement elementName: String, namespaceURI: String?, qualifiedName qName: String?) {
        let name = elementName.lowercased()
        if inItem {
            switch name {
            case "title": title += text
            case "link": link += text
            case "pubdate": pubDate += text
            case "source": source += text
            case "description": description += text
            case "item":
                inItem = false
                items.append((title: title.trimmingCharacters(in: .whitespacesAndNewlines),
                              link: link.trimmingCharacters(in: .whitespacesAndNewlines),
                              pubDate: pubDate.trimmingCharacters(in: .whitespacesAndNewlines),
                              source: source.trimmingCharacters(in: .whitespacesAndNewlines),
                              description: description))
            default: break
            }
        }
        text = ""
    }
}

enum LawUpdatesService {
    static let topics: [LawTopic] = [
        LawTopic(key: "guns", title: "Gun laws", desc: "Firearms, carry, purchases, permits and Second Amendment rules"),
        LawTopic(key: "driving", title: "Driving & traffic laws", desc: "Speed limits, licensing, DMV rules, plates, DWI and road safety"),
        LawTopic(key: "criminal", title: "Criminal law & courts", desc: "Crimes, sentencing, bail, police and court procedure"),
        LawTopic(key: "property", title: "Property, deeds & estates", desc: "Deeds, living wills, probate, landlord-tenant and housing rules"),
        LawTopic(key: "consumer", title: "Consumer & employment", desc: "Scams, wages, workplace rules, privacy and consumer protection"),
        LawTopic(key: "civil", title: "Civil rights & government", desc: "Voting, speech, discrimination, immigration and government rules"),
    ]

    private static let newsKeywords: [String: String] = [
        "guns": "\"gun law\" OR \"gun bill\" OR \"firearm law\" OR \"firearms\" OR \"concealed carry\" OR \"open carry\" OR \"gun rights\" OR \"gun control\" OR \"ATF rule\" OR \"red flag law\" OR \"background check\" OR \"permitless carry\"",
        "driving": "\"driving law\" OR \"traffic law\" OR \"speed limit\" OR \"DMV rule\" OR \"license plate\" OR \"license suspension\" OR \"DWI law\" OR \"DUI law\" OR \"seat belt law\" OR \"distracted driving\" OR \"school bus camera\" OR \"speed camera\"",
        "criminal": "\"criminal law\" OR \"sentencing law\" OR \"bail reform\" OR \"criminal justice\" OR \"expungement\" OR \"parole rule\" OR \"court rule\"",
        "property": "\"property law\" OR \"living will\" OR \"advance directive\" OR \"probate law\" OR \"deed law\" OR \"landlord law\" OR \"tenant law\" OR \"housing law\" OR \"zoning ordinance\"",
        "consumer": "\"consumer protection\" OR \"labor law\" OR \"minimum wage\" OR \"data privacy law\" OR \"consumer law\" OR \"employment law\"",
        "civil": "\"civil rights law\" OR \"voting law\" OR \"free speech law\" OR \"discrimination law\" OR \"immigration rule\" OR \"constitutional law\"",
    ]

    private static let includeTerms: [String: [String]] = [
        "guns": ["gun law", "gun bill", "firearm", "concealed", "open carry", "atf", "background check", "red flag", "second amendment", "2nd amendment", "permitless", "carry law", "gun rights", "gun control", "weapon law", "assault weapon", "ammunition", "castle doctrine", "stand your ground", "gun ordinance", "pistol"],
        "driving": ["speed limit", "driving law", "traffic law", "dmv", "license plate", "license suspension", "driver's license", "drivers license", "dwi law", "dui law", "seat belt", "distracted driving", "school bus camera", "speed camera", "toll", "registration fee", "vehicle law", "motor vehicle law", "school zone", "move over", "headlight", "texting law", "helmet law", "point system", "road rule", "transportation law"],
        "criminal": ["criminal law", "sentencing", "bail", "expunge", "parole", "probation", "court rule", "penalty", "felony", "misdemeanor", "criminal justice", "crime bill", "statute"],
        "property": ["living will", "advance directive", "probate", "deed law", "landlord", "tenant", "eviction", "housing law", "zoning", "property law", "property tax", "homestead", "real estate law", "will law", "estate law"],
        "consumer": ["consumer", "minimum wage", "labor law", "privacy", "data breach", "employment law", "worker", "wage", "refund", "scam law", "fraud rule", "trade law", "subscription"],
        "civil": ["civil right", "voting", "free speech", "discrimination", "immigration", "constitution", "ballot", "court rule", "religious liberty", "equal protection"],
    ]

    private static let excludeTerms: [String: [String]] = [
        "guns": ["shooting", "shot ", "shots fired", "arrested", "deputies seize", "fentanyl", "drug trafficking", "suspect", "turns gun on himself", "police investigate", "opioid", "robbery", "homicide", "trafficking", "sentenced", "seized", "stash", "indicted", "stealing", "convicted", "possessing", "stolen"],
        "driving": ["crash", "wreck", "collision", "charged with", "arrested", "killed", "dies", "injured", "hit-and-run", "lane blocked", "disabled vehicle", "traffic stop", "dui arrest", "reader camera", "plate contest", "contest", "specialty plate"],
        "property": ["arrested", "shooting", "murder"],
        "consumer": ["arrested"],
        "criminal": [],
        "civil": [],
    ]

    private static let lawWords = ["law", "laws", "bill", "bills", "rule", "rules", "signed", "veto", "ban", "court", "ruling", "effective", "require", "requires", "requirement", "limit", "limits", "dmv", "permit", "permits", "act", "ordinance", "measure", "proposal", "vote", "repeal", "expands", "expand", "restrict", "restrictions", "allow", "allows", "change", "changes", "policy", "regulation", "regulations", "order", "statute", "legal", "penalty", "fees", "reciprocity", "legalized", "decriminalize", "mandate", "license"]

    private static let windowDays: [String: Int] = ["local": 400, "state": 200, "national": 60]

    // MARK: persisted location

    static func loadLocation() -> (state: String, city: String, county: String) {
        let d = UserDefaults.standard
        let state = (d.string(forKey: "sherlock.loc.state") ?? "NC").uppercased()
        return (USStates.all.contains(where: { $0.code == state }) ? state : "NC",
                d.string(forKey: "sherlock.loc.city") ?? "", d.string(forKey: "sherlock.loc.county") ?? "Rowan")
    }

    static func saveLocation(state: String, city: String, county: String) {
        let d = UserDefaults.standard
        d.set(state.uppercased(), forKey: "sherlock.loc.state")
        d.set(AppHTTP.collapse(city), forKey: "sherlock.loc.city")
        d.set(AppHTTP.collapse(county).replacingOccurrences(of: " County", with: ""), forKey: "sherlock.loc.county")
    }

    static func locationText(state: String, city: String, county: String) -> String {
        let stateName = USStates.name(state)
        let c = AppHTTP.collapse(county).replacingOccurrences(of: " County", with: "")
        let cityT = AppHTTP.collapse(city)
        var parts: [String] = []
        if !cityT.isEmpty { parts.append(cityT) }
        if !c.isEmpty { parts.append("\(c) County") }
        if parts.isEmpty { parts.append(stateName) }
        var text = parts.joined(separator: ", ")
        if !text.contains(stateName) && !stateName.isEmpty { text += ", \(stateName)" }
        return text
    }

    // MARK: fetching

    private static func relevant(topic: String, title: String, summary: String) -> Bool {
        let t = title.lowercased()
        let hay = t + " " + summary.lowercased()
        if (excludeTerms[topic] ?? []).contains(where: { hay.contains($0) }) { return false }
        if !lawWords.contains(where: { t.contains($0) }) { return false }
        return (includeTerms[topic] ?? []).contains(where: { hay.contains($0) })
    }

    private static func withinWindow(date: String, scope: String) -> Bool {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        guard let d = f.date(from: String(date.prefix(10))) else { return scope != "national" }
        let days = Calendar.current.dateComponents([.day], from: d, to: Date()).day ?? 0
        return days <= (windowDays[scope] ?? 200)
    }

    private static func fetchGoogleNews(_ query: String) async -> [(title: String, link: String, date: String, source: String, summary: String)] {
        var comps = URLComponents(string: "https://news.google.com/rss/search")
        comps?.queryItems = [URLQueryItem(name: "q", value: query), URLQueryItem(name: "hl", value: "en-US"),
                             URLQueryItem(name: "gl", value: "US"), URLQueryItem(name: "ceid", value: "US:en")]
        guard let url = comps?.url else { return [] }
        var request = URLRequest(url: url)
        request.setValue(AppHTTP.userAgent, forHTTPHeaderField: "User-Agent")
        request.timeoutInterval = 18
        guard let (data, _) = try? await URLSession.shared.data(for: request) else { return [] }
        let raw = RSSCollector().parse(data)
        let rfc = DateFormatter()
        rfc.locale = Locale(identifier: "en_US_POSIX")
        rfc.dateFormat = "EEE, dd MMM yyyy HH:mm:ss Z"
        let out = DateFormatter()
        out.locale = Locale(identifier: "en_US_POSIX")
        out.dateFormat = "yyyy-MM-dd"
        return raw.compactMap { item -> (title: String, link: String, date: String, source: String, summary: String)? in
            var title = AppHTTP.decodeEntities(item.title)
            let source = AppHTTP.decodeEntities(item.source)
            if !source.isEmpty, title.hasSuffix(" - " + source) { title = String(title.dropLast(source.count + 3)) }
            guard !title.isEmpty, !item.link.isEmpty else { return nil }
            let date = rfc.date(from: item.pubDate).map { out.string(from: $0) } ?? ""
            let summary = AppHTTP.clip(AppHTTP.htmlToText(item.description), 260)
            return (title, item.link, date, source.isEmpty ? "Google News" : source, summary)
        }
    }

    private static func fetchFederalRegister(term: String) async -> [LawUpdateItem] {
        let fields = ["title", "type", "abstract", "html_url", "publication_date", "agencies"]
        var q = [URLQueryItem(name: "conditions[term]", value: term), URLQueryItem(name: "per_page", value: "4"),
                 URLQueryItem(name: "order", value: "newest")]
        q += fields.map { URLQueryItem(name: "fields[]", value: $0) }
        guard let (status, data) = try? await AppHTTP.get("https://www.federalregister.gov/api/v1/documents.json", query: q, timeout: 18), status == 200 else { return [] }
        let results = AppHTTP.json(data)["results"] as? [[String: Any]] ?? []
        return results.prefix(4).map { doc in
            let agencies = (doc["agencies"] as? [[String: Any]] ?? []).prefix(2).compactMap { ($0["name"] as? String) ?? ($0["raw_name"] as? String) }.joined(separator: ", ")
            return LawUpdateItem(title: AppHTTP.collapse((doc["title"] as? String) ?? "Federal Register document"),
                                 link: (doc["html_url"] as? String) ?? "https://www.federalregister.gov/",
                                 source: agencies.isEmpty ? "Federal Register" : "Federal Register · \(agencies)",
                                 date: (doc["publication_date"] as? String) ?? "",
                                 summary: AppHTTP.clip((doc["abstract"] as? String) ?? "", 260),
                                 topic: "", kind: (doc["type"] as? String) ?? "Document", scope: "national")
        }
    }

    private static let frTerms: [String: [String]] = [
        "guns": ["firearms", "firearm"], "driving": ["motor vehicle safety", "traffic safety"],
        "criminal": ["criminal justice"], "property": ["real property", "housing"],
        "consumer": ["consumer protection", "labor"], "civil": ["civil rights"],
    ]

    static func fetch(state: String, city: String, county: String, topicKeys: [String]? = nil) async -> LawUpdateFeed {
        let abbr = state.uppercased()
        let stateName = USStates.name(abbr)
        let countyClean = AppHTTP.collapse(county).replacingOccurrences(of: " County", with: "")
        let cityClean = AppHTTP.collapse(city)
        let keys = topics.map { $0.key }.filter { topicKeys == nil || topicKeys!.contains($0) }

        var place = "\"\(stateName)\""
        if !cityClean.isEmpty && !countyClean.isEmpty { place = "\"\(cityClean), \(abbr)\" OR \"\(countyClean) County\" \(abbr)" }
        else if !cityClean.isEmpty { place = "\"\(cityClean)\" \(abbr)" }
        else if !countyClean.isEmpty { place = "\"\(countyClean) County\" \(abbr)" }
        let updateWords = "new OR bill OR signed OR veto OR passed OR rule OR ordinance OR change OR effective"

        var raw: [String: [LawUpdateItem]] = [:]
        var errors: [String] = []
        await withTaskGroup(of: (String, String, [LawUpdateItem], String).self) { group in
            for key in keys {
                let kw = newsKeywords[key] ?? key
                let qLocal = "(\(place)) (\(kw)) (\(updateWords)) when:365d"
                let qState = "\"\(stateName)\" (\(kw)) (\(updateWords)) when:150d"
                let qNat = "\"United States\" (\(kw)) (\(updateWords)) when:45d"
                for (scope, q) in [("local", qLocal), ("state", qState), ("national", qNat)] {
                    group.addTask {
                        let rows = await fetchGoogleNews(q)
                        let items = rows.compactMap { row -> LawUpdateItem? in
                            guard relevant(topic: key, title: row.title, summary: row.summary), withinWindow(date: row.date, scope: scope) else { return nil }
                            return LawUpdateItem(title: row.title, link: row.link, source: row.source, date: row.date, summary: row.summary, topic: key, kind: "News", scope: scope)
                        }
                        return (key, scope, items, scope == "news" ? "" : "")
                    }
                }
                for term in (frTerms[key] ?? []).prefix(2) {
                    group.addTask {
                        let items = await fetchFederalRegister(term: term).map { it -> LawUpdateItem in
                            LawUpdateItem(title: it.title, link: it.link, source: it.source, date: it.date, summary: it.summary, topic: key, kind: it.kind, scope: "national")
                        }
                        return (key, "federal", items, "")
                    }
                }
            }
            for await (key, _scope, items, _) in group {
                raw[key, default: []].append(contentsOf: items.map { it in
                    it.topic.isEmpty ? LawUpdateItem(title: it.title, link: it.link, source: it.source, date: it.date, summary: it.summary, topic: key, kind: it.kind, scope: it.scope) : it
                })
            }
        }

        let scopeRank = ["local": 0, "state": 1, "national": 2]
        var feeds: [LawTopicFeed] = []
        for t in topics where keys.contains(t.key) {
            let collected = raw[t.key] ?? []
            let sorted = collected.sorted { a, b in
                let ra = (scopeRank[a.scope] ?? 3, a.kind == "News" ? 0 : 1)
                let rb = (scopeRank[b.scope] ?? 3, b.kind == "News" ? 0 : 1)
                if ra != rb { return ra < rb }
                return a.date > b.date
            }
            var seen = Set<String>()
            var items: [LawUpdateItem] = []
            for entry in sorted {
                let norm = String(entry.title.lowercased().replacingOccurrences(of: "[^a-z0-9]+", with: " ", options: .regularExpression).prefix(70))
                if norm.isEmpty || seen.contains(norm) { continue }
                seen.insert(norm)
                items.append(entry)
                if items.count >= 12 { break }
            }
            feeds.append(LawTopicFeed(key: t.key, title: t.title, desc: t.desc, items: items))
        }
        if keys.allSatisfy({ (raw[$0] ?? []).isEmpty }) { errors.append("No recent updates were returned — try clearing the county/city for statewide and national updates.") }
        let now = AppHTTP.formatDate(Date(), "yyyy-MM-dd HH:mm")
        return LawUpdateFeed(locationText: locationText(state: abbr, city: cityClean, county: countyClean), fetchedAt: now, topics: feeds, errors: errors)
    }

    static func officialLinks(state: String) -> [(title: String, url: String)] {
        var links: [(String, String)] = []
        let abbr = state.uppercased()
        if abbr == "NC" {
            links.append(("NC General Assembly — bills, laws & statutes", "https://www.ncleg.gov/"))
            links.append(("NC General Assembly — General Statutes", "https://www.ncleg.gov/Laws/GeneralStatutes"))
            links.append(("NC Judicial Branch — opinions & court rules", "https://www.nccourts.gov/"))
        } else {
            let q = "\(USStates.name(abbr)) legislature bills laws".addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""
            links.append(("\(USStates.name(abbr)) legislature & laws (search)", "https://www.google.com/search?q=\(q)"))
        }
        links.append(("Federal Register — newest rules & notices", "https://www.federalregister.gov/documents/search?order=newest"))
        links.append(("Congress.gov — bills & public laws", "https://www.congress.gov/"))
        links.append(("eCFR — current federal regulations", "https://www.ecfr.gov/"))
        return links
    }
}
