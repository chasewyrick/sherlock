"""Sherlock engine bridge for the desktop app.

The heavy lifting (HTTP probing, detection heuristics) lives in the upstream
``sherlock_project.query`` module. This file only adapts it for Qt:

* :func:`load_site_data` / :func:`fetch_latest_sites` manage the site manifest
* :class:`SearchWorker` runs a hunt on a background ``QThread`` and streams
  results back to the GUI as Qt signals
* :func:`fetch_exclusions` downloads upstream's false-positive exclusion list

Nothing here imports pandas or the Sherlock CLI.
"""
from __future__ import annotations

import copy
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import requests
from PySide6.QtCore import QThread, Signal

from sherlock_project.query import sherlock
from sherlock_project.sites import SitesInformation

from . import lookups, related, resources

# Curated "popular sites" preset (names must exist in data.json; unknown names are ignored).
POPULAR_SITES: list[str] = [
    "GitHub", "GitLab", "BitBucket", "Codeberg", "Reddit", "Twitter", "Instagram",
    "TikTok", "YouTube", "LinkedIn", "Pinterest", "Snapchat", "Telegram", "Discord",
    "Steam Community (User)", "Twitch", "Spotify", "SoundCloud", "Bandcamp", "last.fm",
    "Roblox", "Minecraft", "HackerNews", "Medium", "Hashnode", "DEV Community",
    "DeviantArt", "Flickr", "tumblr", "Vimeo", "Dribbble", "Behance", "ArtStation",
    "Newgrounds", "BOOTH", "Kaggle", "Hugging Face", "LeetCode",
    "Codeforces", "HackerRank", "Codewars", "freecodecamp", "Replit.com", "CodeSandbox",
    "Docker Hub", "npm", "PyPi", "TryHackMe", "HackTheBox", "HackerOne", "BugCrowd",
    "Intigriti", "Chess", "Lichess", "Duolingo", "Strava", "Patreon", "kofi",
    "BuyMeACoffee", "Keybase", "Bluesky", "threads", "mastodon.social", "VK", "Wattpad",
    "GoodReads", "Letterboxd", "Trakt", "Anilist", "MyAnimeList", "Genius (Users)",
    "Unsplash", "VSCO", "Signal", "Slack", "Trello", "TradingView", "ProductHunt",
    "Linktree", "About.me", "Gravatar", "WordPress", "Launchpad", "SourceForge",
    "SlideShare", "Scribd", "Imgur", "Giphy", "Pastebin", "Fandom", "Itch.io",
]

STATUS_KEYS = ("claimed", "available", "unknown", "illegal", "waf", "info")


def status_key(status) -> str:
    key = str(status).strip().lower()
    return key if key in STATUS_KEYS else "unknown"


@dataclass
class SiteRow:
    """One site's result, ready for the table model and exporters."""

    site: str
    url: str = ""
    url_main: str = ""
    status: str = "unknown"
    query_time: Optional[float] = None
    context: Optional[str] = None
    http_status: object = None
    label: str = ""

    @property
    def display_label(self) -> str:
        """Short pill label: per-row override (lookups) or the default for the status."""
        if self.label:
            return self.label
        return {
            "claimed": "Claimed", "available": "Available", "unknown": "Unknown",
            "waf": "Blocked", "illegal": "Invalid", "info": "Info",
        }.get(self.status, "Unknown")

    def to_dict(self) -> dict:
        return {
            "site": self.site,
            "url": self.url,
            "url_main": self.url_main,
            "status": self.status,
            "label": self.display_label,
            "query_time": self.query_time,
            "context": self.context,
            "http_status": self.http_status,
        }


# ---------------------------------------------------------------------------
# Site manifest handling
# ---------------------------------------------------------------------------
def load_site_data(path: str | Path | None = None, honor_exclusions: bool = False) -> dict[str, dict]:
    """Load the Sherlock site manifest as ``{site_name: raw_entry}``.

    ``path`` defaults to the manifest bundled with the app. When it does not
    exist, the bundled copy is used instead.
    """
    if path is None:
        path = resources.user_sites_path()
        if not path.exists():
            path = resources.bundled_sites_path()
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Site list not found: {path}")
    info = SitesInformation(data_file_path=str(path), honor_exclusions=honor_exclusions)
    return {site.name: site.information for site in info}


def validate_site_data(data: object) -> tuple[bool, str]:
    """Sanity check an updated manifest downloaded from GitHub."""
    if not isinstance(data, dict):
        return False, "Site list is not a JSON object."
    required = ("url", "urlMain", "username_claimed", "errorType")
    good = 0
    for name, entry in data.items():
        if not isinstance(entry, dict):
            continue
        if all(k in entry and isinstance(entry[k], (str, list)) for k in required):
            good += 1
    if good < 100:
        return False, f"Only {good} valid sites found in the downloaded list."
    return True, f"{good} sites"


def fetch_latest_sites(timeout: float = 20.0) -> dict[str, dict]:
    """Download the newest upstream manifest and cache it in the user data dir."""
    response = requests.get(resources.SITE_DATA_URL, timeout=timeout)
    response.raise_for_status()
    data = response.json()
    ok, message = validate_site_data(data)
    if not ok:
        raise ValueError(message)
    data.pop("$schema", None)
    target = resources.user_sites_path()
    tmp = target.with_suffix(".json.tmp")
    tmp.write_text(response.text, encoding="utf-8")
    tmp.replace(target)
    return data


def fetch_exclusions(timeout: float = 6.0) -> set[str]:
    """Fetch the upstream false-positive exclusion list (best effort)."""
    response = requests.get(resources.EXCLUSIONS_URL, timeout=timeout)
    response.raise_for_status()
    return {line.strip() for line in response.text.splitlines() if line.strip()}


def filter_nsfw(site_data: dict[str, dict], include_nsfw: bool) -> dict[str, dict]:
    if include_nsfw:
        return site_data
    return {name: info for name, info in site_data.items() if not info.get("isNSFW")}


def popular_subset(site_data: dict[str, dict]) -> dict[str, dict]:
    by_lower = {name.lower(): name for name in site_data}
    chosen = {}
    for name in POPULAR_SITES:
        real = by_lower.get(name.lower())
        if real and real not in chosen:
            chosen[real] = site_data[real]
    return chosen


# ---------------------------------------------------------------------------
# Background hunt worker
# ---------------------------------------------------------------------------
class _Cancelled(Exception):
    """Raised from the notify callback to unwind ``sherlock()`` on cancel."""


class _WorkerNotify:
    """Implements the parts of ``QueryNotify`` the engine calls."""

    def __init__(self, worker: "SearchWorker"):
        self.worker = worker

    def start(self, message=None):  # noqa: D401 - engine hook
        pass

    def finish(self, message=None):
        pass

    def update(self, result):
        worker = self.worker
        if worker.cancelled or worker.isInterruptionRequested():
            worker.cancelled = True
            raise _Cancelled()
        row = SiteRow(
            site=result.site_name,
            url="" if status_key(result.status) == "illegal" else (result.site_url_user or ""),
            url_main=worker.url_main_by_site.get(result.site_name, ""),
            status=status_key(result.status),
            query_time=result.query_time,
            context=result.context,
        )
        worker.rows.append(row)
        worker.site_done.emit(row)


class SearchWorker(QThread):
    """Runs one Sherlock hunt off the GUI thread and streams results."""

    site_done = Signal(object)      # SiteRow
    hunt_done = Signal(object)      # summary dict
    hunt_failed = Signal(str)
    hunt_cancelled = Signal()

    def __init__(self, username: str, site_data: dict[str, dict] | None = None, timeout: int = 30,
                 proxy: str | None = None, parent=None, mode: str = "username"):
        super().__init__(parent)
        self.username = username
        self.site_data = site_data or {}
        self.mode = mode
        self.timeout = timeout
        self.proxy = proxy or None
        self.cancelled = False
        self.rows: list[SiteRow] = []
        self.url_main_by_site = {name: info.get("urlMain", "") for name, info in self.site_data.items()}
        self.started_at = 0.0
        self.elapsed = 0.0
        self.planned = (len(self.site_data) + related.CHECK_COUNT_USERNAME) if mode == "username" else lookups.check_count(mode)

    def cancel(self) -> None:
        self.cancelled = True
        self.requestInterruption()

    def run(self) -> None:  # executed in the worker thread
        self.started_at = time.monotonic()
        try:
            if self.mode == "username":
                notify = _WorkerNotify(self)
                sherlock(
                    self.username,
                    copy.deepcopy(self.site_data),
                    notify,
                    proxy=self.proxy,
                    timeout=self.timeout,
                )
                self._run_related()
            else:
                self._run_lookup()
        except (_Cancelled, lookups.LookupCancelled):
            self.elapsed = time.monotonic() - self.started_at
            self.hunt_cancelled.emit()
            return
        except Exception as exc:  # pragma: no cover - defensive
            self.elapsed = time.monotonic() - self.started_at
            self.hunt_failed.emit(f"{type(exc).__name__}: {exc}")
            return
        self.elapsed = time.monotonic() - self.started_at
        self.hunt_done.emit(self.summary())

    def _run_related(self) -> None:
        """GitHub / Keybase 'related people' checks appended to username hunts."""
        def on_row(row: SiteRow) -> None:
            if self.cancelled or self.isInterruptionRequested():
                self.cancelled = True
                raise lookups.LookupCancelled()
            self.rows.append(row)
            self.site_done.emit(row)

        related.related_for_username(
            self.username, timeout=self.timeout, proxy=self.proxy, on_row=on_row,
            is_cancelled=lambda: self.cancelled or self.isInterruptionRequested(),
        )

    def _run_lookup(self) -> None:
        """Email / phone / address / IP lookups (live checks streamed as rows)."""
        fn = {
            "email": lookups.lookup_email,
            "phone": lookups.lookup_phone,
            "address": lookups.lookup_address,
            "ip": lookups.lookup_ip,
        }[self.mode]

        def on_row(row: SiteRow) -> None:
            if self.cancelled or self.isInterruptionRequested():
                self.cancelled = True
                raise lookups.LookupCancelled()
            self.rows.append(row)
            self.site_done.emit(row)

        fn(
            self.username,
            timeout=self.timeout,
            proxy=self.proxy,
            on_row=on_row,
            is_cancelled=lambda: self.cancelled or self.isInterruptionRequested(),
        )

    def summary(self) -> dict:
        counts = {key: 0 for key in STATUS_KEYS}
        for row in self.rows:
            counts[row.status] = counts.get(row.status, 0) + 1
        return {
            "username": self.username,
            "mode": self.mode,
            "total_sites": self.planned,
            "base_sites": len(self.site_data) if self.mode == "username" else None,
            "scanned": len(self.rows),
            "counts": counts,
            "claimed": counts.get("claimed", 0),
            "elapsed": self.elapsed,
            "rows": list(self.rows),
        }


# ---------------------------------------------------------------------------
# Simple QThread helpers for network housekeeping
# ---------------------------------------------------------------------------
class UpdateSitesWorker(QThread):
    """Downloads a fresh site manifest from upstream GitHub."""

    updated = Signal(object)  # (site_data dict)
    failed = Signal(str)

    def run(self) -> None:
        try:
            data = fetch_latest_sites()
        except Exception as exc:
            self.failed.emit(str(exc) or type(exc).__name__)
            return
        self.updated.emit(data)


class ExclusionsWorker(QThread):
    """Fetches upstream's false-positive exclusion list in the background."""

    loaded = Signal(object)  # set[str]

    def run(self) -> None:
        try:
            exclusions = fetch_exclusions()
        except Exception:
            return
        if exclusions:
            self.loaded.emit(exclusions)


def normalize_username(raw: str) -> tuple[str, str | None]:
    """Validate/normalize the username typed by the user.

    Returns ``(username, error_message)``.
    """
    name = (raw or "").strip()
    if not name:
        return "", "Enter a username to hunt."
    if len(name) > 64:
        return "", "That username is too long (64 characters max)."
    if any(ch.isspace() for ch in name):
        return "", "Usernames cannot contain spaces."
    if any(ch in name for ch in "/\\?#"):
        return "", "Usernames cannot contain / \\ ? or #."
    return name, None


def row_rank(row) -> tuple:
    """Default sort: claimed first, then info, issues, available; alphabetical within."""
    order = {"claimed": 0, "info": 1, "unknown": 2, "waf": 3, "illegal": 4, "available": 5}
    return (order.get(row.status, 9), row.site.lower())
