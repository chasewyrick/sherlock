"""Live lookup engines for email, phone, physical address and IP address targets.

Everything here makes real network requests at lookup time (no canned data):

* email   - Gravatar profile + avatar, MX / SPF / DMARC via Google DNS-over-HTTPS,
            Kickbox disposable-domain check, RDAP domain registration
* phone   - E.164 formatting / country from an embedded calling-code table, plus
            WhatsApp / Truecaller / DuckDuckGo / Google look-up links
* address - OpenStreetMap Nominatim forward/reverse geocoding, structured address
            parts, coordinates, time zone + local time
* ip      - ipwho.is geolocation/network, PTR via DNS-over-HTTPS, RDAP network
            registration + abuse contact, Shodan host report link

The functions stream rows through ``on_row`` and check ``is_cancelled`` between
checks. They are shared by the GUI worker and the offline self-test (which
points ``ENDPOINTS`` at a local fixture server).
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Callable, Optional
from urllib.parse import quote

import requests

from . import related, resources

USER_AGENT = "SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)"
MAX_CONTEXT = 520

# Live services (override in tests to point at a local fixture server).
ENDPOINTS: dict[str, str] = {
    "gravatar": "https://gravatar.com",
    "avatar": "https://www.gravatar.com",
    "doh": "https://dns.google/resolve",
    "kickbox": "https://open.kickbox.com/v1/disposable",
    "rdap": "https://rdap.org",
    "nominatim": "https://nominatim.openstreetmap.org",
    "timeapi": "https://timeapi.io",
    "ipwho": "https://ipwho.is",
    "xposed": "https://api.xposedornot.com/v1/breach-analytics",
}

MODES = ("username", "email", "phone", "address", "ip")
TYPE_CHOICES = ["Auto", "Username", "Email", "Phone", "Address", "IP address"]
TYPE_TO_MODE = [None, "username", "email", "phone", "address", "ip"]

CHECK_COUNTS = {"email": 13, "phone": 5, "address": 7, "ip": 6}
MODE_LABELS = {"username": "username", "email": "email", "phone": "phone", "address": "address", "ip": "IP address"}

_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)
_PHONE_RE = re.compile(r"^\+?[0-9 ()\-\.]+$")
_COORDS_RE = re.compile(r"^\s*(-?\d{1,3}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)\s*$")
_ISO_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")

_country_codes: Optional[dict[str, list[list[str]]]] = None


class LookupCancelled(Exception):
    """Raised inside a lookup when the hunt was cancelled."""


def _load_country_codes() -> dict[str, list[list[str]]]:
    global _country_codes
    if _country_codes is None:
        try:
            data = json.loads(resources.asset("country_codes.json").read_text(encoding="utf-8"))
            _country_codes = data.get("codes", {})
        except (OSError, ValueError):
            _country_codes = {}
    return _country_codes


# ---------------------------------------------------------------------------
# Input detection / validation
# ---------------------------------------------------------------------------
def _looks_like_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return False


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text)


def _looks_like_phone(text: str) -> bool:
    if not _PHONE_RE.match(text):
        return False
    digits = _digits(text)
    if not (7 <= len(digits) <= 15):
        return False
    if text.startswith("+"):
        return True
    # Require typical phone punctuation so purely numeric strings stay usernames.
    return any(ch in " ()-." for ch in text)


def resolve_mode(text: str, type_index: int = 0) -> str:
    """Pick username / email / phone / address / ip for the search box text."""
    forced = TYPE_TO_MODE[type_index] if 0 <= type_index < len(TYPE_TO_MODE) else None
    if forced:
        return forced
    t = (text or "").strip()
    if not t:
        return "username"
    if "@" in t:
        return "email"
    if _looks_like_ip(t):
        return "ip"
    if _looks_like_phone(t):
        return "phone"
    if any(ch.isspace() for ch in t) or "," in t:
        return "address"
    return "username"


def validate_target(mode: str, raw: str) -> tuple[str, Optional[str]]:
    """Validate + normalize a lookup target. Returns ``(target, error)``."""
    t = (raw or "").strip()
    if mode == "email":
        if len(t) > 254 or not _EMAIL_RE.match(t):
            return "", "Enter a valid email address (e.g. name@example.com)."
        return t.lower(), None
    if mode == "phone":
        if not _PHONE_RE.match(t):
            return "", "Enter a valid phone number (digits, spaces, - ( ) . and an optional leading +)."
        digits = _digits(t)
        if not (7 <= len(digits) <= 15):
            return "", "Enter a valid phone number (7–15 digits, e.g. +1 415 555 2671)."
        return t, None
    if mode == "address":
        t = re.sub(r"\s+", " ", t)
        if not (3 <= len(t) <= 300):
            return "", "Enter a street address, city, or 'lat, lon' coordinates."
        m = _COORDS_RE.match(t)
        if m:
            lat, lon = float(m.group(1)), float(m.group(2))
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                return "", "Coordinates must be latitude (-90..90), longitude (-180..180)."
        return t, None
    if mode == "ip":
        try:
            return str(ipaddress.ip_address(t)), None
        except ValueError:
            return "", "Enter a valid IPv4 or IPv6 address."
    return t, None


def check_count(mode: str) -> int:
    return CHECK_COUNTS.get(mode, 0)


def mode_label(mode: str) -> str:
    return MODE_LABELS.get(mode, mode)


# ---------------------------------------------------------------------------
# HTTP + row helpers
# ---------------------------------------------------------------------------
class _Http:
    def __init__(self, timeout: float, proxy: Optional[str]):
        self.timeout = timeout
        self.proxies = {"http": proxy, "https": proxy} if proxy else None

    def get(self, url: str, params=None, accept: str = "*/*", headers: Optional[dict] = None, allow_redirects: bool = True):
        h = {"User-Agent": USER_AGENT, "Accept": accept}
        if headers:
            h.update(headers)
        return requests.get(url, params=params, headers=h, timeout=self.timeout, proxies=self.proxies, allow_redirects=allow_redirects)


def _clamp_timeout(timeout: float) -> float:
    """Lookup checks are quick probes; never wait minutes on a stuck service."""
    try:
        value = float(timeout)
    except (TypeError, ValueError):
        value = 14.0
    return min(15.0, max(4.0, value))


def _short_error(exc: Exception) -> str:
    if isinstance(exc, requests.exceptions.Timeout):
        return "Timeout Error"
    if isinstance(exc, requests.exceptions.SSLError):
        return "TLS/SSL error"
    if isinstance(exc, requests.exceptions.ConnectionError):
        return "Connection error"
    msg = str(exc).replace("\n", " ").strip()
    return f"{type(exc).__name__}: {msg[:120]}" if msg else type(exc).__name__


def _trim(text: str, limit: int = MAX_CONTEXT) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _row(site: str, status: str, label: str = "", url: str = "", source: str = "", query_time: Optional[float] = None,
         context: Optional[str] = None, http_status=None) -> "object":
    from .engine import SiteRow  # local import avoids a cycle at module import time

    return SiteRow(
        site=site,
        url=url,
        url_main=f"https://{source}/" if source else "",
        status=status,
        query_time=query_time,
        context=_trim(context or "") or None,
        http_status=http_status,
        label=label,
    )


class _Runner:
    """Collects rows, streams them through ``on_row`` and handles cancellation."""

    def __init__(self, on_row: Optional[Callable[[object], None]], is_cancelled: Optional[Callable[[], bool]]):
        self.rows: list = []
        self.on_row = on_row
        self.is_cancelled = is_cancelled

    def check(self) -> None:
        if self.is_cancelled and self.is_cancelled():
            raise LookupCancelled()

    def emit(self, row) -> None:
        self.rows.append(row)
        if self.on_row:
            self.on_row(row)


# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------
_PROVIDERS = [
    (("google.com", "googlemail.com", "gmail"), "Google Workspace / Gmail"),
    (("outlook", "hotmail", "microsoft", "office365", "protection.outlook"), "Microsoft 365 / Outlook"),
    (("yahoodns", "yahoo"), "Yahoo Mail"),
    (("icloud", "me.com", "mac.com"), "iCloud Mail"),
    (("protonmail", "proton.me"), "Proton Mail"),
    (("zoho",), "Zoho Mail"),
    (("yandex",), "Yandex Mail"),
    (("mail.ru",), "Mail.ru"),
    (("messagingengine", "fastmail"), "Fastmail"),
    (("gmx", "web.de", "1und1"), "GMX / Web.de"),
    (("privateemail", "registrar-servers"), "Namecheap Private Email"),
    (("secureserver",), "GoDaddy"),
    (("qq.com",), "QQ Mail"),
    (("163.com", "126.com", "netease"), "NetEase Mail"),
    (("mimecast",), "Mimecast"),
    (("barracuda",), "Barracuda"),
    (("amazonses", "aws"), "Amazon SES / WorkMail"),
    (("cloudflare",), "Cloudflare Email Routing"),
    (("mailgun", "sendgrid", "postmark", "mandrill"), "Transactional mail provider"),
]


def _classify_mx(hosts: list[str]) -> str:
    joined = " ".join(hosts).lower()
    for needles, name in _PROVIDERS:
        if any(n in joined for n in needles):
            return name
    return ""


def _doh(http: _Http, name: str, rtype: str) -> dict:
    r = http.get(ENDPOINTS["doh"], params={"name": name, "type": rtype}, accept="application/dns-json")
    r.raise_for_status()
    return r.json()


def _doh_answers(data: dict, type_code: int) -> list[str]:
    return [str(a.get("data", "")) for a in (data.get("Answer") or []) if a.get("type") == type_code and a.get("data")]


def _clean_txt(data: str) -> str:
    # DNS TXT data is quoted and long records are split into adjacent quoted strings.
    text = data.replace('" "', "").replace('"', "").strip()
    return re.sub(r"\s+", " ", text)


def _parse_iso(value: str) -> Optional[datetime]:
    m = _ISO_DATE_RE.search(value or "")
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def lookup_email(email: str, timeout: float = 14, proxy: Optional[str] = None,
                 on_row: Optional[Callable[[object], None]] = None,
                 is_cancelled: Optional[Callable[[], bool]] = None) -> list:
    """Run the 8 live email checks concurrently and stream their rows as they finish."""
    email = email.strip().lower()
    domain = email.rsplit("@", 1)[-1]
    md5 = hashlib.md5(email.encode("utf-8")).hexdigest()
    http = _Http(_clamp_timeout(timeout), proxy)
    run = _Runner(on_row, is_cancelled)

    # 1. Gravatar profile -----------------------------------------------------
    def check_gravatar_profile():
        t0 = time.monotonic()
        try:
            r = http.get(f"{ENDPOINTS['gravatar']}/{md5}.json", accept="application/json")
            dt = time.monotonic() - t0
            if r.status_code == 200:
                try:
                    data = r.json()
                except ValueError:
                    data = {}
                entry = (data.get("entry") or [{}])[0] if isinstance(data, dict) else {}
                profile_url = entry.get("profileUrl") or f"https://gravatar.com/{md5}"
                parts: list[str] = []
                if entry.get("displayName"):
                    parts.append(str(entry["displayName"]))
                if entry.get("pronouns"):
                    parts.append(str(entry["pronouns"]))
                if entry.get("currentLocation"):
                    parts.append(str(entry["currentLocation"]))
                about = re.sub(r"\s+", " ", str(entry.get("aboutMe") or "")).strip()
                if about:
                    parts.append(about[:200])
                accounts = entry.get("accounts") or []
                if accounts:
                    names = []
                    for acc in accounts[:10]:
                        uname = acc.get("username")
                        short = acc.get("shortname") or acc.get("domain") or "account"
                        names.append(f"{short} (@{uname})" if uname else str(short))
                    parts.append(f"{len(accounts)} linked account{'s' if len(accounts) != 1 else ''}: {', '.join(names)}")
                return _row("Gravatar profile", "claimed", "Found", profile_url, "gravatar.com", dt,
                            " · ".join(parts) or "Public Gravatar profile exists for this email", r.status_code)
            if r.status_code == 404:
                return _row("Gravatar profile", "available", "Not found", "", "gravatar.com", dt,
                            "No public Gravatar profile for this email hash", 404)
            return _row("Gravatar profile", "unknown", "Error", "", "gravatar.com", dt,
                        f"Gravatar answered HTTP {r.status_code}", r.status_code)
        except Exception as exc:
            return _row("Gravatar profile", "unknown", "Error", "", "gravatar.com", time.monotonic() - t0, _short_error(exc))

    # 2. Gravatar avatar ------------------------------------------------------
    def check_gravatar_avatar():
        t0 = time.monotonic()
        try:
            r = http.get(f"{ENDPOINTS['avatar']}/{md5}", params={"d": "404"})
            dt = time.monotonic() - t0
            if r.status_code == 200:
                return _row("Gravatar avatar", "claimed", "Found", f"https://www.gravatar.com/avatar/{md5}?s=200",
                            "gravatar.com", dt, "Custom avatar image is available for this email", 200)
            if r.status_code == 404:
                return _row("Gravatar avatar", "available", "Not found", "", "gravatar.com", dt,
                            "No custom Gravatar avatar for this email", 404)
            return _row("Gravatar avatar", "unknown", "Error", "", "gravatar.com", dt,
                        f"Gravatar avatar endpoint answered HTTP {r.status_code}", r.status_code)
        except Exception as exc:
            return _row("Gravatar avatar", "unknown", "Error", "", "gravatar.com", time.monotonic() - t0, _short_error(exc))

    # 3. Data breach exposure (XposedOrNot, keyless) ---------------------------
    # We report WHICH breaches leaked WHICH kinds of data (passwords, usernames, ...)
    # plus password-strength counts; plaintext leaked passwords are never fetched or shown.
    def check_breaches():
        t0 = time.monotonic()
        try:
            r = http.get(ENDPOINTS["xposed"], params={"email": email}, accept="application/json")
            dt = time.monotonic() - t0
            if r.status_code in (200, 404):
                try:
                    data = r.json() if r.status_code == 200 else {}
                except ValueError:
                    data = {}
                eb = ((data.get("ExposedBreaches") or {}).get("breaches_details") or []) if isinstance(data, dict) else []
                metrics = (data.get("BreachMetrics") or {}) if isinstance(data, dict) else {}
                if eb:
                    names = [str(b.get("breach") or "").strip() for b in eb if b.get("breach")]
                    flat: dict[str, int] = {}

                    def walk(nodes):
                        for node in nodes or []:
                            if not isinstance(node, dict):
                                continue
                            if node.get("children"):
                                walk(node["children"])
                            elif node.get("name"):
                                label = str(node["name"]).replace("data_", "").strip()
                                try:
                                    flat[label] = flat.get(label, 0) + int(node.get("value") or 0)
                                except (TypeError, ValueError):
                                    pass

                    walk(metrics.get("xposed_data"))
                    priority = ["Passwords", "Usernames", "Email addresses", "Names", "Phone numbers",
                                "Physical addresses", "Dates of birth", "IP addresses", "Auth Tokens"]
                    ordered = [k for k in priority if k in flat] + [k for k in flat if k not in priority]
                    data_txt = ", ".join(f"{k} ×{flat[k]}" for k in ordered[:8])
                    risk = (metrics.get("risk") or [{}])[0] if isinstance(metrics.get("risk"), list) else {}
                    strength = (metrics.get("passwords_strength") or [{}])[0] if isinstance(metrics.get("passwords_strength"), list) else {}
                    parts = []
                    if risk.get("risk_label"):
                        parts.append(f"Risk: {risk['risk_label']} {risk.get('risk_score', '')}/100".strip())
                    parts.append(f"{len(names)} breach{'es' if len(names) != 1 else ''}: {', '.join(names[:8])}"
                                 + (" …" if len(names) > 8 else ""))
                    if data_txt:
                        parts.append(f"Leaked data: {data_txt}")
                    pw_bits = []
                    for key, label in (("PlainText", "plaintext"), ("EasyToCrack", "easy to crack"), ("StrongHash", "strongly hashed")):
                        try:
                            if int(strength.get(key) or 0) > 0:
                                pw_bits.append(f"{int(strength[key])} {label}")
                        except (TypeError, ValueError):
                            pass
                    if pw_bits:
                        parts.append("Passwords in breaches: " + ", ".join(pw_bits))
                    parts.append("plaintext passwords are never shown")
                    return _row("Data breaches", "unknown", "Exposed", "", "xposedornot.com", dt, " · ".join(parts), r.status_code)
                return _row("Data breaches", "available", "Not found", "", "xposedornot.com", dt,
                            "No known public breach records for this email (XposedOrNot)", r.status_code)
            if r.status_code == 429:
                return _row("Data breaches", "unknown", "Rate limited", "", "xposedornot.com", dt,
                            "Breach service rate-limited this lookup — try again later", 429)
            return _row("Data breaches", "unknown", "Unavailable", "", "xposedornot.com", dt,
                        f"XposedOrNot answered HTTP {r.status_code}", r.status_code)
        except Exception as exc:
            return _row("Data breaches", "unknown", "Unavailable", "", "xposedornot.com", time.monotonic() - t0, _short_error(exc))

    # 4. MX records -----------------------------------------------------------
    def check_mx():
        t0 = time.monotonic()
        try:
            mx_raw = _doh_answers(_doh(http, domain, "MX"), 15)
            records: list[tuple[int, str]] = []
            null_mx = False
            for item in mx_raw:
                bits = item.split()
                if not bits:
                    continue
                pref = int(bits[0]) if bits[0].isdigit() else 0
                host = bits[-1].rstrip(".").lower()
                if host in ("", "."):
                    null_mx = True
                    continue
                records.append((pref, host))
            records.sort()
            dt = time.monotonic() - t0
            if records:
                hosts = [h for _, h in records]
                provider = _classify_mx(hosts)
                prefix = f"{provider} · " if provider else ""
                listing = ", ".join(f"{p} {h}" for p, h in records[:6]) + (" …" if len(records) > 6 else "")
                return _row("Mail server (MX)", "info", "", "", "dns.google", dt,
                            f"{prefix}{len(records)} MX record{'s' if len(records) != 1 else ''}: {listing}")
            if null_mx:
                return _row("Mail server (MX)", "unknown", "No mail", "", "dns.google", dt,
                            "Null MX record (0 .) — this domain explicitly accepts no email")
            return _row("Mail server (MX)", "unknown", "No MX", "", "dns.google", dt,
                        "No MX records found — this domain cannot receive email")
        except Exception as exc:
            return _row("Mail server (MX)", "unknown", "Error", "", "dns.google", time.monotonic() - t0, _short_error(exc))

    # 5. SPF ------------------------------------------------------------------
    def check_spf():
        t0 = time.monotonic()
        try:
            txt_answers = [_clean_txt(a) for a in _doh_answers(_doh(http, domain, "TXT"), 16)]
            spf = next((t for t in txt_answers if t.lower().startswith("v=spf1")), None)
            dt = time.monotonic() - t0
            if spf:
                return _row("SPF record", "info", "", "", "dns.google", dt, spf)
            return _row("SPF record", "unknown", "No SPF", "", "dns.google", dt,
                        "No SPF record published — anyone can spoof this domain in envelope senders")
        except Exception as exc:
            return _row("SPF record", "unknown", "Error", "", "dns.google", time.monotonic() - t0, _short_error(exc))

    # 6. DMARC ----------------------------------------------------------------
    def check_dmarc():
        t0 = time.monotonic()
        try:
            dmarc_answers = [_clean_txt(a) for a in _doh_answers(_doh(http, f"_dmarc.{domain}", "TXT"), 16)]
            dmarc = next((t for t in dmarc_answers if t.lower().startswith("v=dmarc1")), None)
            dt = time.monotonic() - t0
            if dmarc:
                return _row("DMARC record", "info", "", "", "dns.google", dt, dmarc)
            return _row("DMARC record", "unknown", "No DMARC", "", "dns.google", dt,
                        "No DMARC policy at _dmarc." + domain)
        except Exception as exc:
            return _row("DMARC record", "unknown", "Error", "", "dns.google", time.monotonic() - t0, _short_error(exc))

    # 7. Disposable domain ----------------------------------------------------
    def check_disposable():
        t0 = time.monotonic()
        try:
            r = http.get(f"{ENDPOINTS['kickbox']}/{quote(domain, safe='')}", accept="application/json")
            dt = time.monotonic() - t0
            if r.status_code == 200:
                if bool(r.json().get("disposable")):
                    return _row("Disposable domain", "unknown", "Disposable", "", "open.kickbox.com", dt,
                                "Listed as a disposable / temporary email domain (Kickbox blocklist)", 200)
                return _row("Disposable domain", "info", "Not listed", "", "open.kickbox.com", dt,
                            "Not in the Kickbox disposable-domain blocklist", 200)
            return _row("Disposable domain", "unknown", "Error", "", "open.kickbox.com", dt,
                        f"Kickbox answered HTTP {r.status_code}", r.status_code)
        except Exception as exc:
            return _row("Disposable domain", "unknown", "Error", "", "open.kickbox.com", time.monotonic() - t0, _short_error(exc))

    # 8. RDAP domain registration --------------------------------------------
    def check_rdap():
        t0 = time.monotonic()
        rdap_link = f"{ENDPOINTS['rdap']}/domain/{domain}"
        try:
            r = http.get(rdap_link, accept="application/rdap+json, application/json")
            dt = time.monotonic() - t0
            if r.status_code == 200:
                data = r.json()
                events = {str(e.get("eventAction", "")).lower(): str(e.get("eventDate", "")) for e in (data.get("events") or [])}
                created = _parse_iso(events.get("registration", ""))
                expires = _parse_iso(events.get("expiration", "")) or _parse_iso(events.get("expiry", ""))
                parts: list[str] = []
                if created:
                    age_years = (datetime.now(timezone.utc) - created).days / 365.25
                    parts.append(f"Registered {created.date().isoformat()} ({age_years:.1f} years ago)")
                if expires:
                    parts.append(f"expires {expires.date().isoformat()}")
                changed = _parse_iso(events.get("last changed", ""))
                if changed:
                    parts.append(f"new: last changed {changed.date().isoformat()}")
                registrar = _rdap_registrar(data)
                if registrar:
                    parts.append(f"registrar: {registrar}")
                statuses = [str(st).replace("client ", "").replace("server ", "") for st in (data.get("status") or [])]
                if statuses:
                    parts.append("status: " + ", ".join(statuses[:3]))
                nameservers = [str(n.get("ldhName", "")).lower() for n in (data.get("nameservers") or []) if n.get("ldhName")]
                if nameservers:
                    parts.append("NS: " + ", ".join(nameservers[:4]))
                return _row("Domain registration", "info", "", rdap_link, "rdap.org", dt,
                            " · ".join(parts) or "RDAP record found", 200)
            if r.status_code == 404:
                return _row("Domain registration", "unknown", "No RDAP", "", "rdap.org", dt,
                            f"No RDAP record for .{domain.rsplit('.', 1)[-1]} via rdap.org", 404)
            return _row("Domain registration", "unknown", "Unavailable", "", "rdap.org", dt,
                        f"RDAP answered HTTP {r.status_code}", r.status_code)
        except Exception as exc:
            return _row("Domain registration", "unknown", "Unavailable", "", "rdap.org", time.monotonic() - t0, _short_error(exc))

    # 9 + 10. Website pages mentioning the email (live search links)
    def check_web_ddg():
        enc = quote(email, safe="")
        return _row("Web pages (DuckDuckGo)", "info", "Search link", f"https://duckduckgo.com/?q=%22{enc}%22",
                    "duckduckgo.com", None, "Search DuckDuckGo for website pages mentioning this email")

    def check_web_google():
        enc = quote(email, safe="")
        return _row("Google search", "info", "Search link", f"https://www.google.com/search?q=%22{enc}%22",
                    "google.com", None, "Search Google for website pages mentioning this email")

    checks = [check_gravatar_profile, check_gravatar_avatar, check_breaches, check_mx,
              check_spf, check_dmarc, check_disposable, check_rdap, check_web_ddg, check_web_google]
    executor = ThreadPoolExecutor(max_workers=len(checks), thread_name_prefix="sherlock-lookup")
    futures = [executor.submit(fn) for fn in checks]
    cancelled = False
    try:
        for fut in as_completed(futures):
            if is_cancelled and is_cancelled():
                cancelled = True
                break
            try:
                row = fut.result()
            except Exception:  # defensive: individual checks already catch their errors
                continue
            run.emit(row)
    finally:
        executor.shutdown(wait=not cancelled, cancel_futures=cancelled)
    if cancelled:
        raise LookupCancelled()
    # Related people (GitHub profile + public followers/orgs + Keybase proofs) from the
    # Gravatar-linked GitHub username, falling back to the email's local part.
    candidate = ""
    for row in run.rows:
        if row.site == "Gravatar profile" and row.context:
            m = re.search(r"github \(@([A-Za-z0-9-]+)\)", row.context)
            if m:
                candidate = m.group(1)
                break
    if not candidate:
        local = email.split("@", 1)[0]
        if re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?", local):
            candidate = local
    related.related_for_username(candidate, timeout=timeout, proxy=proxy, on_row=run.emit, is_cancelled=is_cancelled)
    return run.rows


def _vcard_fn(entity: dict) -> str:
    vcard = entity.get("vcardArray")
    if isinstance(vcard, list) and len(vcard) > 1 and isinstance(vcard[1], list):
        for item in vcard[1]:
            if isinstance(item, list) and len(item) >= 4 and item[0] == "fn":
                return str(item[3]).strip()
    return ""


def _rdap_registrar(data: dict) -> str:
    def walk(entities):
        for ent in entities or []:
            roles = [str(r).lower() for r in (ent.get("roles") or [])]
            if "registrar" in roles:
                fn = _vcard_fn(ent)
                if fn:
                    return fn
            nested = walk(ent.get("entities"))
            if nested:
                return nested
        return ""

    return walk(data.get("entities"))


# ---------------------------------------------------------------------------
# Phone
# ---------------------------------------------------------------------------
def _match_calling_code(digits: str) -> tuple[Optional[str], Optional[list[str]]]:
    codes = _load_country_codes()
    for length in (4, 3, 2, 1):
        prefix = digits[:length]
        if prefix in codes and len(digits) > length:
            entries = codes[prefix]
            if entries:
                return prefix, entries[0]
    return None, None


def lookup_phone(raw: str, timeout: float = 14, proxy: Optional[str] = None,
                 on_row: Optional[Callable[[object], None]] = None,
                 is_cancelled: Optional[Callable[[], bool]] = None) -> list:
    run = _Runner(on_row, is_cancelled)
    text = raw.strip()
    digits = _digits(text)
    notes: list[str] = []
    has_plus = text.startswith("+")
    if not has_plus:
        if len(digits) == 10:
            digits = "1" + digits
            notes.append("assumed +1 (US/Canada)")
        elif len(digits) == 11 and digits.startswith("1"):
            notes.append("assumed +1 (US/Canada)")
        else:
            digits = ""

    cc, primary = _match_calling_code(digits) if digits else (None, None)
    national = digits[len(cc):] if cc else ""
    valid = bool(cc) and 7 <= len(digits) <= 15 and len(national) >= 4
    if has_plus and len(_digits(text)) < 7:
        valid = False
    iso, country = (primary[0], primary[1]) if primary else ("", "")
    e164 = f"+{digits}" if valid else ""

    # 1. Format / country -----------------------------------------------------
    if valid:
        extra = f" · {'; '.join(notes)}" if notes else ""
        run.emit(_row("Number format", "info", "", "", "", None,
                      f"E.164 {e164} · {country} (+{cc}) · national number {national}{extra}"))
    else:
        run.emit(_row("Number format", "unknown", "Invalid", "", "", None,
                      "Not a valid international number — include the country code with a leading + (7–15 digits)"))

    def link(site: str, label: str, url: str, source: str, ctx: str):
        run.check()
        if valid:
            run.emit(_row(site, "info", label, url, source, None, ctx))
        else:
            run.emit(_row(site, "available", "Skipped", "", source, None, "Skipped because the number is not valid"))

    # 2-5. Live look-up links (WhatsApp / Truecaller / DuckDuckGo / Google) ----
    enc = quote(e164)
    link("WhatsApp chat link", "Chat link", f"https://wa.me/{digits}", "wa.me",
         "Open a WhatsApp chat for this number — WhatsApp shows whether it is registered")
    t_iso = iso.lower() if iso and iso != "001" else "us"
    link("Truecaller search", "Search link", f"https://www.truecaller.com/search/{t_iso}/{national}", "truecaller.com",
         f"Search Truecaller for {e164 or text}")
    link("DuckDuckGo search", "Search link", f"https://duckduckgo.com/?q=%22{enc}%22", "duckduckgo.com",
         f"Web search DuckDuckGo for “{e164 or text}”")
    link("Google search", "Search link", f"https://www.google.com/search?q=%22{enc}%22", "google.com",
         f"Web search Google for “{e164 or text}”")
    return run.rows


# ---------------------------------------------------------------------------
# Address
# ---------------------------------------------------------------------------
_ADDRESS_ORDER = ["house_number", "road", "pedestrian", "neighbourhood", "suburb", "quarter", "city", "town",
                  "village", "municipality", "county", "state", "postcode", "country"]


def _fmt_offset(seconds) -> str:
    try:
        seconds = int(seconds)
    except (TypeError, ValueError):
        return "UTC"
    sign = "+" if seconds >= 0 else "-"
    seconds = abs(seconds)
    return f"UTC{sign}{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}"


def lookup_address(raw: str, timeout: float = 14, proxy: Optional[str] = None,
                   on_row: Optional[Callable[[object], None]] = None,
                   is_cancelled: Optional[Callable[[], bool]] = None) -> list:
    run = _Runner(on_row, is_cancelled)
    text = re.sub(r"\s+", " ", raw.strip())
    http = _Http(_clamp_timeout(timeout), proxy)
    coords = _COORDS_RE.match(text)
    place: Optional[dict] = None
    match_count = 0

    # 1. Geocode (forward or reverse) -----------------------------------------
    run.check()
    t0 = time.monotonic()
    try:
        if coords:
            lat_in, lon_in = float(coords.group(1)), float(coords.group(2))
            r = http.get(f"{ENDPOINTS['nominatim']}/reverse",
                         params={"lat": lat_in, "lon": lon_in, "format": "jsonv2", "addressdetails": 1, "zoom": 18},
                         accept="application/json")
            dt = time.monotonic() - t0
            if r.status_code == 200:
                data = r.json()
                if isinstance(data, dict) and data.get("lat") and not data.get("error"):
                    place = data
                    match_count = 1
                    run.emit(_row("Address match", "claimed", "Found", _osm_link(data), "openstreetmap.org", dt,
                                  str(data.get("display_name") or "Reverse geocoded place"), 200))
                else:
                    run.emit(_row("Address match", "available", "Not found", "", "openstreetmap.org", dt,
                                  "No place found at these coordinates", 200))
            else:
                run.emit(_row("Address match", "unknown", "Error", "", "openstreetmap.org", dt,
                              f"Nominatim answered HTTP {r.status_code}", r.status_code))
        else:
            r = http.get(f"{ENDPOINTS['nominatim']}/search",
                         params={"q": text, "format": "jsonv2", "addressdetails": 1, "limit": 5, "extratags": 0},
                         accept="application/json")
            dt = time.monotonic() - t0
            if r.status_code == 200:
                results = r.json()
                if isinstance(results, list) and results:
                    place = results[0]
                    match_count = len(results)
                    extra = f" · best of {match_count} matches" if match_count > 1 else ""
                    run.emit(_row("Address match", "claimed", "Found", _osm_link(place), "openstreetmap.org", dt,
                                  str(place.get("display_name") or "Matched place") + extra, 200))
                else:
                    run.emit(_row("Address match", "available", "Not found", "", "openstreetmap.org", dt,
                                  "No OpenStreetMap place matched this address", 200))
            else:
                run.emit(_row("Address match", "unknown", "Error", "", "openstreetmap.org", dt,
                              f"Nominatim answered HTTP {r.status_code}", r.status_code))
    except LookupCancelled:
        raise
    except Exception as exc:
        run.emit(_row("Address match", "unknown", "Error", "", "openstreetmap.org", time.monotonic() - t0, _short_error(exc)))

    skipped = [False]

    if place is None:
        skipped[0] = True

    def skip_row(site: str, source: str, label: str = "Skipped"):
        run.check()
        run.emit(_row(site, "available", label, "", source, None,
                      "Skipped because no place matched" if skipped[0] else ""))

    # 2. Structured address details -------------------------------------------
    if skipped[0]:
        skip_row("Address details", "openstreetmap.org")
    else:
        run.check()
        addr = place.get("address") or {}
        parts = []
        for key in _ADDRESS_ORDER:
            val = addr.get(key)
            if val and val not in parts:
                parts.append(str(val))
        kind = "/".join(x for x in (str(place.get("category") or ""), str(place.get("type") or "")) if x)
        ctx = ", ".join(parts) if parts else "No structured address parts returned"
        if kind:
            ctx += f" · OSM type: {kind}"
        if place.get("name"):
            ctx = f"{place['name']} — {ctx}"
        run.emit(_row("Address details", "info", "", "", "openstreetmap.org", None, ctx))

    # 3. Coordinates ----------------------------------------------------------
    if skipped[0]:
        skip_row("Coordinates", "openstreetmap.org")
    else:
        run.check()
        lat, lon = place.get("lat"), place.get("lon")
        osm = f"{place.get('osm_type', '')}/{place.get('osm_id', '')}".strip("/")
        ctx = f"Latitude {lat}, Longitude {lon}" + (f" · OSM {osm}" if osm else "")
        run.emit(_row("Coordinates", "info", "", "", "openstreetmap.org", None, ctx))

    # 4. Time zone + local time ------------------------------------------------
    if skipped[0]:
        skip_row("Time zone", "timeapi.io")
    else:
        run.check()
        t0 = time.monotonic()
        try:
            r = http.get(f"{ENDPOINTS['timeapi']}/api/TimeZone/coordinate",
                         params={"latitude": place.get("lat"), "longitude": place.get("lon")},
                         accept="application/json")
            dt = time.monotonic() - t0
            if r.status_code == 200:
                tz = r.json()
                zone = tz.get("timeZone") or "Unknown zone"
                local = str(tz.get("currentLocalTime") or "")
                clock = local[11:16] if len(local) >= 16 else ""
                offset = _fmt_offset(((tz.get("currentUtcOffset") or {}).get("seconds")) if isinstance(tz.get("currentUtcOffset"), dict) else None)
                ctx = f"{zone} · local time {clock} · {offset}" if clock else f"{zone} · {offset}"
                run.emit(_row("Time zone", "info", "", "", "timeapi.io", dt, ctx, 200))
            else:
                run.emit(_row("Time zone", "unknown", "Unavailable", "", "timeapi.io", dt,
                              f"Timezone service answered HTTP {r.status_code}", r.status_code))
        except LookupCancelled:
            raise
        except Exception as exc:
            run.emit(_row("Time zone", "unknown", "Unavailable", "", "timeapi.io", time.monotonic() - t0, _short_error(exc)))

    # 5. Google Maps link ------------------------------------------------------
    if skipped[0]:
        skip_row("Google Maps", "google.com")
    else:
        run.check()
        maps_url = f"https://www.google.com/maps/search/?api=1&query={place.get('lat')},{place.get('lon')}"
        run.emit(_row("Google Maps", "info", "Map link", maps_url, "google.com", None,
                      "Open the matched location in Google Maps"))

    # 6. Website pages mentioning this address ---------------------------------
    if skipped[0]:
        skip_row("Web pages (DuckDuckGo)", "duckduckgo.com")
    else:
        run.check()
        enc = quote(text.encode("utf-8"), safe="")
        run.emit(_row("Web pages (DuckDuckGo)", "info", "Search link", f"https://duckduckgo.com/?q=%22{enc}%22",
                      "duckduckgo.com", None, "Search DuckDuckGo for website pages mentioning this address"))

    # 7. Related people: public GitHub users listing this place ----------------
    if skipped[0]:
        skip_row("GitHub users nearby", "github.com")
    else:
        run.check()
        addr = place.get("address") or {}
        locality = ""
        for key in ("city", "town", "village", "municipality", "county", "state", "country"):
            if addr.get(key):
                locality = str(addr[key])
                break
        run.emit(related.github_users_near(locality, timeout=timeout, proxy=proxy))

    return run.rows


def _osm_link(place: dict) -> str:
    otype, oid = place.get("osm_type"), place.get("osm_id")
    if otype and oid:
        kind = {"node": "node", "way": "way", "relation": "relation"}.get(str(otype), str(otype))
        return f"https://www.openstreetmap.org/{kind}/{oid}"
    lat, lon = place.get("lat", ""), place.get("lon", "")
    return f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=17/{lat}/{lon}"


# ---------------------------------------------------------------------------
# IP address
# ---------------------------------------------------------------------------
def _ptr_name(ip) -> str:
    if ip.version == 4:
        return ".".join(reversed(str(ip).split("."))) + ".in-addr.arpa"
    nibbles = ip.exploded.replace(":", "")
    return ".".join(reversed(nibbles)) + ".ip6.arpa"


def _find_abuse(entities) -> tuple[str, str]:
    for ent in entities or []:
        roles = [str(r).lower() for r in (ent.get("roles") or [])]
        if "abuse" in roles:
            fn, email = "", ""
            vcard = ent.get("vcardArray")
            if isinstance(vcard, list) and len(vcard) > 1 and isinstance(vcard[1], list):
                for item in vcard[1]:
                    if isinstance(item, list) and len(item) >= 4:
                        if item[0] == "fn" and not fn:
                            fn = str(item[3]).strip()
                        elif item[0] == "email" and not email:
                            email = str(item[3]).replace("mailto:", "").strip()
            if fn or email:
                return fn, email
        nested = _find_abuse(ent.get("entities"))
        if nested[0] or nested[1]:
            return nested
    return "", ""


def lookup_ip(raw: str, timeout: float = 14, proxy: Optional[str] = None,
              on_row: Optional[Callable[[object], None]] = None,
              is_cancelled: Optional[Callable[[], bool]] = None) -> list:
    """Run geolocation, reverse DNS and RDAP concurrently, then stream the abuse row + Shodan link."""
    run = _Runner(on_row, is_cancelled)
    ip = ipaddress.ip_address(raw.strip())
    ip_str = str(ip)
    http = _Http(_clamp_timeout(timeout), proxy)

    def check_geo():
        t0 = time.monotonic()
        try:
            r = http.get(f"{ENDPOINTS['ipwho']}/{ip_str}", accept="application/json")
            dt = time.monotonic() - t0
            if r.status_code == 200:
                data = r.json()
                if data.get("success"):
                    places = [str(x) for x in (data.get("city"), data.get("region"), data.get("country")) if x]
                    conn = data.get("connection") or {}
                    bits = [", ".join(places)] if places else []
                    if conn.get("isp") or conn.get("org"):
                        bits.append(str(conn.get("org") or conn.get("isp")))
                    if conn.get("asn"):
                        bits.append(f"AS{conn['asn']}")
                    tz = data.get("timezone") or {}
                    if isinstance(tz, dict) and tz.get("id"):
                        bits.append(f"tz {tz['id']}")
                    if data.get("postal"):
                        bits.append(f"postal {data['postal']}")
                    bits.append(f"({data.get('type') or 'IP'} · {ip_str})")
                    return _row("IP geolocation", "info", "", "", "ipwho.is", dt, " · ".join(b for b in bits if b), 200)
                return _row("IP geolocation", "unknown", "Unavailable", "", "ipwho.is", dt,
                            f"No public geolocation: {data.get('message') or 'private, reserved or unknown range'}", 200)
            return _row("IP geolocation", "unknown", "Error", "", "ipwho.is", dt,
                        f"ipwho.is answered HTTP {r.status_code}", r.status_code)
        except Exception as exc:
            return _row("IP geolocation", "unknown", "Error", "", "ipwho.is", time.monotonic() - t0, _short_error(exc))

    def check_ptr():
        t0 = time.monotonic()
        try:
            ptr = _doh_answers(_doh(http, _ptr_name(ip), "PTR"), 12)
            hosts = [p.strip().rstrip(".") for p in ptr if p.strip().rstrip(".")]
            dt = time.monotonic() - t0
            if hosts:
                return _row("Reverse DNS (PTR)", "info", "", "", "dns.google", dt, ", ".join(hosts[:4]))
            return _row("Reverse DNS (PTR)", "available", "No PTR", "", "dns.google", dt,
                        "No PTR record is set for this address")
        except Exception as exc:
            return _row("Reverse DNS (PTR)", "unknown", "Error", "", "dns.google", time.monotonic() - t0, _short_error(exc))

    def check_rdap():
        t0 = time.monotonic()
        rdap_link = f"{ENDPOINTS['rdap']}/ip/{ip_str}"
        try:
            r = http.get(rdap_link, accept="application/rdap+json, application/json")
            dt = time.monotonic() - t0
            if r.status_code == 200:
                data = r.json()
                bits = []
                if data.get("name"):
                    bits.append(str(data["name"]))
                if data.get("handle"):
                    bits.append(f"handle {data['handle']}")
                if data.get("startAddress") and data.get("endAddress"):
                    bits.append(f"{data['startAddress']} – {data['endAddress']}")
                if data.get("country"):
                    bits.append(str(data["country"]))
                if data.get("type"):
                    bits.append(str(data["type"]))
                ip_events = {str(ev.get("eventAction", "")).lower(): str(ev.get("eventDate", ""))[:10] for ev in (data.get("events") or [])}
                if ip_events.get("registration"):
                    bits.append(f"old: registered {ip_events['registration']}")
                if ip_events.get("last changed"):
                    bits.append(f"new: changed {ip_events['last changed']}")
                net = _row("Network registration", "info", "", rdap_link, "rdap.org", dt,
                           " · ".join(bits) or "RDAP network record found", 200)
                fn, email = _find_abuse(data.get("entities"))
                if fn or email:
                    abuse = _row("Abuse contact", "info", "", "", "rdap.org", None, " · ".join(x for x in (fn, email) if x))
                else:
                    abuse = _row("Abuse contact", "available", "Not listed", "", "rdap.org", None,
                                 "No abuse contact listed in the RDAP record")
                return net, abuse
            net = _row("Network registration", "unknown", "Unavailable", "", "rdap.org", dt,
                       f"RDAP answered HTTP {r.status_code}", r.status_code)
            return net, _row("Abuse contact", "available", "Skipped", "", "rdap.org", None, "Skipped because the RDAP lookup failed")
        except Exception as exc:
            net = _row("Network registration", "unknown", "Unavailable", "", "rdap.org", time.monotonic() - t0, _short_error(exc))
            return net, _row("Abuse contact", "available", "Skipped", "", "rdap.org", None, "Skipped because the RDAP lookup failed")

    executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="sherlock-lookup")
    futures = {executor.submit(check_geo): "geo", executor.submit(check_ptr): "ptr", executor.submit(check_rdap): "rdap"}
    abuse_row = None
    cancelled = False
    try:
        for fut in as_completed(futures):
            if is_cancelled and is_cancelled():
                cancelled = True
                break
            try:
                value = fut.result()
            except Exception:
                continue
            if futures[fut] == "rdap":
                run.emit(value[0])
                abuse_row = value[1]
            else:
                run.emit(value)
    finally:
        executor.shutdown(wait=not cancelled, cancel_futures=cancelled)
    if cancelled:
        raise LookupCancelled()
    if abuse_row is not None:
        run.emit(abuse_row)
    run.check()
    run.emit(_row("Shodan host report", "info", "Report link", f"https://www.shodan.io/host/{ip_str}", "shodan.io", None,
                  "Open Shodan for open ports, services and banners observed on this IP"))
    run.check()
    run.emit(_row("Web pages (DuckDuckGo)", "info", "Search link", f"https://duckduckgo.com/?q=%22{quote(ip_str)}%22",
                  "duckduckgo.com", None, "Search DuckDuckGo for website pages mentioning this IP address"))
    return run.rows
