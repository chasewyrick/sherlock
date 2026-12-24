"""Live North Carolina public-safety record lookups.

Two official, keyless sources are used:

* **NC SBI Sex Offender Registry** (``sexoffender.ncsbi.gov``) — nearby-offender
  pins around a geocoded address (radius 1/3/5 miles), name search, and full
  detail pages (photo, physical description, registration status and convictions
  with statute, description, court county, offense/conviction dates and sentence).
* **NC DAC Offender Public Information** (``webapps.doc.state.nc.us/opi``) —
  offender search by name with incarceration summary and complete sentence
  history (docket number, offense, date, felony/misdemeanor, class, county,
  conviction date).

Everything is fetched live; nothing is cached or simulated.  Helper parsers are
pure functions so the offline self-test can exercise them with fixture HTML.
"""
from __future__ import annotations

import math
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Optional
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
ENDPOINTS: dict[str, str] = {
    "registry": "https://sexoffender.ncsbi.gov",
    "geocode": "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer",
    "dac": "https://webapps.doc.state.nc.us/opi",
    "ecourts": "https://portal-nc.tylertech.cloud/Portal/",
}

RADII = (1, 3, 5)
_STREET_WORDS = (
    "st", "street", "ave", "avenue", "rd", "road", "dr", "drive", "ln", "lane", "blvd",
    "way", "ct", "court", "pkwy", "hwy", "cir", "circle", "pl", "place", "ter", "trail",
    "trl", "loop", "run", "pass", "highway", "parkway",
)
_STATE_NAMES = {
    "al", "ak", "az", "ar", "ca", "co", "ct", "de", "fl", "ga", "hi", "id", "il", "in", "ia",
    "ks", "ky", "la", "me", "md", "ma", "mi", "mn", "ms", "mo", "mt", "ne", "nv", "nh", "nj",
    "nm", "ny", "nc", "nd", "oh", "ok", "or", "pa", "ri", "sc", "sd", "tn", "tx", "ut", "vt",
    "va", "wa", "wv", "wi", "wy", "dc",
}
_RACE = {"B": "Black", "W": "White", "A": "Asian", "I": "Native American", "U": "Unknown", "": ""}
_SEX = {"M": "Male", "F": "Female", "": ""}
_COORDS_RE = re.compile(r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")


class OffenderLookupError(Exception):
    """A user-presentable error from a public-safety source."""


# ---------------------------------------------------------------------------
# Records
# ---------------------------------------------------------------------------
@dataclass
class Offense:
    offense: str = ""
    statute: str = ""
    description: str = ""
    offense_date: str = ""
    conviction_date: str = ""
    county: str = ""
    release_date: str = ""
    probation: str = ""
    confinement: str = ""
    victim_age: str = ""
    offender_age: str = ""
    docket: str = ""
    offense_type: str = ""
    class_code: str = ""
    sentence_number: str = ""
    commitment_type: str = ""
    years: str = ""

    def summary(self) -> str:
        parts = [self.description or self.offense]
        if self.statute:
            parts.append(f"NCGS {self.statute}")
        if self.offense_date:
            parts.append(f"offense {self.offense_date}")
        if self.conviction_date:
            parts.append(f"convicted {self.conviction_date}")
        if self.county:
            parts.append(self.county)
        if self.years:
            parts.append(self.years)
        return " · ".join(p for p in parts if p)


@dataclass
class OffenderRecord:
    source: str = "NC SBI Registry"
    srn: str = ""
    name: str = ""
    age: str = ""
    birth_date: str = ""
    sex: str = ""
    race: str = ""
    height: str = ""
    weight: str = ""
    hair: str = ""
    eyes: str = ""
    address: str = ""
    city: str = ""
    state: str = "NC"
    zip: str = ""
    county: str = ""
    lat: Optional[float] = None
    lon: Optional[float] = None
    distance_miles: Optional[float] = None
    predator: bool = False
    registration_status: str = ""
    registration_type: str = ""
    registration_date: str = ""
    last_verified: str = ""
    sheriff: str = ""
    min_period: str = ""
    aliases: str = ""
    marks: str = ""
    violations: str = ""
    offenses: list[Offense] = field(default_factory=list)
    photo_url: str = ""
    detail_url: str = ""
    notes: str = ""
    # NC DAC extra fields
    offender_id: str = ""
    inmate_status: str = ""
    supervision_status: str = ""
    ethnicity: str = ""
    incarceration: dict = field(default_factory=dict)
    sentence_records: list[dict] = field(default_factory=list)

    @property
    def full_address(self) -> str:
        bits = [self.address.strip(), ", ".join(p for p in (self.city, self.state) if p),
                self.zip]
        text = " ".join(b for b in (self.address.strip(), f"{self.city}, {self.state} {self.zip}".strip(", ")) if b.strip(", "))
        return re.sub(r"\s+", " ", text).strip(" ,")

    def charges_text(self) -> str:
        if not self.offenses:
            return "No conviction information published on this record." if self.source.startswith("NC SBI") else "No offense records published."
        return "\n".join(f"• {o.summary()}" for o in self.offenses[:8])

    def map_url(self) -> str:
        if self.lat is not None and self.lon is not None:
            return f"https://www.google.com/maps/search/?api=1&query={self.lat:.5f},{self.lon:.5f}"
        return "https://www.google.com/maps/search/?api=1&query=" + quote(self.full_address)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _clamp(timeout, lo: float = 6.0, hi: float = 20.0) -> float:
    try:
        return min(hi, max(lo, float(timeout)))
    except (TypeError, ValueError):
        return 12.0


def _proxies(proxy: Optional[str]):
    return {"http": proxy, "https": proxy} if proxy else None


def _clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _short_error(exc: Exception) -> str:
    if isinstance(exc, requests.exceptions.Timeout):
        return "Timeout"
    if isinstance(exc, requests.exceptions.ConnectionError):
        return "Connection error"
    return f"{type(exc).__name__}: {str(exc)[:100]}"


def _headers(json_ok: bool = False) -> dict:
    h = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
    if json_ok:
        h["Accept"] = "application/json, text/plain, */*"
    return h


def _open_session(timeout: float, proxy: Optional[str]) -> requests.Session:
    s = requests.Session()
    s.headers.update(_headers())
    s.proxies = _proxies(proxy) or {}
    return s


def hidden_fields(html: str) -> dict:
    """ASP.NET hidden inputs (__VIEWSTATE, __EVENTVALIDATION, ...)."""
    from html import unescape
    return {
        m.group(1): unescape(m.group(2))
        for m in re.finditer(r'<input[^>]+name="(__[A-Z]+)"[^>]*value="([^"]*)"', html or "")
    }


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 3958.7613
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _calc_age(birth: str) -> str:
    m = re.search(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", birth or "")
    if not m:
        return ""
    try:
        month, day, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
        born = datetime(year, month, day)
        now = datetime.now()
        age = now.year - born.year - ((now.month, now.day) < (born.month, born.day))
        return str(age) if 0 <= age <= 120 else ""
    except ValueError:
        return ""


def classify_query(raw: str) -> str:
    """Return ``nearby`` (address / city / ZIP / coordinates) or ``name``."""
    text = _clean(raw)
    if not text:
        return "nearby"
    if _COORDS_RE.match(text):
        return "nearby"
    if re.fullmatch(r"\d{5}(?:-\d{4})?", text):
        return "nearby"
    if re.search(r"\d", text.split(",")[0]):
        return "nearby"
    words = [w.strip(".,").lower() for w in text.split()]
    if any(w in _STREET_WORDS for w in words[1:]):
        return "nearby"
    if "," in text:
        left, right = [p.strip() for p in text.split(",", 1)]
        right_words = [w.strip(".").lower() for w in right.split()]
        if any(w in _STATE_NAMES for w in right_words) or any(w in ("north", "south", "carolina", "virginia", "georgia", "tennessee") for w in right_words):
            return "nearby"
        # "Last, First" is a common way to enter a name.
        if left and right and len(right.split()) <= 2:
            return "name"
    return "name"


def parse_name(raw: str) -> tuple[str, str]:
    """Return ``(first, last)`` from 'First Last', 'Last, First' or 'Last'."""
    text = _clean(raw)
    if "," in text:
        last, first = [p.strip() for p in text.split(",", 1)]
    else:
        parts = text.split()
        if len(parts) == 1:
            first, last = "", parts[0]
        else:
            first, last = parts[0], parts[-1]
    return first.strip(".,"), last.strip(".,")


# ---------------------------------------------------------------------------
# Geocoding (ArcGIS World Geocoder — live, keyless)
# ---------------------------------------------------------------------------
def geocode(raw: str, timeout: float = 12, proxy: Optional[str] = None) -> dict:
    """Geocode an address / city / ZIP / coordinates. Raises OffenderLookupError."""
    text = _clean(raw)
    m = _COORDS_RE.match(text)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise OffenderLookupError("Coordinates must be latitude, longitude within range.")
        return {"address": f"{lat:.5f}, {lon:.5f}", "lat": lat, "lon": lon, "score": 100.0,
                "city": "", "state": "", "zip": "", "county": ""}
    if not text:
        raise OffenderLookupError("Enter an address, city, ZIP code or 'lat, lon'.")
    try:
        r = requests.get(
            f"{ENDPOINTS['geocode']}/findAddressCandidates",
            params={"SingleLine": text, "f": "json", "outFields": "Match_addr,Addr_type,City,RegionAbbr,Postal,CountryCode",
                    "maxLocations": 3, "countryCode": "USA"},
            headers=_headers(json_ok=True), timeout=_clamp(timeout), proxies=_proxies(proxy),
        )
        r.raise_for_status()
        data = r.json()
    except Exception as exc:
        raise OffenderLookupError(f"Geocoding failed: {_short_error(exc)}")
    candidates = data.get("candidates") or []
    if not candidates:
        raise OffenderLookupError(f"Could not locate “{text}”. Try a full street address, city and state, or ZIP code.")
    c = candidates[0]
    loc = c.get("location") or {}
    attrs = c.get("attributes") or {}
    lat, lon = loc.get("y"), loc.get("x")
    if lat is None or lon is None:
        raise OffenderLookupError("Geocoder returned no coordinates for that location.")
    return {
        "address": str(c.get("address") or attrs.get("Match_addr") or text),
        "lat": float(lat), "lon": float(lon), "score": float(c.get("score") or 0),
        "city": str(attrs.get("City") or ""), "state": str(attrs.get("RegionAbbr") or ""),
        "zip": str(attrs.get("Postal") or ""), "county": "",
    }


# ---------------------------------------------------------------------------
# NC SBI registry
# ---------------------------------------------------------------------------
def _registry_session(timeout: float, proxy: Optional[str]) -> tuple[requests.Session, dict]:
    """Open the registry and accept its acceptable-use policy (required cookie)."""
    s = _open_session(timeout, proxy)
    base = ENDPOINTS["registry"]
    r = s.get(f"{base}/", timeout=timeout)
    r.raise_for_status()
    fields = hidden_fields(r.text)
    fields["agree"] = "Agree"
    r2 = s.post(f"{base}/", data=fields, timeout=timeout, allow_redirects=True)
    r2.raise_for_status()
    if "search.aspx" not in r2.url.lower():
        # Retry using the form action on the landing page if the redirect differs.
        if "At least one" not in r2.text and "results.aspx" not in r2.url.lower():
            raise OffenderLookupError("The NC registry did not accept the session (its site may be temporarily unavailable).")
    return s, hidden_fields(r2.text) if hidden_fields(r2.text) else hidden_fields(r.text)


def parse_locate_js(text: str) -> tuple[str, list[dict]]:
    """Parse the JS returned by ``locateoffenders.aspx`` into a message + pin dicts."""
    msg_m = re.search(r"innerText\s*=\s*'([^']*)'", text or "")
    message = _clean(msg_m.group(1)) if msg_m else ""
    pins: list[dict] = []
    pat = re.compile(
        r"createMarker\(new Microsoft\.Maps\.Location\(\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*\),\s*"
        r"'([^']*)',\s*'([^']*)',\s*'([^']*)',\s*'([^']*)',\s*'([^']*)',\s*'([^']*)',\s*'([^']*)'\s*\)"
    )
    for m in pat.finditer(text or ""):
        try:
            lat, lon = float(m.group(1)), float(m.group(2))
        except ValueError:
            continue
        pins.append({
            "lat": lat, "lon": lon, "type": m.group(3), "srn": m.group(4).strip(),
            "name": _clean(m.group(5)), "address": _clean(m.group(6)),
            "city": _clean(m.group(7)), "state": _clean(m.group(8)), "zip": _clean(m.group(9)),
        })
    return message, pins


def nearby_pins(lat: float, lon: float, radius: int = 3, timeout: float = 14,
                proxy: Optional[str] = None) -> tuple[str, list[OffenderRecord]]:
    """Live radius query against the NC SBI registry map endpoint."""
    radius = int(radius) if int(radius) in RADII else 3
    base = ENDPOINTS["registry"]
    t = _clamp(timeout)
    try:
        s, _ = _registry_session(t, proxy)
        r = s.get(f"{base}/locateoffenders.aspx",
                  params={"centerlat": f"{lat:.6f}", "centerlon": f"{lon:.6f}", "radius": str(radius)},
                  timeout=t)
        r.raise_for_status()
        message, pins = parse_locate_js(r.text)
    except OffenderLookupError:
        raise
    except Exception as exc:
        raise OffenderLookupError(f"NC registry lookup failed: {_short_error(exc)}")
    records: list[OffenderRecord] = []
    seen: set[str] = set()
    for p in pins:
        if p["srn"] in seen:
            continue
        seen.add(p["srn"])
        rec = OffenderRecord(
            srn=p["srn"], name=p["name"], address=p["address"], city=p["city"],
            state=p["state"] or "NC", zip=p["zip"], lat=p["lat"], lon=p["lon"],
            distance_miles=haversine_miles(lat, lon, p["lat"], p["lon"]),
            predator=(p.get("type") == "pred"),
            detail_url=f"{base}/details.aspx?SRN={quote(p['srn'])}",
            photo_url=f"{base}/photo.aspx?srn={quote(p['srn'])}",
        )
        records.append(rec)
    records.sort(key=lambda rec: rec.distance_miles if rec.distance_miles is not None else 9999)
    if not message:
        message = f"{len(records)} registered offender{'s' if len(records) != 1 else ''} within {radius} mile{'s' if radius != 1 else ''}" if records else f"No registered offenders returned within {radius} mile{'s' if radius != 1 else ''}."
    return message, records


def parse_registry_results(html: str) -> list[dict]:
    """Rows from the registry ``results.aspx`` table."""
    soup = BeautifulSoup(html or "", "lxml")
    rows: list[dict] = []
    for tr in soup.find_all("tr"):
        link = tr.find("a", href=re.compile(r"details\.aspx\?SRN=", re.I))
        if not link:
            continue
        m = re.search(r"SRN=([A-Za-z0-9]+)", link.get("href", ""))
        if not m:
            continue
        cells = [_clean(td.get_text(" ", strip=True)) for td in tr.find_all("td")]
        # First cell is often the photo link, name follows; fall back to link text.
        texts = [c for c in cells if c]
        name = _clean(link.get_text(" ", strip=True))
        if not name or name.lower() in ("photo", "view"):
            name = next((c for c in texts if "," in c and re.search(r"[A-Za-z]", c)), texts[0] if texts else "")
        others = [c for c in texts if c != name]
        rows.append({"srn": m.group(1), "name": name, "cells": others})
    return rows


def search_registry_names(first: str, last: str, limit: int = 12, timeout: float = 14,
                          proxy: Optional[str] = None) -> tuple[int, list[OffenderRecord]]:
    """Search the registry by name and return the first ``limit`` detailed records."""
    base = ENDPOINTS["registry"]
    t = _clamp(timeout)
    try:
        s, fields = _registry_session(t, proxy)
        data = {**fields}
        for k in ("rs_street", "rs_city", "rs_zip", "lname", "fname", "inclaliasnames", "incaroffenders",
                  "age", "zip", "city", "county", "status", "rs_Srn", "LatBox", "LonBox"):
            data.setdefault(k, "")
        data.update({"lname": last.upper(), "fname": first.upper(), "inclaliasnames": "on",
                     "incaroffenders": "on", "searchbutton1": "Search the Registry"})
        r = s.post(f"{base}/search.aspx", data=data, timeout=t)
        r.raise_for_status()
        html = r.text
        total_m = re.search(r"([\d,]+)\s*matches", html, re.I)
        total = int(total_m.group(1).replace(",", "")) if total_m else 0
        rows = parse_registry_results(html)
        rows = rows[:max(0, int(limit))]
        with ThreadPoolExecutor(max_workers=min(6, max(1, len(rows))), thread_name_prefix="sbi-detail") as ex:
            futs = {ex.submit(_detail_worker, s, row["srn"], row["name"], t, proxy): row for row in rows}
            by_srn: dict[str, OffenderRecord] = {}
            for fut in as_completed(futs):
                row = futs[fut]
                try:
                    rec = fut.result()
                except Exception:
                    rec = None
                if rec is None:
                    rec = OffenderRecord(srn=row["srn"], name=row["name"],
                                         detail_url=f"{base}/details.aspx?SRN={quote(row['srn'])}",
                                         photo_url=f"{base}/photo.aspx?srn={quote(row['srn'])}")
                by_srn[row["srn"]] = rec
        ordered = [by_srn[row["srn"]] for row in rows if row["srn"] in by_srn]
        return total, ordered
    except OffenderLookupError:
        raise
    except Exception as exc:
        raise OffenderLookupError(f"NC registry search failed: {_short_error(exc)}")


def _detail_worker(session: Optional[requests.Session], srn: str, name: str, timeout: float,
                   proxy: Optional[str]) -> Optional[OffenderRecord]:
    base = ENDPOINTS["registry"]
    url = f"{base}/details.aspx?SRN={quote(srn)}"
    try:
        if session is not None:
            r = session.get(url, timeout=timeout)
        else:
            r = requests.get(url, headers=_headers(), timeout=timeout, proxies=_proxies(proxy))
        r.raise_for_status()
    except Exception:
        if session is not None:
            try:
                r = requests.get(url, headers=_headers(), timeout=timeout, proxies=_proxies(proxy))
                r.raise_for_status()
            except Exception:
                return None
        else:
            return None
    rec = parse_registry_detail(r.text, url=url, srn=srn, name=name)
    return rec


def fetch_registry_detail(srn: str, name: str = "", timeout: float = 12,
                          proxy: Optional[str] = None) -> Optional[OffenderRecord]:
    """Fetch one registry detail page live (photo URL included)."""
    return _detail_worker(None, srn, name, _clamp(timeout), proxy)


def parse_registry_detail(html: str, url: str = "", srn: str = "", name: str = "") -> OffenderRecord:
    """Parse an SBI offender detail page into an :class:`OffenderRecord`."""
    base = ENDPOINTS["registry"]
    soup = BeautifulSoup(html or "", "lxml")
    rec = OffenderRecord(srn=srn, name=name, detail_url=url or (f"{base}/details.aspx?SRN={srn}" if srn else ""))
    if not srn:
        srn_el = soup.find(id="srn")
        if srn_el:
            rec.srn = _clean(srn_el.get_text(" ", strip=True))
    rec.photo_url = f"{base}/photo.aspx?srn={quote(rec.srn)}" if rec.srn else ""
    name_el = soup.find(id="name")
    if name_el:
        rec.name = _clean(name_el.get_text(" ", strip=True))
    addr_el = soup.find(id="address")
    if addr_el:
        addr = _clean(addr_el.get_text(" ", strip=True))
        m = re.match(r"^(.*?)\s+([A-Za-z .'-]+),\s*([A-Za-z]{2})\s+(\d{5}(?:-\d{4})?)?$", addr)
        if m:
            rec.address = _clean(m.group(1))
            rec.city = _clean(m.group(2))
            rec.state = m.group(3).upper()
            rec.zip = m.group(4) or ""
        else:
            rec.address = addr

    def by_id(el_id: str) -> str:
        el = soup.find(id=el_id)
        return _clean(el.get_text(" ", strip=True)) if el else ""

    rec.sex = _SEX.get(by_id("sex").upper()[:1], by_id("sex"))
    race_raw = by_id("race").upper()
    rec.race = _RACE.get(race_raw[:1], race_raw)
    rec.height = by_id("height")
    rec.weight = by_id("weight")
    rec.hair = by_id("hair")
    rec.eyes = by_id("eyes")
    rec.birth_date = by_id("birthdate")
    rec.age = _calc_age(rec.birth_date)
    rec.registration_type = by_id("photoReg_status")
    rec.sheriff = by_id("regAuth")
    rec.min_period = by_id("minimumRegistrationPeriod")
    rec.aliases = by_id("alias")
    rec.marks = by_id("NCICScarMarkTattoo")
    rec.last_verified = by_id("add_var")
    rec.registration_status = by_id("reg_status")
    rec.registration_date = by_id("addressdate")
    rec.violations = by_id("violations")

    # Conviction grid: each inner table is one offense.
    grid = soup.find(id="conviction_grid")
    if grid:
        for tbl in grid.find_all("table"):
            if tbl is grid:
                continue
            rows = tbl.find_all("tr", recursive=False) or tbl.find_all("tr")
            if not rows:
                continue
            first = rows[0]
            if "offense" not in " ".join(first.get("class") or []).lower() and not first.find("td", colspan=True):
                continue
            if tbl.find("table") is not None:
                continue
            off = Offense()
            title = _clean(first.get_text(" ", strip=True))
            if title:
                off.offense = title
            for tr in rows[1:]:
                cells = tr.find_all("td")
                label = ""
                for td in cells:
                    txt = _clean(td.get_text(" ", strip=True))
                    classes = td.get("class") or []
                    if "convictheader" in classes or (txt.endswith(":") and txt):
                        label = txt.rstrip(":").strip().lower()
                        continue
                    if not label or not txt:
                        continue
                    key = label
                    if key == "offense date":
                        off.offense_date = txt
                    elif key == "county - state":
                        off.county = txt
                    elif key == "conviction date":
                        off.conviction_date = txt
                    elif key == "release date":
                        off.release_date = txt
                    elif key == "probation":
                        off.probation = txt
                    elif key == "confinement":
                        off.confinement = txt
                    elif key == "statute":
                        off.statute = txt
                    elif key == "description":
                        off.description = txt
                    elif key == "victim's age":
                        off.victim_age = txt
                    elif key == "offender's age":
                        off.offender_age = txt
            if off.description or off.statute or off.offense_date:
                rec.offenses.append(off)
    # Fallback when the grid exists but is structured differently.
    if not rec.offenses and grid:
        text = _clean(grid.get_text(" ", strip=True))
        if text:
            rec.offenses.append(Offense(description=text[:480]))
    return rec


def fetch_registry_photo(srn: str, timeout: float = 10, proxy: Optional[str] = None) -> Optional[bytes]:
    """Return photo bytes for an SRN (the registry serves a silhouette when none exists)."""
    if not srn:
        return None
    url = f"{ENDPOINTS['registry']}/photo.aspx?srn={quote(srn)}"
    try:
        r = requests.get(url, headers={**_headers(), "Accept": "image/*,*/*"}, timeout=_clamp(timeout, 4, 15),
                         proxies=_proxies(proxy))
        if r.status_code == 200 and r.content[:3] in (b"\xff\xd8\xff", b"\x89PN") and len(r.content) > 500:
            return r.content
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# NC DAC — criminal records, sentences, incarceration
# ---------------------------------------------------------------------------
def parse_dac_results(html: str) -> tuple[int, list[dict]]:
    """Parse NC DAC search results. Returns ``(total, rows)``."""
    soup = BeautifulSoup(html or "", "lxml")
    total = 0
    m = re.search(r"([\d,]+)\s+offenders? found", soup.get_text(" ", strip=True), re.I)
    if m:
        total = int(m.group(1).replace(",", ""))
    rows: list[dict] = []
    for tr in soup.find_all("tr"):
        link = tr.find("a", href=re.compile(r"viewoffender\.do\?method=view", re.I))
        if not link:
            continue
        href = link.get("href", "")
        cells = [_clean(td.get_text(" ", strip=True)) for td in tr.find_all("td")]
        texts = [c for c in cells if c]
        off_id = ""
        mm = re.search(r"offenderID=(\d+)", href)
        if mm:
            off_id = mm.group(1)
        if not off_id:
            for c in texts:
                if re.fullmatch(r"\d{5,8}", c):
                    off_id = c
                    break
        if not off_id:
            continue
        # Layout: number, last, suffix, first, middle, gender, race, birth date, age.
        # Some rows merge cells; pull tokens with a light regex fallback.
        row = {"offender_id": off_id, "href": href, "cells": texts}
        if len(texts) >= 8:
            row.update({"number": texts[0], "last": texts[1], "suffix": texts[2], "first": texts[3],
                        "middle": texts[4], "gender": texts[5], "race": texts[6], "birth": texts[7],
                        "age": texts[8] if len(texts) > 8 else ""})
        else:
            joined = " ".join(texts)
            bm = re.search(r"(\d{2}/\d{2}/\d{4})", joined)
            row["birth"] = bm.group(1) if bm else ""
            row["first"] = ""
            row["last"] = ""
            row["age"] = ""
        rows.append(row)
    return total, rows


def _dac_session(timeout: float, proxy: Optional[str]) -> requests.Session:
    s = _open_session(timeout, proxy)
    r = s.get(f"{ENDPOINTS['dac']}/offendersearch.do?method=view", timeout=timeout)
    r.raise_for_status()
    return s


def search_dac(first: str, last: str, limit: int = 10, timeout: float = 16,
               proxy: Optional[str] = None) -> tuple[int, list[OffenderRecord]]:
    """Search NC DAC by name and fetch details (sentences) for up to ``limit`` matches."""
    t = _clamp(timeout, 8, 24)
    base = ENDPOINTS["dac"]
    try:
        s = _dac_session(t, proxy)
        data = {
            "activeFilter": "1", "searchLastName": last.upper(), "searchFirstName": first.upper(),
            "searchMiddleName": "", "searchSoundex": "", "searchOffenderId": "", "searchGender": "",
            "searchRace": "", "ethnicity": "", "searchDOB": "", "searchDOBRange": "",
            "ageMinimum": "", "ageMaximum": "",
        }
        r = s.post(f"{base}/offendersearch.do?method=list", data=data, timeout=t)
        r.raise_for_status()
        total, rows = parse_dac_results(r.text)
        rows = rows[:max(0, int(limit))]
        if not rows:
            return total, []
        def worker(row: dict) -> Optional[OffenderRecord]:
            href = row.get("href", "")
            if not href:
                return None
            url = href if href.startswith("http") else f"{base}/{href.lstrip('/')}"
            try:
                rr = s.get(url, timeout=t)
                rr.raise_for_status()
            except Exception:
                try:
                    rr = requests.get(url, headers=_headers(), timeout=t, proxies=_proxies(proxy))
                    rr.raise_for_status()
                except Exception:
                    return None
            rec = parse_dac_detail(rr.text, url=url)
            rec.name = rec.name or _clean(" ".join(p for p in (row.get("first"), row.get("middle"), row.get("last"), row.get("suffix")) if p))
            rec.birth_date = rec.birth_date or row.get("birth", "")
            rec.age = rec.age or _calc_age(rec.birth_date)
            rec.sex = rec.sex or row.get("gender", "").title()
            rec.race = rec.race or row.get("race", "").title()
            rec.offender_id = rec.offender_id or row.get("offender_id", "")
            return rec
        with ThreadPoolExecutor(max_workers=min(4, len(rows)), thread_name_prefix="dac-detail") as ex:
            results = list(ex.map(worker, rows))
        return total, [rec for rec in results if rec is not None]
    except Exception as exc:
        raise OffenderLookupError(f"NC DAC search failed: {_short_error(exc)}")


def _pairs_from_table(tbl) -> list[tuple[str, str]]:
    """Extract ``(label, value)`` pairs from a two/four-column label:value table."""
    pairs: list[tuple[str, str]] = []
    cells = []
    for td in tbl.find_all(["td", "th"]):
        txt = _clean(td.get_text(" ", strip=True))
        if txt:
            cells.append(txt)
    i = 0
    while i < len(cells) - 1:
        label = cells[i]
        if label.endswith(":"):
            pairs.append((label.rstrip(":").strip(), cells[i + 1]))
            i += 2
        else:
            i += 1
    return pairs


def parse_dac_detail(html: str, url: str = "") -> OffenderRecord:
    """Parse an NC DAC offender detail page: bio, incarceration, sentences & offenses."""
    base = ENDPOINTS["dac"]
    soup = BeautifulSoup(html or "", "lxml")
    rec = OffenderRecord(source="NC DAC Offender Public Information", detail_url=url)
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = _clean(soup.get_text(" | ", strip=True))

    # Bio fields from the "Offender Information" block.
    def find(label: str) -> str:
        m = re.search(re.escape(label) + r"\s*:\s*\|?\s*([^|]+)", text)
        return _clean(m.group(1)) if m else ""

    rec.name = _clean(find("Offender Information").strip("| ").split(" Offender Number")[0]) if False else ""
    m = re.search(r"Offender Information\s*\|?\s*([A-Z][A-Za-z' .,-]+?)\s*\|\s*Offender Number:", text)
    if m:
        rec.name = _clean(m.group(1))
    rec.offender_id = find("Offender Number")
    rec.inmate_status = find("Inmate Status")
    rec.supervision_status = find("Probation/Parole/Post Release Status")
    rec.sex = find("Gender").title() if find("Gender").isupper() else find("Gender")
    rec.race = find("Race").title() if find("Race").isupper() else find("Race")
    rec.ethnicity = find("Ethnic Group").title() if find("Ethnic Group").isupper() else find("Ethnic Group")
    rec.birth_date = find("Birth Date")
    rec.age = find("Age") or _calc_age(rec.birth_date)
    if not rec.offender_id and rec.detail_url:
        mm = re.search(r"offenderID=(\d+)", rec.detail_url)
        rec.offender_id = mm.group(1) if mm else ""

    tables = soup.find_all("table")
    for tbl in tables:
        pairs = _pairs_from_table(tbl)
        if not pairs:
            continue
        keys = {k.lower() for k, _ in pairs}
        # Most Recent Incarceration Summary
        if "incarceration status" in keys or "total incarceration term" in keys or "primary crime" in keys:
            if not rec.incarceration:
                inc = {}
                for k, v in pairs:
                    kl = k.lower()
                    if kl in ("incarceration status", "total incarceration term", "conviction date",
                              "projected release date", "primary crime", "primary crime type",
                              "admission date", "admitting location", "special characteristics",
                              "current status", "control status", "custody classification",
                              "next control review", "next custody review", "escapes?"):
                        inc[k] = v
                if inc:
                    rec.incarceration = inc

    # Sentence records + offense tables.
    # Each meta table containing "Sentence Number:" is followed (within a few tables) by
    # a "Commitment | Docket# | Offense ..." table.
    def cell_grid(tbl) -> list[list[str]]:
        out = []
        for tr in tbl.find_all("tr"):
            cells = [_clean(td.get_text(" ", strip=True)) for td in tr.find_all(["td", "th"])]
            cells = [c for c in cells if c]
            if cells:
                out.append(cells)
        return out

    records: list[dict] = []
    current_meta: dict = {}
    for idx, tbl in enumerate(tables):
        grid = cell_grid(tbl)
        if not grid:
            continue
        flat = " | ".join(" | ".join(r) for r in grid)
        if "Sentence Number:" in flat and "Offense (Qualifier)" not in flat:
            pairs = _pairs_from_table(tbl)
            meta: dict = {}
            for k, v in pairs:
                if k not in meta:
                    meta[k] = v
            # Sentence Types can be multiple.
            for row in grid:
                for i, cell in enumerate(row):
                    if cell.lower().startswith("sentence number") and ":" in cell and i + 1 < len(row) and "Sentence Number" not in meta:
                        meta["Sentence Number"] = row[i + 1]
            if meta.get("Sentence Number"):
                # Keep only the fields we display.
                keep = {}
                for k, v in meta.items():
                    kl = k.lower()
                    if kl.startswith("sentence type") or kl in (
                        "sentence number", "commitment type", "conviction date", "county of conviction",
                        "punishment type", "sentence length", "suspended sentence", "effective date",
                        "service status", "maximum sentence", "minimum sentence", "commitment",
                    ):
                        keep[k] = v
                current_meta = keep
        header_idx = None
        for i, row in enumerate(grid):
            joined = " ".join(row)
            if "Docket#" in joined and "Offense" in joined and "Commitment" in joined:
                header_idx = i
                break
        if header_idx is not None:
            meta = dict(current_meta)
            charges: list[dict] = []
            for row in grid[header_idx + 1:]:
                if len(row) >= 6 and re.match(r"\d{4,}", row[1]):
                    charge = {
                        "commitment": row[0], "docket": row[1], "offense": row[2],
                        "offense_date": row[3], "type": row[4], "class": " ".join(row[5:]),
                    }
                    charges.append(charge)
                    rec.offenses.append(Offense(
                        offense=charge["offense"], offense_date=charge["offense_date"],
                        docket=charge["docket"], offense_type=charge["type"], class_code=charge["class"],
                        sentence_number=meta.get("Sentence Number", ""),
                        conviction_date=meta.get("Conviction Date", ""),
                        county=meta.get("County Of Conviction", ""),
                        commitment_type=meta.get("Commitment Type", ""),
                    ))
            if charges:
                stypes = [f"{k}: {v}" for k, v in meta.items() if k.lower().startswith("sentence type")]
                records.append({
                    "sentence_number": meta.get("Sentence Number", ""),
                    "commitment_type": meta.get("Commitment Type", ""),
                    "conviction_date": meta.get("Conviction Date", ""),
                    "county": meta.get("County Of Conviction", ""),
                    "punishment": meta.get("Punishment Type", ""),
                    "sentence_length": meta.get("Sentence Length") or meta.get("Maximum Sentence") or "",
                    "service_status": meta.get("Service Status", ""),
                    "sentence_types": stypes,
                    "charges": charges,
                })
    rec.sentence_records = records
    if not rec.incarceration:
        for recd in records:
            if recd.get("commitment_type", "").upper() == "INMATE":
                rec.incarceration = {
                    "Primary Crime": next((c["offense"] for c in recd.get("charges", []) if c.get("offense")), ""),
                    "Primary Crime Type": next((c["type"] for c in recd.get("charges", []) if c.get("type")), ""),
                    "Conviction Date": recd.get("conviction_date", ""),
                    "County": recd.get("county", ""),
                    "Sentence Length": recd.get("sentence_length", ""),
                }
                break
    return rec


def audit_links(name: str, first: str = "", last: str = "") -> list[dict]:
    """Official public court / case-document destinations for further research."""
    full = _clean(name)
    q = quote(full)
    return [
        {"label": "eCourts Portal — NC court case search (case records & documents)",
         "url": ENDPOINTS["ecourts"], "note": "Official NC Judicial Branch portal; search by name for criminal/civil case dockets and filed documents."},
        {"label": "NC appellate courts — opinions & case documents",
         "url": "https://www.nccourts.gov/courts/court-of-appeals", "note": "Published appellate opinions, orders and case filings."},
        {"label": "CourtListener — federal & state case law search",
         "url": f"https://www.courtlistener.com/?q={q}", "note": "Free Law Project open case-law database (opinions, dockets, RECAP documents)."},
        {"label": "NC DAC — offender public information (sentences & incarceration)",
         "url": f"{ENDPOINTS['dac']}/offendersearch.do?method=view", "note": "Official NC Department of Adult Correction search."},
        {"label": "NC SBI Sex Offender Registry — official search",
         "url": f"{ENDPOINTS['registry']}/search.aspx", "note": "Official registry search by name, address, city or ZIP."},
        {"label": "NC Clerk of Superior Court — criminal records & case files",
         "url": "https://www.nccourts.gov/help-topics/court-records", "note": "How to obtain certified criminal records and copies of case documents from the clerk."},
    ]
