"""Live court case lookup by case number, person's name or keyword.

Keyless sources:

* **CourtListener** (Free Law Project, https://www.courtlistener.com) — search
  federal and state court opinions and RECAP dockets/case documents from the
  public search page (HTML parsing; no API token needed).
* **NC Appellate Courts eFiling site** (https://www.ncappellatecourts.org) —
  official search of Supreme Court of North Carolina and NC Court of Appeals
  dockets and filed documents by docket number or party name.
* Official links for trial-court records: NC eCourts Portal (Tyler) and Clerk
  of Superior Court (trial-level case files are not available through a keyless
  public API, so the app opens the official search and also surfaces NC DAC
  sentences on the Offenders page).
"""
from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import quote, urljoin

import requests
from bs4 import BeautifulSoup

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
ENDPOINTS: dict[str, str] = {
    "courtlistener": "https://www.courtlistener.com/",
    "ncappellate": "https://www.ncappellatecourts.org",
    "ecourts": "https://portal-nc.tylertech.cloud/Portal/",
    "nccourts_records": "https://www.nccourts.gov/help-topics/court-records",
}
TRIAL_COURT_NOTE = (
    "Trial-court case files (criminal, civil, estates) live in the NC eCourts Portal "
    "(portal-nc.tylertech.cloud/Portal) and county Clerk of Superior Court offices. "
    "They need an interactive name/case-number search and are not exposed through a keyless public API — "
    "open the official portal below. Criminal sentences and incarceration are also on the Offenders page (NC DAC)."
)


@dataclass
class CourtHit:
    title: str
    snippet: str = ""
    source: str = ""
    kind: str = ""
    date: str = ""
    url: str = ""
    docket: str = ""
    court: str = ""
    status: str = ""
    citation: str = ""
    docket_sheet_url: str = ""
    orders_url: str = ""
    extra_links: list = field(default_factory=list)


def _clean(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _headers(json_ok: bool = False) -> dict:
    h = {"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"}
    if json_ok:
        h["Accept"] = "application/json, text/plain, */*"
    return h


def _clip(text: str, limit: int = 320) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _proxies(proxy: Optional[str]):
    return {"http": proxy, "https": proxy} if proxy else None


def looks_like_docket(query: str) -> bool:
    """True for common docket/case number shapes (NC appellate, federal, state)."""
    q = _clean(query).upper().replace(" ", "")
    if not q:
        return False
    patterns = (
        r"^[A-Z]{1,4}\d{2,4}-\d{1,6}$",          # NC appellate: 23-456, P26-876, COA23-123
        r"^\d{1,2}[-:][A-Z]{2,4}-\d{1,6}$",        # COA23-456 style
        r"^\d{1,2}-\d{1,6}$",                      # 23-456
        r"^\d:\d{2}-(?:CV|CR|BK|MJ|MD|MC|AP|CIV|CRIM)-\d+$",  # federal: 5:24-cv-00123
        r"^[A-Z]{2,5}-\d{2}-\d{1,6}$",             # e.g. CR-2024-00123
    )
    return any(re.match(p, q) for p in patterns)


# ---------------------------------------------------------------------------
# CourtListener (HTML search results)
# ---------------------------------------------------------------------------
def parse_courtlistener(html: str) -> list[CourtHit]:
    soup = BeautifulSoup(html or "", "lxml")
    hits: list[CourtHit] = []
    for art in soup.find_all("article"):
        a = art.select_one("a.visitable") or art.find("a", href=True)
        if a is None:
            continue
        href = a.get("href") or ""
        title = _clean(a.get_text(" ", strip=True))
        if not title:
            continue
        url = urljoin(ENDPOINTS["courtlistener"], href).split("?")[0]
        meta: dict[str, str] = {}
        for hdr in art.select(".meta-data-header"):
            label = _clean(hdr.get_text(" ", strip=True)).rstrip(":").lower()
            sib = hdr.find_next_sibling()
            if sib is not None:
                meta.setdefault(label, _clean(sib.get_text(" ", strip=True)))
        snippet = ""
        p = art.find("p")
        if p is not None:
            snippet = _clean(p.get_text(" ", strip=True))
        if not snippet:
            # RECAP cards sometimes keep the summary in the last bottom div.
            for div in art.select("div.bottom"):
                txt = _clean(div.get_text(" ", strip=True))
                if len(txt) > 60 and "cited by" not in txt.lower():
                    snippet = txt
                    break
        if "/opinion/" in href:
            kind = "Opinion"
        elif "/docket/" in href or "/recap/" in href:
            kind = "Docket / case documents"
        elif "/oral-argument/" in href:
            kind = "Oral argument"
        else:
            kind = "Case"
        hits.append(CourtHit(
            title=title,
            snippet=_clip(snippet, 360) if snippet else _clean(" · ".join(x for x in (meta.get("citations", ""), meta.get("status", "")) if x)),
            source="CourtListener", kind=kind, date=meta.get("date filed", ""), url=url,
            docket=meta.get("docket number", ""), court=meta.get("court", ""),
            status=meta.get("status", ""), citation=meta.get("citations", ""),
        ))
    return hits


def search_courtlistener(query: str, kind: str = "opinions", limit: int = 10, timeout: float = 24,
                         proxy: Optional[str] = None) -> list[CourtHit]:
    r = requests.get(ENDPOINTS["courtlistener"], params={"q": _clean(query), "type": "o" if kind == "opinions" else "r"},
                     headers=_headers(), timeout=min(40.0, max(8.0, timeout)), proxies=_proxies(proxy))
    if r.status_code == 403:
        raise RuntimeError("CourtListener blocked the request (HTTP 403)")
    r.raise_for_status()
    return parse_courtlistener(r.text)[:limit]


# ---------------------------------------------------------------------------
# NC Appellate Courts
# ---------------------------------------------------------------------------
def parse_ncappellate(html: str) -> tuple[int, list[CourtHit]]:
    soup = BeautifulSoup(html or "", "lxml")
    text = _clean(soup.get_text(" ", strip=True))
    m = re.search(r"([\d,]+)\s+results?\b", text, re.I)
    total = int(m.group(1).replace(",", "")) if m else 0
    hits: list[CourtHit] = []
    for el in soup.find_all(["h4", "a"]):
        if el.name == "h4":
            htxt = _clean(el.get_text(" ", strip=True))
            mm = re.match(r"^([A-Za-z0-9]+(?:-[A-Za-z0-9]+)+)\s*:\s*(.+)$", htxt)
            if not mm:
                continue
            docket, title = mm.group(1), _clean(mm.group(2))
            restricted = "restricted case" in title.lower()
            url = f"{ENDPOINTS['ncappellate']}/search-results.php?sDocketSearch={quote(docket)}&exact=1"
            hits.append(CourtHit(
                title=f"{docket} — {title}", snippet="",
                source="NC Appellate Courts eFiling", kind="Appellate case",
                date="", url=url, docket=docket, court="NC Supreme Court / Court of Appeals",
                status="Restricted (not available online)" if restricted else "Public docket",
            ))
        elif hits:
            href = el.get("href") or ""
            label = _clean(el.get_text(" ", strip=True))
            hit = hits[-1]
            if "dockets.php" in href and not hit.docket_sheet_url:
                hit.docket_sheet_url = urljoin(ENDPOINTS["ncappellate"], href)
            elif "orders.php" in href and not hit.orders_url:
                hit.orders_url = urljoin(ENDPOINTS["ncappellate"], href)
            elif "show-file.php" in href or label.lower().startswith(("opinion", "motion", "response", "brief", "petition", "record", "notice", "order")):
                if len(hit.extra_links) < 8:
                    hit.extra_links.append(f"{label[:70]} — {urljoin(ENDPOINTS['ncappellate'], href)}")
    return total, hits


def search_ncappellate(query: str, limit: int = 12, timeout: float = 38, proxy: Optional[str] = None) -> tuple[int, list[CourtHit]]:
    q = _clean(query)
    params = {"exact": "0"}
    if looks_like_docket(q):
        params = {"sDocketSearch": q.upper(), "exact": "1"}
    else:
        params["party"] = q
    r = requests.get(f"{ENDPOINTS['ncappellate']}/search-results.php", params=params,
                     headers=_headers(), timeout=min(60.0, max(12.0, timeout)), proxies=_proxies(proxy))
    r.raise_for_status()
    if "Just a moment" in r.text[:3000] and "Search Results" not in r.text:
        raise RuntimeError("NC Appellate Courts site is behind a browser challenge right now")
    total, hits = parse_ncappellate(r.text)
    return total, hits[:limit]


# ---------------------------------------------------------------------------
# Combined lookup
# ---------------------------------------------------------------------------
@dataclass
class CourtResult:
    query: str = ""
    docket_mode: bool = False
    opinions: list = field(default_factory=list)
    dockets: list = field(default_factory=list)
    nc_appellate: list = field(default_factory=list)
    nc_total: int = 0
    errors: list = field(default_factory=list)
    elapsed: float = 0.0

    def all_hits(self) -> list[CourtHit]:
        return list(self.nc_appellate) + list(self.opinions) + list(self.dockets)

    def context_text(self, limit: int = 4500) -> str:
        """Compact text block used as AI research context."""
        lines = [f"Court case lookup for: {self.query}" + (" (docket/case number)" if self.docket_mode else " (name / keyword)")]
        if self.errors:
            lines.append("Source errors: " + "; ".join(self.errors))
        def add(label: str, items: list[CourtHit], note: str = ""):
            if not items:
                return
            lines.append(f"\n{label} ({len(items)} shown{', ' + note if note else ''}):")
            for h in items[:8]:
                bits = [h.title]
                if h.docket:
                    bits.append(f"docket {h.docket}")
                if h.date:
                    bits.append(str(h.date))
                if h.citation:
                    bits.append(str(h.citation))
                if h.court:
                    bits.append(str(h.court))
                if h.status:
                    bits.append(str(h.status))
                lines.append("- " + " · ".join(bits) + (f" — {h.url}" if h.url else ""))
                if h.snippet:
                    lines.append(f"  {h.snippet[:220]}")
        add("NC Appellate Courts", self.nc_appellate, f"{self.nc_total} total results")
        add("CourtListener opinions", self.opinions)
        add("CourtListener dockets / RECAP", self.dockets)
        lines.append("\nTrial court note: " + TRIAL_COURT_NOTE)
        return "\n".join(lines)[:limit]


def lookup_cases(query: str, timeout: float = 30, proxy: Optional[str] = None,
                 include_courtlistener: bool = True) -> CourtResult:
    """Search NC appellate dockets, CourtListener opinions and RECAP dockets in parallel."""
    q = _clean(query)
    result = CourtResult(query=q, docket_mode=looks_like_docket(q))
    if not q:
        result.errors.append("Enter a case number, a person's name, or keywords.")
        return result
    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="sherlock-courts") as ex:
        f_nc = ex.submit(search_ncappellate, q, 12, max(timeout, 20), proxy)
        f_op = ex.submit(search_courtlistener, q, "opinions", 10, timeout, proxy) if include_courtlistener else None
        f_dk = ex.submit(search_courtlistener, q, "dockets", 10, timeout, proxy) if include_courtlistener else None
        try:
            total, hits = f_nc.result()
            result.nc_total, result.nc_appellate = total, hits
        except Exception as exc:
            result.errors.append(f"NC Appellate Courts: {type(exc).__name__}: {str(exc)[:120]}")
        if f_op is not None:
            try:
                result.opinions = f_op.result()
            except Exception as exc:
                result.errors.append(f"CourtListener opinions: {type(exc).__name__}: {str(exc)[:120]}")
        if f_dk is not None:
            try:
                result.dockets = f_dk.result()
            except Exception as exc:
                result.errors.append(f"CourtListener dockets: {type(exc).__name__}: {str(exc)[:120]}")
    result.elapsed = time.monotonic() - t0
    return result
