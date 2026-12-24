"""Live EMS / fire / police radio scanner directory, favorites and location support.

Real, live audio streams come from openly published sources:

* **TrunkRelay.org** — free public P25 scanner streams (Flagler, Volusia and
  St. Johns counties, FL Fire/EMS, plus a statewide FL Fire/EMS dispatch stream).
* **SomaFM** — SF Police Scanner and SF 10-33 public-safety streams (open-source
  friendly, ad-free listener-supported radio; they mix live scanner audio with
  ambient music).
* **Bay County Scanner** — live public-safety scanner stream (Panama City, FL).
* **RadioReference public stream** — Travis County / Austin, TX law enforcement.
* **WARSUG** — Perth Fire & Rescue Service Command stream.
* **Radio Browser** (open-source community radio directory API, radio-browser.info)
  is searched live for additional scanner / police / fire / EMS / dispatch streams.

``scanner_stations`` merges the curated streams with the live directory, scores
stations by distance from a location, and manages locally saved favorites and
user-added custom streams.  Streams are played by the platform's media player
(QtMultimedia on desktop, AVPlayer on iOS) or opened in the browser.
"""
from __future__ import annotations

import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Optional
from urllib.parse import quote, urlparse

import requests

from . import resources

USER_AGENT = "SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)"
ENDPOINTS: dict[str, str] = {
    "radio_browser": "https://de1.api.radio-browser.info",
    "radio_browser_backup": "https://fi1.api.radio-browser.info",
    "ipwho": "https://ipwho.is",
    "geocode": "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer",
    "broadcastify": "https://www.broadcastify.com/listen/",
    "openmhz": "https://openmhz.com/",
}
FAVORITES_FILE = "radio_favorites.json"
CUSTOM_FILE = "radio_custom.json"
CACHE_TTL = 600.0
_rb_cache: dict = {"at": 0.0, "stations": [], "error": ""}
_rb_memory: list[dict] = []

CATEGORIES = ("All", "Police", "Fire", "EMS", "Multi-agency", "Scanner")

# Curated, openly published live streams (verified live MP3/AAC endpoints).
CURATED: list[dict] = [
    {
        "id": "trunkrelay-flagler", "name": "Flagler County Fire & EMS (P25)",
        "category": "Fire & EMS", "city": "Palm Coast", "state": "FL", "country": "US",
        "lat": 29.47, "lon": -81.25, "url": "https://trunkrelay.org/stream/flagler-county-fl.mp3",
        "homepage": "https://trunkrelay.org/county/flagler-county-fl", "source": "TrunkRelay.org",
        "tags": "fire, ems, p25, public safety, scanner, flagler county, florida, dispatch",
    },
    {
        "id": "trunkrelay-fl-fire-ems", "name": "Florida Fire & EMS P25 Dispatch",
        "category": "Fire & EMS", "city": "Florida", "state": "FL", "country": "US",
        "lat": 29.58, "lon": -81.21, "url": "https://trunkrelay.org/stream/florida-fire-ems.mp3",
        "homepage": "https://trunkrelay.org/", "source": "TrunkRelay.org",
        "tags": "fire, ems, p25, public safety, scanner, florida, dispatch",
    },
    {
        "id": "trunkrelay-volusia", "name": "Volusia County Fire Rescue (VHF)",
        "category": "Fire", "city": "Daytona Beach", "state": "FL", "country": "US",
        "lat": 29.21, "lon": -81.02, "url": "https://trunkrelay.org/stream/volusia-county-fl.mp3",
        "homepage": "https://trunkrelay.org/county/volusia-county-fl", "source": "TrunkRelay.org",
        "tags": "fire, rescue, vhf, public safety, scanner, volusia county, florida",
    },
    {
        "id": "trunkrelay-stjohns", "name": "St. Johns County Fire Rescue (P25)",
        "category": "Fire & EMS", "city": "St. Augustine", "state": "FL", "country": "US",
        "lat": 29.89, "lon": -81.31, "url": "https://trunkrelay.org/stream/st-johns-county-fl.mp3",
        "homepage": "https://trunkrelay.org/county/st-johns-county-fl", "source": "TrunkRelay.org",
        "tags": "fire, ems, p25, public safety, scanner, st johns county, florida",
    },
    {
        "id": "bay-county-scanner", "name": "Bay County Scanner LIVE (Police / Fire / EMS)",
        "category": "Multi-agency", "city": "Panama City", "state": "FL", "country": "US",
        "lat": 30.1588, "lon": -85.6602, "url": "http://feeds.baycountyscanner.org:8010/scanner.mp3",
        "homepage": "http://feeds.baycountyscanner.org:8010/", "source": "Bay County Scanner",
        "tags": "police, fire, ems, scanner, public safety, bay county, florida, dispatch",
    },
    {
        "id": "travis-county-le", "name": "Travis County Law Enforcement (Austin)",
        "category": "Police", "city": "Austin", "state": "TX", "country": "US",
        "lat": 30.2672, "lon": -97.7431, "url": "http://audio1.radioreference.com/907330774",
        "homepage": "https://www.radioreference.com/", "source": "RadioReference public stream",
        "tags": "police, law enforcement, sheriff, travis county, austin, texas, scanner",
    },
    {
        "id": "perth-fire-rescue", "name": "Perth Fire and Rescue Service Command",
        "category": "Fire", "city": "Perth", "state": "WA", "country": "AU",
        "lat": -31.9523, "lon": 115.8613, "url": "https://stream.warsug.info/WARSUG",
        "homepage": "https://stream.warsug.info/", "source": "WARSUG",
        "tags": "fire, rescue, fire scanner, perth, western australia, emergency",
    },
    {
        "id": "somafm-sf-police", "name": "SomaFM SF Police Scanner",
        "category": "Police", "city": "San Francisco", "state": "CA", "country": "US",
        "lat": 37.7749, "lon": -122.4194, "url": "https://ice2.somafm.com/scanner-128-mp3",
        "homepage": "https://somafm.com/scanner/", "source": "SomaFM",
        "tags": "police scanner, san francisco, public safety, scanner, california",
    },
    {
        "id": "somafm-sf-1033", "name": "SomaFM SF 10-33 (fire scanner mix)",
        "category": "Fire", "city": "San Francisco", "state": "CA", "country": "US",
        "lat": 37.7749, "lon": -122.4194, "url": "https://ice2.somafm.com/sf1033-128-mp3",
        "homepage": "https://somafm.com/sf1033/", "source": "SomaFM",
        "tags": "fire scanner, fire, san francisco, public safety, scanner, california",
    },
]

_POSITIVE = (
    "scanner", "police", "sheriff", "fire & ems", "fire and ems", "fire/ems", "fire-ems",
    "fire rescue", "fire dispatch", "fire dept", "fire department", "ems dispatch",
    "dispatch", "public safety", "law enforcement", "emergency services", "fire scanner",
    "police scanner", "p25", "fire-em", "fire ems",
)
_NEGATIVE = (
    "gospel", "worship", "sermon", "church", "dance", "techno", "house music", "rock",
    "k-pop", "sports", "sport talk", "gaming", "old time radio", "old-time radio",
    "crime incorporated", "exclusively", "anthems", "bbc radio", "radio mitology",
    "fire vibes", "shouting fire", "wildfire radio", "fireside", "firenze", "firenze",
    "the police", "police band", "sting", "reggae", "jazz", "classical", "country music",
    "top 40", "hits", "news talk", "talk radio", "christian", "bhajan", "quran", "bible",
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _clean(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _proxies(proxy: Optional[str]):
    return {"http": proxy, "https": proxy} if proxy else None


def station_location(st: dict) -> str:
    city = _clean(st.get("city"))
    state = _clean(st.get("state"))
    country = _clean(st.get("country"))
    bits = [b for b in (city, state) if b]
    text = ", ".join(bits)
    if country and country.upper() not in ("US", "USA", "UNITED STATES") and country not in text:
        text = f"{text}, {country}" if text else country
    return text or "Location not listed"


def station_key(st: dict) -> str:
    return _clean(st.get("url")).lower().rstrip("/")


def normalize_station(raw: dict, source: str = "Radio Browser") -> Optional[dict]:
    """Turn a Radio Browser station object into our station dict."""
    url = _clean(raw.get("url_resolved") or raw.get("url"))
    name = _clean(raw.get("name"))
    if not url or not name or not re.match(r"^https?://", url, re.I):
        return None
    tags = _clean(raw.get("tags"))
    country = _clean(raw.get("countrycode") or raw.get("country") or "")
    lat = raw.get("geo_lat")
    lon = raw.get("geo_long")
    try:
        lat = float(lat) if lat not in (None, "", "null") else None
    except (TypeError, ValueError):
        lat = None
    try:
        lon = float(lon) if lon not in (None, "", "null") else None
    except (TypeError, ValueError):
        lon = None
    if lat is not None and not (-90 <= lat <= 90):
        lat = None
    if lon is not None and not (-180 <= lon <= 180):
        lon = None
    return {
        "id": "rb-" + str(raw.get("stationuuid") or station_key({"url": url})),
        "name": name[:110], "category": classify_category(name, tags),
        "city": "", "state": _clean(raw.get("state")), "country": country,
        "lat": lat, "lon": lon, "url": url,
        "homepage": _clean(raw.get("homepage") or ""),
        "source": source, "tags": tags[:160],
        "bitrate": raw.get("bitrate") or 0, "codec": _clean(raw.get("codec")),
    }


def classify_category(name: str, tags: str = "") -> str:
    text = f"{name} {tags}".lower()
    fire = "fire" in text
    ems = any(k in text for k in ("ems", "ambulance", "medical", "rescue"))
    police = any(k in text for k in ("police", "sheriff", "law enforcement", "trooper", "highway patrol"))
    if fire and ems:
        return "Fire & EMS"
    if fire:
        return "Fire"
    if ems:
        return "EMS"
    if police:
        return "Police"
    if any(k in text for k in ("multi", "public safety", "dispatch", "scanner")):
        return "Multi-agency" if "multi" in text else "Scanner"
    return "Scanner"


def looks_public_safety(name: str, tags: str) -> bool:
    text = f"{name} {tags}".lower()
    if any(bad in text for bad in _NEGATIVE):
        # A very explicit scanner feed may still include a benign word; require "scanner" strongly.
        if "scanner" not in text and "dispatch" not in text:
            return False
        if any(bad in text for bad in ("gospel", "worship", "church", "sermon", "dance", "techno", "sports", "k-pop", "firenze")):
            return False
    return any(tok in text for tok in _POSITIVE)


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 3958.7613
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


# ---------------------------------------------------------------------------
# Location
# ---------------------------------------------------------------------------
def ip_location(timeout: float = 8, proxy: Optional[str] = None) -> dict:
    """Approximate current location from the public IP (ipwho.is, keyless)."""
    r = requests.get(ENDPOINTS["ipwho"] + "/", headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                     timeout=min(20.0, max(4.0, timeout)), proxies=_proxies(proxy))
    r.raise_for_status()
    data = r.json()
    if not data.get("success", True) or data.get("latitude") is None:
        raise RuntimeError(_clean(data.get("message") or "IP geolocation failed"))
    city = _clean(data.get("city"))
    region = _clean(data.get("region"))
    cc = _clean(data.get("country_code"))
    return {
        "label": ", ".join(p for p in (city, region) if p) + (f" {cc}" if cc and cc != "US" else (", USA" if cc == "US" else "")),
        "city": city, "state": region, "country": cc, "lat": float(data["latitude"]), "lon": float(data["longitude"]),
        "source": "Approximate location from your public IP (ipwho.is)",
    }


def geocode_location(query: str, timeout: float = 12, proxy: Optional[str] = None) -> dict:
    """Turn 'City, ST' / ZIP / address into a location for nearby-station search."""
    text = _clean(query)
    if not text:
        raise RuntimeError("Enter a city, ZIP code or address.")
    r = requests.get(f"{ENDPOINTS['geocode']}/findAddressCandidates",
                     params={"SingleLine": text, "f": "json", "maxLocations": 1,
                             "outFields": "City,RegionAbbr,CountryCode,Match_addr"},
                     headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                     timeout=min(20.0, max(5.0, timeout)), proxies=_proxies(proxy))
    r.raise_for_status()
    cands = r.json().get("candidates") or []
    if not cands:
        raise RuntimeError(f"Could not find “{text}”. Try 'City, ST' or a ZIP code.")
    c = cands[0]
    attrs = c.get("attributes") or {}
    loc = c.get("location") or {}
    city = _clean(attrs.get("City")) or _clean(c.get("address", "")).split(",")[0]
    state = _clean(attrs.get("RegionAbbr"))
    cc = _clean(attrs.get("CountryCode"))
    return {
        "label": _clean(c.get("address") or text),
        "city": city, "state": state, "country": cc,
        "lat": float(loc["y"]), "lon": float(loc["x"]),
        "source": "Location geocoded via ArcGIS World Geocoder",
    }


# ---------------------------------------------------------------------------
# Radio Browser directory (open-source, keyless)
# ---------------------------------------------------------------------------
_RB_QUERIES = (
    {"tag": "scanner"}, {"tag": "police"}, {"tag": "dispatch"}, {"tag": "public safety"},
    {"tag": "ems"}, {"name": "scanner"}, {"name": "police"}, {"name": "dispatch"},
    {"name": "fire rescue"}, {"name": "sheriff"}, {"name": "fire ems"},
)


def _rb_base(timeout: float) -> str:
    return ENDPOINTS["radio_browser"]


def _rb_fetch_one(params: dict, timeout: float, proxy: Optional[str]) -> list[dict]:
    bases = [ENDPOINTS["radio_browser"]]
    backup = ENDPOINTS.get("radio_browser_backup")
    if backup and backup != bases[0]:
        bases.append(backup)
    last_exc: Optional[Exception] = None
    for base in bases:
        try:
            q = {**params, "limit": 40, "hidebroken": "true", "order": "clickcount", "reverse": "true"}
            r = requests.get(f"{base}/json/stations/search", params=q,
                             headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                             timeout=timeout, proxies=_proxies(proxy))
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, list) else []
        except Exception as exc:
            last_exc = exc
    if last_exc:
        raise last_exc
    return []


def radio_browser_stations(timeout: float = 12, proxy: Optional[str] = None, force: bool = False) -> tuple[list[dict], str]:
    """Live search of Radio Browser for scanner / emergency streams. Returns (stations, error)."""
    global _rb_memory
    now = time.monotonic()
    if not force and _rb_memory and (now - float(_rb_cache.get("at") or 0)) < CACHE_TTL:
        return list(_rb_memory), str(_rb_cache.get("error") or "")
    if not force and _rb_cache.get("stations") and (now - float(_rb_cache.get("at") or 0)) < CACHE_TTL:
        return list(_rb_cache["stations"]), str(_rb_cache.get("error") or "")
    seen: dict[str, dict] = {}
    errors: list[str] = []
    t = min(25.0, max(5.0, timeout))
    with ThreadPoolExecutor(max_workers=6, thread_name_prefix="sherlock-rb") as ex:
        futs = [ex.submit(_rb_fetch_one, q, t, proxy) for q in _RB_QUERIES]
        for fut in as_completed(futs):
            try:
                rows = fut.result()
            except Exception as exc:
                errors.append(type(exc).__name__)
                continue
            for raw in rows:
                if not isinstance(raw, dict):
                    continue
                name = _clean(raw.get("name"))
                tags = _clean(raw.get("tags"))
                if not looks_public_safety(name, tags):
                    continue
                st = normalize_station(raw)
                if st and station_key(st) not in seen:
                    seen[station_key(st)] = st
    stations = sorted(seen.values(), key=lambda s: str(s["name"]).lower())
    err = "" if stations else ("Radio Browser unavailable: " + ", ".join(sorted(set(errors))[:3]) if errors else "Radio Browser returned no scanner stations")
    _rb_memory = stations
    _rb_cache.update({"at": now, "stations": stations, "error": err})
    return list(stations), err


def _curated_stations() -> list[dict]:
    out = []
    for raw in CURATED:
        st = dict(raw)
        st.setdefault("bitrate", 128)
        out.append(st)
    return out


# ---------------------------------------------------------------------------
# Combined catalog + filtering
# ---------------------------------------------------------------------------
def scanner_stations(near: Optional[dict] = None, query: str = "", category: str = "All",
                     timeout: float = 12, proxy: Optional[str] = None,
                     include_directory: bool = True) -> tuple[list[dict], str]:
    """Merged station list (curated + live directory + custom), optionally sorted by distance.

    Returns ``(stations, warning)``.  Every station gets a ``distance_miles`` key when
    ``near`` is given and coordinates are known.
    """
    stations: list[dict] = []
    seen: set[str] = set()
    warnings: list[str] = []

    def add(st: dict) -> None:
        key = station_key(st)
        if key and key not in seen:
            seen.add(key)
            stations.append(st)

    for st in _curated_stations():
        add(st)
    if include_directory:
        extra, err = radio_browser_stations(timeout=timeout, proxy=proxy)
        for st in extra:
            add(st)
        if err:
            warnings.append(err)
    for st in load_custom_stations():
        add(st)

    q = _clean(query).lower()
    cat = _clean(category) or "All"
    out: list[dict] = []
    for st in stations:
        if cat != "All":
            c = str(st.get("category") or "")
            if cat == "Fire & EMS":
                if c not in ("Fire & EMS", "Fire"):
                    continue
            elif cat == "Fire":
                if c not in ("Fire", "Fire & EMS"):
                    continue
            elif c == "All" or c == cat:
                pass
            else:
                continue
        if q:
            hay = " ".join(str(st.get(k) or "") for k in ("name", "city", "state", "country", "tags", "category", "source", "location")).lower()
            if not all(word in hay for word in q.split()):
                continue
        st = dict(st)
        st["location"] = station_location(st)
        if near and st.get("lat") is not None and st.get("lon") is not None:
            st["distance_miles"] = haversine_miles(float(near["lat"]), float(near["lon"]), float(st["lat"]), float(st["lon"]))
        else:
            st["distance_miles"] = None
        out.append(st)

    if near:
        def sort_key(st):
            d = st.get("distance_miles")
            return (0, d) if d is not None else (1, 0)
        out.sort(key=sort_key)
    else:
        out.sort(key=lambda s: (str(s.get("name") or "").lower()))
    return out, "; ".join(warnings)


def distance_text(miles) -> str:
    if miles is None:
        return ""
    if miles < 0.2:
        return f"{miles * 5280:.0f} ft away"
    if miles < 1000:
        return f"{miles:.1f} mi away"
    return f"{miles:,.0f} mi away"


def search_links(near: Optional[dict] = None, query: str = "") -> list[tuple[str, str]]:
    """Official/manual places for more local feeds when the open catalog has no match."""
    q = _clean(query)
    loc = ""
    if near:
        loc = " ".join(p for p in (near.get("city"), near.get("state")) if p)
    label = q or loc
    links = []
    if label:
        links.append((f"Broadcastify search: {label}", f"{ENDPOINTS['broadcastify']}?q={quote(label)}"))
    else:
        links.append(("Broadcastify live feed directory", ENDPOINTS["broadcastify"]))
    links.append(("OpenMHz — community P25 scanner archive", ENDPOINTS["openmhz"]))
    links.append(("Radio Browser — community radio directory", "https://www.radio-browser.info/"))
    return links


# ---------------------------------------------------------------------------
# Favorites + custom stations (persisted as JSON in the user data dir)
# ---------------------------------------------------------------------------
def _fav_path():
    return resources.data_dir() / FAVORITES_FILE


def _custom_path():
    return resources.data_dir() / CUSTOM_FILE


def _load_list(path) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [d for d in data if isinstance(d, dict) and d.get("url") and d.get("name")] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save_list(path, items: list[dict]) -> None:
    try:
        path.write_text(json.dumps(items[:200], indent=2), encoding="utf-8")
    except OSError:
        pass


def load_favorites() -> list[dict]:
    return _load_list(_fav_path())


def load_custom_stations() -> list[dict]:
    return _load_list(_custom_path())


def is_favorite(station_or_url) -> bool:
    url = station_or_url.get("url") if isinstance(station_or_url, dict) else str(station_or_url)
    key = _clean(url).lower().rstrip("/")
    return any(station_key(f) == key for f in load_favorites())


def toggle_favorite(station: dict) -> bool:
    """Add/remove a station from favorites. Returns True when it is now a favorite."""
    favs = load_favorites()
    key = station_key(station)
    existing = [f for f in favs if station_key(f) == key]
    if existing:
        favs = [f for f in favs if station_key(f) != key]
        _save_list(_fav_path(), favs)
        return False
    st = dict(station)
    st.setdefault("id", "fav-" + key)
    st.setdefault("location", station_location(st))
    favs.insert(0, st)
    _save_list(_fav_path(), favs)
    return True


def clear_favorites() -> None:
    _save_list(_fav_path(), [])


def add_custom_station(name: str, url: str, category: str = "Scanner", location: str = "") -> tuple[Optional[dict], str]:
    """Validate + save a user-added stream (http/https). Auto-favorites it."""
    name = _clean(name)
    url = _clean(url)
    if not name:
        return None, "Give the station a name."
    if len(name) > 110:
        name = name[:110]
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None, "Enter a full stream URL starting with http:// or https://"
    existing = load_custom_stations()
    if any(station_key(s) == station_key({"url": url}) for s in existing) or any(station_key(s) == station_key({"url": url}) for s in _curated_stations()):
        return None, "That stream URL is already in the catalog."
    cat = category if category in ("Police", "Fire", "EMS", "Fire & EMS", "Multi-agency", "Scanner") else "Scanner"
    city = state = ""
    if "," in location:
        city, state = [p.strip() for p in location.split(",", 1)]
    st = {
        "id": "custom-" + str(abs(hash(station_key({"url": url}))) % 10**10),
        "name": name, "category": cat, "city": city, "state": state, "country": "",
        "location": _clean(location), "lat": None, "lon": None, "url": url,
        "homepage": "", "source": "Added by you", "tags": "custom, user added", "custom": True,
    }
    existing.insert(0, st)
    _save_list(_custom_path(), existing)
    # Adding a station automatically favorites it.
    if not is_favorite(st):
        toggle_favorite(st)
    return st, ""


def remove_custom_station(url: str) -> None:
    key = station_key({"url": url})
    _save_list(_custom_path(), [s for s in load_custom_stations() if station_key(s) != key])
    _save_list(_fav_path(), [s for s in load_favorites() if station_key(s) != key])
