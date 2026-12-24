import Darwin
import Foundation

// MARK: - Query status

/// Mirrors `sherlock_project.result.QueryStatus`.
enum QueryStatus: String, Codable, CaseIterable, Sendable {
    case claimed
    case available
    case unknown
    case waf
    case illegal
    case info

    var label: String {
        switch self {
        case .claimed: return "Claimed"
        case .available: return "Available"
        case .unknown: return "Unknown"
        case .waf: return "Blocked"
        case .illegal: return "Invalid"
        case .info: return "Info"
        }
    }

    /// Sort order used for the default "relevance" listing (claimed, then info, warnings, available).
    var rank: Int {
        switch self {
        case .claimed: return 0
        case .info: return 1
        case .unknown: return 2
        case .waf: return 3
        case .illegal: return 4
        case .available: return 5
        }
    }
}

// MARK: - Result

/// One site's result, as streamed from the engine to the store / UI.
struct SiteResult: Identifiable, Hashable, Sendable {
    let site: String
    let url: String
    let urlMain: String
    let status: QueryStatus
    let queryTime: Double?
    let context: String?
    let httpStatus: Int?
    /// Optional short pill label override (lookup rows use "Found", "Not found", "Info", "Exposed", ...).
    var label: String? = nil

    var id: String { site }

    var displayLabel: String { label ?? status.label }

    /// Display domain, e.g. `github.com`.
    var domain: String {
        for candidate in [urlMain, url] where !candidate.isEmpty {
            if let host = URL(string: candidate)?.host {
                return host.hasPrefix("www.") ? String(host.dropFirst(4)) : host
            }
        }
        return ""
    }

    var hasProfileURL: Bool { !url.isEmpty }

    /// Claimed results (profiles / found accounts) — used by "Copy links" and "Open all found".
    var opensProfile: Bool { status == .claimed && !url.isEmpty }

    /// Any row that carries a meaningful link: found profiles, lookup info links and RDAP/OSM links.
    var profileURL: URL? {
        guard !url.isEmpty, status == .claimed || status == .info || status == .available else { return nil }
        if status == .available && label == nil { return nil } // username "Available" rows keep a hypothetical URL only
        return URL(string: url)
    }

    var timeText: String {
        guard let queryTime else { return "—" }
        if queryTime < 1 { return "\(Int((queryTime * 1000).rounded())) ms" }
        return String(format: "%.2f s", queryTime)
    }
}

// MARK: - Manifest

/// Arbitrary JSON value — `request_payload` in data.json can be any nested JSON.
enum JSONValue: Codable, Hashable, Sendable {
    case string(String)
    case number(Double)
    case bool(Bool)
    case array([JSONValue])
    case object([String: JSONValue])
    case null

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if container.decodeNil() {
            self = .null
        } else if let value = try? container.decode(Bool.self) {
            self = .bool(value)
        } else if let value = try? container.decode(Double.self) {
            self = .number(value)
        } else if let value = try? container.decode(String.self) {
            self = .string(value)
        } else if let value = try? container.decode([JSONValue].self) {
            self = .array(value)
        } else if let value = try? container.decode([String: JSONValue].self) {
            self = .object(value)
        } else {
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "Unsupported JSON value")
        }
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .string(let value): try container.encode(value)
        case .number(let value): try container.encode(value)
        case .bool(let value): try container.encode(value)
        case .array(let value): try container.encode(value)
        case .object(let value): try container.encode(value)
        case .null: try container.encodeNil()
        }
    }

    /// Replaces every `{}` placeholder inside strings (recursively for objects/arrays).
    func interpolated(username: String) -> JSONValue {
        switch self {
        case .string(let text):
            return .string(text.replacingOccurrences(of: "{}", with: username))
        case .array(let items):
            return .array(items.map { $0.interpolated(username: username) })
        case .object(let dict):
            return .object(dict.mapValues { $0.interpolated(username: username) })
        case .number, .bool, .null:
            return self
        }
    }

    var stringValue: String? {
        if case .string(let value) = self { return value }
        return nil
    }

    var boolValue: Bool? {
        if case .bool(let value) = self { return value }
        return nil
    }

    /// Accepts either a single string or an array of strings.
    var stringList: [String] {
        switch self {
        case .string(let value): return [value]
        case .array(let items): return items.compactMap { $0.stringValue }
        default: return []
        }
    }

    /// Accepts either a single number or an array of numbers.
    var intList: [Int] {
        switch self {
        case .number(let value): return [Int(value)]
        case .array(let items):
            return items.compactMap { item in
                if case .number(let value) = item { return Int(value) }
                return nil
            }
        default: return []
        }
    }

    var stringDict: [String: String]? {
        guard case .object(let dict) = self else { return nil }
        var result: [String: String] = [:]
        for (key, value) in dict {
            if let text = value.stringValue { result[key] = text }
        }
        return result
    }
}

/// One site entry from `data.json`, decoded leniently (unknown fields are ignored).
struct SiteEntry: Identifiable, Hashable, Sendable {
    let name: String
    let url: String
    let urlMain: String
    let usernameClaimed: String
    let errorType: [String]
    let errorMsg: [String]
    let errorCode: [Int]
    let regexCheck: String?
    let urlProbe: String?
    let requestMethod: String?
    let requestPayload: JSONValue?
    let headers: [String: String]?
    let isNSFW: Bool

    var id: String { name }

    var domain: String {
        for candidate in [urlMain, url] where !candidate.isEmpty {
            if let host = URL(string: candidate)?.host {
                return host.hasPrefix("www.") ? String(host.dropFirst(4)) : host
            }
        }
        return ""
    }

    init?(name: String, json: [String: JSONValue]) {
        guard let url = json["url"]?.stringValue, let urlMain = json["urlMain"]?.stringValue else {
            return nil
        }
        self.name = name
        self.url = url
        self.urlMain = urlMain
        self.usernameClaimed = json["username_claimed"]?.stringValue ?? ""
        self.errorType = json["errorType"]?.stringList ?? []
        self.errorMsg = json["errorMsg"]?.stringList ?? []
        self.errorCode = json["errorCode"]?.intList ?? []
        self.regexCheck = json["regexCheck"]?.stringValue
        self.urlProbe = json["urlProbe"]?.stringValue
        self.requestMethod = json["request_method"]?.stringValue
        self.requestPayload = json["request_payload"]
        self.headers = json["headers"]?.stringDict
        self.isNSFW = json["isNSFW"]?.boolValue ?? false
    }
}

// MARK: - Scope / filters

enum SiteScope: String, CaseIterable, Identifiable, Sendable {
    case all
    case popular
    case custom

    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: return "All"
        case .popular: return "Popular"
        case .custom: return "Custom"
        }
    }

    var pickerLabel: String {
        switch self {
        case .all: return "All sites"
        case .popular: return "Popular sites"
        case .custom: return "Custom sites"
        }
    }
}

enum ResultFilter: String, CaseIterable, Identifiable, Sendable {
    case all
    case claimed
    case available
    case issues

    var id: String { rawValue }

    var title: String {
        switch self {
        case .all: return "All"
        case .claimed: return "Claimed"
        case .available: return "Available"
        case .issues: return "Issues"
        }
    }
}

struct HistoryEntry: Codable, Identifiable, Hashable, Sendable {
    let username: String
    let claimed: Int
    let total: Int
    let elapsed: Double
    let date: Date
    let cancelled: Bool
    /// "username" (default / legacy), "email", "phone", "address" or "ip".
    var mode: String? = nil

    var id: String { username.lowercased() + "|" + (mode ?? "username") }

    var targetMode: TargetMode {
        TargetMode(rawValue: mode ?? "username") ?? .username
    }

    var timeText: String {
        if elapsed < 1 { return "\(Int((elapsed * 1000).rounded())) ms" }
        return String(format: "%.1f s", elapsed)
    }

    var relativeText: String {
        let formatter = RelativeDateTimeFormatter()
        formatter.unitsStyle = .abbreviated
        return formatter.localizedString(for: date, relativeTo: Date())
    }
}

// MARK: - Target modes (username / email / phone / address / ip)

enum TargetMode: String, Codable, CaseIterable, Identifiable, Sendable {
    case username
    case email
    case phone
    case address
    case ip

    var id: String { rawValue }

    var noun: String {
        switch self {
        case .username: return "username"
        case .email: return "email"
        case .phone: return "phone number"
        case .address: return "address"
        case .ip: return "IP address"
        }
    }

    var title: String {
        switch self {
        case .username: return "Username"
        case .email: return "Email"
        case .phone: return "Phone"
        case .address: return "Address"
        case .ip: return "IP address"
        }
    }

    var symbol: String {
        switch self {
        case .username: return "at"
        case .email: return "envelope"
        case .phone: return "phone"
        case .address: return "mappin.and.ellipse"
        case .ip: return "network"
        }
    }

    /// Number of live checks a lookup runs (nil for username hunts, which depend on the site scope).
    var checkCount: Int? {
        switch self {
        case .username: return nil
        case .email: return 10
        case .phone: return 5
        case .address: return 6
        case .ip: return 6
        }
    }

    var isLookup: Bool { self != .username }
}

/// What the user picked in the "Look up as" menu; `.auto` detects the target type from the text.
enum InputType: String, CaseIterable, Identifiable, Sendable {
    case auto
    case username
    case email
    case phone
    case address
    case ip

    var id: String { rawValue }

    var title: String {
        switch self {
        case .auto: return "Auto detect"
        case .username: return "Username"
        case .email: return "Email"
        case .phone: return "Phone"
        case .address: return "Address"
        case .ip: return "IP address"
        }
    }

    var forcedMode: TargetMode? {
        switch self {
        case .auto: return nil
        case .username: return .username
        case .email: return .email
        case .phone: return .phone
        case .address: return .address
        case .ip: return .ip
        }
    }
}

enum TargetResolver {
    private static let emailRegex = try! NSRegularExpression(
        pattern: "^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
    )
    private static let phoneChars = CharacterSet(charactersIn: "+0123456789 ()-.")

    static func digits(_ text: String) -> String {
        String(text.filter { $0.isNumber })
    }

    static func isValidIPv4(_ text: String) -> Bool {
        let parts = text.split(separator: ".", omittingEmptySubsequences: false)
        guard parts.count == 4 else { return false }
        for part in parts {
            guard !part.isEmpty, part.count <= 3, part.allSatisfy({ $0.isNumber }), let value = Int(part), value <= 255 else { return false }
            if part.count > 1 && part.hasPrefix("0") { return false }
        }
        return true
    }

    static func isValidIP(_ text: String) -> Bool {
        if isValidIPv4(text) { return true }
        guard text.contains(":") else { return false }
        var addr = in6_addr()
        return text.withCString { inet_pton(AF_INET6, $0, &addr) } == 1
    }

    static func looksLikePhone(_ text: String) -> Bool {
        guard !text.isEmpty, text.unicodeScalars.allSatisfy({ phoneChars.contains($0) }) else { return false }
        let count = digits(text).count
        guard (7...15).contains(count) else { return false }
        if text.hasPrefix("+") { return true }
        return text.contains(where: { " ()-.".contains($0) })
    }

    /// Resolve the target type from the text plus the user's chosen input type.
    static func resolve(_ raw: String, input: InputType) -> TargetMode {
        if let forced = input.forcedMode { return forced }
        let text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if text.isEmpty { return .username }
        if text.contains("@") { return .email }
        if isValidIP(text) { return .ip }
        if looksLikePhone(text) { return .phone }
        if text.contains(where: { $0.isWhitespace }) || text.contains(",") { return .address }
        return .username
    }

    static func isEmail(_ text: String) -> Bool {
        guard text.count <= 254 else { return false }
        let range = NSRange(text.startIndex..., in: text)
        return emailRegex.firstMatch(in: text, range: range) != nil
    }

    /// Validate and normalize a lookup target. Returns (normalized, errorMessage).
    static func validate(_ mode: TargetMode, _ raw: String) -> (String, String?) {
        let t = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        switch mode {
        case .username:
            return (t, SherlockEngine.validate(username: t))
        case .email:
            guard isEmail(t) else { return ("", "Enter a valid email address (e.g. name@example.com).") }
            return (t.lowercased(), nil)
        case .phone:
            guard !t.isEmpty, t.unicodeScalars.allSatisfy({ phoneChars.contains($0) }) else {
                return ("", "Enter a valid phone number (digits, spaces, - ( ) . and an optional leading +).")
            }
            let n = digits(t).count
            guard (7...15).contains(n) else { return ("", "Enter a valid phone number (7–15 digits, e.g. +1 415 555 2671).") }
            return (t, nil)
        case .address:
            let collapsed = t.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
            guard collapsed.count >= 3, collapsed.count <= 300 else {
                return ("", "Enter a street address, city, or 'lat, lon' coordinates.")
            }
            return (collapsed, nil)
        case .ip:
            guard isValidIP(t) else { return ("", "Enter a valid IPv4 or IPv6 address.") }
            return (t, nil)
        }
    }
}

// MARK: - Manifest loading

enum SiteManifestError: LocalizedError {
    case missingBundledFile
    case emptyManifest
    case invalidManifest

    var errorDescription: String? {
        switch self {
        case .missingBundledFile: return "The bundled site list (data.json) is missing from the app."
        case .emptyManifest: return "The site list is empty."
        case .invalidManifest: return "The downloaded site list does not look like a Sherlock manifest."
        }
    }
}

enum SiteManifest {
    static let remoteURL = URL(string: "https://raw.githubusercontent.com/sherlock-project/sherlock/master/sherlock_project/resources/data.json")!
    static let exclusionsURL = URL(string: "https://raw.githubusercontent.com/sherlock-project/sherlock/refs/heads/exclusions/false_positive_exclusions.txt")!
    static let minimumSiteCount = 100

    /// Curated "popular sites" preset (names resolved case-insensitively against the manifest).
    static let popularNames: [String] = [
        "GitHub", "GitLab", "BitBucket", "Codeberg", "Reddit", "Twitter", "Instagram",
        "TikTok", "YouTube", "LinkedIn", "Pinterest", "Snapchat", "Telegram", "Discord",
        "Steam Community (User)", "Twitch", "Spotify", "SoundCloud", "Bandcamp", "last.fm",
        "Roblox", "Minecraft", "HackerNews", "Medium", "Hashnode", "DEV Community",
        "DeviantArt", "Flickr", "tumblr", "Vimeo", "Dribbble", "Behance", "ArtStation",
        "Newgrounds", "BOOTH", "Kaggle", "Hugging Face", "LeetCode", "Codeforces",
        "HackerRank", "Codewars", "freecodecamp", "Replit.com", "CodeSandbox", "Docker Hub",
        "npm", "PyPi", "TryHackMe", "HackTheBox", "HackerOne", "BugCrowd", "Intigriti",
        "Chess", "Lichess", "Duolingo", "Strava", "Patreon", "kofi", "BuyMeACoffee",
        "Keybase", "Bluesky", "threads", "mastodon.social", "VK", "Wattpad", "GoodReads",
        "Letterboxd", "Trakt", "Anilist", "MyAnimeList", "Genius (Users)", "Unsplash",
        "VSCO", "Signal", "Slack", "Trello", "TradingView", "ProductHunt", "Linktree",
        "About.me", "Gravatar", "WordPress", "Launchpad", "SourceForge", "SlideShare",
        "Scribd", "Imgur", "Giphy", "Pastebin", "Fandom", "Itch.io",
    ]

    static var cacheURL: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSTemporaryDirectory())
        return base.appendingPathComponent("Sherlock", isDirectory: true).appendingPathComponent("data.json")
    }

    static func bundledData() throws -> Data {
        guard let url = Bundle.main.url(forResource: "data", withExtension: "json") else {
            throw SiteManifestError.missingBundledFile
        }
        return try Data(contentsOf: url)
    }

    /// Decodes the manifest JSON (`{"$schema": ..., "GitHub": {...}, ...}`) into entries keyed by name.
    static func parse(_ data: Data) throws -> [String: SiteEntry] {
        let raw = try JSONDecoder().decode([String: JSONValue].self, from: data)
        var sites: [String: SiteEntry] = [:]
        for (name, value) in raw where !name.hasPrefix("$") {
            guard case .object(let json) = value else { continue }
            if let entry = SiteEntry(name: name, json: json) {
                sites[name] = entry
            }
        }
        guard sites.count >= minimumSiteCount else { throw SiteManifestError.invalidManifest }
        return sites
    }

    /// Prefers the last downloaded manifest (cached in Application Support), then the bundled one.
    static func loadLocal() throws -> (sites: [String: SiteEntry], source: String) {
        if let cached = try? Data(contentsOf: cacheURL), let sites = try? parse(cached) {
            return (sites, "Updated from GitHub")
        }
        let sites = try parse(try bundledData())
        return (sites, "Bundled with app")
    }

    /// Downloads the newest manifest, validates it, writes the cache and returns the parsed sites.
    static func updateFromRemote() async throws -> (sites: [String: SiteEntry], source: String) {
        var request = URLRequest(url: remoteURL)
        request.timeoutInterval = 25
        request.cachePolicy = .reloadIgnoringLocalCacheData
        let (data, response) = try await URLSession.shared.data(for: request)
        if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
            throw URLError(.badServerResponse)
        }
        let sites = try parse(data)
        let directory = cacheURL.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        try data.write(to: cacheURL, options: .atomic)
        return (sites, "Updated from GitHub")
    }

    /// Upstream's false-positive exclusion list (best effort).
    static func fetchExclusions() async -> Set<String> {
        var request = URLRequest(url: exclusionsURL)
        request.timeoutInterval = 8
        request.cachePolicy = .reloadIgnoringLocalCacheData
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode),
              let text = String(data: data, encoding: .utf8) else {
            return []
        }
        return Set(text.split(whereSeparator: \.isNewline).map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty })
    }
}
