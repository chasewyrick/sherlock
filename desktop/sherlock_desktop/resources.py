"""Paths and app-level constants for Sherlock Desktop."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Sherlock"
APP_DISPLAY = "SHERLOCK"
ORG_NAME = "chasewyrick"
VERSION = "1.0.0"

SITE_DATA_URL = (
    "https://raw.githubusercontent.com/sherlock-project/sherlock/"
    "master/sherlock_project/resources/data.json"
)
EXCLUSIONS_URL = (
    "https://raw.githubusercontent.com/sherlock-project/sherlock/"
    "refs/heads/exclusions/false_positive_exclusions.txt"
)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """Directory that holds bundled resources (PyInstaller ``_MEIPASS`` when frozen)."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parents[2]  # repo root


def asset(name: str) -> Path:
    return bundle_dir() / "desktop" / "assets" / name


def bundled_sites_path() -> Path:
    return bundle_dir() / "sherlock_project" / "resources" / "data.json"


def data_dir() -> Path:
    """Writable per-user folder (history, updated site lists)."""
    override = os.environ.get("SHERLOCK_HOME")
    if override:
        base = Path(override).expanduser()
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming")) / "Sherlock"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support" / "Sherlock"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / "sherlock"
    base.mkdir(parents=True, exist_ok=True)
    return base


def user_sites_path() -> Path:
    return data_dir() / "data.json"


def history_path() -> Path:
    return data_dir() / "history.json"
