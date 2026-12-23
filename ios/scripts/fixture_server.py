#!/usr/bin/env python3
"""Tiny stdlib-only HTTP fixture server for the Swift engine self-test.

Prints the chosen port on the first stdout line (flush=True), then serves
deterministic responses for every Sherlock detection mode.

Usage: python3 ios/scripts/fixture_server.py [--port 0]
"""
import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

USERNAME = "tester1"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # keep stdout clean: the first line is the port
        pass

    def _send(self, code, body, headers=None, head_only=False, content_type="text/html; charset=utf-8"):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if not head_only:
            try:
                self.wfile.write(data)
            except OSError:
                pass

    def _route(self, head_only=False):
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
        elif path == "/waf":
            self._send(200, '<html><span id="challenge-error-text">blocked</span></html>', head_only=head_only)
        elif path == "/latin1":
            # windows-1252 bytes: "Neexistujicí profil" (Czech site fixture)
            self._send(200, "Neexistujic\u00ed profil".encode("cp1252"), head_only=head_only,
                       content_type="text/html; charset=windows-1252")
        elif path == "/post-claimed":
            length = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
            except ValueError:
                payload = {}
            ok = self.command == "POST" and payload.get("username") == USERNAME
            self._send(200 if ok else 400, json.dumps({"ok": ok}), head_only=head_only, content_type="application/json")
        elif path == "/post-available":
            self._send(400, '{"ok":false}', head_only=head_only, content_type="application/json")
        elif path == "/slow":
            time.sleep(2.0)
            self._send(200, "late", head_only=head_only)
        else:
            self._send(404, "not found", head_only=head_only)

    def do_GET(self):  # noqa: N802
        self._route()

    def do_HEAD(self):  # noqa: N802
        self._route(head_only=True)

    def do_POST(self):  # noqa: N802
        self._route()


def main():
    parser = argparse.ArgumentParser(description="Sherlock iOS engine self-test fixture server")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.daemon_threads = True
    print(server.server_address[1], flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
