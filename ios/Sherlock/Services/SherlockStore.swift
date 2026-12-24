import Combine
import Foundation

struct AIResearchAttachment: Identifiable, Equatable {
    let id = UUID()
    let label: String
    let text: String
}

/// One message in the app-wide AI Lawyer conversation (shared by the AI tab and the sheet).
struct ChatMessage: Identifiable, Equatable {
    let id = UUID()
    let role: String
    var content: String
}

/// Destinations pushed inside the Records tab's NavigationStack (also used for Home quick links).
enum RecordRoute: String, Hashable, CaseIterable {
    case incidents
    case offenders
    case courts
    case deeds
    case property
    case burn
    case imei
    case savedDocuments
}

/// App-wide state for Sherlock for iPhone: settings, site manifest, the active hunt or
/// lookup, search history, and AI research attachments. All mutation happens on the main actor.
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

    /// What the user chose in the "Look up as" menu (Auto / Username / Email / Phone / Address / IP).
    @Published var inputType: InputType {
        didSet { defaults.set(inputType.rawValue, forKey: Keys.inputType) }
    }

    // MARK: Manifest

    @Published private(set) var allSites: [String: SiteEntry] = [:]
    @Published private(set) var exclusions: Set<String> = []
    @Published private(set) var sourceNote: String = "Bundled with app"
    @Published private(set) var isUpdatingSites = false
    private var exclusionsLoaded = false

    // MARK: Active hunt / lookup

    @Published var username: String = ""
    @Published private(set) var phase: Phase = .idle
    @Published private(set) var results: [SiteResult] = []
    /// Number of checks the current run expects (sites + related checks for username hunts, or checks for lookups).
    @Published private(set) var totalSites: Int = 0
    /// Sites checked for username hunts (without the related-people rows).
    @Published private(set) var baseSites: Int = 0
    @Published private(set) var activeMode: TargetMode = .username
    @Published private(set) var elapsed: Double = 0
    @Published private(set) var wasCancelled: Bool = false
    @Published private(set) var cancelRequested: Bool = false
    @Published var filter: ResultFilter = .all
    @Published var searchText: String = ""
    @Published var errorMessage: String?
    @Published private(set) var exportURL: URL?

    // MARK: History

    @Published private(set) var history: [HistoryEntry] = []

    // MARK: Navigation (tabs + Records stack)

    /// Selected tab: 0 Search, 1 Records, 2 Laws, 3 Radio, 4 AI Lawyer.
    @Published var selectedTab: Int = 0
    /// Route pushed inside the Records tab (nil = Records hub).
    @Published var recordsRoute: RecordRoute?

    // MARK: AI Lawyer (app-wide)

    @Published var aiSheetVisible = false
    @Published var aiResearch: [AIResearchAttachment] = []
    /// The single shared AI Lawyer conversation (persists across tabs, segments and the sheet).
    @Published var aiMessages: [ChatMessage] = []
    @Published var aiBusy = false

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
        static let inputType = "sherlock.inputType"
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
        if let rawInput = store.string(forKey: Keys.inputType), let savedInput = InputType(rawValue: rawInput) {
            inputType = savedInput
        } else {
            inputType = .auto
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

    /// Sites the next username hunt will check, based on the selected scope.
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

    /// Number of sites the next username hunt would check (shown on the home screen).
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

    // MARK: Mode helpers

    /// Mode the search box would use right now (input type + auto detection); used on the Home screen.
    var pickupMode: TargetMode {
        TargetResolver.resolve(username, input: inputType)
    }

    /// Mode of the current / most recent run. While idle this follows the Home screen picker.
    var targetMode: TargetMode {
        phase == .idle ? pickupMode : activeMode
    }

    var isUsernameMode: Bool { targetMode == .username }

    var modeTitle: String {
        switch targetMode {
        case .username: return "Username hunt"
        case .email: return "Email lookup"
        case .phone: return "Phone lookup"
        case .address: return "Address lookup"
        case .ip: return "IP address lookup"
        }
    }

    var modeIcon: String { targetMode.symbol }

    // Mode-aware result labels
    var claimedTitle: String { isUsernameMode ? "Claimed" : "Found" }
    var availableTitle: String { isUsernameMode ? "Available" : "Not found" }
    var issuesTitle: String { isUsernameMode ? "Issues" : "Warnings" }
    var totalTitle: String { isUsernameMode ? "Sites checked" : "Checks run" }

    func filterTitle(_ item: ResultFilter) -> String {
        switch item {
        case .all: return "All"
        case .claimed: return claimedTitle
        case .available: return availableTitle
        case .issues: return issuesTitle
        }
    }

    /// Home screen summary of what will run.
    var plannedSummary: String {
        let mode = pickupMode
        if mode == .username {
            let count = activeSiteCount
            if count == 0 {
                return scope == .custom ? "No sites selected yet — pick some to start" : "No sites available"
            }
            return "\(count) site\(count == 1 ? "" : "s") + \(RelatedLookup.usernameCheckCount) related-people checks will run in parallel"
        }
        let count = mode.checkCount ?? 0
        let extra: String
        switch mode {
        case .email: extra = " (incl. 3 related-people checks)"
        case .address: extra = " (incl. GitHub users nearby)"
        default: extra = ""
        }
        return "\(count) live checks will run\(extra)"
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
            case .info: break
            }
        }
        return (claimed, available, issues, results.count)
    }

    var infoCount: Int {
        results.filter { $0.status == .info }.count
    }

    /// Results after the active filter chip and search text, relevance-sorted (claimed first, then info).
    var visibleResults: [SiteResult] {
        let needle = searchText.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let indexed = results.enumerated().filter { _, result in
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
            let hay = [result.site, result.domain, result.context ?? "", result.label ?? ""].joined(separator: " ").lowercased()
            return hay.contains(needle)
        }
        let usernameMode = isUsernameMode
        return indexed.sorted { a, b in
            if a.element.status.rank != b.element.status.rank {
                return a.element.status.rank < b.element.status.rank
            }
            if usernameMode {
                let byName = a.element.site.localizedCaseInsensitiveCompare(b.element.site)
                if byName != .orderedSame { return byName == .orderedAscending }
            }
            return a.offset < b.offset
        }.map { $0.element }
    }

    /// Claimed/found rows that carry a link (used by "Copy links").
    var claimedResults: [SiteResult] {
        results.filter { $0.status == .claimed && !$0.url.isEmpty }
            .sorted { $0.site.localizedCaseInsensitiveCompare($1.site) == .orderedAscending }
    }

    var claimedLinksText: String {
        claimedResults.map(\.url).joined(separator: "\n")
    }

    // MARK: Hunting / lookup

    /// Runs a username hunt or one of the live lookups. `mode` re-runs a history entry in its original mode.
    func startHunt(username raw: String? = nil, mode modeOverride: TargetMode? = nil) {
        guard phase != .hunting else { return }
        let name = (raw ?? username).trimmingCharacters(in: .whitespacesAndNewlines)
        let mode = modeOverride ?? TargetResolver.resolve(name, input: inputType)
        var normalized = name
        var sites: [SiteEntry] = []

        if mode == .username {
            if let message = SherlockEngine.validate(username: name) {
                errorMessage = message
                return
            }
            sites = sitesForCurrentScope()
            guard !sites.isEmpty else {
                if scope == .custom {
                    errorMessage = "No sites selected for the Custom scope. Choose sites or switch to All / Popular."
                } else {
                    errorMessage = "No sites are available. Open Settings and update the site list."
                }
                return
            }
        } else {
            let (value, message) = TargetResolver.validate(mode, name)
            if let message {
                errorMessage = message
                return
            }
            normalized = value
        }

        username = normalized
        activeMode = mode
        results = []
        baseSites = mode == .username ? sites.count : (mode.checkCount ?? 0)
        totalSites = mode == .username ? sites.count + RelatedLookup.usernameCheckCount : (mode.checkCount ?? 0)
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
            let timeout = TimeInterval(self.timeout)
            let isCancelled: @MainActor () -> Bool = { [weak self] in self?.cancelRequested ?? true }
            let onRow: @MainActor (SiteResult) -> Void = { [weak self] row in self?.append(row) }
            if mode == .username {
                _ = await SherlockEngine.hunt(
                    username: name, sites: sites, timeout: timeout,
                    isCancelled: isCancelled, onResult: onRow
                )
                if !(Task.isCancelled || self.cancelRequested) {
                    _ = await RelatedLookup.rows(forUsername: name, timeout: 8, isCancelled: isCancelled, onResult: onRow)
                }
            } else {
                _ = await ContactLookup.lookup(
                    mode: mode, target: normalized, timeout: timeout,
                    isCancelled: isCancelled, onResult: onRow
                )
            }
            self.finish()
        }
    }

    func cancelHunt() {
        guard phase == .hunting else { return }
        cancelRequested = true
        // Cancel the Swift task as well: that cancels the in-flight URLSession requests so
        // the engine wakes up immediately instead of waiting for a slow site to answer.
        huntTask?.cancel()
    }

    /// Leaves the results screen and returns to the search form (target is kept for editing).
    func reset() {
        guard phase != .hunting else { return }
        huntTask?.cancel()
        huntTask = nil
        ticker?.cancel()
        ticker = nil
        phase = .idle
        results = []
        totalSites = 0
        baseSites = 0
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

    private func finish() {
        ticker?.cancel()
        ticker = nil
        huntTask = nil
        elapsed = Date().timeIntervalSince(startedAt)
        let cancelled = cancelRequested && results.count < totalSites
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
            cancelled: cancelled,
            mode: activeMode.rawValue
        )
        history.removeAll {
            $0.username.lowercased() == username.lowercased() && ($0.mode ?? "username") == activeMode.rawValue
        }
        history.insert(entry, at: 0)
        if history.count > 20 { history = Array(history.prefix(20)) }
        persistHistory()
        buildExport()
    }

    /// Re-run a history entry in the mode it was originally run with.
    func rerun(_ entry: HistoryEntry) {
        guard phase != .hunting else { return }
        inputType = InputType(mode: entry.targetMode)
        startHunt(username: entry.username, mode: entry.targetMode)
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

    // MARK: AI Lawyer helpers

    func attachResearch(label: String, context: String) {
        let text = context.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        aiResearch.removeAll { $0.label == label }
        aiResearch.append(AIResearchAttachment(label: label, text: String(text.prefix(9000))))
        if aiResearch.count > 4 { aiResearch = Array(aiResearch.suffix(4)) }
    }

    func clearResearch() {
        aiResearch = []
    }

    /// Open the app-wide AI Lawyer sheet, optionally attaching live research results first.
    func openAI(label: String? = nil, context: String? = nil) {
        if let label, let context { attachResearch(label: label, context: context) }
        aiSheetVisible = true
    }

    /// Jump to a Records tool from anywhere (e.g. Home quick links or the AI welcome card).
    func openRecord(_ route: RecordRoute) {
        aiSheetVisible = false
        if selectedTab == 1 {
            recordsRoute = route
        } else {
            // Switch to the Records tab first, then push the route on the next runloop turn so the
            // destination is presented even if the Records tab had not been created yet.
            selectedTab = 1
            recordsRoute = nil
            DispatchQueue.main.async { [weak self] in
                self?.recordsRoute = route
            }
        }
    }

    /// Clear the shared AI conversation (and any attached research).
    func clearAIChat() {
        guard !aiBusy else { return }
        aiMessages = []
        aiResearch = []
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
        let suffix = activeMode == .username ? "" : "_\(activeMode.rawValue)"
        let name = "sherlock_\(safeUser.isEmpty ? "results" : safeUser)\(suffix).csv"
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
        var lines = ["target,mode,site,url,status,response_time_s,http_status,context"]
        for result in ordered {
            let fields: [String] = [
                username,
                activeMode.rawValue,
                result.site,
                result.url,
                result.displayLabel,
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

extension InputType {
    /// Map a target mode back to the picker selection (used when re-running history entries).
    init(mode: TargetMode) {
        switch mode {
        case .username: self = .username
        case .email: self = .email
        case .phone: self = .phone
        case .address: self = .address
        case .ip: self = .ip
        }
    }
}
