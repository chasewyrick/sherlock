"""Live IMEI / TAC device lookup using an open TAC database.

The Type Allocation Code (first 8 digits of an IMEI) identifies the device
model.  ``imei_lookup`` downloads and caches the open-source TAC database from
GitHub (MoazEb/tac-database, ~277k TAC rows, regenerated from GSMA TAC data),
validates the IMEI check digit with the Luhn algorithm, and reports the
brand/model/specs plus official/manual-check links.  No private or simulated
data is used.

Only the TAC is needed to identify a model; the serial portion is masked in
outputs and no owner identity is available from an IMEI through public
keyless sources (carrier/GSMA blacklist checks require an authorised service).
"""
from __future__ import annotations

import csv
import io
import json
import re
import time
from datetime import datetime, timezone
from typing import Callable, Optional

import requests

from . import resources

USER_AGENT = "SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)"
ENDPOINTS: dict[str, str] = {
    "tac_csv": "https://raw.githubusercontent.com/MoazEb/tac-database/main/tac_full.csv",
    "tac_backup": "https://raw.githubusercontent.com/rotaryhack/simtel_random_imei/master/tacdb.csv",
    "imei_info": "https://www.imei.info/",
    "swappa": "https://swappa.com/imei/check",
}
DB_NAME = "tac_full.csv"
META_NAME = "tac_full.meta.json"
DB_TTL_SECONDS = 7 * 24 * 3600
MAX_DB_AGE_WARN = 60 * 24 * 3600

_tac_memory: dict[str, tuple[str, str]] | None = None
_tac_memory_key: tuple[str, float] | None = None


# ---------------------------------------------------------------------------
# IMEI validation
# ---------------------------------------------------------------------------
def luhn_check_digit(first14: str) -> str:
    """Return the check digit that makes ``first14 + digit`` Luhn-valid."""
    total = 0
    for i, ch in enumerate(first14):
        d = int(ch)
        # Positions counted from the right of the 15-digit number: the 14 digits
        # occupy indexes 1..14; indexes 1,3,5... get doubled.
        pos_from_right = 14 - i
        if pos_from_right % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return str((10 - (total % 10)) % 10)


def normalize_imei(raw: str) -> tuple[str, str, str]:
    """Return ``(digits, kind, error)`` where kind is imei14 / imei15 / imeisv."""
    text = (raw or "").strip()
    if not text:
        return "", "", "Enter an IMEI number (15 digits, printed on the box, SIM tray or dial *#06#)."
    cleaned = re.sub(r"[\s\-\.]", "", text)
    if not cleaned.isdigit():
        return "", "", "IMEI can only contain digits (spaces, hyphens and dots are ignored)."
    if len(cleaned) == 14:
        return cleaned, "imei14", ""
    if len(cleaned) == 15:
        return cleaned, "imei15", ""
    if len(cleaned) == 16:
        return cleaned, "imeisv", ""
    return "", "", f"An IMEI has 15 digits (you entered {len(cleaned)}). 14 digits (without the check digit) or 16-digit IMEISV are also accepted."


def imei_luhn_valid(digits: str) -> bool:
    if len(digits) != 15 or not digits.isdigit():
        return False
    return luhn_check_digit(digits[:14]) == digits[14]


def mask_imei(digits: str) -> str:
    if len(digits) < 8:
        return "•" * len(digits)
    return digits[:8] + "•" * max(0, len(digits) - 11) + digits[-3:]


# ---------------------------------------------------------------------------
# TAC database (download + cache)
# ---------------------------------------------------------------------------
def _db_paths():
    base = resources.data_dir()
    return base / DB_NAME, base / META_NAME


def _read_meta() -> dict:
    _, meta_path = _db_paths()
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_meta(meta: dict) -> None:
    _, meta_path = _db_paths()
    try:
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
    except OSError:
        pass


def parse_tac_csv(text: str) -> dict[str, tuple[str, str]]:
    """Parse a TAC CSV into ``{tac: (brand, specs)}``.

    Supports both the MoazEb ``Brand,TAC,SPECS`` format and the Osmocom
    ``tac,name,...`` format (with a leading comment line).
    """
    db: dict[str, tuple[str, str]] = {}
    lines = text.splitlines()
    if not lines:
        return db
    sample = "\n".join(lines[:3]).lower()
    if sample.startswith("osmocom") or (lines[0].startswith("#") or "tac,name" in sample):
        for line in lines:
            if not line or line.startswith("#") or line.lower().startswith("tac,"):
                continue
            try:
                row = next(csv.reader([line]))
            except Exception:
                continue
            if len(row) >= 3 and re.fullmatch(r"\d{6,8}", row[0].strip()):
                tac = row[0].strip()[:8].ljust(8, "0") if len(row[0].strip()) == 6 else row[0].strip()[:8]
                db.setdefault(tac, (row[1].strip(), row[2].strip()))
        return db
    reader = csv.reader(io.StringIO(text))
    header = next(reader, None)
    if not header:
        return db
    h = [c.strip().lower() for c in header]
    try:
        i_brand = h.index("brand")
        i_tac = h.index("tac")
    except ValueError:
        # Unknown header: assume Brand,TAC,SPECS positions.
        i_brand, i_tac, i_specs = 0, 1, 2
    else:
        i_specs = h.index("specs") if "specs" in h else (2 if len(h) > 2 else -1)
    for row in reader:
        if len(row) <= max(i_brand, i_tac):
            continue
        tac = row[i_tac].strip()
        if not re.fullmatch(r"\d{6,8}", tac):
            continue
        tac8 = tac.zfill(8)[:8]
        brand = row[i_brand].strip()
        specs = row[i_specs].strip() if 0 <= i_specs < len(row) else ""
        if tac8 and (tac8 not in db):
            db[tac8] = (brand, specs)
    return db


def _download_db(timeout: float, proxy: Optional[str], meta: dict) -> str:
    proxies = {"http": proxy, "https": proxy} if proxy else None
    errors = []
    for key in ("tac_csv", "tac_backup"):
        try:
            r = requests.get(ENDPOINTS[key], headers={"User-Agent": USER_AGENT}, timeout=timeout, proxies=proxies)
            r.raise_for_status()
            text = r.text
            if len(text) < 5000:
                errors.append(f"{key}: short response")
                continue
            # Quick sanity parse before committing.
            if "tac" not in text[:400].lower() and "osmocom" not in text[:400].lower():
                errors.append(f"{key}: unexpected format")
                continue
            path, _ = _db_paths()
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
            meta.update({
                "fetched_at": time.time(), "source": ENDPOINTS[key],
                "bytes": len(r.content), "url": ENDPOINTS[key],
            })
            _write_meta(meta)
            return text
        except Exception as exc:
            errors.append(f"{key}: {type(exc).__name__}")
    raise RuntimeError("; ".join(errors) or "download failed")


def load_tac_db(timeout: float = 45, proxy: Optional[str] = None,
                is_cancelled: Optional[Callable[[], bool]] = None) -> tuple[dict[str, tuple[str, str]], dict]:
    """Return ``({tac: (brand, specs)}, meta)``, refreshing the cache every 7 days."""
    global _tac_memory, _tac_memory_key
    path, _ = _db_paths()
    meta = _read_meta()
    now = time.time()
    fresh = path.exists() and (now - float(meta.get("fetched_at") or 0)) < DB_TTL_SECONDS
    text: Optional[str] = None
    if path.exists() and fresh:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            text = None
    if text is None:
        if is_cancelled and is_cancelled():
            raise RuntimeError("cancelled")
        try:
            text = _download_db(timeout, proxy, meta)
            meta = _read_meta()
        except Exception as exc:
            if path.exists():
                # Use the stale cache rather than failing, and flag it in meta.
                try:
                    text = path.read_text(encoding="utf-8")
                    meta["stale"] = True
                    meta["error"] = str(exc)
                except OSError:
                    text = None
            if text is None:
                raise RuntimeError(f"Could not download the TAC database: {exc}")
    key = (meta.get("source") or "", float(meta.get("fetched_at") or 0))
    if _tac_memory is None or _tac_memory_key != key:
        db = parse_tac_csv(text)
        if not db:
            raise RuntimeError("TAC database was empty or unreadable")
        _tac_memory = db
        _tac_memory_key = key
    meta.setdefault("count", len(_tac_memory))
    return _tac_memory, meta


def tac_info(tac: str, timeout: float = 45, proxy: Optional[str] = None,
             is_cancelled: Optional[Callable[[], bool]] = None) -> tuple[Optional[tuple[str, str]], dict]:
    db, meta = load_tac_db(timeout=timeout, proxy=proxy, is_cancelled=is_cancelled)
    return db.get(tac), meta


# ---------------------------------------------------------------------------
# Public lookup
# ---------------------------------------------------------------------------
def _fmt_db_age(meta: dict) -> str:
    ts = meta.get("fetched_at")
    if not ts:
        return "date unknown"
    try:
        when = datetime.fromtimestamp(float(ts), tz=timezone.utc)
        age_days = (datetime.now(timezone.utc) - when).days
        return when.strftime("%Y-%m-%d") + (f" ({age_days}d ago)" if age_days > 0 else " (today)")
    except (ValueError, OSError, OverflowError):
        return "date unknown"


def lookup_imei(raw: str, timeout: float = 40, proxy: Optional[str] = None,
                on_row: Optional[Callable[[object], None]] = None,
                is_cancelled: Optional[Callable[[], bool]] = None) -> list:
    """Run a live IMEI → device lookup and return result rows."""
    from .engine import SiteRow
    rows: list = []

    def emit(row):
        rows.append(row)
        if on_row:
            on_row(row)

    def cancelled() -> bool:
        return bool(is_cancelled and is_cancelled())

    digits, kind, error = normalize_imei(raw)
    if error:
        emit(SiteRow(site="IMEI validity", status="unknown", label="Invalid", url_main="https://www.imei.info/",
                     context=error))
        return rows

    tac = digits[:8]
    serial = digits[8:14]
    check = digits[14] if len(digits) >= 15 else ""
    luhn_ok = imei_luhn_valid(digits) if kind == "imei15" else None
    expected = luhn_check_digit(digits[:14])

    if kind == "imei15":
        if luhn_ok:
            emit(SiteRow(site="IMEI validity", status="claimed", label="Valid", url_main="https://www.imei.info/",
                         context=f"15-digit IMEI passes the Luhn check digit (expected {expected}, got {check}). TAC {tac} · serial {serial[:2]}•••• · check digit {check}."))
        else:
            emit(SiteRow(site="IMEI validity", status="unknown", label="Invalid",
                         context=f"Check digit fails: the 15th digit should be {expected} for this IMEI (you entered {check}). Double-check the number printed on the device/box.", url_main="https://www.imei.info/"))
    elif kind == "imei14":
        emit(SiteRow(site="IMEI validity", status="info", label="Missing check digit",
                     context=f"14 digits supplied — the valid 15th check digit would be {expected}. TAC {tac} · serial {serial[:2]}••••."))
    else:
        emit(SiteRow(site="IMEI validity", status="info", label="IMEISV format",
                     context=f"16-digit IMEISV: TAC {tac} · serial {serial[:2]}•••• · software version {digits[14:16]} (IMEISV has no check digit)."))

    t0 = time.monotonic()
    try:
        info, meta = tac_info(tac, timeout=min(60.0, float(timeout) + 20.0), proxy=proxy, is_cancelled=is_cancelled)
        load_error = ""
    except Exception as exc:
        info, meta, load_error = None, {}, str(exc)
    if cancelled():
        return rows

    if info:
        brand, specs = info
        desc = " ".join(p for p in (brand, specs) if p).strip()
        q = re.sub(r"\s+", "+", desc or tac)[:120]
        emit(SiteRow(site="Device model", status="claimed", label="Found",
                     url=f"https://www.google.com/search?q={q}+specs", url_main="https://www.gsmarena.com/",
                     query_time=time.monotonic() - t0,
                     context=f"{desc or 'Device model listed'} · TAC {tac} · brand {brand or 'unknown'} · open TAC database (GitHub MoazEb/tac-database)"))
        emit(SiteRow(site="Device specs & phone details", status="info", label="Search link",
                     url=f"https://www.google.com/search?q={q}+gsmarena+specifications", url_main="https://www.gsmarena.com/",
                     context=f"Search specifications, release date, bands and photos for {desc or 'this TAC'}. Use the GSMArena link or Google search."))
    elif load_error:
        emit(SiteRow(site="Device model", status="unknown", label="Unavailable",
                     context=f"TAC database unavailable: {load_error}"))
    else:
        emit(SiteRow(site="Device model", status="available", label="Not listed",
                     context=f"TAC {tac} is not in the open TAC database. The device may be newer, regional or use an unallocated TAC. Try the manual check links below."))

    emit(SiteRow(site="TAC breakdown", status="info", label="Info",
                 context=f"TAC {tac} (first 8 digits = Type Allocation Code / brand+model) · serial {serial[:2]}•••• (6 digits, masked) · {'check digit ' + check if check else 'no check digit'} · full IMEI {mask_imei(digits)}. IMEIs do not reveal the owner's name or phone number."))
    emit(SiteRow(site="Manual IMEI check", status="info", label="Check link",
                 url=f"{ENDPOINTS['imei_info']}?imei={digits[:15]}", url_main="https://www.imei.info/",
                 context="Open imei.info for carrier/blacklist/status checks and model confirmation (third-party service; some checks require its own account)."))
    emit(SiteRow(site="Carrier & blacklist status", status="info", label="Manual check",
                 url=ENDPOINTS["swappa"], url_main="https://swappa.com/",
                 context="Carrier blacklist / activation-lock status is not available from public keyless APIs. Check with the carrier, Swappa's IMEI checker, Apple/Google activation-lock pages, or a GSMA-authorised service before buying a used phone."))
    if meta:
        src = str(meta.get("source") or "open TAC database")
        emit(SiteRow(site="TAC database source", status="info", label="Live DB",
                     url=src if src.startswith("http") else "https://github.com/MoazEb/tac-database",
                     url_main="https://github.com/MoazEb/tac-database",
                     context=f"{meta.get('count', 0):,} TAC records · last downloaded {_fmt_db_age(meta)} · source: {src}" +
                             (" · using older local cache because the refresh failed" if meta.get("stale") else "")))
    return rows
