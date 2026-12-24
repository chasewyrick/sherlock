"""North Carolina Forest Service online burning permits (live, official service).

The N.C. Forest Service runs a free online burning-permit system at
https://apps.ncagr.gov/burnpermits/ (linked from ncforestservice.gov/burnpermits).
It is a plain HTML form:

1. choose county  → POST ``processcounty.asp`` (county, Submit="Go!")
2. NCFS Burn Permit Form (``burn_standard.asp``) → POST ``permit_process.asp``
   with the permittee's name, community / distance / landmark, start & end
   dates (within 30 days), what is being burned, acres, address, email, phone
   and optional comments.

This module mirrors that flow so the app can validate the address, check the
county is Rowan (or any NC county the user picks), and submit the user's own
attested application to the official service.  Nothing is pre-submitted: the
caller must collect the user's real details and an explicit certification
checkbox.  The server's response (permit number / messages) is returned and
shown verbatim.

Local notes for Rowan County: municipal areas may need a city/town permit too
(Rowan County Fire Marshal / local town office); the app links the official
Rowan County burning-permit page.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
ENDPOINTS: dict[str, str] = {
    "ncfs": "https://apps.ncagr.gov/burnpermits",
    "geocode": "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer",
    "census": "https://geocoding.geo.census.gov/geocoder/geographies/coordinates",
    "rowan_permit_page": "https://www.rowancountync.gov/423/Burning-Permit",
    "rowan_fire_marshal": "https://www.rowancountync.gov/319/Fire-Division",
    "ncfs_info": "https://www.ncagr.gov/divisions/nc-forest-service/open-burning-permits",
}

NC_COUNTIES = [
    "Alamance", "Alexander", "Alleghany", "Anson", "Ashe", "Avery", "Beaufort", "Bertie", "Bladen",
    "Brunswick", "Buncombe", "Burke", "Cabarrus", "Caldwell", "Camden", "Carteret", "Caswell", "Catawba",
    "Chatham", "Cherokee", "Chowan", "Clay", "Cleveland", "Columbus", "Craven", "Cumberland", "Currituck",
    "Dare", "Davidson", "Davie", "Duplin", "Durham", "Edgecombe", "Forsyth", "Franklin", "Gaston", "Gates",
    "Graham", "Granville", "Greene", "Guilford", "Halifax", "Harnett", "Haywood", "Henderson", "Hertford",
    "Hoke", "Hyde", "Iredell", "Jackson", "Johnston", "Jones", "Lee", "Lenoir", "Lincoln", "Macon",
    "Madison", "Martin", "McDowell", "Mecklenburg", "Mitchell", "Montgomery", "Moore", "Nash", "New Hanover",
    "Northampton", "Onslow", "Orange", "Pamlico", "Pasquotank", "Pender", "Perquimans", "Person", "Pitt",
    "Polk", "Randolph", "Richmond", "Robeson", "Rockingham", "Rowan", "Rutherford", "Sampson", "Scotland",
    "Stanly", "Stokes", "Surry", "Swain", "Transylvania", "Union", "Vance", "Wake", "Warren", "Washington",
    "Watauga", "Wayne", "Wilkes", "Wilson", "Yadkin", "Yancey",
]

MATERIALS = [
    ("leaves", "Leaves & yard trimmings"),
    ("grass", "Grass, weeds & clippings"),
    ("ground", "Ground cover / forest litter"),
    ("branches", "Branches, limbs & pine straw"),
    ("other", "Other plant growth only (explain in comments)"),
]

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_DATE_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


class BurnPermitError(Exception):
    """User-presentable error from the burn-permit flow."""


@dataclass
class PermitResult:
    ok: bool = False
    status: str = "error"            # issued | review | rejected | error
    message: str = ""
    permit_number: str = ""
    response_url: str = ""
    response_title: str = ""
    response_text: str = ""
    links: list = field(default_factory=list)
    county: str = ""
    errors: list = field(default_factory=list)
    elapsed: float = 0.0


def _clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _fmt_slug(county: str) -> str:
    for name in NC_COUNTIES:
        if name.lower() == _clean(county).replace(" County", "").lower():
            return name
    return ""


def _mdy_to_date(text: str) -> Optional[date]:
    m = _DATE_RE.match(_clean(text))
    if not m:
        return None
    try:
        return date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
    except ValueError:
        return None


def date_to_portal(d: date) -> str:
    """Format a date like the portal's option values: 12/24/2026, 1/1/2027."""
    return f"{d.month}/{d.day}/{d.year}"


def available_dates(today: Optional[date] = None) -> list[str]:
    base = today or date.today()
    return [date_to_portal(base + timedelta(days=i)) for i in range(0, 30)]


# ---------------------------------------------------------------------------
# Location → county
# ---------------------------------------------------------------------------
def geocode_address(address: str, timeout: float = 12, proxy: Optional[str] = None) -> dict:
    text = _clean(address)
    if not text:
        raise BurnPermitError("Enter the address where you will be burning.")
    proxies = {"http": proxy, "https": proxy} if proxy else None
    try:
        r = requests.get(f"{ENDPOINTS['geocode']}/findAddressCandidates", params={
            "SingleLine": text, "f": "json", "maxLocations": 1, "countryCode": "USA",
            "outFields": "Match_addr,Addr_type,City,RegionAbbr,Postal,CountryCode,LongLabel",
        }, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=min(25.0, max(6.0, timeout)),
            proxies=proxies)
        r.raise_for_status()
        cands = r.json().get("candidates") or []
    except Exception as exc:
        raise BurnPermitError(f"Address lookup failed: {type(exc).__name__}: {str(exc)[:100]}")
    if not cands:
        raise BurnPermitError(f"Could not find “{text}”. Enter a full street address, city and ZIP.")
    c = cands[0]
    loc = c.get("location") or {}
    attrs = c.get("attributes") or {}
    lat, lon = loc.get("y"), loc.get("x")
    if lat is None or lon is None:
        raise BurnPermitError("The address lookup returned no coordinates.")
    return {
        "query": text, "address": _clean(c.get("address") or attrs.get("Match_addr") or text),
        "lat": float(lat), "lon": float(lon), "score": float(c.get("score") or 0),
        "type": _clean(attrs.get("Addr_type")), "city": _clean(attrs.get("City")),
        "state": _clean(attrs.get("RegionAbbr")), "zip": _clean(attrs.get("Postal")),
    }


def county_from_coords(lat: float, lon: float, timeout: float = 10, proxy: Optional[str] = None) -> dict:
    """Return ``{county, state_fips, state}`` from the U.S. Census geocoder."""
    proxies = {"http": proxy, "https": proxy} if proxy else None
    try:
        r = requests.get(ENDPOINTS["census"], params={
            "x": f"{lon:.6f}", "y": f"{lat:.6f}", "benchmark": "Public_AR_Current",
            "vintage": "Current_Current", "layers": "Counties", "format": "json",
        }, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=min(20.0, max(5.0, timeout)),
            proxies=proxies)
        r.raise_for_status()
        geos = ((r.json().get("result") or {}).get("geographies") or {}).get("Counties") or []
    except Exception as exc:
        raise BurnPermitError(f"County lookup failed: {type(exc).__name__}: {str(exc)[:100]}")
    if not geos:
        raise BurnPermitError("Could not determine the county for that location (the Census geocoder covers U.S. addresses only).")
    g = geos[0]
    county = _clean(g.get("NAME") or "").replace(" County", "")
    return {"county": county, "state_fips": str(g.get("STATE") or ""), "state": "NC" if str(g.get("STATE")) == "37" else ""}


def locate_burn_address(address: str, timeout: float = 12, proxy: Optional[str] = None) -> dict:
    """Geocode the burn address and determine NC county; flags Rowan County."""
    loc = geocode_address(address, timeout=timeout, proxy=proxy)
    county_info = county_from_coords(loc["lat"], loc["lon"], timeout=min(timeout, 10), proxy=proxy)
    county = county_info["county"]
    in_nc = county_info.get("state_fips") == "37"
    loc.update({"county": county, "in_nc": in_nc, "is_rowan": county.lower() == "rowan" and in_nc})
    if not in_nc:
        loc["note"] = "This address is outside North Carolina — the N.C. Forest Service online permit system only issues North Carolina permits."
    elif loc["is_rowan"]:
        loc["note"] = "Rowan County, NC — you can apply here with the N.C. Forest Service online permit. If you are inside a city or town, also check local municipal requirements with the Rowan County Fire Marshal or your town office."
    else:
        loc["note"] = f"{county} County, NC — N.C. Forest Service permits are issued statewide; you can continue with this county."
    return loc


# ---------------------------------------------------------------------------
# Official NCFS form
# ---------------------------------------------------------------------------
def _session(proxy: Optional[str]) -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9",
                      "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
    if proxy:
        s.proxies = {"http": proxy, "https": proxy}
    return s


def fetch_form(county: str = "Rowan", timeout: float = 18, proxy: Optional[str] = None,
               session: Optional[requests.Session] = None) -> dict:
    """Open the official NCFS burn-permit form for a county and return dates + page info."""
    name = _fmt_slug(county)
    if not name:
        raise BurnPermitError(f"“{county}” is not a North Carolina county.")
    s = session or _session(proxy)
    t = min(35.0, max(8.0, timeout))
    try:
        r = s.get(ENDPOINTS["ncfs"] + "/", timeout=t)
        r.raise_for_status()
        rr = s.post(f"{ENDPOINTS['ncfs']}/processcounty.asp", data={"county": name, "Submit": "Go!"},
                    timeout=t, allow_redirects=True)
        rr.raise_for_status()
    except Exception as exc:
        raise BurnPermitError(f"Could not reach the N.C. Forest Service burning-permit service: {type(exc).__name__}")
    soup = BeautifulSoup(rr.text, "lxml")
    form = soup.find("form")
    if form is None or "permit_process" not in (form.get("action") or ""):
        text = _clean(soup.get_text(" ", strip=True))
        raise BurnPermitError("The N.C. Forest Service did not return its permit form. " + (text[:180] if text else ""))
    dates: list[str] = []
    sel = soup.find("select", {"name": "datestart"})
    if sel is not None:
        dates = [_clean(o.get("value")) for o in sel.find_all("option") if _clean(o.get("value"))]
    names = {i.get("name") for i in form.find_all(["input", "select", "textarea"]) if i.get("name")}
    return {"session": s, "url": rr.url, "county": name, "dates": dates, "field_names": names,
            "title": _clean(soup.title.get_text(" ", strip=True)) if soup.title else "NCFS Burn Permit Form"}


def fetch_form_dates(county: str = "Rowan", timeout: float = 18, proxy: Optional[str] = None) -> list[str]:
    return fetch_form(county, timeout=timeout, proxy=proxy)["dates"]


def prepare_permit(fields: dict, allowed_dates: Optional[list[str]] = None, today: Optional[date] = None) -> tuple[dict, list[str]]:
    """Validate + normalize user-entered permit fields into the official form's payload."""
    errors: list[str] = []
    g = lambda k: _clean(fields.get(k))  # noqa: E731
    first = g("first_name")[:40]
    last = g("last_name")[:40]
    community = g("community")[:60]
    landmark = g("landmark")[:120]
    street = g("street")[:120]
    town = g("town")[:60]
    zipcode = g("zipcode")[:10]
    email = g("email")[:120]
    phone = re.sub(r"[^\d]", "", g("phone"))[:15]
    comments = g("comments")[:500]
    miles_text = g("miles")
    acres_text = g("acres")
    if len(first) < 1:
        errors.append("First name is required.")
    if len(last) < 1:
        errors.append("Last name is required.")
    if len(community) < 2:
        errors.append("Nearest community (city / town / village) is required.")
    if len(landmark) < 3:
        errors.append("Enter an easily identifiable landmark or road intersection near the burn site.")
    if len(street) < 3:
        errors.append("Street address of the burn location is required.")
    if len(town) < 2:
        errors.append("Town / city of the burn location is required.")
    if len(zipcode) >= 5:
        zipcode = zipcode[:5]
    if not re.fullmatch(r"\d{5}", zipcode):
        errors.append("Enter a valid 5-digit ZIP code.")
    if not _EMAIL_RE.match(email):
        errors.append("Enter a valid email address (the permit confirmation is sent there).")
    if len(phone) < 10:
        errors.append("Enter a 10-digit phone number.")
    miles = None
    try:
        miles = float(miles_text)
        if not (0 < miles <= 60):
            errors.append("Miles from the landmark must be greater than 0 and no more than 60.")
    except (TypeError, ValueError):
        errors.append("Enter the number of miles from the landmark (e.g. 1.5).")
    acres = None
    try:
        acres = float(acres_text)
        if not (0 < acres <= 2000):
            errors.append("Acres to be burned must be greater than 0 (and at most 2000).")
    except (TypeError, ValueError):
        errors.append("Enter the number of acres to be burned (e.g. 0.25).")
    start = _mdy_to_date(g("datestart"))
    end = _mdy_to_date(g("dateend"))
    if start is None or end is None:
        errors.append("Choose valid start and end dates for the burn.")
    else:
        if end < start:
            errors.append("The end date must be on or after the start date.")
        base_day = today or date.today()
        if start < base_day:
            errors.append("The start date cannot be in the past.")
        if (end - base_day).days > 30:
            errors.append("Online N.C. Forest Service permits are valid for up to 30 days from today — choose a date within 30 days.")
        if allowed_dates:
            if date_to_portal(start) not in allowed_dates:
                errors.append(f"The county form does not offer {date_to_portal(start)} as a start date (available through {allowed_dates[-1]}).")
            if date_to_portal(end) not in allowed_dates:
                errors.append(f"The county form does not offer {date_to_portal(end)} as an end date (available through {allowed_dates[-1]}).")
    materials = [key for key, _ in MATERIALS if fields.get(key)]
    if not materials:
        errors.append("Select at least one thing you will burn (only plant growth is allowed).")
    data = {
        "first_name": first, "last_name": last, "community": community,
        "miles": f"{miles:g}" if miles is not None else miles_text,
        "landmark": landmark, "datestart": g("datestart"), "dateend": g("dateend"),
        "acres": f"{acres:g}" if acres is not None else acres_text, "comments": comments,
        "street": street, "town": town, "zipcode": zipcode, "email": email, "phone": phone,
    }
    for key in materials:
        data[key] = key
    return data, errors


def _submit(session: requests.Session, url: str, data: dict, timeout: float) -> requests.Response:
    # official form uses input names directly; the hidden county field is required too
    return session.post(urljoin(url, "permit_process.asp"), data=data, timeout=timeout, allow_redirects=True)


def _interpret_response(rr: requests.Response) -> PermitResult:
    soup = BeautifulSoup(rr.text, "lxml")
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = _clean(soup.get_text(" ", strip=True))
    low = text.lower()
    title = _clean(soup.title.get_text(" ", strip=True)) if soup.title else ""
    links = []
    for a in soup.find_all("a", href=True):
        href = urljoin(rr.url, a.get("href"))
        label = _clean(a.get_text(" ", strip=True)) or href
        if href not in [x[1] for x in links] and len(links) < 12:
            links.append((label[:70], href))
    permit_num = ""
    for pat in (
        r"permit\s*(?:number|no\.?|#|id)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-]{2,})",
        r"(?:authorization|confirmation)\s*(?:number|no\.?|#|code)\s*[:#]?\s*([A-Z0-9][A-Z0-9\-]{2,})",
        r"permit\s+([A-Z0-9]{6,})",
    ):
        m = re.search(pat, text, re.I)
        if m:
            permit_num = m.group(1).strip()
            break
    success_markers = ("permit number", "permit no", "permit #", "permit has been issued", "permit is issued",
                      "your permit", "burn permit", "is valid", "valid for", "expiration date", "expires", "authorized",
                      "print permit", "print your permit", "confirmation")
    error_markers = ("not valid", "invalid", "error", "must be", "please enter", "please provide", "required",
                     "denied", "cannot be", "could not", "try again", "not allowed", "outside", "exceeds",
                     "incorrect", "failed")
    has_success = any(k in low for k in ("permit number", "permit no", "permit #", "permit has been issued",
                                         "permit is issued", "your permit has", "print your permit",
                                         "burn permit number", "authorization number"))
    has_error = any(k in low for k in ("not valid", "invalid", "error", "please enter", "please provide",
                                       "is required", "denied", "could not", "try again", "not allowed",
                                       "must be", "failed", "outside the"))
    result = PermitResult(county="", response_url=rr.url, response_title=title, response_text=text[:4000],
                          permit_number=permit_num, links=links)
    if has_success and not has_error:
        result.ok = True
        result.status = "issued"
        result.message = f"Permit issued by the N.C. Forest Service{(' — permit #' + permit_num) if permit_num else ''}."
    elif has_error and not has_success:
        result.ok = False
        result.status = "rejected"
        # keep the server's explanation (first part of the page text)
        result.message = text[:900] or "The N.C. Forest Service did not accept the application."
    else:
        # Unknown page shape: don't claim success or failure — show the official response.
        result.ok = bool(has_success)
        result.status = "issued" if has_success else "review"
        result.message = ("Application submitted — review the official N.C. Forest Service response below." if not has_success
                          else f"Permit issued{(' — permit #' + permit_num) if permit_num else ''}.")
    return result


def request_permit(fields: dict, certification: bool = False, timeout: float = 28,
                   proxy: Optional[str] = None, allowed_dates: Optional[list[str]] = None,
                   session: Optional[requests.Session] = None) -> PermitResult:
    """Validate and submit the user's burning-permit application to the official NCFS service."""
    t0 = time.monotonic()
    county = _fmt_slug(fields.get("county") or "Rowan")
    result = PermitResult(county=county)
    if not county:
        result.errors = ["Choose a North Carolina county where you will burn."]
        result.message = result.errors[0]
        return result
    if not certification:
        result.errors = ["You must certify that the information is true and that you will follow the burning rules before submitting."]
        result.message = result.errors[0]
        return result
    data, errors = prepare_permit(fields, allowed_dates=allowed_dates)
    if errors:
        result.errors = errors
        result.message = " ".join(errors)
        return result
    t = min(45.0, max(10.0, timeout))
    try:
        form = fetch_form(county, timeout=min(20.0, t), session=session)
    except BurnPermitError as exc:
        result.message = str(exc)
        result.errors = [str(exc)]
        result.elapsed = time.monotonic() - t0
        return result
    # Validate against the actual date options the official form is offering right now.
    if form.get("dates"):
        if data["datestart"] not in form["dates"]:
            msg = f"The official form is not offering {data['datestart']} as a start date right now (available {form['dates'][0]} – {form['dates'][-1]})."
            result.errors = [msg]
            result.message = msg
            return result
        if data["dateend"] not in form["dates"]:
            msg = f"The official form is not offering {data['dateend']} as an end date right now (available {form['dates'][0]} – {form['dates'][-1]})."
            result.errors = [msg]
            result.message = msg
            return result
    payload = {"county": county, **data}
    try:
        rr = _submit(form["session"], form["url"], payload, t)
        rr.raise_for_status()
    except Exception as exc:
        result.message = f"Submitting to the N.C. Forest Service failed: {type(exc).__name__}: {str(exc)[:120]}"
        result.errors = [result.message]
        result.elapsed = time.monotonic() - t0
        return result
    out = _interpret_response(rr)
    out.county = county
    out.elapsed = time.monotonic() - t0
    return out


def safety_checklist() -> list[str]:
    return [
        "Check the weather — don't burn on dry or windy days, and postpone if wind gusts or a wind shift are forecast.",
        "Check for any burn ban: the N.C. Forest Service, NC Division of Air Quality or local officials can ban burning.",
        "Only plant growth may be burned — never household trash, plastic, tires, construction debris or chemicals (15A NCAC 2D.1900).",
        "Clear a control line to bare mineral soil around the pile, keep a water hose/shovel/rake ready, and stay with the fire until it is completely out.",
        "Check local rules — inside a city or town (Rowan County) contact the municipal office / Fire Marshal; some areas require a local permit or ban burning.",
        "Keep smoke and flames away from structures, power lines and roads; never leave a fire unattended.",
        "The permit does not relieve you of liability for damage or of following air-quality and fire laws.",
    ]
