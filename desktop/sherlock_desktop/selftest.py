"""Offline self-test for Sherlock Desktop.

Run with ``python -m desktop.sherlock_desktop --selftest`` (or ``Sherlock.exe --selftest``).
It spins up a tiny local HTTP server, runs a real hunt through :class:`SearchWorker`
against deterministic fixtures and checks that every detection mode, exports and the
bundled site manifest behave. No external network access is required.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import exports, resources
from .engine import (
    POPULAR_SITES,
    SearchWorker,
    SiteRow,
    filter_nsfw,
    load_site_data,
    normalize_username,
    popular_subset,
)

USERNAME = "tester1"
LOOKUP_EMAIL = "tester@example.com"
LOOKUP_MD5 = hashlib.md5(LOOKUP_EMAIL.encode("utf-8")).hexdigest()


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # silence test server
        pass

    def _send(self, code: int, body, headers: dict | None = None, head_only: bool = False,
              content_type: str = "text/html; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if not head_only:
            self.wfile.write(data)

    def _route(self, head_only: bool = False):
        path = self.path.split("?", 1)[0]
        if path == "/claimed":
            self._send(200, "profile page", head_only=head_only)
        elif path == "/msg-claimed":
            self._send(200, "welcome to the profile", head_only=head_only)
        elif path == "/msg-available":
            self._send(200, "sorry, nobody here by that name", head_only=head_only)
        elif path == "/ru-claimed":
            self._send(200, "ok", head_only=head_only)
        elif path == "/redirect":
            self._send(302, "moving", {"Location": "/claimed"}, head_only=head_only)
        elif path == "/slow":
            time.sleep(1.6)
            self._send(200, "late", head_only=head_only)
        elif path == "/post-claimed":
            length = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
            except ValueError:
                payload = {}
            ok = self.command == "POST" and payload.get("username") == USERNAME
            self._send(200 if ok else 400, json.dumps({"ok": ok}), head_only=head_only)
        # ---- lookup fixtures (email / phone / address / IP) ----------------------
        elif path.startswith("/gravatar/") and path.endswith(".json"):
            if path == f"/gravatar/{LOOKUP_MD5}.json":
                body = json.dumps({"entry": [{
                    "hash": LOOKUP_MD5, "displayName": "Tester", "pronouns": "they/them",
                    "profileUrl": f"http://127.0.0.1:{self.server.server_address[1]}/preview-page",
                    "currentLocation": "Testville",
                    "aboutMe": "Fixture profile", "accounts": [
                        {"shortname": "github", "domain": "github.com", "username": "tester1", "url": "https://github.com/tester1"},
                        {"shortname": "twitter", "domain": "twitter.com", "username": "tester", "url": "https://twitter.com/tester"},
                    ],
                }]})
                self._send(200, body, head_only=head_only)
            else:
                self._send(404, "User not found", head_only=head_only)
        elif path.startswith("/avatar/"):
            if path == f"/avatar/{LOOKUP_MD5}":
                self._send(200, "PNGDATA", head_only=head_only)
            else:
                self._send(404, "404 Not Found", head_only=head_only)
        elif path == "/xposed":
            qs = parse_qs(urlparse(self.path).query)
            if qs.get("email", [""])[0] == LOOKUP_EMAIL:
                body = json.dumps({
                    "ExposedBreaches": {"breaches_details": [
                        {"breach": "ExampleBreach", "domain": "example.com", "password_risk": "plaintext"},
                        {"breach": "SecondLeak", "domain": "second.example", "password_risk": "easy"},
                    ]},
                    "BreachMetrics": {
                        "risk": [{"risk_label": "High", "risk_score": 77}],
                        "passwords_strength": [{"PlainText": 2, "EasyToCrack": 1, "StrongHash": 0, "Unknown": 0}],
                        "xposed_data": [{"children": [{"children": [
                            {"name": "data_Passwords", "value": 2},
                            {"name": "data_Usernames", "value": 1},
                            {"name": "data_Email addresses", "value": 3},
                        ]}]}],
                    },
                })
                self._send(200, body, head_only=head_only)
            else:
                self._send(404, "Not found", head_only=head_only)
        elif path == "/dns":
            qs = parse_qs(urlparse(self.path).query)
            name = (qs.get("name", [""])[0] or "").lower().rstrip(".")
            rtype = (qs.get("type", [""])[0] or "").upper()
            answer = []
            if name == "example.com" and rtype == "MX":
                answer = [{"name": "example.com.", "type": 15, "TTL": 60, "data": "10 mail.example.com."}]
            elif name == "example.com" and rtype == "TXT":
                answer = [{"name": "example.com.", "type": 16, "TTL": 60, "data": '"v=spf1 include:_spf.example.com -all"'}]
            elif name == "_dmarc.example.com" and rtype == "TXT":
                answer = [{"name": "_dmarc.example.com.", "type": 16, "TTL": 60, "data": '"v=DMARC1; p=reject; rua=mailto:dmarc@example.com"'}]
            elif name == "8.8.8.8.in-addr.arpa" and rtype == "PTR":
                answer = [{"name": "8.8.8.8.in-addr.arpa.", "type": 12, "TTL": 60, "data": "dns.google."}]
            self._send(200, json.dumps({"Status": 0, "Answer": answer} if answer else {"Status": 0}), head_only=head_only)
        elif path.startswith("/kickbox/"):
            domain = path[len("/kickbox/"):].lower()
            self._send(200, json.dumps({"disposable": domain == "mailinator.com"}), head_only=head_only)
        elif path.startswith("/rdap/domain/"):
            domain = path[len("/rdap/domain/"):].lower()
            if domain == "example.com":
                body = json.dumps({
                    "ldhName": "EXAMPLE.COM",
                    "events": [
                        {"eventAction": "registration", "eventDate": "1995-08-14T04:00:00Z"},
                        {"eventAction": "expiration", "eventDate": "2027-08-13T04:00:00Z"},
                    ],
                    "status": ["client transfer prohibited"],
                    "nameservers": [{"ldhName": "A.IANA-SERVERS.NET"}, {"ldhName": "B.IANA-SERVERS.NET"}],
                    "entities": [{"roles": ["registrar"], "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "Example Registrar, Inc."]]]}],
                })
                self._send(200, body, head_only=head_only)
            else:
                self._send(404, "Not found", head_only=head_only)
        elif path.startswith("/rdap/ip/"):
            ip = path[len("/rdap/ip/"):]
            if ip == "8.8.8.8":
                body = json.dumps({
                    "name": "GOGL", "handle": "NET-8-8-8-0-2", "startAddress": "8.8.8.0", "endAddress": "8.8.8.255",
                    "country": "US", "type": "DIRECT ALLOCATION",
                    "entities": [{"roles": ["abuse"], "vcardArray": ["vcard", [
                        ["version", {}, "text", "4.0"], ["fn", {}, "text", "Abuse"], ["email", {}, "text", "abuse@example.net"],
                    ]]}],
                })
                self._send(200, body, head_only=head_only)
            else:
                self._send(404, "Not found", head_only=head_only)
        elif path.startswith("/ipwho/"):
            if path[len("/ipwho/"):] == "8.8.8.8":
                body = json.dumps({
                    "ip": "8.8.8.8", "success": True, "type": "IPv4", "country": "United States", "region": "California",
                    "city": "San Jose", "postal": "95025", "connection": {"asn": 15169, "org": "Google LLC", "isp": "Google LLC"},
                    "timezone": {"id": "America/Los_Angeles"},
                })
            else:
                body = json.dumps({"success": False, "message": "Reserved range"})
            self._send(200, body, head_only=head_only)
        elif path == "/nominatim/search":
            qs = parse_qs(urlparse(self.path).query)
            q = (qs.get("q", [""])[0] or "").lower()
            if "white house" in q:
                body = json.dumps([{
                    "place_id": 1, "lat": "38.8976387", "lon": "-77.0365525", "category": "office", "type": "government",
                    "name": "White House", "osm_type": "relation", "osm_id": 19761182,
                    "display_name": "White House, 1600 Pennsylvania Avenue Northwest, Washington, United States",
                    "address": {"house_number": "1600", "road": "Pennsylvania Avenue Northwest", "city": "Washington",
                                "state": "District of Columbia", "postcode": "20500", "country": "United States"},
                }])
            else:
                body = "[]"
            self._send(200, body, head_only=head_only)
        elif path == "/nominatim/reverse":
            body = json.dumps({
                "place_id": 2, "lat": "51.5007042", "lon": "-0.1245721", "category": "amenity", "type": "clock",
                "name": "Big Ben", "osm_type": "node", "osm_id": 1802652184,
                "display_name": "Big Ben, Bridge Street, Westminster, London, United Kingdom",
                "address": {"road": "Bridge Street", "suburb": "Westminster", "city": "London", "postcode": "SW1A 2JR", "country": "United Kingdom"},
            })
            self._send(200, body, head_only=head_only)
        elif path == "/timeapi/api/TimeZone/coordinate":
            self._send(200, json.dumps({"timeZone": "Europe/London", "currentLocalTime": "2026-12-24T14:31:50.123",
                                        "currentUtcOffset": {"seconds": 0}}), head_only=head_only)
        elif path == "/preview-page":
            body = (
                '<!doctype html><html><head><title>Fixture Page</title>'
                '<meta property="og:title" content="Fixture OG Title">'
                '<meta name="description" content="Fixture description for preview">'
                '<meta property="og:image" content="/preview-image.png">'
                '<meta property="og:site_name" content="Fixture Site">'
                '</head><body>preview fixture</body></html>'
            )
            self._send(200, body, head_only=head_only)
        elif path == "/preview-image.png":
            png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
            self._send(200, png, head_only=head_only, content_type="image/png")
        elif path.startswith("/gh/users/"):
            rest = path[len("/gh/users/"):]
            login, _, sub = rest.partition("/")
            if login.lower() == "tester1" and not sub:
                body = json.dumps({
                    "login": "tester1", "name": "Terry Tester", "company": "@Acme", "location": "Testville",
                    "bio": "Fixture bio", "public_repos": 3, "followers": 2, "following": 1,
                    "twitter_username": "tester", "blog": "https://tester.example", "email": "terry@example.com",
                    "html_url": "https://github.com/tester1", "created_at": "2015-03-04T12:00:00Z",
                    "updated_at": "2026-11-30T08:00:00Z",
                })
                self._send(200, body, head_only=head_only)
            elif login.lower() == "tester1" and sub == "followers":
                self._send(200, json.dumps([{"login": "alice"}, {"login": "bob"}]), head_only=head_only)
            elif login.lower() == "tester1" and sub == "orgs":
                self._send(200, json.dumps([{"login": "acme-labs"}]), head_only=head_only)
            else:
                self._send(404, json.dumps({"message": "Not Found"}), head_only=head_only)
        elif path == "/gh/search/users":
            self._send(200, json.dumps({"total_count": 2, "items": [{"login": "alice"}, {"login": "bob"}]}), head_only=head_only)
        elif path == "/keybase/user/lookup.json":
            qs = parse_qs(urlparse(self.path).query)
            if (qs.get("username", [""])[0] or "").lower() == "tester1":
                body = json.dumps({
                    "status": {"code": 0, "name": "OK"},
                    "them": [{
                        "full_name": "Terry Tester", "location": "Testville, TS",
                        "proofs_summary": {"all": [
                            {"proof_type": "twitter", "nametag": "tester"},
                            {"proof_type": "github", "nametag": "tester1"},
                        ]},
                    }],
                })
            else:
                body = json.dumps({"status": {"code": 205, "name": "NOT_FOUND"}})
            self._send(200, body, head_only=head_only)
        else:
            self._send(404, "not found", head_only=head_only)

    def do_GET(self):  # noqa: N802
        self._route()

    def do_HEAD(self):  # noqa: N802
        self._route(head_only=True)

    def do_POST(self):  # noqa: N802
        self._route()


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer that stays silent when clients drop keep-alive sockets."""

    daemon_threads = True

    def handle_error(self, request, client_address):
        import sys as _sys
        exc = _sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def _fixture_sites(port: int) -> dict[str, dict]:
    base = f"http://127.0.0.1:{port}"

    def entry(probe: str, **extra) -> dict:
        item = {
            "url": f"{base}/u/{{}}",
            "urlMain": f"{base}/",
            "username_claimed": "someone",
            "urlProbe": f"{base}{probe}",
        }
        item.update(extra)
        return item

    return {
        "StatusClaimed": entry("/claimed", errorType="status_code"),
        "StatusAvailable": entry("/available", errorType="status_code"),
        "StatusRedirect": entry("/redirect", errorType="status_code"),
        "MessageClaimed": entry("/msg-claimed", errorType="message", errorMsg="nobody here"),
        "MessageAvailable": entry("/msg-available", errorType="message", errorMsg=["nobody here", "other"]),
        "ResponseUrlClaimed": entry("/ru-claimed", errorType="response_url"),
        "ResponseUrlAvailable": entry("/ru-available", errorType="response_url"),
        "PostClaimed": entry(
            "/post-claimed", errorType="status_code", request_method="POST",
            request_payload={"username": "{}"},
        ),
        "IllegalName": entry("/claimed", errorType="status_code", regexCheck="^[a-z]+$"),
        "SlowTimeout": entry("/slow", errorType="status_code"),
    }


def run_selftest() -> int:
    from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

    QCoreApplication.instance() or QCoreApplication(sys.argv[:1])
    failures: list[str] = []

    # 1. bundled manifest -----------------------------------------------------
    bundled = load_site_data(resources.bundled_sites_path())
    if len(bundled) < 400:
        failures.append(f"bundled manifest only has {len(bundled)} sites (expected 400+)")
    if any("$schema" in name for name in bundled):
        failures.append("$schema leaked into site list")
    popular = popular_subset(bundled)
    if len(popular) < 40:
        failures.append(f"popular preset resolved to only {len(popular)} sites (of {len(POPULAR_SITES)} names)")
    safe = filter_nsfw(bundled, include_nsfw=False)
    nsfw_count = len(bundled) - len(safe)
    if nsfw_count < 1:
        failures.append("NSFW filter removed nothing")
    for sample in ("bad name", "", "a/b", "x" * 80):
        if normalize_username(sample)[1] is None:
            failures.append(f"normalize_username accepted invalid input {sample!r}")

    # 2. live hunt against the local fixture server ---------------------------
    server = _QuietThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    sites = _fixture_sites(port)
    expected = {
        "StatusClaimed": "claimed",
        "StatusAvailable": "available",
        "StatusRedirect": "claimed",
        "MessageClaimed": "claimed",
        "MessageAvailable": "available",
        "ResponseUrlClaimed": "claimed",
        "ResponseUrlAvailable": "available",
        "PostClaimed": "claimed",
        "IllegalName": "illegal",
        "SlowTimeout": "unknown",
    }
    from . import lookups as lookups_mod, preview as preview_mod, related as related_mod

    base = f"http://127.0.0.1:{port}"
    saved_related = dict(related_mod.ENDPOINTS)
    related_mod.ENDPOINTS.update({"github": base + "/gh", "keybase": base + "/keybase"})
    got: dict[str, SiteRow] = {}
    holder: dict = {}
    failure: list[str] = []
    loop = QEventLoop()
    worker = SearchWorker(USERNAME, sites, timeout=1)
    worker.site_done.connect(lambda row: got.__setitem__(row.site, row))
    worker.hunt_done.connect(lambda s: (holder.__setitem__("summary", s), loop.quit()))
    worker.hunt_failed.connect(lambda msg: (failure.append(msg), loop.quit()))
    guard = QTimer()
    guard.setSingleShot(True)
    guard.timeout.connect(loop.quit)
    guard.start(20000)
    worker.start()
    loop.exec()
    worker.wait(3000)
    guard.stop()
    summary = holder.get("summary")

    if failure:
        failures.append(f"worker failed: {failure[0]}")
    if summary is None:
        failures.append("hunt did not finish within 20s")
    for name, status in expected.items():
        row = got.get(name)
        if row is None:
            failures.append(f"missing result for {name}")
        elif row.status != status:
            failures.append(f"{name}: expected {status}, got {row.status} ({row.context})")
    illegal = got.get("IllegalName")
    if illegal is not None and illegal.url:
        failures.append("IllegalName should not expose a profile URL")
    related_expect = {
        "GitHub profile": ("claimed", "Found"),
        "GitHub related people": ("info", "People"),
        "Keybase identity": ("claimed", "Found"),
    }
    for name, (st, label) in related_expect.items():
        row = got.get(name)
        if row is None:
            failures.append(f"missing related-people row {name}")
        elif row.status != st or row.label != label:
            failures.append(f"related {name}: got {(row.status, row.label)} expected {(st, label)}")
    gh = got.get("GitHub profile")
    gh_ctx = (gh.context or "") if gh else ""
    if gh and not all(x in gh_ctx for x in ("Terry Tester", "terry@example.com", "old: joined 2015-03-04", "new: updated 2026-11-30")):
        failures.append(f"GitHub profile context missing contact/old-new info: {gh_ctx}")
    rel = got.get("GitHub related people")
    if rel and ("@alice" not in (rel.context or "") or "acme-labs" not in (rel.context or "")):
        failures.append(f"GitHub related people context unexpected: {rel.context}")
    kb = got.get("Keybase identity")
    if kb and "twitter (@tester)" not in (kb.context or ""):
        failures.append(f"Keybase context unexpected: {kb.context}")
    if summary is not None and summary["scanned"] != len(expected) + 3:
        failures.append(f"summary scanned {summary['scanned']} != {len(expected) + 3}")
    if summary is not None and summary.get("base_sites") != len(expected):
        failures.append(f"summary base_sites {summary.get('base_sites')} != {len(expected)}")


    # 3b. live lookup engines against the fixture server (email / phone / address / IP) --------
    saved_endpoints = dict(lookups_mod.ENDPOINTS)
    lookups_mod.ENDPOINTS.update({
        "gravatar": base + "/gravatar", "avatar": base + "/avatar", "doh": base + "/dns",
        "kickbox": base + "/kickbox", "rdap": base + "/rdap", "nominatim": base + "/nominatim",
        "timeapi": base + "/timeapi", "ipwho": base + "/ipwho", "xposed": base + "/xposed",
    })
    try:
        email_rows = lookups_mod.lookup_email(LOOKUP_EMAIL, timeout=5)
        got_l = {r.site: r for r in email_rows}
        email_expect = {
            "Gravatar profile": ("claimed", "Found"), "Gravatar avatar": ("claimed", "Found"),
            "Data breaches": ("unknown", "Exposed"), "Mail server (MX)": ("info", ""),
            "SPF record": ("info", ""), "DMARC record": ("info", ""),
            "Disposable domain": ("info", "Not listed"), "Domain registration": ("info", ""),
            "Web pages (DuckDuckGo)": ("info", "Search link"), "Google search": ("info", "Search link"),
            "GitHub profile": ("claimed", "Found"), "GitHub related people": ("info", "People"),
            "Keybase identity": ("claimed", "Found"),
        }
        if len(email_rows) != 13:
            failures.append(f"email lookup returned {len(email_rows)} rows (expected 13)")
        for site, (st, label) in email_expect.items():
            row = got_l.get(site)
            if row is None:
                failures.append(f"email lookup missing {site}")
            elif row.status != st or row.label != label:
                failures.append(f"email lookup {site}: got {(row.status, row.label)} expected {(st, label)}")
        prof = got_l.get("Gravatar profile")
        if prof and "linked account" not in (prof.context or ""):
            failures.append("gravatar profile context should list linked accounts")
        breach = got_l.get("Data breaches")
        bctx = (breach.context or "") if breach else ""
        if "Passwords" not in bctx or "Usernames" not in bctx or "plaintext passwords are never shown" not in bctx:
            failures.append("breach row should report leaked Passwords/Usernames exposure")
        mx = got_l.get("Mail server (MX)")
        if mx and "mail.example.com" not in (mx.context or ""):
            failures.append("MX row missing fixture host")
        rdap_row = got_l.get("Domain registration")
        if rdap_row and "Example Registrar" not in (rdap_row.context or ""):
            failures.append("RDAP row missing registrar")
        email_gh = got_l.get("GitHub profile")
        if email_gh and "Terry Tester" not in (email_gh.context or ""):
            failures.append("email related GitHub profile missing")
        if got_l.get("Web pages (DuckDuckGo)") and "duckduckgo.com/?q=" not in got_l["Web pages (DuckDuckGo)"].url:
            failures.append("email web pages link missing")

        disposable_rows = lookups_mod.lookup_email("someone@mailinator.com", timeout=5)
        disp = {r.site: r for r in disposable_rows}.get("Disposable domain")
        if disp is None or disp.status != "unknown" or disp.label != "Disposable":
            failures.append("disposable domain was not flagged")

        phone_rows = lookups_mod.lookup_phone("+1 415 555 2671", timeout=5)
        if len(phone_rows) != 5 or phone_rows[0].status != "info" or "United States" not in (phone_rows[0].context or ""):
            failures.append(f"phone lookup unexpected: {[(r.site, r.status) for r in phone_rows]}")
        if not any("wa.me/14155552671" in r.url for r in phone_rows):
            failures.append("phone lookup missing wa.me link")
        if not any("truecaller.com/search/us/4155552671" in r.url for r in phone_rows):
            failures.append("phone lookup missing Truecaller link")
        bad_phone = lookups_mod.lookup_phone("+999 1234567", timeout=5)
        if not bad_phone or bad_phone[0].status != "unknown" or bad_phone[0].label != "Invalid":
            failures.append("invalid phone number was not flagged")
        if not all(r.label == "Skipped" for r in bad_phone[1:]):
            failures.append("invalid phone number should skip link rows")

        addr_rows = lookups_mod.lookup_address("White House, Washington", timeout=5)
        a1 = addr_rows[0] if addr_rows else None
        if a1 is None or a1.status != "claimed" or "White House" not in (a1.context or "") or "openstreetmap.org" not in a1.url:
            failures.append(f"address lookup failed: {a1 and (a1.status, a1.context)}")
        if len(addr_rows) != 7 or "United States" not in (addr_rows[1].context or ""):
            failures.append(f"address details row unexpected: {[(r.site, r.status) for r in addr_rows]}")
        if "Europe/London" not in (addr_rows[3].context or "") or "14:31" not in (addr_rows[3].context or ""):
            failures.append(f"address timezone row unexpected: {addr_rows[3].context}")
        if "google.com/maps" not in (addr_rows[4].url or "") or addr_rows[4].label != "Map link":
            failures.append(f"address Google Maps row unexpected: {addr_rows[4].url}")
        if "GitHub users nearby" not in [r.site for r in addr_rows]:
            failures.append("address GitHub users nearby row missing")
        nearby = next((r for r in addr_rows if r.site == "GitHub users nearby"), None)
        if nearby and ("@alice" not in (nearby.context or "") or nearby.label != "People"):
            failures.append(f"GitHub users nearby unexpected: {nearby.context}")
        rev_rows = lookups_mod.lookup_address("51.5007, -0.1246", timeout=5)
        if not rev_rows or rev_rows[0].status != "claimed" or "Big Ben" not in (rev_rows[0].context or ""):
            failures.append("reverse geocode lookup failed")
        none_rows = lookups_mod.lookup_address("zzzz no such place", timeout=5)
        if not none_rows or none_rows[0].status != "available" or none_rows[0].label != "Not found" or len(none_rows) != 7:
            failures.append(f"address 'not found' lookup unexpected: {len(none_rows)} rows")
        if not all(r.label == "Skipped" for r in none_rows[1:]):
            failures.append("address 'not found' should mark the remaining checks as Skipped")

        ip_rows = lookups_mod.lookup_ip("8.8.8.8", timeout=5)
        i_map = {r.site: r for r in ip_rows}
        if len(ip_rows) != 6:
            failures.append(f"ip lookup returned {len(ip_rows)} rows (expected 6)")
        if not any(r.site == "Web pages (DuckDuckGo)" and "duckduckgo.com/?q=" in r.url for r in ip_rows):
            failures.append("ip web pages link missing")
        geo = i_map.get("IP geolocation")
        if geo is None or geo.status != "info" or "Google LLC" not in (geo.context or "") or "San Jose, California" not in (geo.context or ""):
            failures.append(f"ip geolocation row wrong: {geo and geo.context}")
        ptr = i_map.get("Reverse DNS (PTR)")
        if ptr is None or ptr.status != "info" or "dns.google" not in (ptr.context or ""):
            failures.append("ip PTR row wrong")
        reg = i_map.get("Network registration")
        if reg is None or reg.status != "info" or "GOGL" not in (reg.context or ""):
            failures.append("ip RDAP row wrong")
        abuse = i_map.get("Abuse contact")
        if abuse is None or abuse.status != "info" or "abuse@example.net" not in (abuse.context or ""):
            failures.append("ip abuse contact row wrong")
        shodan = i_map.get("Shodan host report")
        if shodan is None or "shodan.io/host/8.8.8.8" not in shodan.url:
            failures.append("ip Shodan link missing")
        priv = {r.site: r for r in lookups_mod.lookup_ip("192.168.1.1", timeout=5)}
        if priv.get("IP geolocation") is None or priv["IP geolocation"].status != "unknown":
            failures.append("private IP geolocation should be flagged unavailable")

        with tempfile.TemporaryDirectory(prefix="sherlock-lookup-") as tmp:
            from pathlib import Path

            out_dir = Path(tmp)
            html_path = exports.export_html(out_dir / "lookup.html", LOOKUP_EMAIL, email_rows, elapsed=0.9, mode="email")
            json_path = exports.export_json(out_dir / "lookup.json", LOOKUP_EMAIL, email_rows, elapsed=0.9, mode="email")
            html_text = html_path.read_text(encoding="utf-8")
            if "EMAIL REPORT" not in html_text or "Leaked data" not in html_text or "Found" not in html_text:
                failures.append("lookup HTML report missing expected content")
            json_data = json.loads(json_path.read_text(encoding="utf-8"))
            if json_data.get("mode") != "email" or json_data.get("summary", {}).get("info") != 8:
                failures.append(f"lookup JSON summary unexpected: {json_data.get('summary')} mode={json_data.get('mode')}")

        # 3c. live page preview against the fixture page + image ------------------------------
        pv = preview_mod.fetch_preview(base + "/preview-page", timeout=5)
        if pv.status != 200 or pv.title != "Fixture OG Title" or "Fixture description" not in pv.description \
                or pv.site_name != "Fixture Site" or not pv.image_url.endswith("/preview-image.png"):
            failures.append(f"preview parse unexpected: {pv}")
        img = preview_mod.fetch_image(pv.image_url, timeout=5)
        if not img or not img.startswith(b"\x89PNG"):
            failures.append("preview image download failed")
        if not preview_mod.fetch_preview("ftp://example.com/x").error:
            failures.append("non-http preview url should fail cleanly")
    finally:
        lookups_mod.ENDPOINTS.clear()
        lookups_mod.ENDPOINTS.update(saved_endpoints)
        related_mod.ENDPOINTS.clear()
        related_mod.ENDPOINTS.update(saved_related)
        server.shutdown()
        server.server_close()

    # 3. exports --------------------------------------------------------------
    rows = [got[name] for name in expected if name in got]
    if rows:
        with tempfile.TemporaryDirectory(prefix="sherlock-selftest-") as tmp:
            from pathlib import Path

            out = Path(tmp)
            csv_path = exports.export_csv(out / "r.csv", USERNAME, rows)
            json_path = exports.export_json(out / "r.json", USERNAME, rows, elapsed=1.25)
            html_path = exports.export_html(out / "r.html", USERNAME, rows, elapsed=1.25)
            csv_text = csv_path.read_text(encoding="utf-8-sig")
            json_data = json.loads(json_path.read_text(encoding="utf-8"))
            html_text = html_path.read_text(encoding="utf-8")
            if "site,url,status" not in csv_text.splitlines()[0]:
                failures.append("CSV header unexpected")
            if f"{USERNAME}" not in csv_text or "StatusClaimed" not in csv_text:
                failures.append("CSV rows missing")
            if json_data.get("summary", {}).get("total") != len(rows):
                failures.append("JSON summary total mismatch")
            if "StatusClaimed" not in html_text or "tester1" not in html_text:
                failures.append("HTML report missing content")

    # 4. offline parser / validation checks for the newer tool modules (no network) -------------
    try:
        from . import burnpermits as bp_mod, courts as courts_mod, deeds as deeds_mod, imei_lookup as imei_mod, lawupdates as lu_mod, scanner as scanner_mod

        if imei_mod.luhn_check_digit("35391511000000") != "9" or not imei_mod.imei_luhn_valid("353915110000009"):
            failures.append("IMEI Luhn validation failed")
        if imei_mod.luhn_check_digit("49015420323751") != "8":
            failures.append("IMEI Luhn known sample failed")
        inv_rows = imei_mod.lookup_imei("abc")
        if not inv_rows or inv_rows[0].label != "Invalid":
            failures.append("IMEI invalid input not rejected")
        db = imei_mod.parse_tac_csv('Brand,TAC,SPECS\nSAMSUNG,35391511,"SAMSUNG GALAXY S9, SM-G965F"\nXIAOMI,86063108,XIAOMI REDMI 15C\n')
        if db.get("35391511", ("", ""))[0] != "SAMSUNG" or "GALAXY S9" not in db["35391511"][1] or db.get("86063108", ("", ""))[0] != "XIAOMI":
            failures.append(f"TAC CSV parser failed: {db}")

        cl_html = '<article><h3 class="bottom serif"><a class="visitable" href="/opinion/123/foo/?q=x">Foo v. Bar (N.Y. 2024)</a></h3><div class="bottom"><span class="meta-data-header">Date Filed:</span><time class="meta-data-value" datetime="2024-10-02">October 2nd, 2024</time><span class="meta-data-header">Status:</span><span class="meta-data-value">Published</span><span class="meta-data-header">Citations: </span><span class="meta-data-value">336 A.3d 890</span><span class="meta-data-header">Docket Number:</span><span class="meta-data-value select-all">2022-0407</span></div><p>Some snippet text.</p></article>'
        court_hits = courts_mod.parse_courtlistener(cl_html)
        if len(court_hits) != 1 or court_hits[0].docket != "2022-0407" or "A.3d 890" not in court_hits[0].citation or court_hits[0].url != "https://www.courtlistener.com/opinion/123/foo/":
            failures.append(f"CourtListener parser failed: {court_hits}")
        nc_html = '<h4 class="col-12">25-123 : State v. Example</h4><a href="https://appellate.nccourts.org/dockets.php?court=2&docket=2-2025-0123-001">Docket Sheet</a><a href="https://appellate.nccourts.org/orders.php?court=2&docket=25-123">Orders</a><span>3 results</span><h4 class="col-12">25-999 : Restricted Case - Not Available Online</h4>'
        nc_total, nc_hits = courts_mod.parse_ncappellate(nc_html)
        if nc_total != 3 or len(nc_hits) != 2 or nc_hits[0].docket != "25-123" or not nc_hits[0].docket_sheet_url or "Restricted" not in nc_hits[1].status:
            failures.append(f"NC appellate parser failed: total={nc_total} hits={nc_hits}")
        if not courts_mod.looks_like_docket("23-456") or not courts_mod.looks_like_docket("5:24-cv-00123") or courts_mod.looks_like_docket("John Smith"):
            failures.append("docket detection heuristic failed")

        deed_html = ('<table id="ctl00_cphMain_tcMain_tpInstruments_ucInstrumentsGridV2_cpgvInstruments">'
                     '<tr class="cottPagedGridViewRowStyle"><td>1</td><td>01/23/2024</td><td>CRP</td><td>P/A</td>'
                     '<td><div><table><tr><td><b>SMITH, JOHN</b></td></tr></table></div></td>'
                     '<td><div><table><tr><td>SMITH, DOLLIE L</td></tr><tr><td>SMITH, JAMES H</td></tr></table></div></td>'
                     '<td><div><table></table></div></td><td></td><td>1436 / 92</td><td></td><td></td><td>1</td></tr>'
                     '<tr class="cottPagedGridViewAltRowStyle"><td>2</td><td>06/26/2025</td><td>CRP</td><td>DEED</td>'
                     '<td><div><table><tr><td>SMITH, JOHN M</td></tr></table></div></td><td><div><table><tr><td>YOUNG, SAMUEL</td></tr></table></div></td>'
                     '<td>Parcel ID: 021</td><td></td><td>1464 / 334</td><td></td><td></td><td>1</td></tr></table>Your search returned 2 results')
        parsed = deeds_mod.parse_cott_results(deed_html)
        if parsed["total"] != 2 or len(parsed["rows"]) != 2 or parsed["rows"][0]["kind"] != "P/A" or parsed["rows"][0]["book_page"] != "1436 / 92" \
                or parsed["rows"][0]["grantors"] != ["SMITH, JOHN"] or parsed["rows"][0]["grantees"] != ["SMITH, DOLLIE L", "SMITH, JAMES H"]:
            failures.append(f"Cott results parser failed: {parsed}")
        if not deeds_mod.is_advance_doc(parsed["rows"][0]) or deeds_mod.is_advance_doc(parsed["rows"][1]):
            failures.append("advance-directive flagging failed")
        if deeds_mod._parse_name("Smith, John") != ("Smith", "John") or deeds_mod._parse_name("John Smith") != ("Smith", "John") or deeds_mod._parse_name("Smith") != ("Smith", ""):
            failures.append("deeds name parser failed")

        if bp_mod.date_to_portal(bp_mod.datetime(2027, 1, 1).date()) != "1/1/2027":
            failures.append("burn permit date formatting failed")
        base_fields = {"county": "Rowan", "first_name": "Test", "last_name": "Person", "community": "Salisbury", "miles": "1.5", "landmark": "Main St", "datestart": "12/25/2026", "dateend": "12/27/2026", "acres": "0.25", "comments": "", "street": "1 Main St", "town": "Salisbury", "zipcode": "28144", "email": "test@example.com", "phone": "704-555-0100", "leaves": True}
        data, errs = bp_mod.prepare_permit(base_fields, allowed_dates=["12/24/2026", "12/25/2026", "12/26/2026", "12/27/2026"], today=bp_mod.datetime(2026, 12, 24).date())
        if errs or data.get("phone") != "7045550100" or data.get("leaves") != "leaves":
            failures.append(f"burn permit prepare failed: {errs} {data}")
        bad = dict(base_fields)
        bad.update({"email": "nope", "acres": "0", "dateend": "12/20/2026"})
        bad.pop("leaves", None)
        _, bad_errs = bp_mod.prepare_permit(bad, today=bp_mod.datetime(2026, 12, 24).date())
        if len(bad_errs) < 3:
            failures.append(f"burn permit validation missed bad fields: {bad_errs}")

        rss = '<rss><channel><item><title>NC House passes new gun law - Example News</title><link>https://example.com/a</link><pubDate>Wed, 23 Dec 2026 08:00:00 GMT</pubDate><source>Example News</source><description>State lawmakers passed a gun bill.</description></item></channel></rss>'
        items = lu_mod.parse_rss(rss)
        if len(items) != 1 or items[0]["title"] != "NC House passes new gun law" or items[0]["date"] != "2026-12-23" or items[0]["source"] != "Example News":
            failures.append(f"RSS parser failed: {items}")
        fr = lu_mod.parse_federal_register({"results": [{"title": "Firearms rule", "html_url": "https://www.federalregister.gov/x", "publication_date": "2026-12-20", "type": "Rule", "abstract": "A rule.", "agencies": [{"name": "ATF"}]}]})
        if len(fr) != 1 or "Federal Register" not in fr[0]["source"] or fr[0]["kind"] != "Rule":
            failures.append(f"Federal Register parser failed: {fr}")
        if not lu_mod._relevant_news("guns", {"title": "NC House passes gun bill", "summary": ""}) or lu_mod._relevant_news("guns", {"title": "Deputies seize firearms in drug trafficking arrest", "summary": ""}):
            failures.append("law updates relevance filter failed")

        if scanner_mod.classify_category("Flagler County Fire & EMS", "fire, ems") != "Fire & EMS" or scanner_mod.classify_category("Travis County Law Enforcement", "police") != "Police":
            failures.append("scanner category classification failed")
        if not scanner_mod.looks_public_safety("TrunkRelay Fire & EMS", "fire, ems, p25") or scanner_mod.looks_public_safety("Fire Vibes Radio", "music, dance"):
            failures.append("scanner public-safety filter failed")
        st, err = scanner_mod.add_custom_station("Selftest Feed", "https://example.com/selftest-stream.mp3", "Police", "Raleigh, NC")
        if err or st is None or not scanner_mod.is_favorite("https://example.com/selftest-stream.mp3"):
            failures.append(f"scanner custom station/favorite failed: {err}")
        else:
            scanner_mod.remove_custom_station(st["url"])
            if scanner_mod.load_favorites() or scanner_mod.load_custom_stations():
                failures.append("scanner favorite cleanup failed")
    except Exception as exc:
        failures.append(f"new module selftest exception: {type(exc).__name__}: {exc}")

    if failures:
        print("selftest FAILED:")
        for item in failures:
            print("  -", item)
        return 1
    claimed = sum(1 for r in got.values() if r.status == "claimed")
    print(
        f"selftest ok: {len(bundled)} sites bundled ({nsfw_count} NSFW), popular preset {len(popular)} sites, "
        f"{len(expected)}/{len(expected)} probes matched ({claimed} claimed), "
        f"lookups ok (email 13, phone 5, address 7, IP 6), related people + preview ok, courts/deeds/burn/law-updates/IMEI/scanner parsers ok, exports ok"
    )
    return 0


def run_smoke() -> int:
    """Offscreen end-to-end GUI check: drives the real MainWindow through a fixture hunt.

    Intended for CI (``Sherlock.exe --smoke``): needs no display and no external network.
    Saves a screenshot of the finished window to ``<data dir>/smoke.png``.
    """
    import os
    from pathlib import Path

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if os.name == "nt" and not os.environ.get("QT_QPA_FONTDIR"):
        fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        if fonts.exists():
            os.environ["QT_QPA_FONTDIR"] = str(fonts)
    os.environ.setdefault("SHERLOCK_OFFLINE", "1")

    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtGui import QFont
    from PySide6.QtWidgets import QApplication

    from . import theme
    from .mainwindow import MainWindow

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setFont(QFont(theme.available_family(["Segoe UI Variable Text", "Segoe UI", "Arial"]), 10))
    app.setStyleSheet(theme.stylesheet())

    server = _QuietThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sites = _fixture_sites(server.server_address[1])
    sites.pop("SlowTimeout")

    from . import lookups as lookups_mod, related as related_mod
    base = f"http://127.0.0.1:{server.server_address[1]}"
    saved_endpoints = dict(lookups_mod.ENDPOINTS)
    saved_related = dict(related_mod.ENDPOINTS)
    related_mod.ENDPOINTS.update({"github": base + "/gh", "keybase": base + "/keybase"})

    failures: list[str] = []
    window = MainWindow(site_data=sites)
    window.resize(1260, 880)
    window.show()
    app.processEvents()
    window.username_edit.setText(USERNAME)
    window._start_hunt()
    if window.worker is None:
        failures.append("hunt did not start")
    else:
        loop = QEventLoop()
        guard = QTimer()
        guard.setSingleShot(True)
        guard.timeout.connect(loop.quit)
        guard.start(20000)
        poll = QTimer()
        poll.setInterval(40)
        poll.timeout.connect(lambda: window.worker is None and loop.quit())
        poll.start()
        loop.exec()
        poll.stop()
        guard.stop()
        app.processEvents()
        if window.worker is not None:
            failures.append("hunt did not finish within 20 s")
        if window.model.rowCount() != 12:
            failures.append(f"expected 12 rows (9 sites + 3 related people), got {window.model.rowCount()}")
        if window.stats_claimed.value_label.text() != "7":
            failures.append(f"expected 7 found/claimed, got {window.stats_claimed.value_label.text()!r}")
        if not window._persistent_footer.startswith("Hunt complete"):
            failures.append(f"unexpected footer: {window._persistent_footer!r}")
    try:
        shot = resources.data_dir() / "smoke.png"
        window.grab().save(str(shot))
        print("screenshot:", shot)
    except Exception as exc:  # pragma: no cover
        print("screenshot failed:", exc)
    window.close()
    lookups_mod.ENDPOINTS.clear()
    lookups_mod.ENDPOINTS.update(saved_endpoints)
    related_mod.ENDPOINTS.clear()
    related_mod.ENDPOINTS.update(saved_related)
    server.shutdown()
    server.server_close()

    if failures:
        print("smoke FAILED:")
        for item in failures:
            print("  -", item)
        return 1
    print("smoke ok: GUI hunted 9 fixture sites + 3 related-people checks (7 found), rendered and closed cleanly")
    return 0
