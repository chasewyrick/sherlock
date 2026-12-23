import Foundation

/// Runtime self-test for the on-device iOS engine (`Models.swift` + `SherlockEngine.swift`).
///
/// It is compiled with `xcrun swiftc` and run on macOS in CI (no simulator needed):
///
///     mkdir -p ios/build
///     xcrun swiftc -O -o ios/build/engine_selftest \
///         ios/Sherlock/Models/Models.swift ios/Sherlock/Services/SherlockEngine.swift \
///         ios/scripts/EngineSelftest.swift
///     ./ios/build/engine_selftest
///
/// The test starts `ios/scripts/fixture_server.py` (stdlib-only) on a free local port and runs
/// real probes through `SherlockEngine.hunt` covering every detection mode, POST payload
/// interpolation, regex rejection, WAF fingerprinting, legacy charset decoding and timeouts.
@main
struct EngineSelftest {
    final class Counter {
        var value = 0
    }

    static func main() async {
        var failures = 0
        func check(_ condition: Bool, _ label: String) {
            if condition {
                print("  ok: \(label)")
            } else {
                print("  FAIL: \(label)")
                failures += 1
            }
        }

        let here = URL(fileURLWithPath: #filePath)
        let repoRoot = here.deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let serverScript = repoRoot.appendingPathComponent("ios/scripts/fixture_server.py").path
        let manifestURL = repoRoot.appendingPathComponent("ios/Sherlock/Resources/data.json")

        // ---- 1. bundled manifest + helpers ----------------------------------
        do {
            let data = try Data(contentsOf: manifestURL)
            let manifest = try SiteManifest.parse(data)
            check(manifest.count >= 400, "bundled manifest parses (\(manifest.count) sites)")
            let wanted = Set(SiteManifest.popularNames.map { $0.lowercased() })
            let popular = manifest.values.filter { wanted.contains($0.name.lowercased()) }
            check(popular.count >= 60, "popular preset resolves (\(popular.count) sites)")
            if let github = manifest["GitHub"] {
                check(github.errorType == ["status_code"] && !github.isNSFW && github.domain == "github.com",
                      "GitHub entry decoded (errorType, domain, isNSFW)")
            } else {
                check(false, "GitHub entry present in manifest")
            }
            if let discord = manifest["Discord"] {
                check(discord.requestMethod == "POST" && discord.requestPayload != nil,
                      "Discord entry keeps POST payload")
            } else {
                check(false, "Discord entry present in manifest")
            }
        } catch {
            check(false, "bundled manifest parse threw: \(error)")
        }

        check(SherlockEngine.validate(username: "") != nil, "empty username rejected")
        check(SherlockEngine.validate(username: "   ") != nil, "blank username rejected")
        check(SherlockEngine.validate(username: "bad name") != nil, "username with space rejected")
        check(SherlockEngine.validate(username: "a/b") != nil, "username with slash rejected")
        check(SherlockEngine.validate(username: "blue") == nil, "valid username accepted")
        check(SherlockEngine.interpolate("https://example.com/{}", username: "a b") == "https://example.com/a%20b",
              "URL interpolation encodes spaces")

        // ---- 2. fixture server ----------------------------------------------
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        process.arguments = ["python3", serverScript, "--port", "0"]
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = FileHandle.nullDevice
        do {
            try process.run()
        } catch {
            print("could not start fixture server: \(error)")
            exit(2)
        }
        defer {
            process.terminate()
            process.waitUntilExit()
        }

        var buffer = Data()
        while !buffer.contains(10) {
            let chunk = pipe.fileHandleForReading.availableData
            if chunk.isEmpty { break }
            buffer.append(chunk)
        }
        guard let portLine = String(data: buffer, encoding: .utf8)?.split(separator: "\n").first,
              let port = Int(portLine) else {
            print("fixture server did not report a port")
            exit(2)
        }
        let base = "http://127.0.0.1:\(port)"
        let username = "tester1"

        // ---- 3. fixtures ----------------------------------------------------
        func entry(_ probe: String, _ extra: [String: JSONValue] = [:]) -> [String: JSONValue] {
            var json: [String: JSONValue] = [
                "url": .string("\(base)/u/{}"),
                "urlMain": .string("\(base)/"),
                "username_claimed": .string("someone"),
                "urlProbe": .string("\(base)\(probe)"),
            ]
            for (key, value) in extra { json[key] = value }
            return json
        }

        let raw: [String: [String: JSONValue]] = [
            "StatusClaimed": entry("/claimed", ["errorType": .string("status_code")]),
            "StatusAvailable": entry("/available", ["errorType": .string("status_code")]),
            "StatusRedirect": entry("/redirect", ["errorType": .string("status_code")]),
            "MessageClaimed": entry("/msg-claimed", [
                "errorType": .string("message"), "errorMsg": .string("nobody here"),
            ]),
            "MessageAvailable": entry("/msg-available", [
                "errorType": .string("message"),
                "errorMsg": .array([.string("nobody here"), .string("other")]),
            ]),
            "Latin1Message": entry("/latin1", [
                "errorType": .string("message"), "errorMsg": .string("Neexistujic\u{00ED} profil"),
            ]),
            "ResponseUrlClaimed": entry("/ru-claimed", ["errorType": .string("response_url")]),
            "ResponseUrlAvailable": entry("/ru-available", ["errorType": .string("response_url")]),
            "PostClaimed": entry("/post-claimed", [
                "errorType": .string("status_code"),
                "request_method": .string("POST"),
                "request_payload": .object(["username": .string("{}")]),
            ]),
            "PostAvailable": entry("/post-available", [
                "errorType": .string("status_code"),
                "request_method": .string("POST"),
                "request_payload": .object(["username": .string("{}")]),
            ]),
            // The upstream engine probes pure status_code sites with HEAD (no body), so request
            // GET explicitly here to exercise WAF fingerprint detection on the response body.
            "WafBlocked": entry("/waf", [
                "errorType": .string("status_code"), "request_method": .string("GET"),
            ]),
            "IllegalName": entry("/claimed", [
                "errorType": .string("status_code"), "regexCheck": .string("^[a-z]+$"),
            ]),
            "SlowTimeout": entry("/slow", ["errorType": .string("status_code")]),
        ]
        let sites = raw.keys.sorted().compactMap { name in raw[name].flatMap { SiteEntry(name: name, json: $0) } }
        check(sites.count == 13, "built \(sites.count) fixture sites")

        let expected: [String: QueryStatus] = [
            "StatusClaimed": .claimed, "StatusAvailable": .available, "StatusRedirect": .claimed,
            "MessageClaimed": .claimed, "MessageAvailable": .available, "Latin1Message": .available,
            "ResponseUrlClaimed": .claimed, "ResponseUrlAvailable": .available,
            "PostClaimed": .claimed, "PostAvailable": .available, "WafBlocked": .waf,
            "IllegalName": .illegal, "SlowTimeout": .unknown,
        ]

        // ---- 4. run the real engine ----------------------------------------
        let streamed = Counter()
        let started = Date()
        let results = await SherlockEngine.hunt(
            username: username,
            sites: sites,
            timeout: 1.2,
            isCancelled: { false },
            onResult: { _ in streamed.value += 1 }
        )
        let elapsed = Date().timeIntervalSince(started)
        let byName = Dictionary(uniqueKeysWithValues: results.map { ($0.site, $0) })

        check(results.count == sites.count, "hunt returned \(results.count)/\(sites.count) results")
        check(streamed.value == results.count, "onResult streamed every result (\(streamed.value))")
        for name in raw.keys.sorted() {
            guard let wanted = expected[name] else { continue }
            let actual = byName[name]
            check(actual?.status == wanted, "\(name): \(actual?.status.rawValue ?? "missing") (expected \(wanted.rawValue))")
        }

        let claimed = results.filter { $0.status == .claimed }.count
        let issues = results.filter { $0.status == .unknown || $0.status == .waf || $0.status == .illegal }.count
        check(claimed == 5 && issues == 3, "counts: \(claimed) claimed, \(issues) issues")

        if let illegal = byName["IllegalName"] {
            check(illegal.url.isEmpty && illegal.profileURL == nil, "invalid username exposes no profile URL")
        }
        if let slow = byName["SlowTimeout"] {
            check(slow.context == "Timeout Error", "slow site reported as Timeout Error (got \(slow.context ?? "nil"))")
        }
        if let status = byName["StatusClaimed"] {
            check(status.profileURL?.absoluteString == "\(base)/u/\(username)", "claimed row keeps its profile URL")
            check((status.httpStatus ?? 0) == 200 && status.queryTime != nil, "claimed row has HTTP status and timing")
        }
        if let waf = byName["WafBlocked"] {
            check(waf.url.hasSuffix("/u/\(username)"), "blocked row still carries the profile URL")
        }
        if let redirect = byName["StatusRedirect"] {
            check(redirect.httpStatus == 200, "status_code probe follows redirects (final 200)")
        }
        check(elapsed < 10, String(format: "hunt finished in %.2fs", elapsed))

        // ---- 4b. cancellation is prompt (Task cancellation cancels in-flight URLSession calls)
        let cancelFlag = Counter()
        let slowSites = sites.filter { $0.name == "SlowTimeout" }
        let cancelStart = Date()
        let huntTask = Task {
            await SherlockEngine.hunt(
                username: username,
                sites: slowSites,
                timeout: 8.0,
                isCancelled: { cancelFlag.value > 0 },
                onResult: { _ in }
            )
        }
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 150_000_000)
            cancelFlag.value = 1
            huntTask.cancel()
        }
        let partial = await huntTask.value
        let cancelElapsed = Date().timeIntervalSince(cancelStart)
        check(partial.isEmpty, "cancelled hunt keeps no half-finished probe results")
        check(cancelElapsed < 1.5, String(format: "cancel respected quickly: %.2fs (fixture sleeps 2s, timeout 8s)", cancelElapsed))

        // ---- 5. classification unit checks ----------------------------------
        func site(_ json: [String: JSONValue]) -> SiteEntry {
            SiteEntry(name: "Unit", json: json)!
        }
        let statusSite = site(entry("/", ["errorType": .string("status_code")]))
        check(SherlockEngine.classify(site: statusSite, statusCode: 200, body: "") == .claimed, "classify status_code 200 -> claimed")
        check(SherlockEngine.classify(site: statusSite, statusCode: 404, body: "") == .available, "classify status_code 404 -> available")
        check(SherlockEngine.classify(site: statusSite, statusCode: 204, body: "") == .claimed, "classify status_code 204 -> claimed")
        let codeSite = site(entry("/", ["errorType": .string("status_code"), "errorCode": .number(404)]))
        check(SherlockEngine.classify(site: codeSite, statusCode: 404, body: "") == .available, "classify explicit errorCode -> available")
        check(SherlockEngine.classify(site: codeSite, statusCode: 200, body: "") == .claimed, "classify explicit errorCode ignores 200 -> claimed")
        let msgSite = site(entry("/", ["errorType": .string("message"), "errorMsg": .string("no such user")]))
        check(SherlockEngine.classify(site: msgSite, statusCode: 200, body: "hello no such user!") == .available, "classify message present -> available")
        check(SherlockEngine.classify(site: msgSite, statusCode: 200, body: "welcome") == .claimed, "classify message absent -> claimed")
        let ruSite = site(entry("/", ["errorType": .string("response_url")]))
        check(SherlockEngine.classify(site: ruSite, statusCode: 302, body: "") == .available, "classify response_url 302 -> available")
        check(SherlockEngine.classify(site: ruSite, statusCode: 200, body: "") == .claimed, "classify response_url 200 -> claimed")
        let unknownSite = site(entry("/", ["errorType": .string("mystery")]))
        check(SherlockEngine.classify(site: unknownSite, statusCode: 200, body: "ok") == .unknown, "classify unsupported errorType -> unknown")
        check(SherlockEngine.classify(site: statusSite, statusCode: 200, body: "<span id=\"challenge-error-text\">") == .waf, "classify WAF fingerprint -> waf")
        let decodeSite = "Neexistujic\u{00ED} profil".data(using: .windowsCP1252)!
        check(SherlockEngine.decodeBody(decodeSite).contains("Neexistujic\u{00ED} profil"), "decodeBody falls back to windows-1252")

        print(failures == 0 ? "ENGINE SELFTEST: ALL PASS" : "ENGINE SELFTEST: \(failures) FAILURE(S)")
        exit(failures == 0 ? 0 : 1)
    }
}
