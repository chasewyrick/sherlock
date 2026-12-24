"""Live "related people" checks from public GitHub and Keybase data.

For a username / email candidate these three live rows are produced:

* GitHub profile        - real name, company, location, bio, followers, linked X handle
* GitHub related people - public followers + organizations on the GitHub account
* Keybase identity      - full name, location and cryptographically linked proofs
                          (other social accounts) when the username exists on Keybase

For an address lookup ``github_users_near`` finds public GitHub users who list
that place as their location. All requests are keyless; GitHub's unauthenticated
rate limit (60 requests/hour per IP) is respected by making at most 4 requests
per lookup and reporting "Rate limited" clearly when it is hit.
"""
from __future__ import annotations

import re
import time
from typing import Callable, Optional
from urllib.parse import quote

import requests

USER_AGENT = "SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)"
ENDPOINTS: dict[str, str] = {
    "github": "https://api.github.com",
    "keybase": "https://keybase.io/_/api/1.0",
}
CHECK_COUNT_USERNAME = 3


def _headers() -> dict:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json, application/json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _clamp(timeout) -> float:
    try:
        return min(10.0, max(4.0, float(timeout)))
    except (TypeError, ValueError):
        return 8.0


def _clean_candidate(value: str) -> str:
    value = (value or "").strip().lstrip("@")
    return value if re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?", value) else ""


def _github_get(url: str, timeout: float, proxy: Optional[str], params=None):
    proxies = {"http": proxy, "https": proxy} if proxy else None
    return requests.get(url, params=params, headers=_headers(), timeout=timeout, proxies=proxies)


def _error_text(exc: Exception) -> str:
    from . import lookups

    return lookups._short_error(exc)


def github_profile(candidate: str, timeout: float = 8, proxy: Optional[str] = None):
    """Returns (SiteRow, profile_json_or_None) for a GitHub username."""
    from . import lookups
    from .engine import SiteRow

    login = _clean_candidate(candidate)
    t0 = time.monotonic()
    if not login:
        return SiteRow(site="GitHub profile", status="available", label="Not found", url_main="https://github.com/",
                       context="No valid GitHub username candidate"), None
    try:
        r = _github_get(f"{ENDPOINTS['github']}/users/{quote(login)}", _clamp(timeout), proxy)
        dt = time.monotonic() - t0
        if r.status_code == 200:
            data = r.json()
            login = str(data.get("login") or login)
            parts = []
            if data.get("name"):
                parts.append(str(data["name"]))
            if data.get("company"):
                parts.append(str(data["company"]).lstrip("@"))
            if data.get("location"):
                parts.append(str(data["location"]))
            bio = re.sub(r"\s+", " ", str(data.get("bio") or "")).strip()
            if bio:
                parts.append(bio[:90])
            parts.append(f"{data.get('public_repos', 0)} public repos · {data.get('followers', 0)} followers")
            if data.get("email"):
                parts.append(f"public email: {data['email']}")
            if data.get("twitter_username"):
                parts.append(f"X/Twitter: @{data['twitter_username']}")
            if data.get("blog"):
                parts.append(str(data["blog"]))
            created = str(data.get("created_at") or "")[:10]
            updated = str(data.get("updated_at") or "")[:10]
            if created:
                parts.append(f"old: joined {created}")
            if updated:
                parts.append(f"new: updated {updated}")
            row = SiteRow(
                site="GitHub profile", status="claimed", label="Found",
                url=str(data.get("html_url") or f"https://github.com/{login}"), url_main="https://github.com/",
                query_time=dt, context=lookups._trim(" · ".join(parts) or "Public GitHub profile", 420), http_status=200,
            )
            return row, data
        if r.status_code == 404:
            return SiteRow(site="GitHub profile", status="available", label="Not found", url_main="https://github.com/",
                           query_time=dt, context=f"No GitHub user @{login}", http_status=404), None
        if r.status_code in (403, 429):
            return SiteRow(site="GitHub profile", status="unknown", label="Rate limited", url_main="https://github.com/",
                           query_time=dt, context="GitHub API rate limit reached — try again later", http_status=r.status_code), None
        return SiteRow(site="GitHub profile", status="unknown", label="Error", url_main="https://github.com/",
                       query_time=dt, context=f"GitHub API answered HTTP {r.status_code}", http_status=r.status_code), None
    except Exception as exc:
        return SiteRow(site="GitHub profile", status="unknown", label="Error", url_main="https://github.com/",
                       query_time=time.monotonic() - t0, context=_error_text(exc)), None


def github_related(candidate: str, profile: Optional[dict], timeout: float = 8, proxy: Optional[str] = None):
    """Public followers + organizations of the GitHub account (people who might be related)."""
    from . import lookups
    from .engine import SiteRow

    login = _clean_candidate(candidate)
    if not login or profile is None:
        return SiteRow(site="GitHub related people", status="available", label="Not found", url_main="https://github.com/",
                       context="No GitHub profile to expand into related people")
    login = str(profile.get("login") or login)
    t0 = time.monotonic()
    base = f"{ENDPOINTS['github']}/users/{quote(login)}"
    try:
        followers_resp = _github_get(f"{base}/followers", _clamp(timeout), proxy, params={"per_page": 8})
        if followers_resp.status_code in (403, 429):
            return SiteRow(site="GitHub related people", status="unknown", label="Rate limited", url_main="https://github.com/",
                           query_time=time.monotonic() - t0, context="GitHub API rate limit reached — try again later",
                           http_status=followers_resp.status_code)
        followers = []
        if followers_resp.status_code == 200:
            followers = [f"@{item.get('login')}" for item in followers_resp.json() if item.get("login")]
        orgs_resp = _github_get(f"{base}/orgs", _clamp(timeout), proxy, params={"per_page": 8})
        orgs = []
        if orgs_resp.status_code == 200:
            orgs = [str(item.get("login") or item.get("name") or "") for item in orgs_resp.json()]
            orgs = [o for o in orgs if o]
        dt = time.monotonic() - t0
        follower_count = int(profile.get("followers") or len(followers))
        parts = []
        if followers:
            more = " …" if follower_count > len(followers) else ""
            parts.append(f"Followers ({follower_count}): {', '.join(followers)}{more}")
        elif follower_count:
            parts.append(f"{follower_count} followers (not shown publicly)")
        else:
            parts.append("No public followers")
        if orgs:
            parts.append("Organizations: " + ", ".join(orgs))
        url = f"https://github.com/{login}?tab=followers" if followers else ""
        return SiteRow(site="GitHub related people", status="info", label="People", url=url, url_main="https://github.com/",
                       query_time=dt, context=lookups._trim(" · ".join(parts), 420), http_status=200)
    except Exception as exc:
        return SiteRow(site="GitHub related people", status="unknown", label="Error", url_main="https://github.com/",
                       query_time=time.monotonic() - t0, context=_error_text(exc))


def keybase_identity(candidate: str, timeout: float = 8, proxy: Optional[str] = None):
    """Keybase full name, location and linked social proofs (public, keyless API)."""
    from . import lookups
    from .engine import SiteRow

    login = _clean_candidate(candidate)
    t0 = time.monotonic()
    if not login:
        return SiteRow(site="Keybase identity", status="available", label="Not found", url_main="https://keybase.io/",
                       context="No valid Keybase username candidate")
    try:
        proxies = {"http": proxy, "https": proxy} if proxy else None
        r = requests.get(
            f"{ENDPOINTS['keybase']}/user/lookup.json",
            params={"username": login.lower(), "fields": "full_name,location,proofs_summary,bio"},
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=_clamp(timeout), proxies=proxies,
        )
        dt = time.monotonic() - t0
        try:
            data = r.json()
        except ValueError:
            data = {}
        status_obj = data.get("status") if isinstance(data, dict) else {}
        code = int((status_obj or {}).get("code", -1))
        them = data.get("them") if isinstance(data, dict) else None
        person = None
        if isinstance(them, list) and them:
            person = them[0] or None
        elif isinstance(them, dict):
            person = them
        if r.status_code == 200 and code == 0 and isinstance(person, dict):
            parts = []
            if person.get("full_name"):
                parts.append(str(person["full_name"]))
            if person.get("location"):
                parts.append(str(person["location"]))
            proofs = ((person.get("proofs_summary") or {}).get("all") or []) if isinstance(person.get("proofs_summary"), dict) else []
            proof_bits = []
            for proof in proofs[:10]:
                if not isinstance(proof, dict):
                    continue
                ptype = str(proof.get("proof_type") or "")
                nametag = str(proof.get("nametag") or "")
                if ptype:
                    proof_bits.append(f"{ptype} (@{nametag})" if nametag else ptype)
            if proof_bits:
                parts.append(f"{len(proof_bits)} linked proofs: {', '.join(proof_bits)}")
            return SiteRow(site="Keybase identity", status="claimed", label="Found", url=f"https://keybase.io/{login}",
                           url_main="https://keybase.io/", query_time=dt,
                           context=lookups._trim(" · ".join(parts) or "Public Keybase identity", 420), http_status=200)
        if code == 205 or code == 404 or (r.status_code == 200 and code != 0):
            return SiteRow(site="Keybase identity", status="available", label="Not found", url_main="https://keybase.io/",
                           query_time=dt, context=f"No Keybase identity @{login}", http_status=r.status_code)
        return SiteRow(site="Keybase identity", status="unknown", label="Unavailable", url_main="https://keybase.io/",
                       query_time=dt, context=f"Keybase API answered HTTP {r.status_code} (code {code})", http_status=r.status_code)
    except Exception as exc:
        return SiteRow(site="Keybase identity", status="unknown", label="Error", url_main="https://keybase.io/",
                       query_time=time.monotonic() - t0, context=_error_text(exc))


def related_for_username(candidate: str, timeout: float = 8, proxy: Optional[str] = None,
                         on_row: Optional[Callable[[object], None]] = None,
                         is_cancelled: Optional[Callable[[], bool]] = None) -> list:
    """Run the three related-people checks for a username / email candidate."""
    from . import lookups

    rows: list = []

    def check():
        if is_cancelled and is_cancelled():
            raise lookups.LookupCancelled()

    def emit(row):
        rows.append(row)
        if on_row:
            on_row(row)

    check()
    profile_row, profile = github_profile(candidate, timeout, proxy)
    emit(profile_row)
    check()
    emit(github_related(candidate, profile, timeout, proxy))
    check()
    emit(keybase_identity(candidate, timeout, proxy))
    return rows


def github_users_near(location_label: str, timeout: float = 8, proxy: Optional[str] = None):
    """Public GitHub users who list a place as their location (people who might be related)."""
    from . import lookups
    from .engine import SiteRow

    label = re.sub(r"\s+", " ", (location_label or "").strip())
    t0 = time.monotonic()
    if not label:
        return SiteRow(site="GitHub users nearby", status="available", label="Skipped", url_main="https://github.com/",
                       context="No city or region was resolved for this address")
    try:
        query = f'location:"{label}"'
        r = _github_get(f"{ENDPOINTS['github']}/search/users", _clamp(timeout), proxy, params={"q": query, "per_page": 8})
        dt = time.monotonic() - t0
        if r.status_code == 200:
            data = r.json()
            items = data.get("items") or []
            total = int(data.get("total_count") or len(items))
            logins = [f"@{item.get('login')}" for item in items if item.get("login")]
            search_url = f"https://github.com/search?q={quote(query)}&type=users"
            if total > 0 and logins:
                more = " …" if total > len(logins) else ""
                return SiteRow(site="GitHub users nearby", status="info", label="People", url=search_url,
                               url_main="https://github.com/", query_time=dt,
                               context=lookups._trim(f"{total} GitHub users publicly list {label}: {', '.join(logins)}{more}", 420),
                               http_status=200)
            return SiteRow(site="GitHub users nearby", status="available", label="Not found", url=search_url,
                           url_main="https://github.com/", query_time=dt,
                           context=f"No GitHub users publicly list {label}", http_status=200)
        if r.status_code in (403, 429):
            return SiteRow(site="GitHub users nearby", status="unknown", label="Rate limited", url_main="https://github.com/",
                           query_time=dt, context="GitHub API rate limit reached — try again later", http_status=r.status_code)
        return SiteRow(site="GitHub users nearby", status="unknown", label="Error", url_main="https://github.com/",
                       query_time=dt, context=f"GitHub search answered HTTP {r.status_code}", http_status=r.status_code)
    except Exception as exc:
        return SiteRow(site="GitHub users nearby", status="unknown", label="Error", url_main="https://github.com/",
                       query_time=time.monotonic() - t0, context=_error_text(exc))
