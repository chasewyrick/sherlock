"""Register of Deeds / recorder-of-deeds document lookup (living wills, deeds, powers of attorney…).

Built-in live portal
--------------------
**Rowan County, North Carolina Register of Deeds** runs Cott Systems *eSearch*
(https://rod.rowancountync.gov).  Its guest (no-account) index search is driven
live by :class:`CottClient`: accept the guest login, open *Quick Name Search*,
post the name / index type / filed-date range and parse the result grid
(recorded date, index, document kind, grantors, grantees, description, book/page,
reference).  The same client works for any other county that uses the same Cott
eSearch "v4" portal — users can add their own state / city / county portal in
the app and enter its Cott base URL to enable in-app searches there too.

Other counties / states
-----------------------
Portals that are not Cott-based are still kept in the user's directory with
their official search URL (open in browser).  Users can add any state, county /
city and portal URL; entries persist in ``deeds_portals.json`` in the app data
directory.  This module never bypasses a portal's login or paywall: it only
uses the free public guest index search where the county offers one.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from typing import Callable, Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from . import resources
from . import lawupdates  # US_STATES

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
ENDPOINTS: dict[str, str] = {
    "rowan": "https://rod.rowancountync.gov",
    "rowan_public": "https://www.rowancountync.gov/423/Burning-Permit",
}
CUSTOM_FILE = "deeds_portals.json"
SELECTED_FILE = "deeds_selected.json"
COTT_PATH = "/external/LandRecords/protected/v4"
COTT_LOGIN = "/external/User/Login.aspx?ReturnUrl=%2FExternal%2F"

INDEX_TYPES = [
    ("CRP", "Consolidated Real Property (current deeds, POAs, declarations)"),
    ("", "All index types"),
    ("LAN", "Land Records 1975–1994 (historical)"),
    ("MAR", "Marriage records"),
    ("DTH", "Death records"),
    ("BTH", "Birth records"),
    ("DEL", "Delayed births"),
    ("UCC", "UCC filings"),
]

ADVANCE_KEYWORDS = (
    "LIVING WILL", "ADVANCE", "ADV DIRECT", "ADV DIR", "HEALTH CARE", "HEALTHCARE", "PHYSICIAN",
    "LIFE SUPPORT", "RIGHT TO DIE", "DECLARATION", "HCPOA", "MEDICAL", "COMFORT CARE", "DNR",
)
ADVANCE_KINDS = {"P/A", "DECL", "DECL/", "WILL", "WILL/", "WILL", "MISC", "MISC/"}

BUILTIN_PORTALS: list[dict] = [
    {
        "id": "rowan-nc", "name": "Rowan County Register of Deeds (NC)", "state": "NC",
        "county": "Rowan", "city": "Salisbury", "url": "https://rod.rowancountync.gov/",
        "search_url": "https://rod.rowancountync.gov/", "cott_base": "https://rod.rowancountync.gov",
        "live": True, "builtin": True,
        "note": "Cott eSearch guest access · live in-app name, date-range and index search · deeds, deeds of trust, powers of attorney, declarations and other recorded documents. Document images may require a paid copy from the Register of Deeds.",
    },
    {
        "id": "nc-statutes-advance", "name": "NC Advance Directives statutes (Ch. 32A) — NC General Assembly", "state": "NC",
        "county": "", "city": "", "url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_32A.html",
        "search_url": "https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/ByChapter/Chapter_32A.html", "cott_base": "",
        "live": False, "builtin": True,
        "note": "Official text of North Carolina's advance directives laws (living wills, health care powers of attorney, natural death). Reference only — opens in your browser.",
    },
    {
        "id": "nc-county-rod-finder", "name": "Find another North Carolina county Register of Deeds", "state": "NC",
        "county": "", "city": "",
        "url": "https://www.google.com/search?q=North+Carolina+county+Register+of+Deeds+online+records+search",
        "search_url": "https://www.google.com/search?q=North+Carolina+county+Register+of+Deeds+online+records+search", "cott_base": "",
        "live": False, "builtin": True,
        "note": "Directory search for the 100 NC county Register of Deeds offices. Add your county's portal under “Add your own Register of Deeds” to keep it here.",
    },
    {
        "id": "us-recorder-finder", "name": "Find your county recorder / Register of Deeds (any U.S. state)", "state": "US",
        "county": "", "city": "",
        "url": "https://www.google.com/search?q=county+recorder+of+deeds+official+records+search",
        "search_url": "https://www.google.com/search?q=county+recorder+of+deeds+official+records+search", "cott_base": "",
        "live": False, "builtin": True,
        "note": "Use this to locate your county's official recorded-documents portal, then add it to the app with its state, city/county and URL.",
    },
]


class DeedsError(Exception):
    """User-presentable error from a register-of-deeds portal."""


def _clean(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _clip(text: str, limit: int = 360) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------------------
# Portal directory persistence
# ---------------------------------------------------------------------------
def _custom_path():
    return resources.data_dir() / CUSTOM_FILE


def _selected_path():
    return resources.data_dir() / SELECTED_FILE


def load_custom_portals() -> list[dict]:
    try:
        data = json.loads(_custom_path().read_text(encoding="utf-8"))
        return [p for p in data if isinstance(p, dict) and p.get("id") and p.get("url")] if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save_custom(portals: list[dict]) -> None:
    try:
        _custom_path().write_text(json.dumps(portals[:80], indent=2), encoding="utf-8")
    except OSError:
        pass


def all_portals() -> list[dict]:
    out = [dict(p) for p in BUILTIN_PORTALS]
    out.extend(dict(p, custom=True) for p in load_custom_portals())
    return out


def get_portal(portal_id: str) -> Optional[dict]:
    for p in all_portals():
        if p.get("id") == portal_id:
            return p
    return None


def selected_portal() -> dict:
    try:
        pid = json.loads(_selected_path().read_text(encoding="utf-8")).get("id")
    except (OSError, ValueError, AttributeError):
        pid = None
    return get_portal(pid) or all_portals()[0]


def save_selected_portal(portal_id: str) -> None:
    if not get_portal(portal_id):
        return
    try:
        _selected_path().write_text(json.dumps({"id": portal_id}), encoding="utf-8")
    except OSError:
        pass


def _norm_url(url: str) -> str:
    url = _clean(url)
    if url and not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    return url


def add_custom_portal(name: str, state: str, county: str, city: str, url: str,
                      cott_base: str = "", note: str = "") -> tuple[Optional[dict], str]:
    name = _clean(name)
    if not name:
        return None, "Give the portal a name (e.g. “Wake County Register of Deeds”)."
    st = (state or "").strip().upper()
    if st not in lawupdates.US_STATES:
        return None, "Choose a U.S. state."
    url = _norm_url(url)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None, "Enter the official search URL starting with http:// or https://"
    cott = _norm_url(cott_base) if _clean(cott_base) else ""
    if cott and (urlparse(cott).scheme not in ("http", "https") or not urlparse(cott).netloc):
        return None, "The Cott eSearch base URL must be a valid http(s) URL (leave it blank if unsure)."
    county = _clean(county).replace(" County", "")[:60]
    city = _clean(city)[:60]
    pid = "custom-" + hashlib.md5(f"{st}|{county}|{city}|{name}|{url}".encode("utf-8")).hexdigest()[:10]
    existing = [p for p in load_custom_portals() if p.get("id") != pid]
    if any(p.get("url") == url and p.get("id") != pid for p in existing):
        return None, "That portal URL is already in your directory."
    portal = {
        "id": pid, "name": name[:100], "state": st, "county": county, "city": city,
        "url": url, "search_url": url, "cott_base": cott, "live": bool(cott), "custom": True,
        "note": _clean(note)[:300] or ("Cott eSearch portal — live in-app search enabled." if cott else "Opens the official portal in your browser."),
    }
    existing.insert(0, portal)
    _save_custom(existing)
    return portal, ""


def remove_custom_portal(portal_id: str) -> None:
    remaining = [p for p in load_custom_portals() if p.get("id") != portal_id]
    _save_custom(remaining)
    if selected_portal().get("id") == portal_id:
        try:
            _selected_path().unlink()
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Cott Systems eSearch client
# ---------------------------------------------------------------------------
def _form_data(soup, overrides: dict | None = None, checks: tuple = (), submit_suffix: str = "",
               event_target: str = "") -> dict:
    form = soup.find("form")
    if form is None:
        raise DeedsError("The portal page did not contain a search form.")
    data: dict[str, str] = {}
    for i in form.find_all("input"):
        nm = i.get("name")
        typ = (i.get("type") or "text").lower()
        if not nm:
            continue
        if typ in ("submit", "image", "button", "reset"):
            continue
        if typ in ("checkbox", "radio"):
            if i.has_attr("checked") or nm in checks:
                data[nm] = i.get("value") or "on"
            continue
        data[nm] = i.get("value") or ""
    for sel in form.find_all("select"):
        nm = sel.get("name")
        if not nm:
            continue
        opt = sel.find("option", selected=True) or sel.find("option")
        data[nm] = (opt.get("value") if opt is not None else "") or ""
    if overrides:
        names = list(data.keys()) + [i.get("name") for i in form.find_all(["input", "select"]) if i.get("name")]
        for key, value in overrides.items():
            matches = [n for n in names if n and n.endswith(key)]
            target = matches[0] if matches else key
            if value is None:
                data.pop(target, None)
            else:
                data[target] = value
    if event_target:
        data["__EVENTTARGET"] = event_target
        data["__EVENTARGUMENT"] = ""
    if submit_suffix:
        for i in form.find_all("input"):
            if (i.get("name") or "").endswith(submit_suffix):
                data[i.get("name")] = i.get("value") or "Search"
                break
    return data


def parse_cott_results(html: str) -> dict:
    """Parse a Cott eSearch results page into total, rows and a status message."""
    soup = BeautifulSoup(html or "", "lxml")
    for tag in soup(["script", "style"]):
        tag.decompose()
    text = _clean(soup.get_text(" ", strip=True))
    total = 0
    m = re.search(r"returned\s+([\d,]+)\s+results?", text, re.I)
    if m:
        total = int(m.group(1).replace(",", ""))
    message = ""
    low = text.lower()
    if "more than the maximum" in low:
        message = ("Too many results — the county portal limits result counts. Add a first name, choose an index type or set a filed-date range.")
    elif re.search(r"returned\s+0\s+results?", low) or "no records" in low or "no results" in low:
        message = "No recorded documents matched that search on the county portal."
    elif any(k in low for k in ("please enter", "must enter", "invalid date", "at least one")):
        snippet = re.search(r"(please enter[^.]{0,100}|must enter[^.]{0,100}|invalid date[^.]{0,100}|at least one[^.]{0,100})", low)
        if snippet and total == 0:
            message = _clean(snippet.group(1)).capitalize() + "."
    grid = None
    for tbl in soup.find_all("table", id=True):
        if (tbl.get("id") or "").lower().endswith("cpgvinstruments"):
            grid = tbl
            break
    rows: list[dict] = []
    if grid is not None:
        for tr in grid.find_all("tr"):
            tds = tr.find_all("td", recursive=False)
            if len(tds) < 10:
                continue
            cells = [_clean(td.get_text(" ", strip=True)) for td in tds]
            if not cells[0].isdigit() or not re.match(r"^\d{1,2}/\d{1,2}/\d{4}$", cells[1] or ""):
                continue

            def multi(td) -> list[str]:
                vals: list[str] = []
                for itr in td.find_all("tr"):
                    v = _clean(itr.get_text(" ", strip=True))
                    if v and v not in vals:
                        vals.append(v)
                if not vals:
                    v = _clean(td.get_text(" ", strip=True))
                    if v:
                        vals.append(v)
                return vals

            rows.append({
                "row": cells[0],
                "date": cells[1],
                "index": cells[2],
                "kind": cells[3],
                "grantors": multi(tds[4]),
                "grantees": multi(tds[5]),
                "description": cells[6] if len(cells) > 6 else "",
                "license": cells[7] if len(cells) > 7 else "",
                "book_page": cells[8] if len(cells) > 8 else "",
                "ref": cells[9] if len(cells) > 9 else "",
                "amount": cells[10] if len(cells) > 10 else "",
            })
    return {"total": total, "rows": rows, "message": message}


def is_advance_doc(row: dict) -> bool:
    """Best-effort match for living wills / advance directives / health-care POAs in an index row."""
    hay = f"{row.get('kind', '')} {row.get('description', '')} {row.get('grantors', '')} {row.get('grantees', '')}".upper()
    if any(k in hay for k in ADVANCE_KEYWORDS):
        return True
    kind = (row.get("kind") or "").upper().strip()
    # P/A (power of attorney) and DECL (declaration) are commonly where advance
    # directives/living wills are indexed when the description itself is blank.
    return kind in {"P/A", "DECL", "WILL"}


class CottClient:
    """Minimal public-guest client for Cott Systems eSearch v4 portals."""

    def __init__(self, base: str, timeout: float = 35, proxy: Optional[str] = None):
        self.base = _norm_url(base).rstrip("/")
        self.timeout = min(60.0, max(10.0, float(timeout)))
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        })
        if proxy:
            self.session.proxies = {"http": proxy, "https": proxy}
        self._guest_done = False

    def guest_login(self) -> None:
        if self._guest_done:
            return
        try:
            r = self.session.get(self.base + "/", timeout=self.timeout)
            r.raise_for_status()
        except Exception as exc:
            raise DeedsError(f"Could not reach the Register of Deeds portal ({type(exc).__name__}).")
        soup = BeautifulSoup(r.text, "lxml")
        form = soup.find("form")
        if form is None:
            raise DeedsError("The Register of Deeds portal did not show its sign-in page.")
        data: dict[str, str] = {}
        guest_name = ""
        for i in form.find_all("input"):
            nm = i.get("name") or ""
            typ = (i.get("type") or "text").lower()
            if typ == "hidden":
                data[nm] = i.get("value") or ""
            elif typ == "submit" and "guestlogin" in nm.lower().replace("$", "").replace("_", ""):
                guest_name = nm
                data[nm] = i.get("value") or "Guest Login"
        if not guest_name:
            raise DeedsError("This portal does not offer a guest login, so live in-app search is not available — open its official search site instead.")
        action = urljoin(r.url, form.get("action") or r.url)
        try:
            r2 = self.session.post(action, data=data, timeout=self.timeout, allow_redirects=True)
            r2.raise_for_status()
        except Exception as exc:
            raise DeedsError(f"Guest login to the portal failed ({type(exc).__name__}).")
        if "Quick Name Search" not in r2.text and "SrchName.aspx" not in r2.url:
            raise DeedsError("The portal did not accept guest access right now. Open the official search site in your browser instead.")
        self._guest_done = True

    def quick_search(self, last: str, first: str = "", date_from: str = "", date_to: str = "",
                     index_type: str = "CRP", sort: str = "Date Descending",
                     limit_rows: int = 150) -> dict:
        self.guest_login()
        url = f"{self.base}{COTT_PATH}/SrchName.aspx"
        try:
            r = self.session.get(url, timeout=self.timeout)
            r.raise_for_status()
        except Exception as exc:
            raise DeedsError(f"Could not open the portal's Quick Name Search ({type(exc).__name__}).")
        soup = BeautifulSoup(r.text, "lxml")
        overrides = {
            "txtFirmSurname": _clean(last).upper(),
            "txtGivenName": _clean(first).upper(),
            "ddlWildcardLast": "0", "ddlWildcardFirst": "0",
            "ddlSide": "-1", "ddlType": "-1", "ddlIndexType": index_type or "",
            "txtFiledFrom": _clean(date_from), "txtFiledThru": _clean(date_to),
            "ddlSortDir": sort,
        }
        data = _form_data(soup, overrides, submit_suffix="ucSrchNames$btnInstruments")
        try:
            rr = self.session.post(r.url, data=data, timeout=max(self.timeout, 45.0), allow_redirects=True)
            rr.raise_for_status()
        except Exception as exc:
            raise DeedsError(f"The portal search request failed ({type(exc).__name__}).")
        parsed = parse_cott_results(rr.text)
        parsed["rows"] = parsed["rows"][:limit_rows]
        parsed["portal_url"] = self.base + "/"
        return parsed


def _parse_name(query: str, first_name: str = "") -> tuple[str, str]:
    q = _clean(query)
    first = _clean(first_name)
    if first:
        return q.rstrip(","), first
    if "," in q:
        last, fst = [p.strip() for p in q.split(",", 1)]
        return last, fst.split(" ")[0] if fst else ""
    parts = q.split()
    if len(parts) <= 1:
        return q, ""
    return parts[-1], " ".join(parts[:-1])


def search_deeds(portal_id: str, query: str, first_name: str = "", filter_advance: bool = False,
                 date_from: str = "", date_to: str = "", index_type: str = "CRP",
                 timeout: float = 35, proxy: Optional[str] = None) -> dict:
    """Search recorded documents live on a Cott-based portal (if enabled)."""
    portal = get_portal(portal_id)
    if portal is None:
        return {"ok": False, "rows": [], "all_rows": [], "total": 0, "message": "Portal not found.", "portal": None}
    q = _clean(query)
    if not q and not _clean(first_name):
        return {"ok": False, "rows": [], "all_rows": [], "total": 0,
                "message": "Enter a person's name (for example “Smith, John” or “John Smith”).", "portal": portal}
    base_url = portal.get("cott_base") or ""
    base = {"portal": portal, "query": q, "filter_advance": filter_advance, "date_from": date_from,
            "date_to": date_to, "index_type": index_type, "ok": False, "rows": [], "all_rows": [],
            "total": 0, "message": "", "elapsed": 0.0, "name": {"last": "", "first": ""}}
    if not base_url:
        base["message"] = "Live in-app search is not enabled for this portal — press “Open official search site” to search there."
        return base
    last, first = _parse_name(q, first_name)
    base["name"] = {"last": last, "first": first}
    t0 = time.monotonic()
    try:
        client = CottClient(base_url, timeout=timeout, proxy=proxy)
        parsed = client.quick_search(last, first, date_from=date_from, date_to=date_to, index_type=index_type)
    except DeedsError as exc:
        base["message"] = str(exc)
        base["elapsed"] = time.monotonic() - t0
        return base
    except Exception as exc:
        base["message"] = f"Search failed: {type(exc).__name__}: {str(exc)[:120]}"
        base["elapsed"] = time.monotonic() - t0
        return base
    base["elapsed"] = time.monotonic() - t0
    all_rows = parsed["rows"]
    total = parsed["total"] or len(all_rows)
    base["all_rows"] = all_rows
    base["total"] = total
    base["message"] = parsed["message"]
    rows = all_rows
    if filter_advance:
        rows = [r for r in all_rows if is_advance_doc(r)]
        if not rows and all_rows and not base["message"]:
            base["message"] = (f"{len(all_rows)} document(s) matched that name, but none are indexed as a living will / power of attorney / declaration "
                               "in the public index. Turn off the “Living wills & advance directives” filter to see every recorded document, "
                               "or contact the Register of Deeds for a certified copy search.")
    base["rows"] = rows
    base["ok"] = True
    if not base["message"] and not rows:
        base["message"] = "No recorded documents matched that search."
    return base


def row_title(row: dict) -> str:
    kind = row.get("kind") or "Document"
    book = row.get("book_page") or ""
    return f"{kind} · {row.get('date') or 'n.d.'}" + (f" · Book/Page {book}" if book else "")


def row_detail(row: dict) -> str:
    parts = []
    if row.get("grantors"):
        parts.append("Grantor: " + "; ".join(row["grantors"][:4]))
    if row.get("grantees"):
        parts.append("Grantee: " + "; ".join(row["grantees"][:4]))
    if row.get("description"):
        parts.append("Description: " + row["description"])
    if row.get("book_page"):
        parts.append("Book/Page: " + row["book_page"])
    if row.get("ref"):
        parts.append("Ref: " + row["ref"])
    if row.get("amount"):
        parts.append("Consideration: " + row["amount"])
    flag = "living will / advance directive / POA match" if is_advance_doc(row) else ""
    if flag:
        parts.append("⚑ " + flag)
    return " · ".join(parts)


def deeds_context_text(result: dict, limit: int = 3800) -> str:
    """Compact block attached to the AI Lawyer for grounded answers."""
    if not result:
        return ""
    portal = result.get("portal") or {}
    lines = [f"Register of Deeds search — {portal.get('name', 'portal')} ({portal.get('county', '')} {portal.get('state', '')}). "
             f"Query: {result.get('query', '')} (first name: {result.get('name', {}).get('first', '')}); "
             f"filter living wills/advance directives: {'on' if result.get('filter_advance') else 'off'}; "
             f"total index matches: {result.get('total', 0)}; shown: {len(result.get('rows') or [])}."]
    if result.get("message"):
        lines.append("Portal message: " + str(result["message"])[:300])
    for i, row in enumerate((result.get("rows") or [])[:12], 1):
        lines.append(f"{i}. {row_title(row)} — {row_detail(row)}")
    if result.get("filter_advance"):
        lines.append("Note: the advance-directive filter flags rows whose index kind is P/A, DECL or WILL, or whose description mentions living will / advance directive / health care / physician / life support.")
    lines.append("Recorded index entries are not the full document text; certified copies come from the Register of Deeds. "
                 "A living will (advance directive) is a healthcare document — confirm the person's current wishes and any revocation with the family/attending physician and the Register of Deeds.")
    return "\n".join(lines)[:limit]
