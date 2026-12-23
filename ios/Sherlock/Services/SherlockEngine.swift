import Foundation

/// On-device re-implementation of Sherlock's probe engine for iOS.
///
/// It follows `sherlock_project/query.py` closely: the same manifest fields,
/// request method / payload / headers handling, the four detection modes
/// (`status_code`, `message`, `response_url` and combinations), the `regexCheck`
/// guard and the WAF fingerprints. No server is required — requests go straight
/// from the iPhone to the sites.
enum SherlockEngine {
    static let userAgent =
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"

    /// WAF fingerprints copied from `sherlock_project/query.py` (keep in sync with upstream).
    private static let wafSignatures: [String] = [
        #".loading-spinner{visibility:hidden}body.no-js .challenge-running{display:none}body.dark{background-color:#222;color:#d9d9d9}body.dark a{color:#fff}body.dark a:hover{color:#ee730a;text-decoration:underline}body.dark .lds-ring div{border-color:#999 transparent transparent}body.dark .font-red{color:#b20f03}body.dark"#,
        #"<span id="challenge-error-text">"#,
        "AwsWafIntegration.forceRefreshToken",
        #"{return l.onPageView}}),Object.defineProperty(r,"perimeterxIdentifiers",{enumerable:"#,
    ]

    private static let supportedErrorTypes: Set<String> = ["message", "status_code", "response_url"]

    /// Cancels redirects for `response_url` probes (like `allow_redirects=False` in requests).
    private final class NoRedirectDelegate: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
        func urlSession(
            _ session: URLSession,
            task: URLSessionTask,
            willPerformHTTPRedirection response: HTTPURLResponse,
            newRequest request: URLRequest,
            completionHandler: @escaping (URLRequest?) -> Void
        ) {
            completionHandler(nil)
        }
    }

    private static let noRedirectDelegate = NoRedirectDelegate()

    // MARK: - Public entry point

    /// Probes `sites` for `username`, streaming each result through `onResult` on the main actor.
    ///
    /// At most `maxConcurrent` requests are in flight. Returns the results collected so far;
    /// if `isCancelled()` becomes true the hunt stops early (in-flight tasks are cancelled).
    static func hunt(
        username: String,
        sites: [SiteEntry],
        timeout: TimeInterval,
        maxConcurrent: Int = 20,
        isCancelled: @escaping @MainActor () -> Bool,
        onResult: @escaping @MainActor (SiteResult) -> Void
    ) async -> [SiteResult] {
        let session = makeSession(timeout: timeout)
        defer { session.finishTasksAndInvalidate() }

        let limit = max(1, maxConcurrent)
        var collected: [SiteResult] = []
        collected.reserveCapacity(sites.count)

        await withTaskGroup(of: SiteResult?.self) { group in
            var nextIndex = 0
            var inFlight = 0

            while nextIndex < sites.count || inFlight > 0 {
                if Task.isCancelled { break }
                if await isCancelled() { break }
                while inFlight < limit && nextIndex < sites.count {
                    let site = sites[nextIndex]
                    nextIndex += 1
                    inFlight += 1
                    group.addTask { () -> SiteResult? in
                        await probe(site: site, username: username, timeout: timeout, session: session)
                    }
                }
                guard inFlight > 0 else { break }
                let finished = await group.next()
                inFlight -= 1
                // Cancelling the parent task makes the in-flight URLSession calls fail fast,
                // which wakes `group.next()`; drop whatever just returned and stop here.
                if Task.isCancelled { break }
                if await isCancelled() { break }
                if let result = finished ?? nil {
                    collected.append(result)
                    await onResult(result)
                }
            }
            group.cancelAll()
        }
        return collected
    }

    // MARK: - Session

    private static func makeSession(timeout: TimeInterval) -> URLSession {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = timeout
        configuration.timeoutIntervalForResource = max(timeout * 2, 60)
        configuration.httpShouldSetCookies = false
        configuration.httpCookieAcceptPolicy = .never
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        configuration.urlCache = nil
        configuration.waitsForConnectivity = false
        configuration.httpMaximumConnectionsPerHost = 8
        return URLSession(configuration: configuration)
    }

    // MARK: - Probe

    /// Interpolates `{}` in a URL template. (Matches upstream: spaces become `%20`.)
    static func interpolate(_ template: String, username: String) -> String {
        template.replacingOccurrences(of: "{}", with: username.replacingOccurrences(of: " ", with: "%20"))
    }

    /// Probes one site. Never throws: failures become `.unknown` results with a context message.
    static func probe(site: SiteEntry, username: String, timeout: TimeInterval, session: URLSession) async -> SiteResult {
        let profileURL = interpolate(site.url, username: username)

        // Usernames that cannot exist on the site (regexCheck) are skipped without a request.
        if let pattern = site.regexCheck, !pattern.isEmpty {
            let range = username.range(of: pattern, options: .regularExpression)
            if range == nil {
                return SiteResult(
                    site: site.name, url: "", urlMain: site.urlMain, status: .illegal,
                    queryTime: nil, context: nil, httpStatus: nil
                )
            }
        }

        let probeURL = interpolate(site.urlProbe ?? site.url, username: username)
        guard let url = URL(string: probeURL) else {
            return SiteResult(
                site: site.name, url: profileURL, urlMain: site.urlMain, status: .unknown,
                queryTime: nil, context: "Invalid probe URL", httpStatus: nil
            )
        }

        // Method: explicit request_method, otherwise HEAD for pure status_code probes and GET for the rest.
        let method: String
        if let explicit = site.requestMethod, !explicit.isEmpty {
            method = explicit.uppercased()
        } else if site.errorType == ["status_code"] {
            method = "HEAD"
        } else {
            method = "GET"
        }

        var request = URLRequest(url: url)
        request.httpMethod = method
        request.timeoutInterval = timeout

        var headers: [String: String] = [
            "User-Agent": userAgent,
            "Accept": "*/*",
            "Accept-Language": "en-US,en;q=0.9",
        ]
        if let extra = site.headers {
            for (key, value) in extra {
                headers[key] = value
            }
        }
        for (key, value) in headers {
            request.setValue(value, forHTTPHeaderField: key)
        }

        if let payload = site.requestPayload, method != "GET", method != "HEAD" {
            let expanded = payload.interpolated(username: username)
            if let body = try? JSONEncoder().encode(expanded) {
                request.httpBody = body
                if request.value(forHTTPHeaderField: "Content-Type") == nil {
                    request.setValue("application/json", forHTTPHeaderField: "Content-Type")
                }
            }
        }

        let allowRedirects = !site.errorType.contains("response_url")
        let started = Date()
        do {
            let (data, response) = try await send(request, allowRedirects: allowRedirects, session: session)
            let elapsed = Date().timeIntervalSince(started)
            guard let http = response as? HTTPURLResponse else {
                return SiteResult(
                    site: site.name, url: profileURL, urlMain: site.urlMain, status: .unknown,
                    queryTime: elapsed, context: "No HTTP response", httpStatus: nil
                )
            }
            let body: String
            if method == "HEAD" || data.isEmpty {
                body = ""
            } else {
                body = decodeBody(data)
            }
            let status = classify(site: site, statusCode: http.statusCode, body: body)
            return SiteResult(
                site: site.name,
                url: status == .illegal ? "" : profileURL,
                urlMain: site.urlMain,
                status: status,
                queryTime: elapsed,
                context: nil,
                httpStatus: http.statusCode
            )
        } catch {
            let elapsed = Date().timeIntervalSince(started)
            let nsError = error as NSError
            var context = "Unknown Error"
            if nsError.domain == NSURLErrorDomain {
                switch nsError.code {
                case NSURLErrorTimedOut:
                    context = "Timeout Error"
                case NSURLErrorCannotConnectToHost, NSURLErrorCannotFindHost, NSURLErrorNetworkConnectionLost,
                     NSURLErrorNotConnectedToInternet, NSURLErrorDNSLookupFailed, NSURLErrorInternationalRoamingOff,
                     NSURLErrorDataNotAllowed:
                    context = "Error Connecting"
                case NSURLErrorCancelled:
                    context = "Cancelled"
                default:
                    context = "Request Error (\(nsError.code))"
                }
            }
            return SiteResult(
                site: site.name, url: profileURL, urlMain: site.urlMain, status: .unknown,
                queryTime: elapsed, context: context, httpStatus: nil
            )
        }
    }

    /// Decodes a response body. Like `requests`' apparent encoding, this falls back to legacy
    /// single-byte encodings when a page is not valid UTF-8 (several sites use windows-1252
    /// or Latin-1 for their "user not found" message that `message` detection matches on).
    static func decodeBody(_ data: Data) -> String {
        if let text = String(data: data, encoding: .utf8) { return text }
        if let text = String(data: data, encoding: .windowsCP1252) { return text }
        if let text = String(data: data, encoding: .isoLatin1) { return text }
        return String(decoding: data, as: UTF8.self)
    }

    private static func send(_ request: URLRequest, allowRedirects: Bool, session: URLSession) async throws -> (Data, URLResponse) {
        if allowRedirects {
            return try await session.data(for: request)
        }
        return try await session.data(for: request, delegate: noRedirectDelegate)
    }

    // MARK: - Classification (mirrors upstream `sherlock()`)

    static func classify(site: SiteEntry, statusCode: Int, body: String) -> QueryStatus {
        // 1. WAF challenge pages are inconclusive.
        if !body.isEmpty, wafSignatures.contains(where: { body.contains($0) }) {
            return .waf
        }

        let errorTypes = Set(site.errorType)
        guard !errorTypes.isEmpty, errorTypes.isSubset(of: supportedErrorTypes) else {
            return .unknown
        }

        var status: QueryStatus = .unknown

        // 2. "message": an error message in the body means the username is free.
        if errorTypes.contains("message") {
            var errorFlag = true
            for message in site.errorMsg where body.contains(message) {
                errorFlag = false
                break
            }
            status = errorFlag ? .claimed : .available
        }

        // 3. "status_code": HTTP status decides (404 / non-2xx normally means available).
        if errorTypes.contains("status_code") && status != .available {
            status = .claimed
            if site.errorCode.contains(statusCode) {
                status = .available
            } else if statusCode >= 300 || statusCode < 200 {
                status = .available
            }
        }

        // 4. "response_url": with redirects disabled, any 2xx is a hit.
        if errorTypes.contains("response_url") && status != .available {
            status = (200..<300).contains(statusCode) ? .claimed : .available
        }

        return status
    }

    // MARK: - Helpers used by the store

    /// Validates a username before hunting. Returns an error message, or nil when valid.
    static func validate(username raw: String) -> String? {
        let name = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if name.isEmpty { return "Enter a username to hunt." }
        if name.count > 64 { return "That username is too long (64 characters max)." }
        if name.contains(where: { $0.isWhitespace }) { return "Usernames cannot contain spaces." }
        if name.contains(where: { "/\\?#".contains($0) }) { return "Usernames cannot contain / \\ ? or #." }
        return nil
    }
}
