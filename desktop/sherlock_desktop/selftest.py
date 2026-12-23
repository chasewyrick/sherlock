"""Offline self-test for Sherlock Desktop.

Run with ``python -m desktop.sherlock_desktop --selftest`` (or ``Sherlock.exe --selftest``).
It spins up a tiny local HTTP server, runs a real hunt through :class:`SearchWorker`
against deterministic fixtures and checks that every detection mode, exports and the
bundled site manifest behave. No external network access is required.
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # silence test server
        pass

    def _send(self, code: int, body: str, headers: dict | None = None, head_only: bool = False):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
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
        else:
            self._send(404, "not found", head_only=head_only)

    def do_GET(self):  # noqa: N802
        self._route()

    def do_HEAD(self):  # noqa: N802
        self._route(head_only=True)

    def do_POST(self):  # noqa: N802
        self._route()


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
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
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
    server.shutdown()
    server.server_close()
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
    if summary is not None and summary["scanned"] != len(expected):
        failures.append(f"summary scanned {summary['scanned']} != {len(expected)}")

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

    if failures:
        print("selftest FAILED:")
        for item in failures:
            print("  -", item)
        return 1
    claimed = sum(1 for r in got.values() if r.status == "claimed")
    print(
        f"selftest ok: {len(bundled)} sites bundled ({nsfw_count} NSFW), popular preset {len(popular)} sites, "
        f"{len(expected)}/{len(expected)} probes matched ({claimed} claimed), exports ok"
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

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sites = _fixture_sites(server.server_address[1])
    sites.pop("SlowTimeout")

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
        if window.model.rowCount() != 9:
            failures.append(f"expected 9 rows, got {window.model.rowCount()}")
        if window.stats_claimed.value_label.text() != "5":
            failures.append(f"expected 5 claimed, got {window.stats_claimed.value_label.text()!r}")
        if not window._persistent_footer.startswith("Hunt complete"):
            failures.append(f"unexpected footer: {window._persistent_footer!r}")
    try:
        shot = resources.data_dir() / "smoke.png"
        window.grab().save(str(shot))
        print("screenshot:", shot)
    except Exception as exc:  # pragma: no cover
        print("screenshot failed:", exc)
    window.close()
    server.shutdown()
    server.server_close()

    if failures:
        print("smoke FAILED:")
        for item in failures:
            print("  -", item)
        return 1
    print("smoke ok: GUI hunted 9 fixture sites (5 claimed), rendered and closed cleanly")
    return 0
