import Combine
import Foundation

/// App-wide state for Sherlock for iPhone: settings, site manifest, the active hunt
/// and search history. All mutation happens on the main actor.
@MainActor
final class SherlockStore: ObservableObject {
    enum Phase: Equatable {
        case idle
        case hunting
        case finished
    }

    // MARK: Persisted settings

    @Published var includeNSFW: Bool {
        didSet { defaults.set(includeNSFW, forKey: Keys.includeNSFW) }
    }

    @Published var timeout: Int {
        didSet {
            let clamped = min(180, max(5, timeout))
            defaults.set(clamped, forKey: Keys.timeout)
        }
    }

    @Published var scope: SiteScope {
        didSet { defaults.set(scope.rawValue, forKey: Keys.scope) }
    }

    @Published var customSites: Set<String> {
        didSet { defaults.set(Array(customSites), forKey: Keys.customSites) }
    }

    // MARK: Manifest

    @Published private(set) var allSites: [String: SiteEntry] = [:]
    @Published private(set) var exclusions: Set<String> = []
    @Published private(set) var sourceNote: String = "Bundled with app"
    @Published private(set) var isUpdatingSites = false
    private var exclusionsLoaded = false

    // MARK: Active hunt

    @Published var username: String = ""
    @Published private(set) var phase: Phase = .idle
    @Published private(set) var results: [SiteResult] = []
    @Published private(set) var totalSites: Int = 0
    @Published private(set) var elapsed: Double = 0
    @Published private(set) var wasCancelled: Bool = false
    @Published private(set) var cancelRequested: Bool = false
    @Published var filter: ResultFilter = .all
    @Published var searchText: String = ""
    @Published var errorMessage: String?
    @Published private(set) var exportURL: URL?

    // MARK: History

    @Published private(set) var history: [HistoryEntry] = []

    private let defaults = UserDefaults.standard
    private var huntTask: Task<Void, Never>?
    private var ticker: Task<Void, Never>?
    private var startedAt = Date()

    private enum Keys {
        static let includeNSFW = "sherlock.includeNSFW"
        static let timeout = "sherlock.timeout"
        static let scope = "sherlock.scope"
        static let customSites = "sherlock.customSites"
        static let history = "sherlock.history"
    }

    // MARK: Init

    init() {
        let store = UserDefaults.standard
        includeNSFW = store.bool(forKey: Keys.includeNSFW)
        let savedTimeout = store.object(forKey: Keys.timeout) as? Int ?? 30
        timeout = min(180, max(5, savedTimeout))
        customSites = Set(store.stringArray(forKey: Keys.customSites) ?? [])
        if let rawScope = store.string(forKey: Keys.scope), let savedScope = SiteScope(rawValue: rawScope) {
            scope = savedScope
        } else {
            scope = .all
        }
        if let data = store.data(forKey: Keys.history),
           let savedHistory = try? JSONDecoder().decode([HistoryEntry].self, from: data) {
            history = savedHistory
        }
        loadSites()
    }

    // MARK: Site collections

    /// All usable sites, i.e. excluding upstream's false-positive list and (by default) NSFW sites.
    private var usableSites: [SiteEntry] {
        allSites.values.filter { entry in
            !exclusions.contains(entry.name) && (includeNSFW || !entry.isNSFW)
        }
    }

    private static func alphabetical(_ a: SiteEntry, _ b: SiteEntry) -> Bool {
        a.name.localizedCaseInsensitiveCompare(b.name) == .orderedAscending
    }

    /// Sites the next hunt will check, based on the selected scope.
    func sitesForCurrentScope() -> [SiteEntry] {
        let usable = usableSites
        switch scope {
        case .all:
            return usable.sorted(by: Self.alphabetical)
        case .popular:
            let wanted = Set(SiteManifest.popularNames.map { $0.lowercased() })
            return usable.filter { wanted.contains($0.name.lowercased()) }.sorted(by: Self.alphabetical)
        case .custom:
            return usable.filter { customSites.contains($0.name) }.sorted(by: Self.alphabetical)
        }
    }

    /// Number of sites the next hunt would check (shown on the home screen).
    var activeSiteCount: Int { sitesForCurrentScope().count }

    /// Sites offered in the custom-site picker (alphabetical, respects the NSFW toggle).
    var pickerSites: [SiteEntry] {
        allSites.values
            .filter { includeNSFW || !$0.isNSFW }
            .sorted(by: Self.alphabetical)
    }

    var popularSiteNames: Set<String> {
        Set(SiteManifest.popularNames.map { $0.lowercased() })
    }

    /// Popular sites among the picker list (for the "Popular sites only" preset).
    var popularPickerSites: [SiteEntry] {
        let wanted = popularSiteNames
        return pickerSites.filter { wanted.contains($0.name.lowercased()) }
    }

    func toggleCustomSite(_ name: String) {
        if customSites.contains(name) {
            customSites.remove(name)
        } else {
            customSites.insert(name)
        }
    }

    func setCustomSites(_ names: Set<String>) {
        customSites = names
    }

    // MARK: Derived hunt data

    var counts: (claimed: Int, available: Int, issues: Int, total: Int) {
        var claimed = 0
        var available = 0
        var issues = 0
        for result in results {
            switch result.status {
            case .claimed: claimed += 1
            case .available: available += 1
            case .unknown, .waf, .illegal: issues += 1
            }
        }
        return (claimed, available, issues, results.count)
    }

    /// Results after the active filter chip and search text, relevance-sorted (claimed first).
    var visibleResults: [SiteResult] {
        let needle = searchText.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let filtered = results.filter { result in
            switch filter {
            case .all:
                break
            case .claimed:
                if result.status != .claimed { return false }
            case .available:
                if result.status != .available { return false }
            case .issues:
                if !(result.status == .unknown || result.status == .waf || result.status == .illegal) { return false }
            }
            guard !needle.isEmpty else { return true }
            return result.site.lowercased().contains(needle) || result.domain.lowercased().contains(needle)
        }
        return filtered.sorted { a, b in
            if a.status.rank != b.status.rank { return a.status.rank < b.status.rank }
            let byName = a.site.localizedCaseInsensitiveCompare(b.site)
            if byName != .orderedSame { return byName == .orderedAscending }
            return a.site < b.site
        }
    }

    var claimedResults: [SiteResult] {
        results.filter { $0.opensProfile }
            .sorted { $0.site.localizedCaseInsensitiveCompare($1.site) == .orderedAscending }
    }

    var claimedLinksText: String {
        claimedResults.map(\.url).joined(separator: "\n")
    }

    // MARK: Hunting

    func startHunt(username raw: String? = nil) {
        guard phase != .hunting else { return }
        let name = (raw ?? username).trimmingCharacters(in: .whitespacesAndNewlines)
        if let message = SherlockEngine.validate(username: name) {
            errorMessage = message
            return
        }
        let sites = sitesForCurrentScope()
        guard !sites.isEmpty else {
            if scope == .custom {
                errorMessage = "No sites selected for the Custom scope. Choose sites or switch to All / Popular."
            } else {
                errorMessage = "No sites are available. Open Settings and update the site list."
            }
            return
        }

        username = name
        results = []
        totalSites = sites.count
        elapsed = 0
        wasCancelled = false
        cancelRequested = false
        exportURL = nil
        errorMessage = nil
        filter = .all
        searchText = ""
        phase = .hunting
        startedAt = Date()
        startTicker()

        huntTask = Task { [weak self] in
            guard let self else { return }
            let collected = await SherlockEngine.hunt(
                username: name,
                sites: sites,
                timeout: TimeInterval(self.timeout),
                isCancelled: { [weak self] in self?.cancelRequested ?? true },
                onResult: { [weak self] result in self?.append(result) }
            )
            self.finish(collected: collected)
        }
    }

    func cancelHunt() {
        guard phase == .hunting else { return }
        cancelRequested = true
        // Cancel the Swift task as well: that cancels the in-flight URLSession requests so
        // the engine wakes up immediately instead of waiting for a slow site to answer.
        huntTask?.cancel()
    }

    /// Leaves the results screen and returns to the search form (username is kept for editing).
    func reset() {
        guard phase != .hunting else { return }
        huntTask?.cancel()
        huntTask = nil
        ticker?.cancel()
        ticker = nil
        phase = .idle
        results = []
        totalSites = 0
        elapsed = 0
        wasCancelled = false
        cancelRequested = false
        filter = .all
        searchText = ""
        exportURL = nil
        errorMessage = nil
    }

    private func append(_ result: SiteResult) {
        results.append(result)
    }

    private func finish(collected: [SiteResult]) {
        ticker?.cancel()
        ticker = nil
        huntTask = nil
        elapsed = Date().timeIntervalSince(startedAt)
        let cancelled = cancelRequested && collected.count < totalSites
        wasCancelled = cancelled
        cancelRequested = false
        phase = .finished

        let current = counts
        let entry = HistoryEntry(
            username: username,
            claimed: current.claimed,
            total: totalSites,
            elapsed: elapsed,
            date: Date(),
            cancelled: cancelled
        )
        history.removeAll { $0.username.lowercased() == username.lowercased() }
        history.insert(entry, at: 0)
        if history.count > 14 { history = Array(history.prefix(14)) }
        persistHistory()
        buildExport()
    }

    private func startTicker() {
        ticker?.cancel()
        ticker = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 100_000_000)
                guard let self, self.phase == .hunting else { break }
                self.elapsed = Date().timeIntervalSince(self.startedAt)
            }
        }
    }

    // MARK: History

    func clearHistory() {
        history = []
        persistHistory()
    }

    private func persistHistory() {
        if let data = try? JSONEncoder().encode(history) {
            defaults.set(data, forKey: Keys.history)
        }
    }

    // MARK: Site manifest

    private func loadSites() {
        do {
            let loaded = try SiteManifest.loadLocal()
            allSites = loaded.sites
            sourceNote = loaded.source
        } catch {
            allSites = [:]
            errorMessage = "Could not load the site list: \(error.localizedDescription)"
        }
    }

    /// Downloads upstream's false-positive exclusion list once (silently ignored when offline).
    func loadExclusionsIfNeeded() async {
        guard !exclusionsLoaded else { return }
        exclusionsLoaded = true
        let names = await SiteManifest.fetchExclusions()
        if !names.isEmpty { exclusions = names }
    }

    /// Pulls the newest manifest from GitHub and caches it for future launches.
    func updateSites() async {
        guard !isUpdatingSites, phase != .hunting else { return }
        isUpdatingSites = true
        defer { isUpdatingSites = false }
        do {
            let loaded = try await SiteManifest.updateFromRemote()
            allSites = loaded.sites
            sourceNote = loaded.source
        } catch {
            errorMessage = "Couldn't update the site list: \(error.localizedDescription)"
        }
    }

    /// Drops the cached manifest so the bundled site list is used again.
    func resetSitesToBundled() {
        try? FileManager.default.removeItem(at: SiteManifest.cacheURL)
        loadSites()
    }

    func replaceError(_ message: String?) {
        errorMessage = message
    }

    // MARK: CSV export

    private func buildExport() {
        guard !results.isEmpty else {
            exportURL = nil
            return
        }
        let safeUser = String(username.map { ch -> Character in
            if ch.isLetter || ch.isNumber || "-_.".contains(ch) { return ch }
            return "_"
        })
        let name = "sherlock_\(safeUser.isEmpty ? "results" : safeUser).csv"
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(name)
        do {
            try makeCSV().write(to: url, atomically: true, encoding: .utf8)
            exportURL = url
        } catch {
            exportURL = nil
        }
    }

    private func makeCSV() -> String {
        let ordered = results.sorted { a, b in
            if a.status.rank != b.status.rank { return a.status.rank < b.status.rank }
            return a.site.localizedCaseInsensitiveCompare(b.site) == .orderedAscending
        }
        var lines = ["username,site,url,status,response_time_s,http_status,context"]
        for result in ordered {
            let fields: [String] = [
                username,
                result.site,
                result.url,
                result.status.label,
                result.queryTime.map { String(format: "%.3f", $0) } ?? "",
                result.httpStatus.map { String($0) } ?? "",
                (result.context ?? "").replacingOccurrences(of: "\n", with: " "),
            ]
            lines.append(fields.map(Self.csvEscape).joined(separator: ","))
        }
        return lines.joined(separator: "\n") + "\n"
    }

    private static func csvEscape(_ value: String) -> String {
        if value.contains(",") || value.contains("\"") || value.contains("\n") || value.contains("\r") {
            return "\"" + value.replacingOccurrences(of: "\"", with: "\"\"") + "\""
        }
        return value
    }
}
