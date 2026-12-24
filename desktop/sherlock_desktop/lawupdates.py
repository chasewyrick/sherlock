"""Live law-update feed for a city / county / state and the whole U.S.

Sources (all keyless, live):

* **Google News RSS** — recent news coverage about new gun laws, driving laws,
  criminal/property/consumer/civil-rights rules for the chosen local area
  (county or city + state), the state, and the nation.  The feed is restricted
  to recent items with update keywords ("law", "bill", "signed", "rule", ...).
* **Federal Register API** — official newest federal rules, proposed rules and
  notices for each topic.
* Official lookup links (Federal Register, Congress.gov, eCFR, NC General
  Assembly, NC courts) for verifying primary sources.

The user's chosen location is saved in ``location.json`` in the app data dir.
"""
from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable, Optional
from urllib.parse import quote

import requests

from . import resources

USER_AGENT = "SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)"
ENDPOINTS: dict[str, str] = {
    "gnews": "https://news.google.com/rss/search",
    "federalregister": "https://www.federalregister.gov/api/v1/documents.json",
    "federalregister_site": "https://www.federalregister.gov",
    "ncleg": "https://www.ncleg.gov",
    "congress": "https://www.congress.gov",
    "ecfr": "https://www.ecfr.gov",
}
LOCATION_FILE = "location.json"
MAX_ITEMS_PER_TOPIC = 12

US_STATES: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri",
    "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
    "DC": "District of Columbia",
}

# (key, title, description)
TOPICS: list[tuple[str, str, str]] = [
    ("guns", "Gun laws", "Firearms, carry, purchases, permits and Second Amendment rules"),
    ("driving", "Driving & traffic laws", "Speed limits, licensing, DMV rules, plates, DWI and road safety"),
    ("criminal", "Criminal law & courts", "Crimes, sentencing, bail, police and court procedure"),
    ("property", "Property, deeds & estates", "Deeds, living wills, probate, landlord-tenant and housing rules"),
    ("consumer", "Consumer & employment", "Scams, wages, workplace rules, privacy and consumer protection"),
    ("civil", "Civil rights & government", "Voting, speech, discrimination, immigration and government rules"),
]

_NEWS_KEYWORDS: dict[str, str] = {
    "guns": '"gun law" OR "gun bill" OR "firearm law" OR "firearms" OR "concealed carry" OR "open carry" OR "gun rights" OR "gun control" OR "ATF rule" OR "red flag law" OR "background check" OR "permitless carry"',
    "driving": '"driving law" OR "traffic law" OR "speed limit" OR "DMV rule" OR "license plate" OR "license suspension" OR "DWI law" OR "DUI law" OR "seat belt law" OR "distracted driving" OR "school bus camera" OR "speed camera"',
    "criminal": '"criminal law" OR "sentencing law" OR "bail reform" OR "criminal justice" OR "expungement" OR "parole rule" OR "court rule"',
    "property": '"property law" OR "living will" OR "advance directive" OR "probate law" OR "deed law" OR "landlord law" OR "tenant law" OR "housing law" OR "zoning ordinance"',
    "consumer": '"consumer protection" OR "labor law" OR "minimum wage" OR "data privacy law" OR "consumer law" OR "employment law"',
    "civil": '"civil rights law" OR "voting law" OR "free speech law" OR "discrimination law" OR "immigration rule" OR "constitutional law"',
}
_NEWS_UPDATE_WORDS: dict[str, str] = {
    "guns": "new OR bill OR signed OR veto OR passed OR rule OR ordinance OR effective OR change",
    "driving": "new OR bill OR signed OR veto OR passed OR rule OR ordinance OR effective OR change",
    "criminal": "new OR bill OR signed OR veto OR passed OR rule OR court OR effective",
    "property": "new OR bill OR signed OR veto OR passed OR rule OR ordinance OR effective",
    "consumer": "new OR bill OR signed OR veto OR passed OR rule OR effective",
    "civil": "new OR bill OR signed OR veto OR passed OR rule OR court OR effective",
}
# Relevance filters for news items (skip reports about individual crimes/crashes that are not law changes).
_TOPIC_INCLUDE: dict[str, tuple[str, ...]] = {
    "guns": ("gun law", "gun bill", "firearm", "concealed", "open carry", "atf", "background check", "red flag",
             "second amendment", "2nd amendment", "permiless", "permitless", "carry law", "gun rights", "gun control",
             "weapon law", "assault weapon", "ammunition", "castle doctrine", "stand your ground", "gun ordinance", "pistol"),
    "driving": ("speed limit", "driving law", "traffic law", "dmv", "license plate", "license suspension", "driver's license",
                "drivers license", "dwi law", "dui law", "seat belt", "distracted driving", "school bus camera", "speed camera",
                "toll", "registration fee", "vehicle law", "motor vehicle law", "school zone", "move over", "headlight",
                "texting law", "helmet law", "point system", "road rule", "transportation law"),
    "criminal": ("criminal law", "sentencing", "bail", "expunge", "parole", "probation", "court rule", "penalty", "felony",
                 "misdemeanor", "criminal justice", "crime bill", "statute"),
    "property": ("living will", "advance directive", "probate", "deed law", "landlord", "tenant", "eviction", "housing law",
                 "zoning", "property law", "property tax", "homestead", "real estate law", "will law", "estate law"),
    "consumer": ("consumer", "minimum wage", "labor law", "privacy", "data breach", "employment law", "worker", "wage",
                 "refund", "scam law", "fraud rule", "trade law", "subscription"),
    "civil": ("civil right", "voting", "free speech", "discrimination", "immigration", "constitution", "ballot", "court rule",
              "religious liberty", "equal protection"),
}
_TOPIC_EXCLUDE: dict[str, tuple[str, ...]] = {
    "guns": ("shooting", "shot ", "shots fired", "arrested", "deputies seize", "fentanyl", "drug trafficking", "suspect",
             "turns gun on himself", "police investigate", "opioid", "robbery", "homicide", "trafficking", "sentenced", "aized", "seized", "stash", "indicted", "stealing", "convicted", "possessing", "stolen"),
    "driving": ("crash", "wreck", "collision", "charged with", "arrested", "killed", "dies", "injured", "hit-and-run",
                "lane blocked", "disabled vehicle", "traffic stop", "dui arrest", "reader camera", "plate contest", "contest", "specialty plate"),
    "property": ("arrested", "shooting", "murder"),
    "consumer": ("arrested",),
    "criminal": (),
    "civil": (),
}


_LAW_WORDS = (
    "law", "laws", "bill", "bills", "rule", "rules", "signed", "veto", "ban", "court", "ruling", "effective",
    "require", "requires", "requirement", "limit", "limits", "dmv", "permit", "permits", "act", "ordinance",
    "measure", "proposal", "vote", "repeal", "expands", "expand", "restrict", "restrictions", "allow", "allows",
    "change", "changes", "policy", "regulation", "regulations", "order", "statute", "legal", "penalty", "fees",
    "ithdrawal", "reciprocity", "legalized", "decriminalize", "mandate", "license",
)
_WINDOW_DAYS = {"local": 400, "state": 200, "national": 60}


def _relevant_news(topic: str, item: dict) -> bool:
    title = str(item.get("title") or "").lower()
    hay = title + " " + str(item.get("summary") or "").lower()
    if any(bad in hay for bad in _TOPIC_EXCLUDE.get(topic, ())):
        return False
    if not any(word in title for word in _LAW_WORDS):
        return False
    return any(good in hay for good in _TOPIC_INCLUDE.get(topic, ()))


def _within_window(item: dict, scope: str, today: date) -> bool:
    raw = str(item.get("date") or "")
    try:
        when = date.fromisoformat(raw[:10])
    except ValueError:
        return scope != "national"
    return (today - when).days <= _WINDOW_DAYS.get(scope, 200)


_FR_TERMS: dict[str, list[str]] = {
    "guns": ["firearms", "firearm"],
    "driving": ["motor vehicle safety", "traffic safety"],
    "criminal": ["criminal justice"],
    "property": ["real property", "housing"],
    "consumer": ["consumer protection", "labor"],
    "civil": ["civil rights"],
}


def _clean(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _proxies(proxy: Optional[str]):
    return {"http": proxy, "https": proxy} if proxy else None


def _headers(json_ok: bool = False) -> dict:
    h = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
    if json_ok:
        h["Accept"] = "application/json"
    return h


def _clip(text: str, limit: int = 300) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------------------
# Saved location
# ---------------------------------------------------------------------------
def _loc_path():
    return resources.data_dir() / LOCATION_FILE


def load_location() -> dict:
    loc = {"state": "NC", "city": "", "county": "Rowan"}
    try:
        saved = json.loads(_loc_path().read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            if str(saved.get("state") or "").upper() in US_STATES:
                loc["state"] = str(saved["state"]).upper()
            loc["city"] = _clean(saved.get("city"))
            loc["county"] = _clean(saved.get("county"))
    except (OSError, ValueError):
        pass
    return loc


def save_location(state: str, city: str = "", county: str = "") -> dict:
    st = (state or "NC").upper()
    if st not in US_STATES:
        st = "NC"
    loc = {"state": st, "city": _clean(city)[:80], "county": _clean(county).replace(" County", "")[:80]}
    try:
        _loc_path().write_text(json.dumps(loc, indent=2), encoding="utf-8")
    except OSError:
        pass
    return loc


def location_text(loc: dict) -> str:
    state_name = US_STATES.get(loc.get("state", "NC"), loc.get("state", ""))
    county = _clean(loc.get("county"))
    city = _clean(loc.get("city"))
    parts = []
    if city:
        parts.append(city)
    if county:
        parts.append(f"{county} County")
    if not parts:
        parts.append(state_name)
    text = ", ".join(parts)
    if state_name and state_name not in text:
        text += f", {state_name}"
    return text


# ---------------------------------------------------------------------------
# Feed sources
# ---------------------------------------------------------------------------
def _strip_html(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", str(text or ""))
    text = (text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&quot;", '"')
            .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
    return _clean(text)


def parse_rss(xml_text: str) -> list[dict]:
    items: list[dict] = []
    try:
        root = ET.fromstring(xml_text.encode("utf-8") if isinstance(xml_text, str) else xml_text)
    except ET.ParseError:
        return items
    for item in root.iter("item"):
        title = _clean(item.findtext("title"))
        link = _clean(item.findtext("link"))
        raw_date = _clean(item.findtext("pubDate"))
        source = _clean(item.findtext("source"))
        summary = _clip(_strip_html(item.findtext("description")), 260)
        date = ""
        try:
            dt = parsedate_to_datetime(raw_date) if raw_date else None
            if dt is not None:
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                date = dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
        except (TypeError, ValueError, OverflowError):
            date = ""
        if source and title.endswith(" - " + source):
            title = title[: -(len(source) + 3)].rstrip()
        if title and link:
            items.append({"title": title, "link": link, "source": source or "Google News",
                          "date": date, "summary": summary})
    return items


def _fetch_gnews(query: str, timeout: float, proxy: Optional[str]) -> list[dict]:
    r = requests.get(ENDPOINTS["gnews"],
                     params={"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"},
                     headers=_headers(), timeout=timeout, proxies=_proxies(proxy))
    r.raise_for_status()
    return parse_rss(r.text)


def parse_federal_register(payload: dict) -> list[dict]:
    items: list[dict] = []
    for doc in (payload or {}).get("results") or []:
        agencies = ", ".join(_clean(a.get("name") or a.get("raw_name")) for a in (doc.get("agencies") or [])[:2])
        summary = _clip(_clean(doc.get("abstract") or "Federal Register document"), 260)
        items.append({
            "title": _clean(doc.get("title") or "Federal Register document"),
            "link": _clean(doc.get("html_url") or ENDPOINTS["federalregister_site"]),
            "source": "Federal Register" + (f" · {agencies}" if agencies else ""),
            "date": _clean(doc.get("publication_date")),
            "summary": summary,
            "kind": _clean(doc.get("type") or "Document"),
            "scope": "National",
        })
    return items


def _fetch_federal_register(term: str, timeout: float, proxy: Optional[str], limit: int = 5) -> list[dict]:
    r = requests.get(ENDPOINTS["federalregister"], params={
        "conditions[term]": term, "per_page": limit, "order": "newest",
        "fields[]": ["title", "type", "abstract", "html_url", "publication_date", "agencies", "document_number"],
    }, headers=_headers(json_ok=True), timeout=timeout, proxies=_proxies(proxy))
    r.raise_for_status()
    return parse_federal_register(r.json())


def _local_query(loc: dict, topic: str) -> str:
    state = loc.get("state", "NC")
    state_name = US_STATES.get(state, state)
    county = _clean(loc.get("county"))
    city = _clean(loc.get("city"))
    if city and county:
        place = f'"{city}, {state}" OR "{county} County" {state}'
    elif city:
        place = f'"{city}" {state}'
    elif county:
        place = f'"{county} County" {state}'
    else:
        place = f'"{state_name}"'
    return f"({place}) ({_NEWS_KEYWORDS[topic]}) ({_NEWS_UPDATE_WORDS[topic]}) when:365d"


def _state_query(loc: dict, topic: str) -> str:
    state_name = US_STATES.get(loc.get("state", "NC"), loc.get("state", ""))
    return f'"{state_name}" ({_NEWS_KEYWORDS[topic]}) ({_NEWS_UPDATE_WORDS[topic]}) when:150d'


def _national_query(topic: str) -> str:
    return f'"United States" ({_NEWS_KEYWORDS[topic]}) ({_NEWS_UPDATE_WORDS[topic]}) when:45d'


def fetch_updates(state: str = "NC", city: str = "", county: str = "", topics: Optional[list[str]] = None,
                  timeout: float = 14, proxy: Optional[str] = None,
                  on_progress: Optional[Callable[[str], None]] = None) -> dict:
    """Fetch live law updates for the location. Returns a dict with per-topic lists + errors."""
    loc = {"state": (state or "NC").upper(), "city": _clean(city), "county": _clean(county).replace(" County", "")}
    keys = [t[0] for t in TOPICS if (not topics or t[0] in topics)]
    t = min(25.0, max(6.0, float(timeout or 14)))
    jobs: list[tuple[str, str, str, Callable[[], list[dict]]]] = []
    for key in keys:
        jobs.append((key, "local", "news", lambda k=key: _fetch_gnews(_local_query(loc, k), t, proxy)))
        jobs.append((key, "state", "news", lambda k=key: _fetch_gnews(_state_query(loc, k), t, proxy)))
        jobs.append((key, "national", "news", lambda k=key: _fetch_gnews(_national_query(k), t, proxy)))
        for term in _FR_TERMS.get(key, [])[:2]:
            jobs.append((key, "national", "federal", lambda term=term: _fetch_federal_register(term, t, proxy, 4)))

    collected: dict[str, list[dict]] = {k: [] for k in keys}
    errors: list[str] = []
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=8, thread_name_prefix="sherlock-updates") as ex:
        futs = {}
        for key, scope, source, fn in jobs:
            fut = ex.submit(fn)
            futs[fut] = (key, scope, source)
        done = 0
        for fut in as_completed(futs):
            key, scope, source = futs[fut]
            try:
                rows = fut.result()
            except Exception as exc:
                errors.append(f"{source} {key}: {type(exc).__name__}: {str(exc)[:80]}")
                rows = []
            for row in rows:
                if source == "news" and (not _relevant_news(key, row) or not _within_window(row, scope, date.today())):
                    continue
                item = dict(row)
                item.update({"topic": key, "scope": scope, "kind": item.get("kind") or ("News" if source == "news" else "Rule")})
                collected[key].append(item)
            done += 1
            if on_progress:
                try:
                    on_progress(f"Checked {done}/{len(jobs)} live sources…")
                except Exception:
                    pass

    out: dict[str, list[dict]] = {}
    for key in keys:
        seen: set[str] = set()
        items = []
        # Prefer local & state news first, then national news, then official Federal Register.
        scope_rank = {"local": 0, "state": 1, "national": 2}
        ordered = sorted(collected[key], key=lambda it: it.get("date") or "", reverse=True)
        ordered.sort(key=lambda it: (scope_rank.get(it.get("scope"), 3), 0 if it.get("kind") == "News" else 1))
        for it in ordered:
            norm = re.sub(r"[^a-z0-9]+", " ", (it.get("title") or "").lower()).strip()[:70]
            if not norm or norm in seen:
                continue
            seen.add(norm)
            items.append(it)
            if len(items) >= MAX_ITEMS_PER_TOPIC:
                break
        out[key] = items
    # de-duplicate errors (keep the first few)
    uniq_errors = list(dict.fromkeys(errors))[:5]
    return {
        "location": loc, "location_text": location_text(loc), "topics": out, "errors": uniq_errors,
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "elapsed": time.monotonic() - started,
    }


def updates_context_text(result: dict, limit: int = 4200) -> str:
    """Compact text block for the AI Lawyer research attachment."""
    if not result:
        return ""
    lines = [f"Live law-update feed for {result.get('location_text', '')} (fetched {result.get('fetched_at', '')})"]
    if result.get("errors"):
        lines.append("Some sources failed: " + "; ".join(result["errors"][:3]))
    titles = {k: title for k, title, _ in TOPICS}
    for key, items in (result.get("topics") or {}).items():
        if not items:
            continue
        lines.append(f"\n== {titles.get(key, key)} ({len(items)} items) ==")
        for it in items[:7]:
            lines.append(f"- [{it.get('scope')}/{it.get('kind')}] {it.get('date') or 'n.d.'} — {it.get('title')} ({it.get('source')})")
            if it.get("summary"):
                lines.append(f"  {str(it['summary'])[:220]}")
            lines.append(f"  {it.get('link')}")
    return "\n".join(lines)[:limit]


def official_links(state: str = "NC", county: str = "") -> list[tuple[str, str]]:
    abbr = (state or "NC").upper()
    name = US_STATES.get(abbr, abbr)
    links = [
        ("Federal Register — newest rules, proposed rules & notices", "https://www.federalregister.gov/documents/search?order=newest"),
        ("Congress.gov — search bills & public laws", "https://www.congress.gov/search?q=%7B%22source%22%3A%22legislation%22%2C%22search%22%3A%22law%22%7D"),
        ("eCFR — current federal regulations", "https://www.ecfr.gov/"),
    ]
    if abbr == "NC":
        links = [
            ("NC General Assembly — bills, laws & statutes (official)", "https://www.ncleg.gov/"),
            ("NC General Assembly — General Statutes", "https://www.ncleg.gov/Laws/GeneralStatutes"),
            ("NC General Assembly — ratified bills / session laws", "https://www.ncleg.gov/Laws"),
            ("NC Judicial Branch — opinions & court rules", "https://www.nccourts.gov/"),
        ] + links
    else:
        q = quote(f"{name} legislature bills laws")
        links = [(f"{name} legislature & laws (search)", f"https://www.google.com/search?q={q}")] + links
    return links
