import CryptoKit
import Darwin
import Foundation

/// Live lookups for email addresses, phone numbers, physical addresses and IP addresses.
///
/// Mirrors `desktop/sherlock_desktop/lookups.py` so the iPhone app offers the same
/// checks as the Windows app, entirely on-device:
///
/// * email   - Gravatar profile + avatar, XposedOrNot breach exposure (which data
///             classes such as Passwords/Usernames were leaked — never plaintext
///             passwords), MX / SPF / DMARC via DNS-over-HTTPS, Kickbox disposable
///             domains, RDAP domain registration
/// * phone   - E.164 formatting + country from the bundled calling-code table and
///             WhatsApp / Truecaller / DuckDuckGo / Google look-up links
/// * address - OpenStreetMap Nominatim forward/reverse geocoding, structured parts,
///             coordinates, time zone + local time
/// * ip      - ipwho.is geolocation/network, PTR via DNS-over-HTTPS, RDAP network
///             registration + abuse contact, Shodan host report link
struct LookupEndpoints: Sendable {
    var gravatar = "https://gravatar.com"
    var avatar = "https://www.gravatar.com"
    var doh = "https://dns.google/resolve"
    var kickbox = "https://open.kickbox.com/v1/disposable"
    var rdap = "https://rdap.org"
    var nominatim = "https://nominatim.openstreetmap.org"
    var timeapi = "https://timeapi.io"
    var ipwho = "https://ipwho.is"
    var xposed = "https://api.xposedornot.com/v1/breach-analytics"
    var github = "https://api.github.com"
    var keybase = "https://keybase.io/_/api/1.0"
}

enum ContactLookup {
    static let userAgent = "SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)"
    static let maxContext = 520

    /// Live services. Overridable by the engine self-test so it can run against local fixtures.
    static var endpoints = LookupEndpoints()

    /// Calling code -> [[ISO2, country name]] (bundled country_codes.json). Overridable in tests.
    static var countryCodes: [String: [[String]]] = ContactLookup.loadBundledCountryCodes()

    // MARK: - HTTP plumbing

    private final class HTTP: @unchecked Sendable {
        let session: URLSession

        init(timeout: TimeInterval) {
            let cfg = URLSessionConfiguration.ephemeral
            cfg.timeoutIntervalForRequest = timeout
            cfg.timeoutIntervalForResource = max(timeout * 2, 20)
            cfg.httpShouldSetCookies = false
            cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
            cfg.urlCache = nil
            cfg.waitsForConnectivity = false
            session = URLSession(configuration: cfg)
        }

        func finish() {
            session.finishTasksAndInvalidate()
        }

        func get(_ base: String, query: [URLQueryItem] = [], accept: String = "*/*") async throws -> (Int, Data, HTTPURLResponse) {
            var comps = URLComponents(string: base)
            if !query.isEmpty {
                let existingItems = comps?.queryItems ?? []
                comps?.queryItems = existingItems + query
            }
            guard let url = comps?.url else { throw URLError(.badURL) }
            var request = URLRequest(url: url)
            request.httpMethod = "GET"
            request.setValue(ContactLookup.userAgent, forHTTPHeaderField: "User-Agent")
            request.setValue(accept, forHTTPHeaderField: "Accept")
            let (data, response) = try await session.data(for: request)
            guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
            return (http.statusCode, data, http)
        }
    }

    private static func clampTimeout(_ value: TimeInterval) -> TimeInterval {
        min(15, max(4, value))
    }

    private static func shortError(_ error: Error) -> String {
        if error is CancellationError { return "Cancelled" }
        let ns = error as NSError
        if ns.domain == NSURLErrorDomain {
            switch ns.code {
            case NSURLErrorTimedOut: return "Timeout Error"
            case NSURLErrorCancelled: return "Cancelled"
            case NSURLErrorCannotConnectToHost, NSURLErrorCannotFindHost, NSURLErrorNotConnectedToInternet,
                 NSURLErrorNetworkConnectionLost, NSURLErrorDNSLookupFailed, NSURLErrorInternationalRoamingOff,
                 NSURLErrorDataNotAllowed:
                return "Connection error"
            case NSURLErrorSecureConnectionFailed, NSURLErrorServerCertificateUntrusted, NSURLErrorServerCertificateHasBadDate,
                 NSURLErrorServerCertificateNotYetValid, NSURLErrorServerCertificateHasUnknownRoot:
                return "TLS/SSL error"
            default: return "Request error (\(ns.code))"
            }
        }
        return "Request error"
    }

    private static func trimText(_ text: String, limit: Int = maxContext) -> String {
        let collapsed = text.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
        if collapsed.count <= limit { return collapsed }
        return String(collapsed.prefix(limit - 1)) + "…"
    }

    private static func row(_ site: String, _ status: QueryStatus, label: String? = nil, url: String = "", source: String = "",
                            time: Double? = nil, context: String? = nil, http: Int? = nil) -> SiteResult {
        let text = trimText(context ?? "")
        return SiteResult(
            site: site, url: url, urlMain: source.isEmpty ? "" : "https://\(source)/", status: status,
            queryTime: time, context: text.isEmpty ? nil : text, httpStatus: http, label: label
        )
    }

    private static func jsonObject(_ data: Data) -> [String: Any] {
        (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
    }

    private static func elapsed(since start: Date) -> Double {
        Date().timeIntervalSince(start)
    }

    /// True when the task is cancelled or the UI asked to stop (keeps `await` out of boolean expressions).
    @inline(__always)
    private static func stopNow(_ isCancelled: @MainActor () -> Bool) async -> Bool {
        if Task.isCancelled { return true }
        return await isCancelled()
    }

    // MARK: - Country calling codes

    private static func loadBundledCountryCodes() -> [String: [[String]]] {
        guard let url = Bundle.main.url(forResource: "country_codes", withExtension: "json"),
              let data = try? Data(contentsOf: url),
              let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let codes = root["codes"] as? [String: [[String]]] else {
            return [:]
        }
        return codes
    }

    private static func matchCallingCode(_ digits: String) -> (code: String, iso: String, country: String)? {
        for length in [4, 3, 2, 1] where digits.count > length {
            let prefix = String(digits.prefix(length))
            if let entries = countryCodes[prefix], let first = entries.first, first.count >= 2 {
                return (prefix, first[0], first[1])
            }
        }
        return nil
    }

    // MARK: - Entry point

    /// Runs the live lookup for `mode` and streams each finished row through `onResult`.
    /// Returns the rows collected so far (partial results when cancelled).
    static func lookup(mode: TargetMode, target: String, timeout: TimeInterval,
                       isCancelled: @escaping @MainActor () -> Bool,
                       onResult: @escaping @MainActor (SiteResult) -> Void) async -> [SiteResult] {
        let http = HTTP(timeout: clampTimeout(timeout))
        defer { http.finish() }
        switch mode {
        case .email:
            return await emailLookup(target, http: http, isCancelled: isCancelled, onResult: onResult)
        case .phone:
            return await phoneLookup(target, isCancelled: isCancelled, onResult: onResult)
        case .address:
            return await addressLookup(target, http: http, isCancelled: isCancelled, onResult: onResult)
        case .ip:
            return await ipLookup(target, http: http, isCancelled: isCancelled, onResult: onResult)
        case .username:
            return []
        }
    }

    // MARK: - Email

    private static func md5Hex(_ text: String) -> String {
        Insecure.MD5.hash(data: Data(text.utf8)).map { String(format: "%02x", $0) }.joined()
    }

    private static func cleanTXT(_ raw: String) -> String {
        let joined = raw.replacingOccurrences(of: "\" \"", with: "")
        let unquoted = joined.replacingOccurrences(of: "\"", with: "")
        return unquoted.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
    }

    private static func dohAnswers(_ http: HTTP, name: String, type: String) async throws -> [String] {
        let result = try await http.get(endpoints.doh, query: [URLQueryItem(name: "name", value: name), URLQueryItem(name: "type", value: type)],
                                        accept: "application/dns-json")
        guard result.0 == 200 else { throw URLError(.badServerResponse) }
        let obj = jsonObject(result.1)
        let answers = obj["Answer"] as? [[String: Any]] ?? []
        return answers.compactMap { $0["data"] as? String }
    }

    private static func classifyMX(_ hosts: [String]) -> String {
        let providers: [([String], String)] = [
            (["google.com", "googlemail.com", "gmail"], "Google Workspace / Gmail"),
            (["outlook", "hotmail", "microsoft", "office365", "protection.outlook"], "Microsoft 365 / Outlook"),
            (["yahoodns", "yahoo"], "Yahoo Mail"),
            (["icloud", "me.com", "mac.com"], "iCloud Mail"),
            (["protonmail", "proton.me"], "Proton Mail"),
            (["zoho"], "Zoho Mail"),
            (["yandex"], "Yandex Mail"),
            (["mail.ru"], "Mail.ru"),
            (["messagingengine", "fastmail"], "Fastmail"),
            (["gmx", "web.de", "1und1"], "GMX / Web.de"),
            (["privateemail", "registrar-servers"], "Namecheap Private Email"),
            (["secureserver"], "GoDaddy"),
            (["qq.com"], "QQ Mail"),
            (["163.com", "126.com", "netease"], "NetEase Mail"),
            (["mimecast"], "Mimecast"),
            (["barracuda"], "Barracuda"),
            (["amazonses", "aws"], "Amazon SES / WorkMail"),
            (["cloudflare"], "Cloudflare Email Routing"),
            (["mailgun", "sendgrid", "postmark", "mandrill"], "Transactional mail provider"),
        ]
        let joined = hosts.joined(separator: " ").lowercased()
        for (needles, label) in providers where needles.contains(where: { joined.contains($0) }) {
            return label
        }
        return ""
    }

    private static func parseDatePrefix(_ text: String) -> Date? {
        let prefix = String(text.prefix(10))
        guard prefix.count == 10 else { return nil }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = "yyyy-MM-dd"
        return formatter.date(from: prefix)
    }

    private static func vcardFN(_ entity: [String: Any]) -> String {
        guard let vcard = entity["vcardArray"] as? [Any], vcard.count > 1, let items = vcard[1] as? [Any] else { return "" }
        for item in items {
            if let entry = item as? [Any], entry.count >= 4, (entry[0] as? String) == "fn", let value = entry[3] as? String {
                return value.trimmingCharacters(in: .whitespacesAndNewlines)
            }
        }
        return ""
    }

    private static func rdapRegistrar(_ data: [String: Any]) -> String {
        func walk(_ entities: [[String: Any]]?) -> String {
            for entity in entities ?? [] {
                let roles = (entity["roles"] as? [String] ?? []).map { $0.lowercased() }
                if roles.contains("registrar") {
                    let name = vcardFN(entity)
                    if !name.isEmpty { return name }
                }
                if let nested = entity["entities"] as? [[String: Any]] {
                    let found = walk(nested)
                    if !found.isEmpty { return found }
                }
            }
            return ""
        }
        return walk(data["entities"] as? [[String: Any]])
    }

    private static func flattenExposedData(_ nodes: [[String: Any]], into flat: inout [String: Int]) {
        for node in nodes {
            if let children = node["children"] as? [[String: Any]], !children.isEmpty {
                flattenExposedData(children, into: &flat)
            } else if let name = node["name"] as? String {
                let label = name.replacingOccurrences(of: "data_", with: "")
                let value: Int
                if let number = node["value"] as? Int { value = number }
                else if let number = node["value"] as? Double { value = Int(number) }
                else if let text = node["value"] as? String, let number = Int(text) { value = number }
                else { value = 0 }
                flat[label, default: 0] += value
            }
        }
    }

    private static func emailLookup(_ email: String, http: HTTP, isCancelled: @escaping @MainActor () -> Bool,
                                    onResult: @escaping @MainActor (SiteResult) -> Void) async -> [SiteResult] {
        let target = email.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let domain = target.split(separator: "@").last.map(String.init) ?? target
        let md5 = md5Hex(target)
        let ep = endpoints
        var collected: [SiteResult] = []

        // 1. Gravatar profile
        let checkProfile: @Sendable () async -> SiteResult = {
            let started = Date()
            do {
                let (status, data, _) = try await http.get("\(ep.gravatar)/\(md5).json", accept: "application/json")
                let time = elapsed(since: started)
                if status == 200 {
                    let obj = jsonObject(data)
                    let entries = obj["entry"] as? [[String: Any]] ?? []
                    let entry = entries.first ?? [:]
                    let profileURL = entry["profileUrl"] as? String ?? "https://gravatar.com/\(md5)"
                    var parts: [String] = []
                    if let name = entry["displayName"] as? String, !name.isEmpty { parts.append(name) }
                    if let pronouns = entry["pronouns"] as? String, !pronouns.isEmpty { parts.append(pronouns) }
                    if let location = entry["currentLocation"] as? String, !location.isEmpty { parts.append(location) }
                    if let about = entry["aboutMe"] as? String {
                        let cleaned = about.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
                        if !cleaned.isEmpty { parts.append(String(cleaned.prefix(200))) }
                    }
                    if let accounts = entry["accounts"] as? [[String: Any]], !accounts.isEmpty {
                        let names = accounts.prefix(10).map { acc -> String in
                            let username = acc["username"] as? String ?? ""
                            let short = acc["shortname"] as? String ?? acc["domain"] as? String ?? "account"
                            return username.isEmpty ? short : "\(short) (@\(username))"
                        }
                        parts.append("\(accounts.count) linked account\(accounts.count == 1 ? "" : "s"): \(names.joined(separator: ", "))")
                    }
                    let context = parts.isEmpty ? "Public Gravatar profile exists for this email" : parts.joined(separator: " · ")
                    return row("Gravatar profile", .claimed, label: "Found", url: profileURL, source: "gravatar.com", time: time,
                               context: context, http: 200)
                }
                if status == 404 {
                    return row("Gravatar profile", .available, label: "Not found", source: "gravatar.com", time: time,
                               context: "No public Gravatar profile for this email hash", http: 404)
                }
                return row("Gravatar profile", .unknown, label: "Error", source: "gravatar.com", time: time,
                           context: "Gravatar answered HTTP \(status)", http: status)
            } catch {
                return row("Gravatar profile", .unknown, label: "Error", source: "gravatar.com",
                           time: elapsed(since: started), context: shortError(error))
            }
        }

        // 2. Gravatar avatar
        let checkAvatar: @Sendable () async -> SiteResult = {
            let started = Date()
            do {
                let (status, _, _) = try await http.get("\(ep.avatar)/\(md5)", query: [URLQueryItem(name: "d", value: "404")])
                let time = elapsed(since: started)
                if status == 200 {
                    return row("Gravatar avatar", .claimed, label: "Found", url: "https://www.gravatar.com/avatar/\(md5)?s=200",
                               source: "gravatar.com", time: time, context: "Custom avatar image is available for this email", http: 200)
                }
                if status == 404 {
                    return row("Gravatar avatar", .available, label: "Not found", source: "gravatar.com", time: time,
                               context: "No custom Gravatar avatar for this email", http: 404)
                }
                return row("Gravatar avatar", .unknown, label: "Error", source: "gravatar.com", time: time,
                           context: "Gravatar avatar endpoint answered HTTP \(status)", http: status)
            } catch {
                return row("Gravatar avatar", .unknown, label: "Error", source: "gravatar.com",
                           time: elapsed(since: started), context: shortError(error))
            }
        }

        // 3. Data breach exposure (XposedOrNot) — which data classes leaked, never plaintext passwords
        let checkBreaches: @Sendable () async -> SiteResult = {
            let started = Date()
            do {
                let (status, data, _) = try await http.get(ep.xposed, query: [URLQueryItem(name: "email", value: target)], accept: "application/json")
                let time = elapsed(since: started)
                if status == 200 || status == 404 {
                    let obj = status == 200 ? jsonObject(data) : [:]
                    let ebRoot = obj["ExposedBreaches"] as? [String: Any] ?? [:]
                    let breaches = ebRoot["breaches_details"] as? [[String: Any]] ?? []
                    if !breaches.isEmpty {
                        let names = breaches.compactMap { $0["breach"] as? String }.filter { !$0.isEmpty }
                        let metrics = obj["BreachMetrics"] as? [String: Any] ?? [:]
                        var flat: [String: Int] = [:]
                        flattenExposedData(metrics["xposed_data"] as? [[String: Any]] ?? [], into: &flat)
                        let priority = ["Passwords", "Usernames", "Email addresses", "Names", "Phone numbers",
                                        "Physical addresses", "Dates of birth", "IP addresses", "Auth Tokens"]
                        var ordered = priority.filter { flat[$0] != nil }
                        ordered += flat.keys.filter { !priority.contains($0) }.sorted()
                        let dataText = ordered.prefix(8).map { "\($0) ×\(flat[$0] ?? 0)" }.joined(separator: ", ")
                        var parts: [String] = []
                        if let riskList = metrics["risk"] as? [[String: Any]], let first = riskList.first,
                           let label = first["risk_label"] as? String {
                            let score = (first["risk_score"] as? NSNumber)?.stringValue ?? "\(first["risk_score"] ?? "")"
                            parts.append("Risk: \(label) \(score)/100")
                        }
                        var breachText = "\(names.count) breach\(names.count == 1 ? "" : "es"): \(names.prefix(8).joined(separator: ", "))"
                        if names.count > 8 { breachText += " …" }
                        parts.append(breachText)
                        if !dataText.isEmpty { parts.append("Leaked data: \(dataText)") }
                        if let strengthList = metrics["passwords_strength"] as? [[String: Any]], let strength = strengthList.first {
                            var bits: [String] = []
                            for (key, word) in [("PlainText", "plaintext"), ("EasyToCrack", "easy to crack"), ("StrongHash", "strongly hashed")] {
                                let value = (strength[key] as? NSNumber)?.intValue ?? 0
                                if value > 0 { bits.append("\(value) \(word)") }
                            }
                            if !bits.isEmpty { parts.append("Passwords in breaches: " + bits.joined(separator: ", ")) }
                        }
                        parts.append("plaintext passwords are never shown")
                        return row("Data breaches", .unknown, label: "Exposed", source: "xposedornot.com", time: time,
                                   context: parts.joined(separator: " · "), http: status)
                    }
                    return row("Data breaches", .available, label: "Not found", source: "xposedornot.com", time: time,
                               context: "No known public breach records for this email (XposedOrNot)", http: status)
                }
                if status == 429 {
                    return row("Data breaches", .unknown, label: "Rate limited", source: "xposedornot.com", time: time,
                               context: "Breach service rate-limited this lookup — try again later", http: 429)
                }
                return row("Data breaches", .unknown, label: "Unavailable", source: "xposedornot.com", time: time,
                           context: "XposedOrNot answered HTTP \(status)", http: status)
            } catch {
                return row("Data breaches", .unknown, label: "Unavailable", source: "xposedornot.com",
                           time: elapsed(since: started), context: shortError(error))
            }
        }

        // 4. MX records
        let checkMX: @Sendable () async -> SiteResult = {
            let started = Date()
            do {
                let answers = try await dohAnswers(http, name: domain, type: "MX")
                var records: [(Int, String)] = []
                var nullMX = false
                for item in answers {
                    let bits = item.split(separator: " ").map(String.init)
                    guard !bits.isEmpty else { continue }
                    let pref = Int(bits[0]) ?? 0
                    let host = (bits.last ?? "").trimmingCharacters(in: CharacterSet(charactersIn: ".")).lowercased()
                    if host.isEmpty { nullMX = true; continue }
                    records.append((pref, host))
                }
                records.sort { $0.0 < $1.0 }
                let time = elapsed(since: started)
                if !records.isEmpty {
                    let hosts = records.map { $0.1 }
                    let provider = classifyMX(hosts)
                    let prefix = provider.isEmpty ? "" : "\(provider) · "
                    let listing = records.prefix(6).map { "\($0.0) \($0.1)" }.joined(separator: ", ") + (records.count > 6 ? " …" : "")
                    return row("Mail server (MX)", .info, source: "dns.google", time: time,
                               context: "\(prefix)\(records.count) MX record\(records.count == 1 ? "" : "s"): \(listing)")
                }
                if nullMX {
                    return row("Mail server (MX)", .unknown, label: "No mail", source: "dns.google", time: time,
                               context: "Null MX record (0 .) — this domain explicitly accepts no email")
                }
                return row("Mail server (MX)", .unknown, label: "No MX", source: "dns.google", time: time,
                           context: "No MX records found — this domain cannot receive email")
            } catch {
                return row("Mail server (MX)", .unknown, label: "Error", source: "dns.google",
                           time: elapsed(since: started), context: shortError(error))
            }
        }

        // 5. SPF
        let checkSPF: @Sendable () async -> SiteResult = {
            let started = Date()
            do {
                let answers = try await dohAnswers(http, name: domain, type: "TXT").map(cleanTXT)
                let time = elapsed(since: started)
                if let spf = answers.first(where: { $0.lowercased().hasPrefix("v=spf1") }) {
                    return row("SPF record", .info, source: "dns.google", time: time, context: spf)
                }
                return row("SPF record", .unknown, label: "No SPF", source: "dns.google", time: time,
                           context: "No SPF record published — anyone can spoof this domain in envelope senders")
            } catch {
                return row("SPF record", .unknown, label: "Error", source: "dns.google",
                           time: elapsed(since: started), context: shortError(error))
            }
        }

        // 6. DMARC
        let checkDMARC: @Sendable () async -> SiteResult = {
            let started = Date()
            do {
                let answers = try await dohAnswers(http, name: "_dmarc.\(domain)", type: "TXT").map(cleanTXT)
                let time = elapsed(since: started)
                if let dmarc = answers.first(where: { $0.lowercased().hasPrefix("v=dmarc1") }) {
                    return row("DMARC record", .info, source: "dns.google", time: time, context: dmarc)
                }
                return row("DMARC record", .unknown, label: "No DMARC", source: "dns.google", time: time,
                           context: "No DMARC policy at _dmarc.\(domain)")
            } catch {
                return row("DMARC record", .unknown, label: "Error", source: "dns.google",
                           time: elapsed(since: started), context: shortError(error))
            }
        }

        // 7. Disposable domain
        let checkDisposable: @Sendable () async -> SiteResult = {
            let started = Date()
            do {
                let encoded = domain.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? domain
                let (status, data, _) = try await http.get("\(ep.kickbox)/\(encoded)", accept: "application/json")
                let time = elapsed(since: started)
                if status == 200 {
                    let disposable = (jsonObject(data)["disposable"] as? Bool) ?? false
                    if disposable {
                        return row("Disposable domain", .unknown, label: "Disposable", source: "open.kickbox.com", time: time,
                                   context: "Listed as a disposable / temporary email domain (Kickbox blocklist)", http: 200)
                    }
                    return row("Disposable domain", .info, label: "Not listed", source: "open.kickbox.com", time: time,
                               context: "Not in the Kickbox disposable-domain blocklist", http: 200)
                }
                return row("Disposable domain", .unknown, label: "Error", source: "open.kickbox.com", time: time,
                           context: "Kickbox answered HTTP \(status)", http: status)
            } catch {
                return row("Disposable domain", .unknown, label: "Error", source: "open.kickbox.com",
                           time: elapsed(since: started), context: shortError(error))
            }
        }

        // 8. RDAP domain registration
        let checkRDAP: @Sendable () async -> SiteResult = {
            let started = Date()
            let link = "\(ep.rdap)/domain/\(domain)"
            do {
                let (status, data, _) = try await http.get(link, accept: "application/rdap+json, application/json")
                let time = elapsed(since: started)
                if status == 200 {
                    let obj = jsonObject(data)
                    var events: [String: String] = [:]
                    for event in obj["events"] as? [[String: Any]] ?? [] {
                        if let action = event["eventAction"] as? String, let date = event["eventDate"] as? String {
                            events[action.lowercased()] = date
                        }
                    }
                    var parts: [String] = []
                    let registrationText = events["registration"] ?? ""
                    if let created = parseDatePrefix(registrationText) {
                        let years = Date().timeIntervalSince(created) / (365.25 * 86400)
                        let dateText = String(registrationText.prefix(10))
                        parts.append(String(format: "Registered %@ (%.1f years ago)", dateText, years))
                    }
                    let expirationText = events["expiration"] ?? events["expiry"] ?? ""
                    if parseDatePrefix(expirationText) != nil {
                        parts.append("expires \(String(expirationText.prefix(10)))")
                    }
                    let registrar = rdapRegistrar(obj)
                    if !registrar.isEmpty { parts.append("registrar: \(registrar)") }
                    let statuses = (obj["status"] as? [String] ?? []).map {
                        $0.replacingOccurrences(of: "client ", with: "").replacingOccurrences(of: "server ", with: "")
                    }
                    if !statuses.isEmpty { parts.append("status: \(statuses.prefix(3).joined(separator: ", "))") }
                    let nameservers = (obj["nameservers"] as? [[String: Any]] ?? []).compactMap { ($0["ldhName"] as? String)?.lowercased() }
                    if !nameservers.isEmpty { parts.append("NS: \(nameservers.prefix(4).joined(separator: ", "))") }
                    return row("Domain registration", .info, url: link, source: "rdap.org", time: time,
                               context: parts.isEmpty ? "RDAP record found" : parts.joined(separator: " · "), http: 200)
                }
                if status == 404 {
                    let tld = domain.split(separator: ".").last.map(String.init) ?? domain
                    return row("Domain registration", .unknown, label: "No RDAP", source: "rdap.org", time: time,
                               context: "No RDAP record for .\(tld) via rdap.org", http: 404)
                }
                return row("Domain registration", .unknown, label: "Unavailable", source: "rdap.org", time: time,
                           context: "RDAP answered HTTP \(status)", http: status)
            } catch {
                return row("Domain registration", .unknown, label: "Unavailable", source: "rdap.org",
                           time: elapsed(since: started), context: shortError(error))
            }
        }

        // 9 + 10. Website pages mentioning the email (live search links)
        let encodedTarget = target.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? target
        let checkWebDDG: @Sendable () async -> SiteResult = {
            row("Web pages (DuckDuckGo)", .info, label: "Search link", url: "https://duckduckgo.com/?q=%22\(encodedTarget)%22",
                source: "duckduckgo.com", context: "Search DuckDuckGo for website pages mentioning this email")
        }
        let checkWebGoogle: @Sendable () async -> SiteResult = {
            row("Google search", .info, label: "Search link", url: "https://www.google.com/search?q=%22\(encodedTarget)%22",
                source: "google.com", context: "Search Google for website pages mentioning this email")
        }

        let checks: [@Sendable () async -> SiteResult] = [
            checkProfile, checkAvatar, checkBreaches, checkMX, checkSPF, checkDMARC, checkDisposable, checkRDAP,
            checkWebDDG, checkWebGoogle,
        ]
        await withTaskGroup(of: SiteResult.self) { group in
            for check in checks {
                group.addTask { await check() }
            }
            for await result in group {
                if await stopNow(isCancelled) {
                    group.cancelAll()
                    break
                }
                collected.append(result)
                await onResult(result)
            }
        }
        // 11-13. Related people: Gravatar-linked GitHub account + Keybase proofs
        if !(await stopNow(isCancelled)) {
            let related = await RelatedLookup.rows(forEmail: target, timeout: 8, isCancelled: isCancelled, onResult: onResult)
            collected.append(contentsOf: related)
        }
        return collected
    }

    // MARK: - Phone

    private static func phoneLookup(_ raw: String, isCancelled: @escaping @MainActor () -> Bool,
                                    onResult: @escaping @MainActor (SiteResult) -> Void) async -> [SiteResult] {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        var digits = TargetResolver.digits(text)
        let hasPlus = text.hasPrefix("+")
        var notes: [String] = []
        if !hasPlus {
            if digits.count == 10 {
                digits = "1" + digits
                notes.append("assumed +1 (US/Canada)")
            } else if digits.count == 11 && digits.hasPrefix("1") {
                notes.append("assumed +1 (US/Canada)")
            } else {
                digits = ""
            }
        }
        var valid = false
        var e164 = ""
        var cc = ""
        var iso = ""
        var country = ""
        var national = ""
        if !digits.isEmpty, let match = matchCallingCode(digits) {
            cc = match.code
            iso = match.iso
            country = match.country
            national = String(digits.dropFirst(cc.count))
            valid = (7...15).contains(digits.count) && national.count >= 4
        }
        if valid { e164 = "+\(digits)" }

        var rows: [SiteResult] = []
        func emit(_ result: SiteResult) async -> Bool {
            if await stopNow(isCancelled) { return false }
            rows.append(result)
            await onResult(result)
            return true
        }

        if valid {
            let extra = notes.isEmpty ? "" : " · " + notes.joined(separator: "; ")
            guard await emit(row("Number format", .info, context: "E.164 \(e164) · \(country) (+\(cc)) · national number \(national)\(extra)")) else { return rows }
        } else {
            guard await emit(row("Number format", .unknown, label: "Invalid",
                                 context: "Not a valid international number — include the country code with a leading + (7–15 digits)")) else { return rows }
        }

        let encoded = e164.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? e164
        let tISO = (!iso.isEmpty && iso != "001") ? iso.lowercased() : "us"
        let links: [(String, String, String, String, String)] = [
            ("WhatsApp chat link", "Chat link", "https://wa.me/\(digits)", "wa.me",
             "Open a WhatsApp chat for this number — WhatsApp shows whether it is registered"),
            ("Truecaller search", "Search link", "https://www.truecaller.com/search/\(tISO)/\(national)", "truecaller.com",
             "Search Truecaller for \(valid ? e164 : text)"),
            ("DuckDuckGo search", "Search link", "https://duckduckgo.com/?q=%22\(encoded)%22", "duckduckgo.com",
             "Web search DuckDuckGo for “\(valid ? e164 : text)”"),
            ("Google search", "Search link", "https://www.google.com/search?q=%22\(encoded)%22", "google.com",
             "Web search Google for “\(valid ? e164 : text)”"),
        ]
        for (site, label, url, source, context) in links {
            let result: SiteResult
            if valid {
                result = row(site, .info, label: label, url: url, source: source, context: context)
            } else {
                result = row(site, .available, label: "Skipped", source: source, context: "Skipped because the number is not valid")
            }
            guard await emit(result) else { return rows }
        }
        return rows
    }

    // MARK: - Address

    private static let coordsRegex = try! NSRegularExpression(pattern: "^\\s*(-?\\d{1,3}(?:\\.\\d+)?)\\s*,\\s*(-?\\d{1,3}(?:\\.\\d+)?)\\s*$")

    private static func osmLink(_ place: [String: Any]) -> String {
        let otype = place["osm_type"] as? String ?? ""
        let oid = place["osm_id"].map { "\($0)" } ?? ""
        if !otype.isEmpty, !oid.isEmpty, otype != "0" {
            return "https://www.openstreetmap.org/\(otype)/\(oid)"
        }
        let lat = place["lat"].map { "\($0)" } ?? ""
        let lon = place["lon"].map { "\($0)" } ?? ""
        return "https://www.openstreetmap.org/?mlat=\(lat)&mlon=\(lon)#map=17/\(lat)/\(lon)"
    }

    private static func formatUTCOffset(_ seconds: Int) -> String {
        let sign = seconds >= 0 ? "+" : "-"
        let value = abs(seconds)
        return String(format: "UTC%@%02d:%02d", sign, value / 3600, (value % 3600) / 60)
    }

    private static func addressLookup(_ raw: String, http: HTTP, isCancelled: @escaping @MainActor () -> Bool,
                                      onResult: @escaping @MainActor (SiteResult) -> Void) async -> [SiteResult] {
        let text = raw.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
        let ep = endpoints
        var rows: [SiteResult] = []
        func emit(_ result: SiteResult) async -> Bool {
            if await stopNow(isCancelled) { return false }
            rows.append(result)
            await onResult(result)
            return true
        }
        func skipped(_ site: String, _ source: String) -> SiteResult {
            row(site, .available, label: "Skipped", source: source, context: "Skipped because no place matched")
        }

        var place: [String: Any]?
        let started = Date()
        var matchCount = 0

        let ns = text as NSString
        if let match = coordsRegex.firstMatch(in: text, range: NSRange(location: 0, length: ns.length)),
           match.numberOfRanges >= 3,
           let lat = Double(ns.substring(with: match.range(at: 1))),
           let lon = Double(ns.substring(with: match.range(at: 2))) {
            do {
                let (status, data, _) = try await http.get(
                    "\(ep.nominatim)/reverse",
                    query: [URLQueryItem(name: "lat", value: String(lat)), URLQueryItem(name: "lon", value: String(lon)),
                            URLQueryItem(name: "format", value: "jsonv2"), URLQueryItem(name: "addressdetails", value: "1"),
                            URLQueryItem(name: "zoom", value: "18")],
                    accept: "application/json")
                let time = elapsed(since: started)
                let obj = jsonObject(data)
                if status == 200, obj["lat"] != nil, obj["error"] == nil {
                    place = obj
                    matchCount = 1
                    guard await emit(row("Address match", .claimed, label: "Found", url: osmLink(obj), source: "openstreetmap.org",
                                         time: time, context: obj["display_name"] as? String ?? "Reverse geocoded place", http: 200)) else { return rows }
                } else if status == 200 {
                    guard await emit(row("Address match", .available, label: "Not found", source: "openstreetmap.org", time: time,
                                         context: "No place found at these coordinates", http: 200)) else { return rows }
                } else {
                    guard await emit(row("Address match", .unknown, label: "Error", source: "openstreetmap.org", time: time,
                                         context: "Nominatim answered HTTP \(status)", http: status)) else { return rows }
                }
            } catch {
                guard await emit(row("Address match", .unknown, label: "Error", source: "openstreetmap.org",
                                     time: elapsed(since: started), context: shortError(error))) else { return rows }
            }
        } else {
            do {
                let (status, data, _) = try await http.get(
                    "\(ep.nominatim)/search",
                    query: [URLQueryItem(name: "q", value: text), URLQueryItem(name: "format", value: "jsonv2"),
                            URLQueryItem(name: "addressdetails", value: "1"), URLQueryItem(name: "limit", value: "5")],
                    accept: "application/json")
                let time = elapsed(since: started)
                let list = (try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]] ?? []
                if status == 200, let first = list.first {
                    place = first
                    matchCount = list.count
                    let display = first["display_name"] as? String ?? "Matched place"
                    let extra = matchCount > 1 ? " · best of \(matchCount) matches" : ""
                    guard await emit(row("Address match", .claimed, label: "Found", url: osmLink(first), source: "openstreetmap.org",
                                         time: time, context: display + extra, http: 200)) else { return rows }
                } else if status == 200 {
                    guard await emit(row("Address match", .available, label: "Not found", source: "openstreetmap.org", time: time,
                                         context: "No OpenStreetMap place matched this address", http: 200)) else { return rows }
                } else {
                    guard await emit(row("Address match", .unknown, label: "Error", source: "openstreetmap.org", time: time,
                                         context: "Nominatim answered HTTP \(status)", http: status)) else { return rows }
                }
            } catch {
                guard await emit(row("Address match", .unknown, label: "Error", source: "openstreetmap.org",
                                     time: elapsed(since: started), context: shortError(error))) else { return rows }
            }
        }

        guard let found = place else {
            for site in ["Address details", "Coordinates", "Time zone", "Google Maps", "Web pages (DuckDuckGo)"] {
                let source = site == "Time zone" ? "timeapi.io" : (site == "Google Maps" ? "google.com" : (site.hasPrefix("Web pages") ? "duckduckgo.com" : "openstreetmap.org"))
                guard await emit(skipped(site, source)) else { return rows }
            }
            return rows
        }

        // Address details
        let address = found["address"] as? [String: Any] ?? [:]
        let order = ["house_number", "road", "pedestrian", "neighbourhood", "suburb", "quarter", "city", "town",
                     "village", "municipality", "county", "state", "postcode", "country"]
        var parts: [String] = []
        for key in order {
            if let value = address[key] as? String, !value.isEmpty, !parts.contains(value) { parts.append(value) }
        }
        var details = parts.isEmpty ? "No structured address parts returned" : parts.joined(separator: ", ")
        let kindParts = [found["category"] as? String ?? "", found["type"] as? String ?? ""].filter { !$0.isEmpty }
        if !kindParts.isEmpty { details += " · OSM type: \(kindParts.joined(separator: "/"))" }
        if let name = found["name"] as? String, !name.isEmpty { details = "\(name) — \(details)" }
        guard await emit(row("Address details", .info, source: "openstreetmap.org", context: details)) else { return rows }

        // Coordinates
        let latText = found["lat"].map { "\($0)" } ?? ""
        let lonText = found["lon"].map { "\($0)" } ?? ""
        var coordContext = "Latitude \(latText), Longitude \(lonText)"
        let osmType = found["osm_type"] as? String ?? ""
        let osmID = found["osm_id"].map { "\($0)" } ?? ""
        if !osmType.isEmpty, !osmID.isEmpty { coordContext += " · OSM \(osmType)/\(osmID)" }
        guard await emit(row("Coordinates", .info, source: "openstreetmap.org", context: coordContext)) else { return rows }

        // Time zone + local time
        let tzStart = Date()
        do {
            let (status, data, _) = try await http.get(
                "\(ep.timeapi)/api/TimeZone/coordinate",
                query: [URLQueryItem(name: "latitude", value: latText), URLQueryItem(name: "longitude", value: lonText)],
                accept: "application/json")
            let time = elapsed(since: tzStart)
            if status == 200 {
                let obj = jsonObject(data)
                let zone = obj["timeZone"] as? String ?? "Unknown zone"
                let local = obj["currentLocalTime"] as? String ?? ""
                var clock = ""
                if local.count >= 16 {
                    let start = local.index(local.startIndex, offsetBy: 11)
                    let end = local.index(local.startIndex, offsetBy: 16)
                    clock = String(local[start..<end])
                }
                let offsetSeconds = ((obj["currentUtcOffset"] as? [String: Any])?["seconds"] as? NSNumber)?.intValue ?? 0
                let offset = formatUTCOffset(offsetSeconds)
                let context = clock.isEmpty ? "\(zone) · \(offset)" : "\(zone) · local time \(clock) · \(offset)"
                _ = await emit(row("Time zone", .info, source: "timeapi.io", time: time, context: context, http: 200))
            } else {
                _ = await emit(row("Time zone", .unknown, label: "Unavailable", source: "timeapi.io", time: time,
                                   context: "Timezone service answered HTTP \(status)", http: status))
            }
        } catch {
            _ = await emit(row("Time zone", .unknown, label: "Unavailable", source: "timeapi.io",
                               time: elapsed(since: tzStart), context: shortError(error)))
        }
        let mapsURL = "https://www.google.com/maps/search/?api=1&query=\(latText),\(lonText)"
        guard await emit(row("Google Maps", .info, label: "Map link", url: mapsURL, source: "google.com",
                             context: "Open the matched location in Google Maps")) else { return rows }
        let encodedAddress = text.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? text
        guard await emit(row("Web pages (DuckDuckGo)", .info, label: "Search link",
                             url: "https://duckduckgo.com/?q=%22\(encodedAddress)%22", source: "duckduckgo.com",
                             context: "Search DuckDuckGo for website pages mentioning this address")) else { return rows }
        // Related people nearby: public GitHub users who list this city/region as their location.
        if !(await stopNow(isCancelled)) {
            let cityText = (address["city"] as? String) ?? (address["town"] as? String) ?? (address["village"] as? String)
                ?? (address["municipality"] as? String) ?? (address["hamlet"] as? String) ?? ""
            let stateText = (address["state"] as? String) ?? ""
            let placeLabel = [cityText, stateText].filter { !$0.isEmpty }.joined(separator: ", ")
            let relatedRows = await RelatedLookup.githubUsersNear(locationLabel: placeLabel, timeout: 8,
                                                                 isCancelled: isCancelled, onResult: onResult)
            rows.append(contentsOf: relatedRows)
        }
        _ = matchCount
        return rows
    }

    // MARK: - IP address

    private static func canonicalIP(_ raw: String) -> String {
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if TargetResolver.isValidIPv4(text) {
            let nums = text.split(separator: ".").compactMap { Int($0) }
            return nums.count == 4 ? nums.map(String.init).joined(separator: ".") : text
        }
        var addr = in6_addr()
        guard text.withCString({ inet_pton(AF_INET6, $0, &addr) }) == 1 else { return text }
        var buffer = [CChar](repeating: 0, count: Int(INET6_ADDRSTRLEN))
        guard inet_ntop(AF_INET6, &addr, &buffer, socklen_t(INET6_ADDRSTRLEN)) != nil else { return text }
        return String(cString: buffer)
    }

    private static func ipv6Nibbles(_ text: String) -> String? {
        var addr = in6_addr()
        guard text.withCString({ inet_pton(AF_INET6, $0, &addr) }) == 1 else { return nil }
        return withUnsafeBytes(of: &addr) { raw -> String in
            raw.map { String(format: "%02x", $0) }.joined()
        }
    }

    private static func ptrName(_ ip: String) -> String {
        if TargetResolver.isValidIPv4(ip) {
            return ip.split(separator: ".").reversed().joined(separator: ".") + ".in-addr.arpa"
        }
        guard let nibbles = ipv6Nibbles(ip) else { return ip }
        return nibbles.reversed().map(String.init).joined(separator: ".") + ".ip6.arpa"
    }

    private static func findAbuse(_ entities: [[String: Any]]?) -> (String, String) {
        for entity in entities ?? [] {
            let roles = (entity["roles"] as? [String] ?? []).map { $0.lowercased() }
            if roles.contains("abuse") {
                var fn = ""
                var email = ""
                if let vcard = entity["vcardArray"] as? [Any], vcard.count > 1, let items = vcard[1] as? [Any] {
                    for item in items {
                        guard let entry = item as? [Any], entry.count >= 4, let key = entry[0] as? String else { continue }
                        if key == "fn", fn.isEmpty, let value = entry[3] as? String { fn = value.trimmingCharacters(in: .whitespacesAndNewlines) }
                        if key == "email", email.isEmpty, let value = entry[3] as? String {
                            email = value.replacingOccurrences(of: "mailto:", with: "").trimmingCharacters(in: .whitespacesAndNewlines)
                        }
                    }
                }
                if !fn.isEmpty || !email.isEmpty { return (fn, email) }
            }
            let nested = findAbuse(entity["entities"] as? [[String: Any]])
            if !nested.0.isEmpty || !nested.1.isEmpty { return nested }
        }
        return ("", "")
    }

    private static func ipLookup(_ raw: String, http: HTTP, isCancelled: @escaping @MainActor () -> Bool,
                                 onResult: @escaping @MainActor (SiteResult) -> Void) async -> [SiteResult] {
        let ip = canonicalIP(raw)
        let ep = endpoints
        var collected: [SiteResult] = []

        let checkGeo: @Sendable () async -> SiteResult = {
            let started = Date()
            do {
                let (status, data, _) = try await http.get("\(ep.ipwho)/\(ip)", accept: "application/json")
                let time = elapsed(since: started)
                if status == 200 {
                    let obj = jsonObject(data)
                    if (obj["success"] as? Bool) == true {
                        var bits: [String] = []
                        let places = [obj["city"] as? String, obj["region"] as? String, obj["country"] as? String].compactMap { $0 }.filter { !$0.isEmpty }
                        if !places.isEmpty { bits.append(places.joined(separator: ", ")) }
                        if let connection = obj["connection"] as? [String: Any] {
                            if let org = (connection["org"] as? String) ?? (connection["isp"] as? String), !org.isEmpty { bits.append(org) }
                            if let asn = connection["asn"] { bits.append("AS\(asn)") }
                        }
                        if let tz = obj["timezone"] as? [String: Any], let tzid = tz["id"] as? String, !tzid.isEmpty { bits.append("tz \(tzid)") }
                        if let postal = obj["postal"] as? String, !postal.isEmpty { bits.append("postal \(postal)") }
                        bits.append("(\(obj["type"] as? String ?? "IP") · \(ip))")
                        return row("IP geolocation", .info, source: "ipwho.is", time: time, context: bits.joined(separator: " · "), http: 200)
                    }
                    let message = obj["message"] as? String ?? "private, reserved or unknown range"
                    return row("IP geolocation", .unknown, label: "Unavailable", source: "ipwho.is", time: time,
                               context: "No public geolocation: \(message)", http: 200)
                }
                return row("IP geolocation", .unknown, label: "Error", source: "ipwho.is", time: time,
                           context: "ipwho.is answered HTTP \(status)", http: status)
            } catch {
                return row("IP geolocation", .unknown, label: "Error", source: "ipwho.is",
                           time: elapsed(since: started), context: shortError(error))
            }
        }

        let checkPTR: @Sendable () async -> SiteResult = {
            let started = Date()
            do {
                let answers = try await dohAnswers(http, name: ptrName(ip), type: "PTR")
                let hosts = answers.map { $0.trimmingCharacters(in: CharacterSet(charactersIn: ". ")) }.filter { !$0.isEmpty }
                let time = elapsed(since: started)
                if !hosts.isEmpty {
                    return row("Reverse DNS (PTR)", .info, source: "dns.google", time: time, context: hosts.prefix(4).joined(separator: ", "))
                }
                return row("Reverse DNS (PTR)", .available, label: "No PTR", source: "dns.google", time: time,
                           context: "No PTR record is set for this address")
            } catch {
                return row("Reverse DNS (PTR)", .unknown, label: "Error", source: "dns.google",
                           time: elapsed(since: started), context: shortError(error))
            }
        }

        let checkRDAP: @Sendable () async -> (SiteResult, SiteResult) = {
            let started = Date()
            let link = "\(ep.rdap)/ip/\(ip)"
            let skippedAbuse = row("Abuse contact", .available, label: "Skipped", source: "rdap.org",
                                   context: "Skipped because the RDAP lookup failed")
            do {
                let (status, data, _) = try await http.get(link, accept: "application/rdap+json, application/json")
                let time = elapsed(since: started)
                if status == 200 {
                    let obj = jsonObject(data)
                    var bits: [String] = []
                    if let name = obj["name"] as? String, !name.isEmpty { bits.append(name) }
                    if let handle = obj["handle"] as? String, !handle.isEmpty { bits.append("handle \(handle)") }
                    if let start = obj["startAddress"] as? String, let end = obj["endAddress"] as? String { bits.append("\(start) – \(end)") }
                    if let country = obj["country"] as? String, !country.isEmpty { bits.append(country) }
                    if let type = obj["type"] as? String, !type.isEmpty { bits.append(type) }
                    let net = row("Network registration", .info, url: link, source: "rdap.org", time: time,
                                  context: bits.isEmpty ? "RDAP network record found" : bits.joined(separator: " · "), http: 200)
                    let (fn, email) = findAbuse(obj["entities"] as? [[String: Any]])
                    let abuse: SiteResult
                    if !fn.isEmpty || !email.isEmpty {
                        abuse = row("Abuse contact", .info, source: "rdap.org", context: [fn, email].filter { !$0.isEmpty }.joined(separator: " · "))
                    } else {
                        abuse = row("Abuse contact", .available, label: "Not listed", source: "rdap.org",
                                    context: "No abuse contact listed in the RDAP record")
                    }
                    return (net, abuse)
                }
                return (row("Network registration", .unknown, label: "Unavailable", source: "rdap.org", time: time,
                            context: "RDAP answered HTTP \(status)", http: status), skippedAbuse)
            } catch {
                return (row("Network registration", .unknown, label: "Unavailable", source: "rdap.org",
                            time: elapsed(since: started), context: shortError(error)), skippedAbuse)
            }
        }

        var abuseRow: SiteResult?
        await withTaskGroup(of: (Int, SiteResult, SiteResult?).self) { group in
            group.addTask { (0, await checkGeo(), nil) }
            group.addTask { (1, await checkPTR(), nil) }
            group.addTask {
                let pair = await checkRDAP()
                return (2, pair.0, pair.1)
            }
            for await (kind, main, extra) in group {
                if await stopNow(isCancelled) {
                    group.cancelAll()
                    break
                }
                collected.append(main)
                await onResult(main)
                if kind == 2 { abuseRow = extra }
            }
        }
        if await stopNow(isCancelled) { return collected }
        if let abuseRow {
            collected.append(abuseRow)
            await onResult(abuseRow)
        }
        let shodan = row("Shodan host report", .info, label: "Report link", url: "https://www.shodan.io/host/\(ip)", source: "shodan.io",
                         context: "Open Shodan for open ports, services and banners observed on this IP")
        collected.append(shodan)
        await onResult(shodan)
        let webRow = row("Web pages (DuckDuckGo)", .info, label: "Search link",
                         url: "https://duckduckgo.com/?q=%22\(ip)%22", source: "duckduckgo.com",
                         context: "Search DuckDuckGo for website pages mentioning this IP address")
        if !(await stopNow(isCancelled)) {
            collected.append(webRow)
            await onResult(webRow)
        }
        return collected
    }

    // MARK: - Live page preview (OpenGraph / meta / title)

    private static func htmlUnescape(_ text: String) -> String {
        var out = text
        let map = ["&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": "\"", "&#39;": "'", "&#x27;": "'", "&apos;": "'", "&nbsp;": " "]
        for (key, value) in map { out = out.replacingOccurrences(of: key, with: value) }
        if let regex = try? NSRegularExpression(pattern: "&#(x?[0-9a-fA-F]+);") {
            let ns = out as NSString
            var result = ""
            var last = 0
            for match in regex.matches(in: out, range: NSRange(location: 0, length: ns.length)) {
                result += ns.substring(with: NSRange(location: last, length: match.range.location - last))
                let token = ns.substring(with: match.range(at: 1))
                let value: UInt32?
                if token.hasPrefix("x") || token.hasPrefix("X") { value = UInt32(token.dropFirst(), radix: 16) }
                else { value = UInt32(token) }
                if let value, let scalar = Unicode.Scalar(value) { result.unicodeScalars.append(scalar) }
                last = match.range.location + match.range.length
            }
            result += ns.substring(from: last)
            out = result
        }
        return out
    }

    private static func parseAttributes(_ tag: String) -> [String: String] {
        var attrs: [String: String] = [:]
        guard let regex = try? NSRegularExpression(pattern: "([a-zA-Z_:][-a-zA-Z0-9_:.]*)\\s*=\\s*(?:\"([^\"]*)\"|'([^']*)'|([^\\s>]+))") else { return attrs }
        let ns = tag as NSString
        for match in regex.matches(in: tag, range: NSRange(location: 0, length: ns.length)) {
            let key = ns.substring(with: match.range(at: 1)).lowercased()
            for group in [2, 3, 4] {
                let range = match.range(at: group)
                if range.location != NSNotFound {
                    attrs[key] = htmlUnescape(ns.substring(with: range))
                    break
                }
            }
        }
        return attrs
    }

    /// Fetches a URL and extracts its live page title, description, OpenGraph metadata and preview image URL.
    static func fetchPreview(for rawURL: String, timeout: TimeInterval = 12) async -> PagePreview {
        let cleaned = rawURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: cleaned), let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https" else {
            return PagePreview(url: rawURL, finalURL: rawURL, status: nil, title: nil, description: nil, siteName: nil, imageURL: nil, error: "Not a web page link")
        }
        let http = HTTP(timeout: clampTimeout(timeout))
        defer { http.finish() }
        do {
            var request = URLRequest(url: url)
            request.httpMethod = "GET"
            request.setValue(userAgent, forHTTPHeaderField: "User-Agent")
            request.setValue("text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", forHTTPHeaderField: "Accept")
            let (data, response) = try await http.session.data(for: request)
            guard let final = response as? HTTPURLResponse else {
                return PagePreview(url: rawURL, finalURL: rawURL, status: nil, title: nil, description: nil, siteName: nil, imageURL: nil, error: "No HTTP response")
            }
            let body = String(data: data.prefix(400_000), encoding: .utf8) ?? String(decoding: data.prefix(400_000), as: UTF8.self)
            var meta: [String: String] = [:]
            var titleTag = ""
            if let metaRegex = try? NSRegularExpression(pattern: "(?is)<meta\\b[^>]*>") {
                let ns = body as NSString
                for match in metaRegex.matches(in: body, range: NSRange(location: 0, length: ns.length)) {
                    let attrs = parseAttributes(ns.substring(with: match.range))
                    let key = (attrs["property"] ?? attrs["name"] ?? attrs["itemprop"] ?? "").lowercased()
                    if !key.isEmpty, let content = attrs["content"], !content.isEmpty, meta[key] == nil {
                        meta[key] = content
                    }
                }
            }
            if let titleRegex = try? NSRegularExpression(pattern: "(?is)<title[^>]*>(.*?)</title>"), let match = titleRegex.firstMatch(in: body, range: NSRange(location: 0, length: (body as NSString).length)) {
                titleTag = htmlUnescape((body as NSString).substring(with: match.range(at: 1)))
            }
            func pick(_ keys: [String]) -> String? {
                for key in keys {
                    if let value = meta[key], !value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                        return trimText(htmlUnescape(value), limit: 400)
                    }
                }
                return nil
            }
            var title = pick(["og:title", "twitter:title"]) ?? trimText(titleTag, limit: 400)
            if title.isEmpty { title = final.url?.host ?? cleaned }
            if title.count > 140 { title = String(title.prefix(139)) + "…" }
            var description = pick(["og:description", "twitter:description", "description"]) ?? ""
            if description.count > 300 { description = String(description.prefix(299)) + "…" }
            var image = pick(["og:image", "og:image:url", "twitter:image", "twitter:image:src"]) ?? ""
            if !image.isEmpty, let base = final.url, let resolved = URL(string: image, relativeTo: base)?.absoluteURL { image = resolved.absoluteString }
            return PagePreview(url: rawURL, finalURL: final.url?.absoluteString ?? rawURL, status: final.statusCode, title: title,
                                description: description.isEmpty ? nil : description, siteName: pick(["og:site_name", "application-name"]),
                                imageURL: image.isEmpty ? nil : image, error: nil)
        } catch {
            return PagePreview(url: rawURL, finalURL: rawURL, status: nil, title: nil, description: nil, siteName: nil, imageURL: nil, error: shortError(error))
        }
    }
}

/// Live preview metadata for a URL (OpenGraph / meta description / title + preview image).
struct PagePreview: Sendable, Equatable {
    var url: String
    var finalURL: String
    var status: Int?
    var title: String?
    var description: String?
    var siteName: String?
    var imageURL: String?
    var error: String?
}
