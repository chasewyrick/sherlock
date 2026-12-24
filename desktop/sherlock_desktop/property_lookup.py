"""Live property, tax, ownership and utility (power / water / pipeline) lookups.

Sources (all keyless, live):

* **ArcGIS World Geocoder** — address → coordinates.
* **NC OneMap Parcels** (NC Center for Geographic Information and Analysis) —
  property boundary polygons, owner name and public mailing address, assessed
  land/improvement values, sale/transfer dates, deed reference, acreage, use,
  county source and source update dates.  Covers North Carolina.
* **OpenStreetMap Overpass API** — mapped electric transmission lines, pipelines
  and water infrastructure near the property (distance, voltage, operator, tags).
* Official utility links (NC811 dig/locate requests, NC OneMap) are returned as
  rows; 811 dig tickets are not public per-address records.

``lookup_property`` is used by the desktop GUI worker and can be pointed at a
fixture server in the offline self-test by overriding ``ENDPOINTS``.
"""
from __future__ import annotations

import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Optional
from urllib.parse import quote

import requests

from . import offenders

USER_AGENT = "SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)"
ENDPOINTS: dict[str, str] = {
    "geocode": "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer",
    "parcels": "https://services.nconemap.gov/secure/rest/services/NC1Map_Parcels/MapServer",
    "overpass": "https://overpass-api.de/api/interpreter",
    "overpass_backup": "https://overpass.kumi.systems/api/interpreter",
    "dig": "https://www.nc811.org/",
    "nconemap": "https://www.nconemap.gov/",
}
COORDS_RE = re.compile(r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")


# ---------------------------------------------------------------------------
# Result container
# ---------------------------------------------------------------------------
@dataclass
class PropertyResult:
    rows: list = field(default_factory=list)
    location: Optional[dict] = None
    parcel: Optional[dict] = None
    geometry: list = field(default_factory=list)       # list of rings: [(lat, lon), ...]
    utilities: dict = field(default_factory=dict)
    error: str = ""


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def _clean(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _money(v) -> str:
    if v is None or v == "":
        return ""
    try:
        n = float(v)
    except (TypeError, ValueError):
        return _clean(v)
    if n == int(n):
        return f"${int(n):,}"
    return f"${n:,.2f}"


def _date_from_ms(v) -> str:
    if v in (None, ""):
        return ""
    try:
        n = float(v)
    except (TypeError, ValueError):
        return _clean(v)
    if n > 1e11:
        n /= 1000.0
    try:
        return datetime.fromtimestamp(n, tz=timezone.utc).strftime("%Y-%m-%d")
    except (OverflowError, OSError, ValueError):
        return ""


def _fmt_date(value) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, (int, float)):
        return _date_from_ms(value)
    text = _clean(value)
    if text.replace(".", "", 1).isdigit():
        return _date_from_ms(text)
    return text


def _s(v) -> str:
    """ArcGIS often pads strings with spaces or uses empty-looking values."""
    text = _clean(v)
    return "" if text.lower() in ("none", "null", "n/a", "-", "0") and text != "0" else text


def _join(parts, sep: str = " · ") -> str:
    return sep.join(p for p in parts if p)


def _clamp(timeout, lo: float = 5.0, hi: float = 30.0) -> float:
    try:
        return min(hi, max(lo, float(timeout)))
    except (TypeError, ValueError):
        return 12.0


def _proxies(proxy: Optional[str]):
    return {"http": proxy, "https": proxy} if proxy else None


# ---------------------------------------------------------------------------
# Geocoding
# ---------------------------------------------------------------------------
def geocode(raw: str, timeout: float = 12, proxy: Optional[str] = None) -> dict:
    """Geocode an address, city/ZIP, or 'lat, lon' via ArcGIS World Geocoder."""
    text = _clean(raw)
    m = COORDS_RE.match(text)
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise offenders.OffenderLookupError("Coordinates must be latitude, longitude within range.")
        return {"address": f"{lat:.5f}, {lon:.5f}", "lat": lat, "lon": lon, "score": 100.0,
                "city": "", "state": "", "zip": "", "type": "Coordinates"}
    if not text:
        raise offenders.OffenderLookupError("Enter a property address, city/ZIP, or 'lat, lon'.")
    try:
        r = requests.get(
            f"{ENDPOINTS['geocode']}/findAddressCandidates",
            params={"SingleLine": text, "f": "json", "maxLocations": 1,
                    "outFields": "Match_addr,Addr_type,City,RegionAbbr,Postal,CountryCode,LongLabel"},
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=_clamp(timeout, 6, 20), proxies=_proxies(proxy),
        )
        r.raise_for_status()
        data = r.json()
    except Exception as exc:
        raise offenders.OffenderLookupError(f"Address lookup failed: {offenders._short_error(exc)}")
    cands = data.get("candidates") or []
    if not cands:
        raise offenders.OffenderLookupError(f"No location matched “{text}”. Include street, city and state or ZIP.")
    c = cands[0]
    loc = c.get("location") or {}
    attrs = c.get("attributes") or {}
    lat, lon = loc.get("y"), loc.get("x")
    if lat is None or lon is None:
        raise offenders.OffenderLookupError("The geocoder returned no coordinates for that address.")
    return {
        "address": _clean(c.get("address") or attrs.get("Match_addr") or text),
        "lat": float(lat), "lon": float(lon), "score": float(c.get("score") or 0),
        "city": _s(attrs.get("City")), "state": _s(attrs.get("RegionAbbr")),
        "zip": _s(attrs.get("Postal")), "type": _s(attrs.get("Addr_type")),
        "long_label": _clean(attrs.get("LongLabel") or c.get("address") or text),
    }


# ---------------------------------------------------------------------------
# NC OneMap parcels
# ---------------------------------------------------------------------------
def parse_arcgis_parcel(payload: dict) -> tuple[Optional[dict], list[list[tuple[float, float]]]]:
    """Convert an ArcGIS query response into a flat property dict + boundary rings."""
    features = (payload or {}).get("features") or []
    if not features:
        return None, []
    feat = features[0]
    a = feat.get("attributes") or {}
    geom = feat.get("geometry") or {}

    def g(key: str) -> str:
        return _s(a.get(key))

    owner = _join([g("ownname"), g("ownname2")], " & ")
    mailing = _join([
        " ".join(x for x in (g("mailadd"), g("maddstname")) if x).strip(),
        _join([g("mcity"), g("mstate"), g("mzip")], " "),
    ], ", ")
    mailing = re.sub(r"\s*,\s*$", "", re.sub(r"\s+", " ", mailing)).strip(" ,")
    site = g("siteadd")
    city = g("scity")
    state = g("sstate") or ("NC" if g("stfips") else "")
    zipc = g("szip")
    use_bits = [g("parusedsc2"), g("parusedesc")]
    use = " — ".join(x for x in use_bits if x and x.upper() != "NONE")
    if g("legdecfull") and not use:
        use = g("legdecfull")
    deed = _join([g("sourceref"), g("legdecfull") if g("legdecfull") and g("legdecfull") not in use else ""], " · ")
    revised = _fmt_date(g("revdatetx")) or _fmt_date(a.get("revisedate")) or g("reviseyear")
    parcel = {
        "owner": owner,
        "parcel_id": g("parno"),
        "alt_parcel_id": g("altparno"),
        "county": g("cntyname"),
        "site_address": _join([site, _join([city, _join([state, zipc], " ")], ", ")], ", "),
        "site_city": city, "site_state": state, "site_zip": zipc,
        "mailing_address": mailing,
        "acreage": a.get("gisacres"),
        "land_value": a.get("landval"),
        "improved_value": a.get("improvval"),
        "total_value": a.get("parval"),
        "assessed_value": a.get("presentval"),
        "valuation_type": g("parvaltype") or ("Assessed" if a.get("presentval") not in (None, "") else ""),
        "sale_date": _fmt_date(g("saledatetx")) or _fmt_date(a.get("saledate")),
        "transfer_date": _fmt_date(g("transfdate")),
        "deed": deed,
        "subdivision": g("subdivisio"),
        "use": use,
        "source_agent": g("sourceagnt"),
        "source_date": _fmt_date(g("sourcedatx")) or _fmt_date(g("sourcedate")),
        "revised": revised,
        "owner_type": g("owntype"),
        "structure": g("struct"),
        "year_built": g("structyear"),
        "mapref": g("mapref"),
        "notes": g("recareatx"),
        "gnisid": g("gnisid"),
        "raw": a,
    }
    rings: list[list[tuple[float, float]]] = []
    for ring in (geom.get("rings") or []):
        pts = []
        for pt in ring:
            if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                try:
                    pts.append((float(pt[1]), float(pt[0])))  # [lon, lat] -> (lat, lon)
                except (TypeError, ValueError):
                    pass
        if len(pts) >= 4:
            rings.append(pts)
    return parcel, rings


def query_parcel(lat: float, lon: float, timeout: float = 30, proxy: Optional[str] = None) -> tuple[Optional[dict], list]:
    """Live point-in-parcel query against NC OneMap (polygons layer 1)."""
    params = {
        "geometry": f"{lon:.6f},{lat:.6f}",
        "geometryType": "esriGeometryPoint",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "*",
        "returnGeometry": "true",
        "outSR": "4326",
        "geometryPrecision": "6",
        "resultRecordCount": "1",
        "f": "json",
    }
    r = requests.get(f"{ENDPOINTS['parcels']}/1/query", params=params,
                     headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                     timeout=_clamp(timeout, 10, 50), proxies=_proxies(proxy))
    r.raise_for_status()
    payload = r.json()
    if isinstance(payload, dict) and payload.get("error"):
        raise RuntimeError(str(payload["error"].get("message") or "NC OneMap query error"))
    parcel, rings = parse_arcgis_parcel(payload)
    return parcel, rings


# ---------------------------------------------------------------------------
# OpenStreetMap Overpass — power lines, pipelines, water infrastructure
# ---------------------------------------------------------------------------
def _distance_miles(lat1, lon1, lat2, lon2) -> float:
    from .offenders import haversine_miles
    return haversine_miles(lat1, lon1, lat2, lon2)


def build_utility_query(lat: float, lon: float, radius_m: int = 1600) -> str:
    return (
        "[out:json][timeout:22];"
        "("
        f'way["power"~"^(line|minor_line|cable)$"](around:{radius_m},{lat:.6f},{lon:.6f});'
        f'way["man_made"="pipeline"](around:{radius_m},{lat:.6f},{lon:.6f});'
        f'way["man_made"~"^(water_works|water_tower|reservoir_covered)$"](around:{radius_m},{lat:.6f},{lon:.6f});'
        f'node["man_made"~"^(water_tower|water_works|pumping_station)$"](around:{radius_m},{lat:.6f},{lon:.6f});'
        f'way["waterway"~"^(aqueduct|canal)$"](around:{radius_m},{lat:.6f},{lon:.6f});'
        ");out tags center 120;"
    )


def parse_overpass(payload: dict, lat: float, lon: float) -> dict:
    """Categorize Overpass elements into power lines, pipelines and water features."""
    power: list[dict] = []
    pipelines: list[dict] = []
    water: list[dict] = []
    for el in (payload or {}).get("elements") or []:
        tags = el.get("tags") or {}
        if not tags:
            continue
        center = el.get("center") or ({"lat": el.get("lat"), "lon": el.get("lon")} if el.get("lat") is not None else {})
        elat, elon = center.get("lat"), center.get("lon")
        dist = _distance_miles(lat, lon, elat, elon) if elat is not None and elon is not None else None
        hub = "power" in tags and tags.get("power") in ("tower", "pole", "substation", "transformer")
        if "power" in tags and tags.get("power") in ("line", "minor_line", "cable"):
            name = tags.get("name") or ""
            volt = str(tags.get("voltage") or "").strip()
            try:
                if volt and ";" not in volt:
                    kv = float(volt)
                    voltage_text = f"{kv / 1000:.0f} kV" if kv >= 1000 else f"{kv:.0f} V"
                else:
                    voltage_text = volt
            except ValueError:
                voltage_text = volt
            parts = [name or f"{voltage_text + ' ' if voltage_text else ''}power line", tags.get("operator") or ""]
            if voltage_text:
                parts.append(voltage_text)
            if tags.get("location"):
                parts.append(f"{tags['location']} lines")
            if dist is not None:
                parts.append(f"{dist:.2f} mi away")
            power.append({
                "name": name or f"{voltage_text + ' ' if voltage_text else ''}power line".strip(),
                "voltage": voltage_text, "operator": tags.get("operator") or "",
                "location": tags.get("location") or "", "cables": tags.get("cables") or "",
                "distance_miles": dist, "lat": elat, "lon": elon,
                "text": _join(parts, " · "), "osm_id": el.get("id"),
            })
        elif tags.get("man_made") == "pipeline":
            substance = tags.get("substance") or tags.get("content") or tags.get("type") or ""
            usage = tags.get("usage") or tags.get("pipeline") or ""
            kind = "Water pipeline" if "water" in substance.lower() else ("Pipeline" if not substance else f"{substance.title()} pipeline")
            parts = [tags.get("name") or kind, substance, usage, tags.get("operator") or ""]
            if dist is not None:
                parts.append(f"{dist:.2f} mi away")
            pipelines.append({
                "name": tags.get("name") or kind, "kind": kind, "substance": substance,
                "operator": tags.get("operator") or "", "distance_miles": dist,
                "lat": elat, "lon": elon, "text": _join(parts, " · "), "osm_id": el.get("id"),
                "is_water": "water" in substance.lower(),
            })
        elif tags.get("man_made") in ("water_works", "water_tower", "pumping_station") or tags.get("waterway") in ("aqueduct", "canal"):
            kind = {
                "water_works": "Water works", "water_tower": "Water tower",
                "pumping_station": "Pumping station", "aqueduct": "Aqueduct", "canal": "Canal",
            }.get(tags.get("man_made") or tags.get("waterway"), "Water feature")
            parts = [tags.get("name") or kind, kind if tags.get("name") else "", tags.get("operator") or ""]
            if dist is not None:
                parts.append(f"{dist:.2f} mi away")
            water.append({
                "name": tags.get("name") or kind, "kind": kind, "operator": tags.get("operator") or "",
                "distance_miles": dist, "lat": elat, "lon": elon,
                "text": _join(parts, " · "), "osm_id": el.get("id"),
            })
        elif hub:
            # Substations/towers are appended to power only if nothing better; keep concise.
            pass
    for items in (power, pipelines, water):
        items.sort(key=lambda x: x["distance_miles"] if x["distance_miles"] is not None else 1e9)
    water_pipes = [p for p in pipelines if p.get("is_water")]
    return {
        "power": power, "pipelines": pipelines, "water": water,
        "water_pipes": water_pipes, "radius_m": 1600, "radius_miles": 0.994,
    }


def utility_summary(util: dict) -> tuple[str, str]:
    """Human summaries for the Power and Water rows."""
    power = util.get("power") or []
    pipes = util.get("pipelines") or []
    water = util.get("water") or []
    if power:
        volts = []
        for p in power:
            if p["voltage"] and p["voltage"] not in volts:
                volts.append(p["voltage"])
        nearest = min((p["distance_miles"] for p in power if p["distance_miles"] is not None), default=None)
        text = f"{len(power)} mapped power line{'s' if len(power) != 1 else ''} within 1 mi"
        if volts:
            text += " · " + ", ".join(volts[:5])
        if nearest is not None:
            text += f" · nearest {nearest:.2f} mi"
        text += " · source: OpenStreetMap contributors"
    else:
        text = "No power lines mapped in OpenStreetMap within 1 mile. Overhead/underground lines may still exist — check with the utility."
    water_bits = []
    if pipes:
        kinds = []
        for p in pipes:
            k = p["kind"]
            if p["substance"]:
                k += f" ({p['substance']})"
            if k not in kinds:
                kinds.append(k)
        water_bits.append(f"{len(pipes)} pipeline{'s' if len(pipes) != 1 else ''} ({', '.join(kinds[:4])})")
    if water:
        kinds = []
        for w in water:
            if w["kind"] not in kinds:
                kinds.append(w["kind"])
        water_bits.append(f"{len(water)} water feature{'s' if len(water) != 1 else ''} ({', '.join(kinds[:4])})")
    if water_bits:
        water_text = "Within 1 mi: " + " · ".join(water_bits) + " · source: OpenStreetMap contributors"
    else:
        water_text = "No water pipelines or water facilities mapped in OpenStreetMap within 1 mile. Water/sewer lines are usually unmapped — check with the local utility."
    return text, water_text


# ---------------------------------------------------------------------------
# Row builders + orchestrator
# ---------------------------------------------------------------------------
def _make_row(site, status, label, url, source, context, query_time=None, http_status=None):
    from .engine import SiteRow
    ctx = context if len(context) <= 500 else context[:499].rstrip() + "…"
    return SiteRow(site=site, url=url, url_main=f"https://{source}/" if source else "", status=status,
                   query_time=query_time, context=ctx, http_status=http_status, label=label)


def _owner_contact(parcel: dict) -> str:
    bits = [f"Owner: {parcel.get('owner') or 'not listed'}"]
    if parcel.get("mailing_address"):
        bits.append(f"Public mailing address: {parcel['mailing_address']}")
    if parcel.get("owner_type"):
        bits.append(f"Owner type: {parcel['owner_type']}")
    if parcel.get("source_agent"):
        bits.append(f"Source: {parcel['source_agent']}")
    return _join(bits)


def _tax_summary(parcel: dict) -> str:
    bits = []
    if parcel.get("total_value") not in (None, ""):
        bits.append(f"Total value {_money(parcel['total_value'])}")
    if parcel.get("land_value") not in (None, ""):
        bits.append(f"land {_money(parcel['land_value'])}")
    if parcel.get("improved_value") not in (None, ""):
        bits.append(f"improvements {_money(parcel['improved_value'])}")
    if parcel.get("assessed_value") not in (None, ""):
        bits.append(f"assessed {_money(parcel['assessed_value'])}")
    if parcel.get("valuation_type"):
        bits.append(f"({parcel['valuation_type']})")
    if parcel.get("sale_date"):
        bits.append(f"last sale {parcel['sale_date']}")
    if parcel.get("transfer_date"):
        bits.append(f"transfer {parcel['transfer_date']}")
    if parcel.get("deed"):
        bits.append(f"deed {parcel['deed']}")
    if parcel.get("source_agent"):
        bits.append(f"source: {parcel['source_agent']}")
    return _join(bits)


def lookup_property(raw: str, timeout: float = 16, proxy: Optional[str] = None,
                    on_row: Optional[Callable[[object], None]] = None,
                    is_cancelled: Optional[Callable[[], bool]] = None,
                    radius_m: int = 1600) -> PropertyResult:
    """Run a live property + utilities lookup. Rows are streamed through ``on_row``."""
    result = PropertyResult()
    t0 = time.monotonic()

    def emit(row):
        result.rows.append(row)
        if on_row:
            on_row(row)

    def cancelled() -> bool:
        return bool(is_cancelled and is_cancelled())

    try:
        loc = geocode(raw, timeout=timeout, proxy=proxy)
    except offenders.OffenderLookupError as exc:
        result.error = str(exc)
        return result
    result.location = loc
    lat, lon = loc["lat"], loc["lon"]
    osm_url = f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=16/{lat:.5f}/{lon:.5f}"
    emit(_make_row(
        "Property location", "claimed", "Found", osm_url, "openstreetmap.org",
        _join([loc.get("address"), f"coordinates {lat:.5f}, {lon:.5f}",
               f"geocoder match {loc.get('score', 0):.0f}%" if loc.get("score") else "",
               loc.get("type") or "", "geocoded live via ArcGIS World Geocoder · map: OpenStreetMap"]),
        time.monotonic() - t0, 200,
    ))

    if cancelled():
        return result

    # Parcel + utility lookups run in parallel.
    parcel: Optional[dict] = None
    rings: list = []
    parcel_error = ""
    util: dict = {}
    util_error = ""
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="sherlock-property") as ex:
        fut_parcel = ex.submit(query_parcel, lat, lon, max(20.0, timeout), proxy)
        fut_util = ex.submit(_utilities_worker, lat, lon, timeout, proxy, radius_m)
        try:
            parcel, rings = fut_parcel.result()
        except Exception as exc:
            parcel_error = offenders._short_error(exc)
        try:
            util, util_error = fut_util.result()
        except Exception as exc:
            util_error = offenders._short_error(exc)

    if cancelled():
        return result
    result.parcel = parcel
    result.geometry = rings
    result.utilities = util or {}

    if parcel:
        addr_bits = [f"Owner: {parcel.get('owner') or 'not listed'}",
                     f"Parcel ID: {parcel.get('parcel_id') or '—'}"]
        if parcel.get("alt_parcel_id"):
            addr_bits.append(f"alt ID {parcel['alt_parcel_id']}")
        if parcel.get("site_address"):
            addr_bits.append(f"site: {parcel['site_address']}")
        if parcel.get("county"):
            addr_bits.append(f"{parcel['county']} County, {parcel.get('site_state') or 'NC'}")
        if parcel.get("acreage") not in (None, ""):
            try:
                addr_bits.append(f"{float(parcel['acreage']):.2f} acres")
            except (TypeError, ValueError):
                addr_bits.append(f"{parcel['acreage']} acres")
        if parcel.get("use"):
            addr_bits.append(f"use: {parcel['use']}")
        if parcel.get("subdivision"):
            addr_bits.append(f"subdivision: {parcel['subdivision']}")
        emit(_make_row("Parcel & owner", "claimed", "Found", osm_url, "nconemap.gov",
                       _join(addr_bits) + " · live NC OneMap parcel record", time.monotonic() - t0, 200))
        emit(_make_row("Owner contact (public record)", "info", "Public record",
                       f"https://www.google.com/maps/search/?api=1&query={quote(parcel.get('mailing_address') or '')}" if parcel.get("mailing_address") else "",
                       "nconemap.gov", _owner_contact(parcel) + " · public assessor record — use for lawful contact only",
                       time.monotonic() - t0, 200))
        tax_ctx = _tax_summary(parcel)
        if tax_ctx:
            emit(_make_row("Tax & assessed value", "info", "Public record", "", "nconemap.gov",
                           tax_ctx + " · from the county assessor's live parcel data", time.monotonic() - t0, 200))
        updated = _join([
            f"source data dated {parcel['source_date']}" if parcel.get("source_date") else "",
            f"revised {parcel['revised']}" if parcel.get("revised") else "",
            f"year built {parcel['year_built']}" if parcel.get("year_built") else "",
            f"county source: {parcel['source_agent']}" if parcel.get("source_agent") else "",
            "pulled live from NC OneMap (county updates vary by county)",
        ])
        emit(_make_row("Record freshness", "info", "Live GIS", ENDPOINTS["nconemap"], "nconemap.gov",
                       updated, time.monotonic() - t0, 200))
        if rings:
            pts = sum(len(r) for r in rings)
            emit(_make_row("Parcel boundary", "info", "Live GIS", ENDPOINTS["nconemap"],
                           "nconemap.gov", f"{len(rings)} boundary ring(s), {pts} vertices returned with the parcel polygon — drawn live on the map below",
                           time.monotonic() - t0, 200))
    else:
        ctx = ("No NC OneMap parcel matched this point. NC OneMap covers North Carolina parcels only; "
               "for other states use the county appraisal district / assessor link.")
        if parcel_error:
            ctx = f"NC OneMap parcel query did not complete ({parcel_error}). Try again or open the county assessor."
        emit(_make_row("Parcel & owner", "available", "Not listed", ENDPOINTS["nconemap"], "nconemap.gov", ctx,
                       time.monotonic() - t0))

    if util:
        power_ctx, water_ctx = utility_summary(util)
    else:
        power_ctx = water_ctx = ""
    if util_error and not util:
        power_ctx = f"Utility map lookup did not complete ({util_error}). Overpass/OSM may be busy — try again."
        water_ctx = power_ctx
    emit(_make_row("Power lines nearby", "info", "Nearby", f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=15/{lat:.5f}/{lon:.5f}",
                   "openstreetmap.org", power_ctx, time.monotonic() - t0, 200))
    emit(_make_row("Water & pipelines nearby", "info", "Nearby", f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=15/{lat:.5f}/{lon:.5f}",
                   "openstreetmap.org", water_ctx, time.monotonic() - t0, 200))
    emit(_make_row("Dig records (811)", "info", "811 link", ENDPOINTS["dig"], "nc811.org",
                   "Before digging call or click NC 811 (8-1-1). Dig/locate tickets are filed with NC811 and are not published per address; request a free locate for underground power, water, gas and telecom lines. Official portal: nc811.org",
                   time.monotonic() - t0, 200))
    emit(_make_row("Utility & tax links", "info", "Links", _utility_links_url(loc), "nconemap.gov",
                   "Official sources: NC OneMap parcel viewer & county tax assessor, NC811 locate requests, OpenStreetMap utilities. "
                   "Tax bills and payment portals are handled by the county tax office.",
                   time.monotonic() - t0, 200))
    return result


def _utility_links_url(loc: dict) -> str:
    q = quote(f"{loc.get('city', '')} {loc.get('state', '')} county tax assessor property search".strip())
    return f"https://www.google.com/search?q={q}"


def _utilities_worker(lat: float, lon: float, timeout: float, proxy: Optional[str], radius_m: int) -> tuple[dict, str]:
    query = build_utility_query(lat, lon, radius_m=radius_m)
    last_error = ""
    bases = [ENDPOINTS["overpass"]]
    backup = ENDPOINTS.get("overpass_backup")
    if backup and backup != bases[0]:
        bases.append(backup)
    for base in bases:
        try:
            r = requests.post(base, data={"data": query},
                              headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                              timeout=_clamp(timeout, 12, 40), proxies=_proxies(proxy))
            if r.status_code != 200:
                last_error = f"HTTP {r.status_code}"
                continue
            payload = r.json()
            if payload.get("remark") and not payload.get("elements"):
                # Overpass reports timeouts/errors in "remark".
                remark = _clean(payload.get("remark"))
                if "runtime error" in remark.lower() or "timed out" in remark.lower():
                    last_error = remark[:120]
                    continue
            return parse_overpass(payload, lat, lon), ""
        except Exception as exc:
            last_error = offenders._short_error(exc)
    return {}, last_error
