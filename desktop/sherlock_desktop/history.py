"""Tiny JSON-backed search history for the desktop app."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from . import resources

MAX_ENTRIES = 14


def _load_raw() -> list[dict]:
    path = resources.history_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    entries = []
    for item in data:
        if isinstance(item, dict) and isinstance(item.get("username"), str) and item["username"]:
            kind = str(item.get("type") or "username")
            if kind not in ("username", "email", "phone", "address", "ip"):
                kind = "username"
            entries.append({
                "username": item["username"],
                "type": kind,
                "claimed": int(item.get("claimed", 0) or 0),
                "total": int(item.get("total", 0) or 0),
                "elapsed": float(item.get("elapsed", 0) or 0),
                "when": str(item.get("when", "")),
                "cancelled": bool(item.get("cancelled", False)),
            })
    return entries[:MAX_ENTRIES]


def load_history() -> list[dict]:
    return _load_raw()


def add_entry(username: str, claimed: int, total: int, elapsed: float, cancelled: bool = False,
              mode: str = "username") -> list[dict]:
    entries = [e for e in _load_raw() if not (e["username"].lower() == username.lower() and e.get("type", "username") == mode)]
    entries.insert(0, {
        "username": username,
        "type": mode,
        "claimed": int(claimed),
        "total": int(total),
        "elapsed": round(float(elapsed), 2),
        "when": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "cancelled": bool(cancelled),
    })
    entries = entries[:MAX_ENTRIES]
    try:
        resources.history_path().write_text(json.dumps(entries, indent=2), encoding="utf-8")
    except OSError:
        pass
    return entries


def clear_history() -> None:
    try:
        resources.history_path().unlink(missing_ok=True)
    except OSError:
        pass


def when_utc(entry: dict) -> datetime | None:
    raw = entry.get("when", "")
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def relative_time(entry: dict, now: datetime | None = None) -> str:
    dt = when_utc(entry)
    if dt is None:
        return ""
    now = now or datetime.now(timezone.utc)
    seconds = max(0, int((now - dt).total_seconds()))
    if seconds < 45:
        return "just now"
    if seconds < 3600:
        return f"{max(1, seconds // 60)} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    if seconds < 7 * 86400:
        return f"{seconds // 86400} d ago"
    return dt.astimezone().strftime("%b %d")
