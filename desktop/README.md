# Sherlock Desktop — Windows PC app

A native dark-themed Windows app (Python + PySide6) around the Sherlock username engine. It loads the same `data.json` manifest as the CLI and runs the same `sherlock()` query function on a background thread, streaming results into a table as they arrive.

![Sherlock Desktop](../docs/images/apps/desktop-results.png)

## Features

- **Live hunt** — username box + **Hunt** button (or Enter). 20 parallel requests via the upstream engine; each result appears immediately.
- **Status-aware results table** — site + domain, colour-coded pill (Claimed / Available / Unknown / Blocked / Invalid), response time, clickable **Open ↗** link. Claimed rows get a green accent and sort first by default; click headers to sort by site, status, time or link.
- **Summary cards** — Claimed, Available, Unknown / blocked, Sites checked (`n / total`).
- **Progress row** — activity text, animated progress bar, elapsed clock (`m:ss`), **Cancel** (keeps partial results and leaves the bar where it stopped). Closing the window mid-hunt never hangs on slow requests: the worker is detached and the process exits cleanly.
- **Scopes** — All sites (~570 non-NSFW of 596 in the synced upstream manifest), Popular sites (curated preset of 87), Custom sites (searchable checklist dialog with *Popular only* preset). NSFW sites are excluded unless **Include NSFW sites** is ticked.
- **Options** — per-site timeout (5–180 s), optional HTTP/SOCKS proxy, include NSFW.
- **Filters** — All / Claimed / Available / Issues chips + quick site/domain search, with a friendly empty-state when nothing matches.
- **Recent hunts** — last 14 hunts persisted in `%APPDATA%\Sherlock\history.json`; chips on the home screen and a **Recent ▾** menu on the results card re-run a username.
- **Update sites** — downloads the newest manifest from `sherlock-project/sherlock` on GitHub, validates it and caches it locally; on startup upstream's false-positive exclusion list is fetched silently (best effort).
- **Export** — **Copy links** (claimed URLs), **Export CSV**, **Export JSON**, and a polished self-contained **HTML report** with summary cards, status pills and links.
- **Open all found** — opens the claimed profiles in your browser (asks first; capped at 12 tabs, remaining links via *Copy links*).
- **Native touches** — Windows 11 dark title bar matched to the app palette, taskbar icon/AppUserModelID, high-DPI, keyboard-friendly.

## Screenshots

| Home | Site picker |
|---|---|
| ![Home](../docs/images/apps/desktop-home.png) | ![Site picker](../docs/images/apps/desktop-site-picker.png) |

## Run from a checkout

Requires Python 3.10+ on Windows (the app also runs on macOS/Linux for development).

```powershell
pip install -r desktop/requirements.txt
python -m desktop.sherlock_desktop          # or desktop\run_windows.bat
```

Useful flags:

| Flag | What it does |
|---|---|
| `--selftest` | Offline engine test: starts a local HTTP fixture server, runs a real hunt through `SearchWorker` (status_code, message, response_url, redirect, POST payload, regex, timeout) and checks CSV/JSON/HTML export + bundled manifest. Exit code 0/1. |
| `--smoke` | Offscreen GUI smoke test for frozen builds: opens the real `MainWindow`, hunts 9 fixture sites, checks the table/stats/footer, saves a screenshot and exits. |
| `--version` | Print `Sherlock Desktop 1.0.0`. |
| `--reset` | Delete the cached site list and search history (`%APPDATA%\Sherlock`). |

### Build the .exe

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build_windows.ps1
```

The script creates a repo-local `.venv` (unless `-NoVenv`), installs `desktop/requirements.txt` + PyInstaller, regenerates the icons, runs PyInstaller with `desktop/sherlock.spec`, runs the packaged `--selftest` and `--smoke` checks, and zips the app:

```
desktop\dist\Sherlock\Sherlock.exe           the app (one-folder build, ~125 MB unpacked)
desktop\dist\Sherlock-Windows-x64.zip        distributable (~54 MB)
desktop\dist\smoke.png                       screenshot produced by the packaged GUI smoke test
```

If PySide6 and PyInstaller are already installed in your current Python, use
`desktop\build_windows.ps1 -NoVenv -SkipInstall` for a faster local build.

The GitHub Actions workflow `.github/workflows/build-windows.yml` runs the same steps on `windows-latest` and uploads `Sherlock-Windows-x64` (plus a smoke screenshot artifact).

## Project structure

```
desktop/
  sherlock_desktop/
    app.py            entry point: QApplication, theme, argument flags, --selftest/--smoke/--reset
    resources.py      bundle/asset paths, %APPDATA%\Sherlock data dir, site-list URLs
    engine.py         manifest loading/validation/filtering, SearchWorker(QThread), update/exclusion workers
    exports.py        CSV, JSON and HTML report writers
    history.py        JSON-backed recent hunts
    theme.py          palette + Qt stylesheet (QSS) + fonts
    widgets.py        ResultModel, ResultProxy, ResultTableView, ResultDelegate, StatCard, SitePickerDialog
    mainwindow.py     MainWindow: layout, state machine, actions, updates, exports
    selftest.py       run_selftest() and run_smoke()
  scripts/make_icons.py   procedural icons: sherlock.ico, PNGs, and the iOS AppIcon + BrandMark
  assets/               generated icons + UI glyphs (chevrons, checkmark, sort arrows) committed for convenience
  launcher.py           frozen-app entry script
  sherlock.spec         PyInstaller spec (bundles data.json, pyproject.toml, assets; trims unused Qt modules/pandas)
  build_windows.ps1     one-command build
  run_windows.bat       run from checkout
  requirements.txt      runtime deps: PySide6, requests, requests-futures, colorama, tomli
```

### How it fits together

- `sherlock_project/query.py` is the upstream network engine, moved verbatim from `sherlock.py` so the desktop app can import `sherlock()` without pandas or the CLI. `sherlock.py` re-exports the same names.
- `SearchWorker` deep-copies the selected site dict, runs `sherlock(username, sites, notify, proxy, timeout)` on a `QThread`, and emits a Qt signal per `QueryResult` from the notify callback. **Cancel** sets a flag that raises out of the notify callback, keeping partial results.
- `engine.load_site_data()` uses upstream `SitesInformation` with the bundled/cached manifest path; `filter_nsfw`, `popular_subset` and the custom selection build each hunt's scope.
- `ResultProxy` provides the status category filter, text search, and Sherlock-aware column sorting (claimed → unknown → blocked → invalid → available on the Status column).
- The model/delegate paints rows directly (`QStyledItemDelegate`) for smooth scrolling with ~600 rows and consistent dark styling.

### Live probing

All hunts are live: `SearchWorker` calls the upstream `sherlock()` engine, which sends real HTTP requests to the site URLs in the manifest (live `data.json`, in-memory only — results are never cached between hunts). Fixtures are used exclusively by `--selftest` and `--smoke`.

### Data locations

| What | Where |
|---|---|
| Updated site list, history, windowed-build log | `%APPDATA%\Sherlock\` (`data.json`, `history.json`, `desktop.log`) |
| Exports | wherever you save them (default folder: `Documents`) |

## Notes

- "Unknown" (timeouts / connection errors) and "Blocked" (WAF challenge pages) are inconclusive, not proof that an account does not exist.
- A few legacy sites in the manifest use `http://`; the app follows the manifest as-is, same as the CLI.
- The Windows executable is unsigned; SmartScreen may warn on first launch ("More info → Run anyway").
