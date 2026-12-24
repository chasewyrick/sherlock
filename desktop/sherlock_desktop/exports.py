"""Export helpers: CSV, JSON and a self-contained HTML report."""
from __future__ import annotations

import csv
import html
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from .engine import SiteRow, row_rank
from .theme import STATUS

STATUS_LABELS = {key: value[0] for key, value in STATUS.items()}
STATUS_LABELS.update({"claimed": "Claimed", "available": "Available"})

MODE_TITLES = {
    "username": "USERNAME REPORT",
    "email": "EMAIL REPORT",
    "phone": "PHONE REPORT",
    "address": "ADDRESS REPORT",
    "ip": "IP ADDRESS REPORT",
}

LOOKUP_SOURCES = (
    "Gravatar, XposedOrNot breach analytics, Google DNS-over-HTTPS, Kickbox disposable domains, "
    "RDAP, OpenStreetMap Nominatim, timeapi.io, ipwho.is and Shodan links"
)


def sorted_rows(rows: list[SiteRow]) -> list[SiteRow]:
    return sorted(rows, key=row_rank)


def found_rows(rows: list[SiteRow]) -> list[SiteRow]:
    return sorted((r for r in rows if r.status == "claimed"), key=lambda r: r.site.lower())


def counts(rows: list[SiteRow]) -> dict[str, int]:
    out = {"claimed": 0, "available": 0, "unknown": 0, "waf": 0, "illegal": 0, "info": 0}
    for row in rows:
        out[row.status] = out.get(row.status, 0) + 1
    out["issues"] = out["unknown"] + out["waf"] + out["illegal"]
    out["total"] = len(rows)
    return out


def format_time(seconds: float | None) -> str:
    if seconds is None:
        return ""
    if seconds < 1:
        return f"{int(round(seconds * 1000))} ms"
    return f"{seconds:.2f} s"


def export_csv(path: str | Path, username: str, rows: list[SiteRow]) -> Path:
    path = Path(path)
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(["username", "site", "url", "status", "response_time_s", "http_status", "context"])
        for row in sorted_rows(rows):
            status_text = row.display_label if row.label else STATUS_LABELS.get(row.status, row.status)
            if row.status == "claimed" and not row.label:
                status_text = "Claimed"
            elif row.status == "available" and not row.label:
                status_text = "Available"
            writer.writerow([
                username,
                row.site,
                row.url,
                status_text,
                f"{row.query_time:.3f}" if isinstance(row.query_time, (int, float)) else "",
                row.http_status if row.http_status not in (None, "") else "",
                (row.context or "").replace("\n", " ").strip(),
            ])
    return path


def export_json(path: str | Path, username: str, rows: list[SiteRow], elapsed: float | None = None,
                mode: str = "username") -> Path:
    path = Path(path)
    c = counts(rows)
    payload = {
        "app": "Sherlock Desktop",
        "mode": mode,
        "username": username,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "elapsed_seconds": round(elapsed, 2) if elapsed is not None else None,
        "summary": c,
        "results": [
            {
                "site": row.site,
                "url": row.url,
                "status": row.status,
                "status_label": row.display_label,
                "response_time_s": round(row.query_time, 3) if isinstance(row.query_time, (int, float)) else None,
                "http_status": row.http_status if row.http_status not in (None, "") else None,
                "context": (row.context or "").strip() or None,
            }
            for row in sorted_rows(rows)
        ],
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def export_html(path: str | Path, username: str, rows: list[SiteRow], elapsed: float | None = None,
                mode: str = "username") -> Path:
    path = Path(path)
    lookup = mode != "username"
    c = counts(rows)
    generated = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z").strip()

    style = {
        "claimed": ("#3DDC97", "#123A2E"),
        "available": ("#94A3B8", "#1A2334"),
        "unknown": ("#F5B942", "#3A2E12"),
        "waf": ("#FB923C", "#3B2513"),
        "illegal": ("#B49BF5", "#2A2247"),
        "info": ("#60A5FA", "#12243D"),
    }
    body_rows = []
    for row in sorted_rows(rows):
        fg, bg = style.get(row.status, style["unknown"])
        label = html.escape(row.display_label)
        site = html.escape(row.site)
        url = html.escape(row.url, quote=True)
        clickable = bool(row.url) and row.status in ("claimed", "available", "info")
        if clickable:
            site_cell = f'<a class="site" href="{url}" target="_blank" rel="noopener">{site}</a>'
            link_cell = f'<a class="open" href="{url}" target="_blank" rel="noopener">Open ↗</a>'
        else:
            site_cell = f'<span class="site">{site}</span>'
            link_cell = '<span class="dim">—</span>'
        context = html.escape((row.context or "").strip())
        limit = 600 if lookup else 140
        if len(context) > limit:
            context = context[: limit - 1] + "…"
        domain = html.escape(site_domain(row))
        dom_html = f'<div class="dom">{domain}</div>' if domain else ""
        body_rows.append(
            f'<tr class="r-{row.status}"><td>{site_cell}{dom_html}<div class="ctx">{context}</div></td>'
            f'<td><span class="pill" style="color:{fg};background:{bg}">{label}</span></td>'
            f'<td class="num">{html.escape(format_time(row.query_time))}</td>'
            f'<td class="num">{html.escape(str(row.http_status if row.http_status not in (None, "") else "—"))}</td>'
            f"<td>{link_cell}</td></tr>"
        )

    e_user = html.escape(username)
    title_text = html.escape(MODE_TITLES.get(mode, "SHERLOCK REPORT"))
    if lookup:
        cards = [
            ("c-claimed", c["claimed"], "Found"),
            ("c-available", c["available"], "Not found"),
            ("c-issues", c["issues"], "Warnings"),
            ("c-info", c["info"], "Info"),
            ("", c["total"], "Checks run"),
            ("", html.escape(format_time(elapsed)) if elapsed else "—", "Elapsed"),
        ]
        meta_extra = f"{c['total']} checks"
        footer_extra = (
            f"Live lookups used {html.escape(LOOKUP_SOURCES)}. "
            "Breach results list which services were breached and which kinds of data "
            "(passwords, usernames, …) were exposed — plaintext passwords are never fetched or shown. "
            "Info and warning rows are context, not verdicts; verify manually."
        )
    else:
        cards = [
            ("c-claimed", c["claimed"], "Claimed"),
            ("c-available", c["available"], "Available"),
            ("c-issues", c["issues"], "Unknown / blocked"),
            ("", c["total"], "Sites checked"),
            ("", html.escape(format_time(elapsed)) if elapsed else "—", "Elapsed"),
        ]
        meta_extra = f"{c['total']} sites checked"
        footer_extra = (
            "“Claimed” means the username responded as an existing account at scan time — always verify manually. "
            "“Unknown” and “Blocked” results are inconclusive (timeouts, WAFs or rate limits), not proof of absence."
        )
    cards_html = "\n".join(
        f'    <div class="card {cls}"><b>{val}</b><small>{cap}</small></div>' for cls, val, cap in cards
    )
    head_label = "Source / details" if lookup else "Site"

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sherlock report — {e_user}</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:#0B0F17; color:#E8EDF7; font-family:"Segoe UI",system-ui,-apple-system,Segoe UI,sans-serif; }}
  .wrap {{ max-width: 980px; margin: 0 auto; padding: 40px 24px 64px; }}
  .brand {{ display:flex; align-items:center; gap:12px; color:#F5B942; font-weight:800; letter-spacing:2.5px; font-size:13px; }}
  .brand span.dot {{ width:10px; height:10px; border-radius:50%; background:#3DDC97; display:inline-block; }}
  h1 {{ margin:14px 0 4px; font-size:34px; letter-spacing:-0.5px; word-break:break-word; }}
  h1 em {{ color:#F5B942; font-style:normal; }}
  .meta {{ color:#8A96AC; font-size:13px; }}
  .cards {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(130px,1fr)); gap:12px; margin:26px 0 10px; }}
  .card {{ background:#111827; border:1px solid #222D42; border-radius:14px; padding:16px 18px; }}
  .card b {{ display:block; font-size:26px; font-weight:700; }}
  .card small {{ color:#8A96AC; font-size:11px; letter-spacing:1px; text-transform:uppercase; font-weight:700; }}
  .c-claimed b {{ color:#3DDC97; }} .c-available b {{ color:#94A3B8; }} .c-issues b {{ color:#F5B942; }} .c-info b {{ color:#60A5FA; }}
  .panel {{ background:#111827; border:1px solid #222D42; border-radius:14px; margin-top:18px; overflow:hidden; }}
  table {{ width:100%; border-collapse:collapse; font-size:13.5px; }}
  th {{ text-align:left; font-size:10.5px; text-transform:uppercase; letter-spacing:1px; color:#5C6880; padding:12px 16px; border-bottom:1px solid #222D42; }}
  td {{ padding:12px 16px; border-bottom:1px solid #182133; vertical-align:top; }}
  tr:last-child td {{ border-bottom:none; }}
  tr.r-claimed td:first-child {{ box-shadow: inset 3px 0 0 #3DDC97; }}
  tr.r-info td:first-child {{ box-shadow: inset 3px 0 0 #60A5FA; }}
  .site {{ color:#E8EDF7; font-weight:600; text-decoration:none; }}
  a.site:hover {{ color:#F5B942; }}
  .dom {{ color:#5C6880; font-size:11px; margin-top:1px; }}
  .ctx {{ color:#8A96AC; font-size:12px; margin-top:4px; word-break:break-word; line-height:1.45; }}
  .pill {{ display:inline-block; padding:4px 11px; border-radius:999px; font-size:11.5px; font-weight:700; white-space:nowrap; }}
  .num {{ color:#8A96AC; white-space:nowrap; font-variant-numeric: tabular-nums; }}
  .open {{ color:#F5B942; font-weight:600; text-decoration:none; white-space:nowrap; }}
  .open:hover {{ text-decoration:underline; }}
  .dim {{ color:#3B4559; }}
  footer {{ margin-top:26px; color:#5C6880; font-size:12px; line-height:1.6; }}
  footer a {{ color:#8A96AC; }}
  @media (max-width: 720px) {{ .cards {{ grid-template-columns:repeat(2,1fr); }} }}
</style>
</head>
<body>
<div class="wrap">
  <div class="brand"><span class="dot"></span> SHERLOCK · {title_text}</div>
  <h1>Results for <em>{e_user}</em></h1>
  <div class="meta">Generated {html.escape(generated)} · {meta_extra} · {html.escape(format_time(elapsed)) if elapsed else ''}</div>
  <div class="cards">
{cards_html}
  </div>
  <div class="panel">
    <table>
      <thead><tr><th>{head_label}</th><th>Status</th><th>Time</th><th>HTTP</th><th>Link</th></tr></thead>
      <tbody>
        {''.join(body_rows)}
      </tbody>
    </table>
  </div>
  <footer>
    Generated by <strong>Sherlock Desktop</strong> (open-source
    <a href="https://github.com/sherlock-project/sherlock">sherlock-project</a> engine for username hunts).
    {footer_extra}
  </footer>
</div>
</body>
</html>
"""
    path.write_text(doc, encoding="utf-8")
    return path


def site_domain(row: SiteRow) -> str:
    """Display domain for the subtitle under a site name."""
    for candidate in (row.url_main, row.url):
        if candidate:
            netloc = urlparse(candidate).netloc
            if netloc:
                return netloc[4:] if netloc.startswith("www.") else netloc
    return ""
