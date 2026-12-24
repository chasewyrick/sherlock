import CryptoKit
import Foundation

/// Live "related people" checks from public GitHub and Keybase data.
///
/// Mirrors `desktop/sherlock_desktop/related.py`:
/// * GitHub profile         – real name, company, location, bio, repos/followers, contact links
///                            and public account dates (old: joined / new: updated)
/// * GitHub related people  – public followers + organizations on the account
/// * Keybase identity       – full name, location and cryptographically linked social proofs
/// * GitHub users nearby    – public GitHub users who list an address's city/region (address lookup)
enum RelatedLookup {
    static let usernameCheckCount = 3

    // MARK: - HTTP helper

    private struct SimpleHTTP {
        let session: URLSession

        init(timeout: TimeInterval) {
            let cfg = URLSessionConfiguration.ephemeral
            let t = min(10, max(4, timeout))
            cfg.timeoutIntervalForRequest = t
            cfg.timeoutIntervalForResource = max(t * 2, 12)
            cfg.httpShouldSetCookies = false
            cfg.requestCachePolicy = .reloadIgnoringLocalCacheData
            cfg.urlCache = nil
            cfg.waitsForConnectivity = false
            session = URLSession(configuration: cfg)
        }

        func finish() {
            session.finishTasksAndInvalidate()
        }

        func get(_ base: String, query: [URLQueryItem] = [], headers: [String: String] = [:]) async throws -> (Int, Data) {
            var comps = URLComponents(string: base)
            if !query.isEmpty {
                let existingItems = comps?.queryItems ?? []
                comps?.queryItems = existingItems + query
            }
            guard let url = comps?.url else { throw URLError(.badURL) }
            var request = URLRequest(url: url)
            request.httpMethod = "GET"
            request.setValue("SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)", forHTTPHeaderField: "User-Agent")
            request.setValue("application/vnd.github+json, application/json", forHTTPHeaderField: "Accept")
            for (key, value) in headers {
                request.setValue(value, forHTTPHeaderField: key)
            }
            let (data, response) = try await session.data(for: request)
            guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
            return (http.statusCode, data)
        }
    }

    // MARK: - Helpers

    @inline(__always)
    private static func stopNow(_ isCancelled: @MainActor () -> Bool) async -> Bool {
        if Task.isCancelled { return true }
        return await isCancelled()
    }

    private static func jsonObject(_ data: Data) -> [String: Any] {
        (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
    }

    private static func jsonArray(_ data: Data) -> [[String: Any]] {
        (try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]] ?? []
    }

    private static func clean(_ value: String) -> String {
        value.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
    }

    private static func trim(_ text: String, _ limit: Int = 420) -> String {
        let collapsed = clean(text)
        if collapsed.count <= limit { return collapsed }
        return String(collapsed.prefix(limit - 1)) + "…"
    }

    private static func shortError(_ error: Error) -> String {
        if error is CancellationError { return "Cancelled" }
        let ns = error as NSError
        if ns.domain == NSURLErrorDomain {
            switch ns.code {
            case NSURLErrorTimedOut: return "Timeout Error"
            case NSURLErrorCancelled: return "Cancelled"
            case NSURLErrorCannotConnectToHost, NSURLErrorCannotFindHost, NSURLErrorNotConnectedToInternet,
                 NSURLErrorNetworkConnectionLost, NSURLErrorDNSLookupFailed, NSURLErrorDataNotAllowed:
                return "Connection error"
            default: return "Request error (\(ns.code))"
            }
        }
        return "Request error"
    }

    private static func candidate(_ raw: String) -> String {
        let cleaned = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            .trimmingCharacters(in: CharacterSet(charactersIn: "@"))
        guard !cleaned.isEmpty, cleaned.count <= 39,
              cleaned.range(of: "^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$", options: .regularExpression) != nil
        else { return "" }
        return cleaned
    }

    private static func makeRow(_ site: String, _ status: QueryStatus, label: String? = nil, url: String = "",
                                source: String = "", time: Double? = nil, context: String? = nil,
                                http: Int? = nil) -> SiteResult {
        let text = trim(context ?? "")
        return SiteResult(
            site: site, url: url, urlMain: source.isEmpty ? "" : "https://\(source)/", status: status,
            queryTime: time, context: text.isEmpty ? nil : text, httpStatus: http, label: label
        )
    }

    // MARK: - Username → GitHub profile, related people, Keybase

    /// Runs the three related-people checks for a GitHub/Keybase candidate.
    /// An empty candidate yields three "Not found" rows (used when an email has no linked GitHub account).
    @discardableResult
    static func rows(forUsername raw: String, timeout: TimeInterval = 8,
                     isCancelled: @escaping @MainActor () -> Bool,
                     onResult: @escaping @MainActor (SiteResult) -> Void) async -> [SiteResult] {
        var collected: [SiteResult] = []
        let http = SimpleHTTP(timeout: timeout)
        defer { http.finish() }
        let ep = ContactLookup.endpoints
        let ghHeaders = ["X-GitHub-Api-Version": "2022-11-28"]

        func emit(_ row: SiteResult) async -> Bool {
            if await stopNow(isCancelled) { return false }
            collected.append(row)
            await onResult(row)
            return true
        }
        func emitRest(_ rows: [SiteResult]) async {
            for row in rows {
                if !(await emit(row)) { break }
            }
        }

        let login = candidate(raw)
        guard !login.isEmpty else {
            await emitRest([
                makeRow("GitHub profile", .available, label: "Not found", source: "github.com",
                        context: "No valid GitHub username candidate"),
                makeRow("GitHub related people", .available, label: "Not found", source: "github.com",
                        context: "No GitHub profile to expand into related people"),
                makeRow("Keybase identity", .available, label: "Not found", source: "keybase.io",
                        context: "No valid Keybase username candidate"),
            ])
            return collected
        }

        // 1. GitHub profile
        var profileFound = false
        let started = Date()
        do {
            let (status, data) = try await http.get("\(ep.github)/users/\(login)", headers: ghHeaders)
            let time = Date().timeIntervalSince(started)
            if status == 200 {
                profileFound = true
                let obj = jsonObject(data)
                let resolvedLogin = (obj["login"] as? String) ?? login
                var parts: [String] = []
                if let name = obj["name"] as? String, !name.isEmpty { parts.append(name) }
                if let company = obj["company"] as? String, !company.isEmpty {
                    parts.append(company.trimmingCharacters(in: CharacterSet(charactersIn: "@")))
                }
                if let location = obj["location"] as? String, !location.isEmpty { parts.append(location) }
                if let bio = obj["bio"] as? String {
                    let cleaned = clean(bio)
                    if !cleaned.isEmpty { parts.append(String(cleaned.prefix(90))) }
                }
                let repos = (obj["public_repos"] as? NSNumber)?.intValue ?? 0
                let followers = (obj["followers"] as? NSNumber)?.intValue ?? 0
                parts.append("\(repos) public repos · \(followers) followers")
                if let email = obj["email"] as? String, !email.isEmpty { parts.append("public email: \(email)") }
                if let twitter = obj["twitter_username"] as? String, !twitter.isEmpty { parts.append("X/Twitter: @\(twitter)") }
                if let blog = obj["blog"] as? String, !blog.isEmpty { parts.append(blog) }
                if let created = obj["created_at"] as? String, created.count >= 10 {
                    parts.append("old: joined \(String(created.prefix(10)))")
                }
                if let updated = obj["updated_at"] as? String, updated.count >= 10 {
                    parts.append("new: updated \(String(updated.prefix(10)))")
                }
                let url = (obj["html_url"] as? String) ?? "https://github.com/\(resolvedLogin)"
                let context = parts.isEmpty ? "Public GitHub profile" : parts.joined(separator: " · ")
                guard await emit(makeRow("GitHub profile", .claimed, label: "Found", url: url, source: "github.com",
                                         time: time, context: context, http: 200)) else { return collected }
            } else if status == 404 {
                guard await emit(makeRow("GitHub profile", .available, label: "Not found", source: "github.com",
                                         time: time, context: "No GitHub user @\(login)", http: 404)) else { return collected }
            } else if status == 403 || status == 429 {
                guard await emit(makeRow("GitHub profile", .unknown, label: "Rate limited", source: "github.com",
                                         time: time, context: "GitHub API rate limit reached — try again later", http: status)) else { return collected }
            } else {
                guard await emit(makeRow("GitHub profile", .unknown, label: "Unavailable", source: "github.com",
                                         time: time, context: "GitHub answered HTTP \(status)", http: status)) else { return collected }
            }
        } catch {
            guard await emit(makeRow("GitHub profile", .unknown, label: "Error", source: "github.com",
                                     time: Date().timeIntervalSince(started), context: shortError(error))) else { return collected }
        }

        // 2. GitHub related people (public followers + organizations)
        if profileFound {
            let relStart = Date()
            do {
                let (fStatus, fData) = try await http.get("\(ep.github)/users/\(login)/followers",
                                                          query: [URLQueryItem(name: "per_page", value: "8")], headers: ghHeaders)
                if fStatus == 403 || fStatus == 429 {
                    guard await emit(makeRow("GitHub related people", .unknown, label: "Rate limited", source: "github.com",
                                             time: Date().timeIntervalSince(relStart),
                                             context: "GitHub API rate limit reached — try again later", http: fStatus)) else { return collected }
                } else {
                    let followerLogins = jsonArray(fData).compactMap { $0["login"] as? String }
                    var orgLogins: [String] = []
                    let (oStatus, oData) = try await http.get("\(ep.github)/users/\(login)/orgs", headers: ghHeaders)
                    if oStatus == 200 {
                        orgLogins = jsonArray(oData).compactMap { $0["login"] as? String }
                    }
                    if fStatus == 200, !followerLogins.isEmpty || !orgLogins.isEmpty {
                        var parts: [String] = []
                        if !followerLogins.isEmpty {
                            parts.append("Public followers: " + followerLogins.map { "@\($0)" }.joined(separator: ", "))
                        }
                        if !orgLogins.isEmpty {
                            parts.append("Organizations: " + orgLogins.map { "@\($0)" }.joined(separator: ", "))
                        }
                        let url = "https://github.com/\(login)?tab=followers"
                        guard await emit(makeRow("GitHub related people", .info, label: "People", url: url, source: "github.com",
                                                 time: Date().timeIntervalSince(relStart),
                                                 context: parts.joined(separator: " · "), http: 200)) else { return collected }
                    } else {
                        guard await emit(makeRow("GitHub related people", .available, label: "Not found", source: "github.com",
                                                 time: Date().timeIntervalSince(relStart),
                                                 context: "No public followers or organizations listed on @\(login)", http: fStatus)) else { return collected }
                    }
                }
            } catch {
                guard await emit(makeRow("GitHub related people", .unknown, label: "Error", source: "github.com",
                                         time: Date().timeIntervalSince(relStart), context: shortError(error))) else { return collected }
            }
        } else {
            guard await emit(makeRow("GitHub related people", .available, label: "Not found", source: "github.com",
                                     context: "No GitHub profile to expand into related people")) else { return collected }
        }

        // 3. Keybase identity
        let kbStarted = Date()
        do {
            let (status, data) = try await http.get("\(ep.keybase)/user/lookup.json",
                                                    query: [URLQueryItem(name: "username", value: login.lowercased()),
                                                            URLQueryItem(name: "fields", value: "full_name,location,proofs_summary,bio")])
            let time = Date().timeIntervalSince(kbStarted)
            let obj = jsonObject(data)
            let statusObj = obj["status"] as? [String: Any] ?? [:]
            let code = (statusObj["code"] as? NSNumber)?.intValue ?? -1
            var person: [String: Any]?
            if let them = obj["them"] as? [[String: Any]] { person = them.first }
            else if let them = obj["them"] as? [String: Any] { person = them }
            if status == 200, code == 0, let person {
                var parts: [String] = []
                if let fullName = person["full_name"] as? String, !fullName.isEmpty { parts.append(fullName) }
                if let location = person["location"] as? String, !location.isEmpty { parts.append(location) }
                let proofsRoot = person["proofs_summary"] as? [String: Any] ?? [:]
                let proofs = proofsRoot["all"] as? [[String: Any]] ?? []
                let proofTexts: [String] = proofs.compactMap { proof in
                    let kind = (proof["proof_type"] as? String) ?? ""
                    let nametag = (proof["nametag"] as? String) ?? ""
                    guard !nametag.isEmpty else { return nil }
                    return kind.isEmpty ? nametag : "\(kind) (@\(nametag))"
                }
                if !proofTexts.isEmpty {
                    parts.append("proofs: " + proofTexts.prefix(8).joined(separator: ", "))
                }
                let url = "https://keybase.io/\(login.lowercased())"
                let context = parts.isEmpty ? "Keybase account exists" : parts.joined(separator: " · ")
                guard await emit(makeRow("Keybase identity", .claimed, label: "Found", url: url, source: "keybase.io",
                                         time: time, context: context, http: 200)) else { return collected }
            } else if status == 200, code != 0 {
                guard await emit(makeRow("Keybase identity", .available, label: "Not found", source: "keybase.io",
                                         time: time, context: "No Keybase account for @\(login)", http: 200)) else { return collected }
            } else {
                guard await emit(makeRow("Keybase identity", .unknown, label: "Unavailable", source: "keybase.io",
                                         time: time, context: "Keybase answered HTTP \(status)", http: status)) else { return collected }
            }
        } catch {
            guard await emit(makeRow("Keybase identity", .unknown, label: "Error", source: "keybase.io",
                                     time: Date().timeIntervalSince(kbStarted), context: shortError(error))) else { return collected }
        }
        return collected
    }

    // MARK: - Email → Gravatar-linked GitHub candidate → related rows

    /// Discovers the GitHub username linked to an email's Gravatar profile, then runs the 3 related checks.
    @discardableResult
    static func rows(forEmail email: String, timeout: TimeInterval = 8,
                     isCancelled: @escaping @MainActor () -> Bool,
                     onResult: @escaping @MainActor (SiteResult) -> Void) async -> [SiteResult] {
        let target = email.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let hash = Insecure.MD5.hash(data: Data(target.utf8)).map { String(format: "%02x", $0) }.joined()
        var githubUser = ""
        let http = SimpleHTTP(timeout: timeout) // separate session; RelatedLookup below uses its own
        do {
            let (status, data) = try await http.get("\(ContactLookup.endpoints.gravatar)/\(hash).json")
            if status == 200 {
                let obj = jsonObject(data)
                let entries = obj["entry"] as? [[String: Any]] ?? []
                let accounts = (entries.first?["accounts"] as? [[String: Any]]) ?? []
                for account in accounts {
                    let short = ((account["shortname"] as? String) ?? "").lowercased()
                    let domain = ((account["domain"] as? String) ?? "").lowercased()
                    if short == "github" || domain.contains("github.com") {
                        if let username = account["username"] as? String, !username.isEmpty {
                            githubUser = username
                            break
                        }
                    }
                }
            }
        } catch {
            // Gravatar unavailable / cancelled → fall through to the "not found" related rows.
        }
        http.finish()
        return await rows(forUsername: githubUser, timeout: timeout, isCancelled: isCancelled, onResult: onResult)
    }

    // MARK: - Address → GitHub users who publicly list that place

    @discardableResult
    static func githubUsersNear(locationLabel raw: String, timeout: TimeInterval = 8,
                                isCancelled: @escaping @MainActor () -> Bool,
                                onResult: @escaping @MainActor (SiteResult) -> Void) async -> [SiteResult] {
        var collected: [SiteResult] = []
        let http = SimpleHTTP(timeout: timeout)
        defer { http.finish() }
        let ep = ContactLookup.endpoints

        func emit(_ row: SiteResult) async -> Bool {
            if await stopNow(isCancelled) { return false }
            collected.append(row)
            await onResult(row)
            return true
        }

        let label = clean(raw)
        guard !label.isEmpty else {
            await emit(makeRow("GitHub users nearby", .available, label: "Skipped", source: "github.com",
                               context: "No city or region was resolved for this address"))
            return collected
        }
        let query = "location:\"\(label)\""
        var searchURL = "https://github.com/search?type=users"
        if var comps = URLComponents(string: "https://github.com/search") {
            comps.queryItems = [URLQueryItem(name: "q", value: query), URLQueryItem(name: "type", value: "users")]
            searchURL = comps.url?.absoluteString ?? searchURL
        }
        let started = Date()
        do {
            let (status, data) = try await http.get("\(ep.github)/search/users",
                                                    query: [URLQueryItem(name: "q", value: query), URLQueryItem(name: "per_page", value: "8")],
                                                    headers: ["X-GitHub-Api-Version": "2022-11-28"])
            let time = Date().timeIntervalSince(started)
            if status == 200 {
                let obj = jsonObject(data)
                let items = obj["items"] as? [[String: Any]] ?? []
                let total = (obj["total_count"] as? NSNumber)?.intValue ?? items.count
                let logins = items.compactMap { $0["login"] as? String }.map { "@\($0)" }
                if total > 0, !logins.isEmpty {
                    let more = total > logins.count ? " …" : ""
                    let context = "\(total) GitHub users publicly list \(label): \(logins.joined(separator: ", "))\(more)"
                    _ = await emit(makeRow("GitHub users nearby", .info, label: "People", url: searchURL, source: "github.com",
                                           time: time, context: context, http: 200))
                } else {
                    _ = await emit(makeRow("GitHub users nearby", .available, label: "Not found", url: searchURL, source: "github.com",
                                           time: time, context: "No GitHub users publicly list \(label)", http: 200))
                }
            } else if status == 403 || status == 429 {
                _ = await emit(makeRow("GitHub users nearby", .unknown, label: "Rate limited", source: "github.com",
                                       time: time, context: "GitHub API rate limit reached — try again later", http: status))
            } else {
                _ = await emit(makeRow("GitHub users nearby", .unknown, label: "Unavailable", source: "github.com",
                                       time: time, context: "GitHub answered HTTP \(status)", http: status))
            }
        } catch {
            _ = await emit(makeRow("GitHub users nearby", .unknown, label: "Error", source: "github.com",
                                   time: Date().timeIntervalSince(started), context: shortError(error)))
        }
        return collected
    }
}
