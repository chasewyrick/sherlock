# Sherlock — Windows PC & iOS apps

Hunt down accounts by username across hundreds of social networks — now as a **native Windows desktop app** and a **native iPhone app**, both built on the open-source [sherlock-project](https://github.com/sherlock-project/sherlock) engine and site list.

![Sherlock Desktop](docs/images/apps/desktop-results.png)

| | Windows PC | iOS |
|---|---|---|
| App | **Sherlock Desktop** (Python + PySide6, packaged with PyInstaller) | **Sherlock** for iPhone (SwiftUI, iOS 17+) |
| Get it | Unzip `dist/Sherlock-Windows-x64.zip` and run `Sherlock.exe` (also attached to [Releases](../../releases)) | Sideload `dist/Sherlock-unsigned.ipa` with AltStore, Sideloadly, TrollStore, etc. (also attached to [Releases](../../releases)) |
| Runs where | Fully local on your PC | Fully on-device on your iPhone — no server, no account |
| CI build | [`.github/workflows/build-windows.yml`](.github/workflows/build-windows.yml) | [`.github/workflows/build-ios.yml`](.github/workflows/build-ios.yml) |

> `dist/` is generated build output and is not committed to git: the two files are attached to the latest **Release** and uploaded as workflow artifacts (`Sherlock-Windows-x64`, `Sherlock-unsigned-ipa`).
> The IPA is **unsigned** (no Apple Developer account is required to build it); sign it with your own Apple ID / certificate through your sideloading tool.

## What both apps do

- **Enter a username → Hunt.** Every selected site is probed in parallel (20 requests at a time) and results stream in live.
- **Claimed first.** Results are colour-coded: **Claimed** (profile found), **Available** (not found), **Unknown** (timeout / connection error), **Blocked** (WAF challenge) and **Invalid** (username cannot exist there). Claimed rows get a green accent, sort to the top, and open in your browser.
- **Scopes.** Check **All sites** (~570 after the NSFW filter; the manifest holds 596 sites), a curated **Popular sites** preset (~87), or a **Custom** list you pick yourself.
- **Filters & search.** Filter by All / Claimed / Available / Issues and search site names or domains.
- **Recent hunts** are remembered (tap one to re-run it).
- **Options.** Per-site timeout, optional proxy (desktop), include-NSFW toggle.
- **Fresh site list.** Pull the latest `data.json` from the upstream sherlock-project whenever you want; the bundled copy is the live upstream manifest (596 sites, synced 2026-12-24) and still works offline. Upstream's false-positive exclusion list is applied automatically.
- **Export.**
  - Desktop: Copy links, CSV, JSON, and a self-contained styled **HTML report**.
  - iOS: Copy claimed links and share/export a **CSV** via the system share sheet.

## Live data, never simulated

Every result shown by either app comes from a **real HTTP request made at hunt time** to the site's live page/API, evaluated by the Sherlock detection rules. There is no demo mode, mock transport or canned result set in the shipped apps:

- Desktop probes run through the upstream `sherlock_project.query.sherlock()` engine (`requests` / `requests-futures`); iOS runs `SherlockEngine.probe()` (`URLSession` directly from the iPhone). Both use the live site URLs from `data.json` and fetch updates/exclusions from GitHub when online.
- The local fixture server (`desktop/sherlock_desktop/selftest.py`, `ios/scripts/fixture_server.py`) exists only inside the test-only paths (`--selftest`, `--smoke`, and CI's Swift `EngineSelftest`) and is never loaded by `Sherlock.exe` or the iOS app during normal use.
- "Claimed" is a point-in-time live answer from the site; "Unknown"/"Blocked" are inconclusive network/WAF answers. Nothing is cached or precomputed between hunts.

## Repository layout

```
sherlock_project/            upstream Python engine (CLI unchanged)
  query.py                   network engine, extracted from sherlock.py so GUIs can reuse it without pandas
  sherlock.py                CLI + output writers, re-exports query symbols (backwards compatible)
desktop/                     Windows desktop app
  sherlock_desktop/          app package (engine bridge, Qt widgets, exporter, selftest)
  scripts/make_icons.py      procedural app icons (.ico/.png + iOS icon)
  sherlock.spec              PyInstaller spec
  build_windows.ps1          one-command build + packaged selftest + GUI smoke test + zip
  run_windows.bat            run straight from a checkout
ios/                         iPhone app
  Sherlock.xcodeproj         Xcode 16 project (synchronized folder)
  Config/Info.plist          ATS, dark UI, portrait, version keys
  Sherlock/                  SwiftUI sources, bundled data.json, assets (AppIcon, BrandMark)
  scripts/make_ipa.sh        build an unsigned IPA on a Mac
  scripts + README           build details
.github/workflows/
  build-windows.yml          builds Sherlock-Windows-x64.zip on windows-latest
  build-ios.yml              builds Sherlock-unsigned.ipa on macos-latest
docs/pyproject/README.md     upstream Sherlock documentation (CLI, library, Docker)
```

## Run from source

**Windows desktop app** (Python 3.10+):

```powershell
pip install -r desktop/requirements.txt
python -m desktop.sherlock_desktop           # or: desktop\run_windows.bat
python -m desktop.sherlock_desktop --selftest  # offline engine test (local HTTP fixtures)
python -m desktop.sherlock_desktop --smoke     # offscreen GUI smoke test
```

Build the distributable `.exe`:

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1
# -> desktop\dist\Sherlock\Sherlock.exe and desktop\dist\Sherlock-Windows-x64.zip
# On a machine that already has PySide6 + PyInstaller: add -NoVenv -SkipInstall
```

See [`desktop/README.md`](desktop/README.md) for features, architecture and troubleshooting.

**iOS app:**

```bash
open ios/Sherlock.xcodeproj        # Xcode 16+, pick an iPhone simulator/device and Run
./ios/scripts/make_ipa.sh          # on macOS: -> ios/build/Sherlock-unsigned.ipa
```

On Windows/Linux, push to GitHub and download the `Sherlock-unsigned-ipa` artifact from the **Build iOS IPA** workflow. See [`ios/README.md`](ios/README.md).

## Command line & library (upstream)

The original CLI still works exactly as before (see [`docs/pyproject/README.md`](docs/pyproject/README.md)):

```bash
pip install -e .
sherlock blue --site GitHub --site Reddit
```

The only upstream-code changes are:

1. `sherlock_project/query.py` now holds the network query engine (moved verbatim out of `sherlock.py`) so front ends can import it without pandas/the CLI. `sherlock.py` imports and re-exports those names, so existing imports keep working.
2. `sherlock_project/__init__.py` reads the project version with `tomllib` on Python 3.11+ (falling back to `tomli` on 3.9/3.10), which avoids a compiled `tomli` dependency in frozen builds.

## Notes & responsible use

- Sherlock only looks up **publicly visible profile pages** using the same detection heuristics as the upstream CLI. Some sites rate-limit or block automated checks; those show up as **Blocked** / **Unknown** instead of a verdict.
- Results are a point-in-time signal, not proof. Always verify a profile manually before relying on it.
- The iOS app is unsigned; installing it requires trusting/signing it yourself. App Store distribution would need an Apple Developer account, a signing team and a review pass.
- Sherlock is MIT-licensed (see [`LICENSE`](LICENSE)); the site manifest and detection logic come from [sherlock-project/sherlock](https://github.com/sherlock-project/sherlock).
