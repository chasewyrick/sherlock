# Sherlock for iPhone (iOS app)

A native SwiftUI app for iOS 17+ that runs the Sherlock username hunt **entirely on the iPhone** — no server, no account, no API key. It ships the same `data.json` site manifest as the CLI and re-implements the detection logic in Swift (`SherlockEngine`) so requests go straight from the phone to each site.

## What's inside

| Screen | What you get |
|---|---|
| **Home** | Brand header, big username field, gold **Hunt** button, scope picker (All / Popular / Custom), per-site timeout stepper, NSFW toggle, live "N sites will be checked" hint, recent hunts grid (tap to re-run, Clear). Gear opens Settings. |
| **Hunting** | Live progress card (big `checked / total` counter, animated gold progress bar, elapsed clock), Claimed / Available / Issues tiles, Cancel button (keeps partial results), and a live feed of results streaming in with claimed profiles floating to the top. |
| **Results** | `@username` header with summary line (or PARTIAL badge when cancelled), **New hunt** button, 2×2 stat tiles (Claimed, Available, Unknown/blocked, Sites checked), filter chips with counts (All / Claimed / Available / Issues), site filter field, and result rows: site + domain, status pill, response time, **Open ↗** on claimed profiles (opens in the default browser). Bottom bar: **Copy links** and **Export CSV** (system share sheet with a generated CSV file). |
| **Settings** | NSFW toggle, timeout stepper, manifest info (site count, source, active count), **Update site list from GitHub**, reset to bundled list, clear history, about/disclaimer. |
| **Choose sites** | Searchable checklist for the Custom scope, with presets (Popular only / Select all / Clear). |

### Behaviour details

- **Scopes** — All usable sites (bundled list minus upstream's false-positive exclusions and, by default, NSFW sites), a curated Popular preset (~87 sites), or your own Custom selection (persisted in `UserDefaults`).
- **Engine** (`Services/SherlockEngine.swift`) mirrors `sherlock_project/query.py`:
  - `status_code` probes use `HEAD` by default; `message` / `response_url` probes use `GET`; explicit `request_method` (`GET`/`HEAD`/`POST`/`PUT`) and JSON `request_payload` (with `{}` interpolation) are supported.
  - `message` detection checks `errorMsg` (string or list) in the response body; `status_code` honours `errorCode` (int or list) and non-2xx codes; `response_url` disables redirects (per-task `URLSessionTaskDelegate`) and treats 2xx as claimed.
  - `regexCheck` usernames that cannot exist are reported as **Invalid** without a request.
  - Cloudflare / AWS WAF / PerimeterX fingerprints mark a result **Blocked**.
  - Timeouts and connection failures become **Unknown** with a context string ("Timeout Error", "Error Connecting", …).
  - 20 requests in flight via a sliding-window `TaskGroup`; **Cancel is immediate** — it sets the cancel flag and cancels the hunt task, which cancels the in-flight `URLSession` requests so the engine wakes up and keeps only the results that already completed.
- **Site list updates** — Settings → *Update site list from GitHub* downloads the newest manifest, validates it (≥100 valid entries) and caches it in Application Support. The bundled copy is the live upstream manifest (596 sites, synced 2026-12-24) and always works offline. Every hunt probes the real sites live via `URLSession` — there is no simulation path in the app. Upstream's exclusion list is fetched once at launch (best effort).
- **Persistence** — settings, custom site selection and the last 14 hunts are stored in `UserDefaults`.
- **Networking note** — `Info.plist` sets `NSAllowsArbitraryLoads` because a handful of legacy sites in the upstream manifest only serve `http://`. Everything else is standard HTTPS.
- **Export** — after a hunt, a CSV (`username,site,url,status,response_time_s,http_status,context`) is written to the temp directory and offered through `ShareLink`.

## Project layout

```
ios/
├── Sherlock.xcodeproj/            Xcode 16 project (PBXFileSystemSynchronizedRootGroup — files auto-included)
│   └── xcshareddata/xcschemes/Sherlock.xcscheme
├── Config/Info.plist              ATS, dark UI, portrait, version keys
├── Sherlock/
│   ├── SherlockApp.swift          @main → injects SherlockStore
│   ├── Models/Models.swift        QueryStatus, SiteResult, JSONValue, SiteEntry, manifest loading, history
│   ├── Services/SherlockEngine.swift  on-device probe engine (detection logic, WAF, concurrency, cancellation)
│   ├── Services/SherlockStore.swift   @MainActor ObservableObject: settings, manifest, hunt, filters, history, CSV
│   ├── Support/Theme.swift        palette, status colours, reusable views (cards, pills, chips, stat tiles)
│   ├── Views/ContentView.swift     phase switch (home / hunting / results) + error alert
│   ├── Views/HomeView.swift       hero, search card, options, recent hunts
│   ├── Views/HuntingView.swift    live progress, stats, streaming feed
│   ├── Views/ResultsView.swift    summary, filters, result list, bottom export bar
│   ├── Views/ResultRow.swift      result row card
│   ├── Views/SettingsView.swift   settings form
│   ├── Views/SitePickerView.swift custom-site checklist
│   ├── Resources/data.json        bundled site manifest (copy of sherlock_project/resources/data.json)
│   └── Assets.xcassets/           AppIcon (1024 opaque), BrandMark, AccentColor
├── scripts/make_ipa.sh            macOS: build + package unsigned Sherlock-unsigned.ipa
├── scripts/EngineSelftest.swift   runtime self-test for the Swift engine (run in CI via xcrun swiftc)
└── scripts/fixture_server.py      stdlib-only HTTP fixtures used by EngineSelftest
```

Bundle identifier: `com.chasewyrick.sherlock` · Display name: **Sherlock** · iPhone only, portrait · Deployment target iOS 17.0 · Swift 5 mode.

## Build

### Xcode (macOS, Xcode 16+)

```bash
open ios/Sherlock.xcodeproj
```

Select the **Sherlock** scheme and an iPhone simulator or device, then Run. For a physical device set your signing team under *Signing & Capabilities* (change the bundle id if it clashes).

### Unsigned IPA (for sideloading)

On a Mac with Xcode:

```bash
./ios/scripts/make_ipa.sh          # → ios/build/Sherlock-unsigned.ipa
```

### GitHub Actions (no Mac needed)

`.github/workflows/build-ios.yml` runs on `macos-15-intel` (Intel macOS 15 image with Xcode 16; switch to `macos-15` / `macos-latest` for arm64) for every push touching `ios/**` (and via *Run workflow*). Before building the app it compiles and runs **`ios/scripts/EngineSelftest.swift`** with `xcrun swiftc` against a local Python fixture server (`fixture_server.py`): that exercises the real engine end-to-end — every detection mode (`status_code`, `message` incl. windows-1252 bodies, `response_url`), POST payload interpolation, regex rejection, WAF fingerprinting, timeouts and prompt cancel — plus manifest decoding and classification unit checks. Then it regenerates the icon (best effort), runs `xcodebuild` with code signing disabled for `generic/platform=iOS`, packages `Payload/` into `Sherlock-unsigned.ipa` and uploads the **Sherlock-unsigned-ipa** artifact. Download it, then install with your sideloading tool of choice (AltStore, Sideloadly, TrollStore, etc.) — you sign it with your own Apple ID/certificate.

Icons are generated procedurally and committed, so the build does not depend on Pillow:

```bash
python desktop/scripts/make_icons.py     # rewrites desktop/assets/* and ios/.../AppIcon + BrandMark
```

## Troubleshooting

- **Every result is Unknown / Error Connecting** — the phone has no usable connection, or a VPN/DNS filter is blocking outbound requests.
- **Many Blocked results on one site** — that site is challenging automated requests (Cloudflare/WAF). Try again later; the CLI hits the same walls.
- **A hunt feels slow** — raise concurrency? The app keeps 20 requests in flight like the CLI; lower the timeout in Settings if you care more about speed than stragglers.
- **App won't install** — the IPA is unsigned: sign it with your own certificate through your sideloader, or build and run from Xcode with a signing team.
