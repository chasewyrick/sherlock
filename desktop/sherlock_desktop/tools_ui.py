"""New desktop tool pages: Offenders & Criminal Records, Property & Utilities, IMEI.

The AI Lawyer and Live Scanner pages live in :mod:`tools_ai_radio`; this module
also holds the shared helpers (background worker, page base class, link/row
browser, small dialogs) used by both.
"""
from __future__ import annotations

import base64
import html
import os
import time
from typing import Callable, Optional

from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from . import imei_lookup, offenders, property_lookup, resources, theme
from .engine import SiteRow
from .mapview import MapView

# Detached workers that were still blocked in network I/O at shutdown (kept alive
# until the process exits; app.py calls os._exit after the Qt event loop returns).
_LINGER: list = []


# ---------------------------------------------------------------------------
# Small widget helpers
# ---------------------------------------------------------------------------
def esc(text) -> str:
    return html.escape(str(text or ""), quote=True)


def label(text: str = "", size: float = 10, weight: QFont.Weight = QFont.Weight.Normal,
          color: str = theme.TEXT, wrap: bool = False, object_name: str | None = None) -> QLabel:
    lab = QLabel(text)
    lab.setFont(theme.font(size, weight))
    lab.setStyleSheet(f"color: {color}; background: transparent;")
    lab.setWordWrap(wrap)
    if object_name:
        lab.setObjectName(object_name)
    return lab


def button(text: str, obj: str = "ghost", tip: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(obj)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if tip:
        b.setToolTip(tip)
    return b


def card(obj: str = "card") -> QFrame:
    f = QFrame()
    f.setObjectName(obj)
    return f


def divider() -> QFrame:
    f = QFrame()
    f.setObjectName("divider")
    f.setFixedHeight(1)
    return f


def page_header(title: str, subtitle: str, trailing: QWidget | None = None) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(2, 0, 2, 0)
    lay.setSpacing(12)
    col = QVBoxLayout()
    col.setSpacing(2)
    t = QLabel(title)
    t.setObjectName("pageTitle")
    t.setFont(theme.font(15, QFont.Weight.Black))
    col.addWidget(t)
    s = QLabel(subtitle)
    s.setObjectName("muted")
    s.setFont(theme.font(9.3))
    s.setWordWrap(True)
    col.addWidget(s)
    lay.addLayout(col, 1)
    if trailing is not None:
        lay.addWidget(trailing, 0, Qt.AlignmentFlag.AlignTop)
    return w


def open_url(url: str) -> bool:
    if not url:
        return False
    return QDesktopServices.openUrl(QUrl(url))


def _short(text: str, limit: int = 150) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------------------
# Background worker + page base
# ---------------------------------------------------------------------------
class FnWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], object], parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self) -> None:  # worker thread
        try:
            result = self.fn()
        except Exception as exc:  # noqa: BLE001 - surface any failure to the page
            self.failed.emit(str(exc) or type(exc).__name__)
            return
        self.done.emit(result)


def run_async(owner, fn: Callable[[], object], on_done: Callable | None = None,
              on_failed: Callable[[str], None] | None = None) -> FnWorker:
    """Run ``fn`` on a QThread owned by ``owner`` and deliver its result on the GUI thread."""
    worker = FnWorker(fn, owner)
    workers = getattr(owner, "_workers", None)
    if workers is not None:
        workers.append(worker)

    def _done(result):
        if workers is not None and worker in workers:
            workers.remove(worker)
        if on_done is not None:
            try:
                on_done(result)
            except RuntimeError:
                pass

    def _failed(message):
        if workers is not None and worker in workers:
            workers.remove(worker)
        if on_failed is not None:
            try:
                on_failed(message)
            except RuntimeError:
                pass

    worker.done.connect(_done)
    worker.failed.connect(_failed)
    worker.finished.connect(worker.deleteLater)
    worker.start()
    return worker


class ToolPage(QWidget):
    """Base class for tool pages: keeps workers alive and detaches them safely on close."""

    page_key = ""
    ai_requested = Signal(str, str)  # (research label, grounded context) -> AI Lawyer

    def __init__(self, parent=None):
        super().__init__(parent)
        self._workers: list = []

    def activated(self) -> None:
        """Called when the page becomes visible (lazy-load hook)."""

    def _on_shutdown(self) -> None:
        """Hook to stop timers/players/map fetchers."""

    def shutdown(self) -> None:
        self._on_shutdown()
        for w in list(self._workers):
            try:
                if hasattr(w, "cancel"):
                    w.cancel()
                for name in ("done", "failed", "delta"):
                    sig = getattr(w, name, None)
                    if sig is not None:
                        try:
                            sig.disconnect()
                        except (RuntimeError, TypeError):
                            pass
                if w.isRunning() and not w.wait(220):
                    w.setParent(None)
                    _LINGER.append(w)
            except RuntimeError:
                pass
        self._workers.clear()


# ---------------------------------------------------------------------------
# HTML helpers
# ---------------------------------------------------------------------------
def row_html(row: SiteRow, heading: bool = True) -> str:
    status_color = {
        "claimed": "#3DDC97", "available": "#94A3B8", "unknown": "#F5B942", "waf": "#FB923C",
        "illegal": "#B49BF5", "info": "#60A5FA",
    }.get(row.status, "#94A3B8")
    label_map = {"claimed": "Found", "available": "Not found", "unknown": "Warning", "info": "Info",
                 "waf": "Blocked", "illegal": "Invalid"}
    display = row.label or label_map.get(row.status, row.status)
    source = ""
    for candidate in (row.url_main, row.url):
        if candidate and "://" in candidate:
            host = candidate.split("://", 1)[1].split("/", 1)[0]
            source = host[4:] if host.startswith("www.") else host
            break
    parts = []
    if heading:
        parts.append(f"<div style='font-size:14pt; font-weight:800; color:#E8EDF7;'>{esc(row.site)}</div>")
    pill = f"<span style='color:{status_color}; font-weight:700;'>{esc(display)}</span>"
    meta = " · ".join(x for x in (source, row.url_main or "") if x)
    if meta:
        pill += f" <span style='color:#8A96AC;'>· {esc(meta)}</span>"
    parts.append(f"<div style='margin-top:2px;'>{pill}</div>")
    if row.context:
        text = esc(row.context).replace("\n", "<br>")
        parts.append(f"<div style='margin-top:8px; color:#C3CCDC; font-size:10pt;'>{text}</div>")
    if row.url:
        parts.append(f"<div style='margin-top:8px; color:#8A96AC; font-size:9pt;'>{esc(row.url)}</div>")
    timing = ""
    if row.query_time is not None:
        timing = f"{row.query_time:.2f} s" if row.query_time >= 1 else f"{int(row.query_time * 1000)} ms"
    if row.http_status is not None:
        timing = (timing + f" · HTTP {row.http_status}").strip(" ·")
    if timing:
        parts.append(f"<div style='margin-top:4px; color:#5C6880; font-size:8.5pt;'>{esc(timing)}</div>")
    return "".join(parts)


class RowBrowser(QWidget):
    """List of result rows beside a detail pane (used by IMEI and legal lookup)."""

    def __init__(self, empty_text: str = "Results appear here.", parent=None):
        super().__init__(parent)
        self._rows: list[SiteRow] = []
        self._empty = empty_text
        self._workers: list = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.list = QListWidget()
        self.list.setObjectName("hitList")
        self.list.setWordWrap(True)
        self.list.setMinimumWidth(320)
        self.list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.list.currentRowChanged.connect(self._show_row)
        self.list.itemDoubleClicked.connect(lambda *_: self._open_current())
        self.splitter.addWidget(self.list)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(8)
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        self.detail.setHtml(f"<div style='color:#8A96AC; padding:10px;'>{esc(empty_text)}</div>")
        rl.addWidget(self.detail, 1)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.open_btn = button("Open link", "ghostAccent", "Open the selected row's link in your browser")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_current)
        self.hint_label = label("Select a row to see full details · double-click to open its link", 8.5, color=theme.FAINT)
        self.hint_label.setWordWrap(True)
        bar.addWidget(self.open_btn)
        bar.addWidget(self.hint_label, 1)
        rl.addLayout(bar)
        self.splitter.addWidget(right)
        self.splitter.setStretchFactor(0, 5)
        self.splitter.setStretchFactor(1, 6)
        self.splitter.setSizes([430, 560])
        outer.addWidget(self.splitter)

    def set_empty(self, text: str) -> None:
        self._rows = []
        self.list.clear()
        self.detail.setHtml(f"<div style='color:#8A96AC; padding:10px;'>{esc(text)}</div>")
        self.open_btn.setEnabled(False)

    def set_rows(self, rows: list[SiteRow]) -> None:
        self._rows = list(rows)
        self.list.blockSignals(True)
        self.list.clear()
        for r in rows:
            item = QListWidgetItem(f"{r.site}\n{_short(r.context or '', 150)}")
            item.setToolTip(_short(r.context or "", 600))
            item.setSizeHint(QSize(0, 58))
            self.list.addItem(item)
        self.list.blockSignals(False)
        if rows:
            self.list.setCurrentRow(0)
            self._show_row(0)
        else:
            self.detail.setHtml(f"<div style='color:#8A96AC; padding:10px;'>{esc(self._empty)}</div>")
            self.open_btn.setEnabled(False)

    def current_row(self) -> Optional[SiteRow]:
        idx = self.list.currentRow()
        return self._rows[idx] if 0 <= idx < len(self._rows) else None

    def _show_row(self, index: int) -> None:
        if not (0 <= index < len(self._rows)):
            self.open_btn.setEnabled(False)
            return
        row = self._rows[index]
        self.detail.setHtml("<div style='padding:6px;'>" + row_html(row) + "</div>")
        self.open_btn.setEnabled(bool(row.url))

    def _open_current(self) -> None:
        row = self.current_row()
        if row and row.url:
            open_url(row.url)


# ---------------------------------------------------------------------------
# Offenders & criminal records
# ---------------------------------------------------------------------------
def _kv_table(pairs: list[tuple[str, str]]) -> str:
    rows = []
    for k, v in pairs:
        if not v:
            continue
        rows.append(
            f"<tr><td style='color:#8A96AC; padding:2px 14px 2px 0; vertical-align:top;'>{esc(k)}</td>"
            f"<td style='color:#E8EDF7; padding:2px 0;'>{esc(v)}</td></tr>"
        )
    return "<table cellspacing='0' cellpadding='0'>" + "".join(rows) + "</table>" if rows else ""


def _section(title: str) -> str:
    return f"<div style='color:#60A5FA; font-weight:700; margin-top:14px; margin-bottom:4px;'>{esc(title)}</div>"


def sbi_detail_html(rec: offenders.OffenderRecord) -> str:
    parts = [
        f"<div style='font-size:15pt; font-weight:800; color:#E8EDF7;'>{esc(rec.name or 'Registry record')}</div>",
        f"<div style='color:#F5B942; font-weight:600;'>NC SBI Sex Offender Registry · {esc(rec.registration_status or 'Registration status not listed')}"
        + (f" · <span style='color:#F87171;'>PREDATOR</span>" if rec.predator else "") + "</div>",
    ]
    sub = []
    if rec.age:
        sub.append(f"{rec.age} years old")
    if rec.birth_date:
        sub.append(f"born {rec.birth_date}")
    if rec.distance_miles is not None:
        sub.append(f"{rec.distance_miles:.2f} miles from searched location")
    if sub:
        parts.append(f"<div style='color:#C3CCDC; margin-top:3px;'>{esc(' · '.join(sub))}</div>")
    phys = _kv_table([
        ("Sex", rec.sex), ("Race", rec.race), ("Height", rec.height), ("Weight", rec.weight),
        ("Hair", rec.hair), ("Eyes", rec.eyes), ("SRN", rec.srn),
    ])
    if phys:
        parts.append(_section("PHYSICAL DESCRIPTION") + phys)
    addr = _kv_table([
        ("Address", rec.full_address), ("County", rec.county),
        ("Registration status", rec.registration_status), ("Registration type", rec.registration_type),
        ("Registered", rec.registration_date), ("Last address verified", rec.last_verified),
        ("Registering sheriff", rec.sheriff), ("Minimum registration period", rec.min_period),
        ("Aliases", rec.aliases), ("Scars / marks / tattoos", rec.marks), ("Violations", rec.violations),
    ])
    if addr:
        parts.append(_section("ADDRESS & REGISTRATION") + addr)
    parts.append(_section("CHARGES & CONVICTIONS"))
    if rec.offenses:
        for i, off in enumerate(rec.offenses, 1):
            title = esc(off.description or off.offense or f"Offense {i}")
            statute = f" · N.C.G.S. § {esc(off.statute)}" if off.statute else ""
            fields = _kv_table([
                ("Offense date", off.offense_date), ("Conviction date", off.conviction_date),
                ("County / state", off.county), ("Release date", off.release_date),
                ("Probation", off.probation), ("Confinement", off.confinement),
                ("Victim's age", off.victim_age), ("Offender's age at offense", off.offender_age),
            ])
            parts.append(
                f"<div style='margin-top:8px; padding:8px 10px; background-color:#0E1525; border:1px solid #222D42; border-radius:6px;'>"
                f"<div style='color:#E8EDF7; font-weight:700;'>Offense {i}: {title}{statute}</div>{fields}</div>"
            )
    else:
        parts.append("<div style='color:#8A96AC;'>No conviction information is published on this registry record.</div>")
    if rec.detail_url:
        parts.append(f"<div style='margin-top:10px; color:#8A96AC; font-size:9pt;'>Official record: {esc(rec.detail_url)}</div>")
    parts.append("<div style='margin-top:6px; color:#5C6880; font-size:8.5pt;'>Registry entries are supplied by registrants and agencies; verify with the sheriff's office. "
                 "Use this public-safety information lawfully — never to harass, threaten or intimidate.</div>")
    return "".join(parts)


def dac_detail_html(rec: offenders.OffenderRecord) -> str:
    parts = [
        f"<div style='font-size:15pt; font-weight:800; color:#E8EDF7;'>{esc(rec.name or 'Offender record')}</div>",
        "<div style='color:#F5B942; font-weight:600;'>NC DAC Offender Public Information · criminal record / sentences</div>",
    ]
    bio = _kv_table([
        ("Offender number", rec.offender_id), ("Age", rec.age), ("Birth date", rec.birth_date),
        ("Sex", rec.sex), ("Race", rec.race), ("Ethnicity", rec.ethnicity),
        ("Inmate status", rec.inmate_status), ("Probation / parole status", rec.supervision_status),
    ])
    if bio:
        parts.append(_section("OFFENDER") + bio)
    if rec.incarceration:
        inc = _kv_table([(k, str(v)) for k, v in rec.incarceration.items()])
        parts.append(_section("MOST RECENT INCARCERATION / ARREST SUMMARY") + inc)
    parts.append(_section("CHARGES, SENTENCES & CONVICTIONS"))
    records = rec.sentence_records or []
    shown_charges = 0
    if records:
        for recd in records[:10]:
            head = " · ".join(x for x in (
                f"Sentence {recd.get('sentence_number') or '—'}",
                recd.get("commitment_type") or "",
                f"convicted {recd['conviction_date']}" if recd.get("conviction_date") else "",
                recd.get("county") or "",
                recd.get("punishment") or "",
            ) if x)
            rows = []
            for ch in (recd.get("charges") or [])[:8]:
                shown_charges += 1
                rows.append(
                    f"<tr><td style='color:#8A96AC; padding:2px 10px 2px 0; vertical-align:top; white-space:nowrap;'>{esc(ch.get('offense_date') or '')}</td>"
                    f"<td style='color:#E8EDF7; padding:2px 0;'>{esc(ch.get('offense') or '')}"
                    f"<span style='color:#8A96AC;'> · {esc(ch.get('type') or '')} {esc(ch.get('class') or '')} · docket {esc(ch.get('docket') or '—')}</span></td></tr>"
                )
            extra = len(recd.get("charges") or []) - 8
            more = f"<div style='color:#8A96AC;'>+ {extra} more charge(s) in this sentence — open the official record for all.</div>" if extra > 0 else ""
            parts.append(
                "<div style='margin-top:8px; padding:8px 10px; background-color:#0E1525; border:1px solid #222D42; border-radius:6px;'>"
                f"<div style='color:#E8EDF7; font-weight:700;'>{esc(head)}</div>"
                + (f"<div style='color:#C3CCDC;'>Sentence: {esc(' · '.join(recd.get('sentence_types') or []))}"
                   + (f" · length {esc(recd['sentence_length'])}" if recd.get("sentence_length") else "") + "</div>" if (recd.get("sentence_types") or recd.get("sentence_length")) else "")
                + "<table cellspacing='0' cellpadding='0'>" + "".join(rows) + "</table>" + more + "</div>"
            )
    elif rec.offenses:
        for off in rec.offenses[:14]:
            parts.append(f"<div style='margin-top:5px; color:#E8EDF7;'>• {esc(off.summary())}"
                         + (f" <span style='color:#8A96AC;'>· docket {esc(off.docket)}</span>" if off.docket else "") + "</div>")
    else:
        parts.append("<div style='color:#8A96AC;'>No sentence or offense rows were published for this record.</div>")
    if rec.detail_url:
        parts.append(f"<div style='margin-top:10px; color:#8A96AC; font-size:9pt;'>Official record: {esc(rec.detail_url)}</div>")
    parts.append(f"<div style='margin-top:6px; color:#5C6880; font-size:8.5pt;'>NC DAC records cover adult corrections and may not list every arrest or dismissed charge. "
                 f"Court case files and documents: NC eCourts Portal (portal-nc.tylertech.cloud/Portal) or the Clerk of Superior Court. "
                 "An arrest is not a conviction; only a court decides guilt.</div>")
    return "".join(parts)


class OffendersPage(ToolPage):
    page_key = "offenders"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._token = 0
        self._detail_token = 0
        self._records: list[offenders.OffenderRecord] = []
        self._photo_cache: dict[str, Optional[bytes]] = {}
        self._selected: Optional[offenders.OffenderRecord] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(page_header(
            "Offenders & Criminal Records",
            "Live North Carolina Sex Offender Registry map + NC DAC criminal records. Public records — verify with the official sources and use lawfully; never to harass or threaten.",
        ))

        # search card
        search = card()
        sl = QVBoxLayout(search)
        sl.setContentsMargins(16, 14, 16, 12)
        sl.setSpacing(9)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("Address, city, ZIP — or a person's name (e.g. “1 E Edenton St, Raleigh, NC” or “John Smith”)")
        self.query_edit.setFixedHeight(44)
        self.query_edit.setClearButtonEnabled(True)
        self.query_edit.returnPressed.connect(self._search)
        row.addWidget(self.query_edit, 1)
        self.search_btn = button("Search records", "primary", "Search the live registry map or criminal records")
        self.search_btn.setFixedHeight(44)
        self.search_btn.setMinimumWidth(150)
        self.search_btn.clicked.connect(self._search)
        row.addWidget(self.search_btn)
        sl.addLayout(row)
        opts = QHBoxLayout()
        opts.setSpacing(8)
        opts.addWidget(label("Map radius", 9.5, QFont.Weight.DemiBold, theme.MUTED))
        self.radius_combo = QComboBox()
        self.radius_combo.addItem("1 mile", 1)
        self.radius_combo.addItem("3 miles", 3)
        self.radius_combo.addItem("5 miles", 5)
        self.radius_combo.setCurrentIndex(1)
        self.radius_combo.setFixedHeight(32)
        self.radius_combo.setFixedWidth(110)
        self.radius_combo.setToolTip("Radius around a geocoded address for the live registry map")
        self.radius_combo.activated.connect(self._radius_changed)
        opts.addWidget(self.radius_combo)
        hint = label("An address, city or ZIP shows registered offenders near you on a live map (closest first). A name searches NC SBI registry convictions and NC DAC sentences.", 8.8, color=theme.MUTED, wrap=True)
        opts.addWidget(hint, 1)
        sl.addLayout(opts)
        lay.addWidget(search)

        # body
        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)

        left = card("panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)
        self.status_label = label("Enter an address or name to begin.", 9.2, QFont.Weight.DemiBold, theme.TEXT_SOFT, wrap=True)
        self.status_label.setObjectName("statusLabel")
        ll.addWidget(self.status_label)
        self.results_list = QListWidget()
        self.results_list.setObjectName("hitList")
        self.results_list.setWordWrap(True)
        self.results_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.results_list.currentRowChanged.connect(self._on_selected)
        self.results_list.itemDoubleClicked.connect(self._open_selected)
        ll.addWidget(self.results_list, 1)
        self.count_label = label("No search yet", 8.5, color=theme.FAINT)
        ll.addWidget(self.count_label)
        body.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(10)
        self.map = MapView(self)
        self.map.setMinimumHeight(250)
        self.map.setMaximumHeight(330)
        self.map.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.map.hide()
        rl.addWidget(self.map)

        detail_card = card("panel")
        dl = QHBoxLayout(detail_card)
        dl.setContentsMargins(14, 14, 14, 14)
        dl.setSpacing(14)
        self.photo_label = QLabel("No photo")
        self.photo_label.setObjectName("photoBox")
        self.photo_label.setFixedSize(148, 190)
        self.photo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo_label.setFont(theme.font(8.5))
        self.photo_label.setStyleSheet(f"color: {theme.FAINT}; background-color: {theme.BG_DEEP}; border: 1px solid {theme.BORDER}; border-radius: 10px;")
        dl.addWidget(self.photo_label, 0, Qt.AlignmentFlag.AlignTop)
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        self.detail.setHtml("<div style='color:#8A96AC; padding:8px;'>Select a record to see charges, conviction details, registration and official links here. "
                            "For court dockets and case documents use the NC eCourts Portal (portal-nc.tylertech.cloud/Portal) or the Clerk of Superior Court.</div>")
        dl.addWidget(self.detail, 1)
        rl.addWidget(detail_card, 1)
        body.addWidget(right)
        body.setStretchFactor(0, 4)
        body.setStretchFactor(1, 7)
        body.setSizes([420, 760])
        lay.addWidget(body, 1)

    # ------------------------------------------------------------------ search
    def _radius_changed(self, *_args) -> None:
        if self._records and self.map.isVisible() and self.query_edit.text().strip():
            self._search()

    def _search(self) -> None:
        text = self.query_edit.text().strip()
        if not text:
            self.status_label.setText("Enter an address, city, ZIP or a person's name first.")
            return
        kind = offenders.classify_query(text)
        radius = int(self.radius_combo.currentData() or 3)
        self._token += 1
        token = self._token
        self.search_btn.setEnabled(False)
        self.search_btn.setText("Searching…")
        self.status_label.setText("Querying the live NC SBI " + ("offender map…" if kind == "nearby" else "registry and NC DAC records…"))
        self.results_list.blockSignals(True)
        self.results_list.clear()
        self.results_list.blockSignals(False)
        self._records = []
        self.map.clear()
        self.map.hide()
        self.photo_label.setPixmap(QPixmap())
        self.photo_label.setText("No photo")
        self.count_label.setText("Searching…")

        if kind == "nearby":
            def work():
                loc = offenders.geocode(text, timeout=12)
                message, recs = offenders.nearby_pins(loc["lat"], loc["lon"], radius=radius, timeout=16)
                return {"kind": "nearby", "loc": loc, "message": message, "records": recs, "radius": radius}
        else:
            def work():
                from concurrent.futures import ThreadPoolExecutor
                first, last = offenders.parse_name(text)
                with ThreadPoolExecutor(max_workers=2, thread_name_prefix="sherlock-records") as ex:
                    f_reg = ex.submit(offenders.search_registry_names, first, last, 8, 16)
                    f_dac = ex.submit(offenders.search_dac, first, last, 6, 20)
                out = {"kind": "name", "registry": [], "registry_total": 0, "registry_err": "",
                       "dac": [], "dac_total": 0, "dac_err": ""}
                try:
                    out["registry_total"], out["registry"] = f_reg.result()
                except Exception as exc:
                    out["registry_err"] = str(exc)
                try:
                    out["dac_total"], out["dac"] = f_dac.result()
                except Exception as exc:
                    out["dac_err"] = str(exc)
                return out

        run_async(self, work,
                  lambda res: self._on_search_done(token, res),
                  lambda msg: self._on_search_failed(token, msg))

    def _on_search_done(self, token: int, res: dict) -> None:
        if token != self._token:
            return
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Search records")
        self._records = []
        if res["kind"] == "nearby":
            loc = res["loc"]
            recs = res["records"]
            self._records = recs
            self.map.show()
            markers = [{"lat": loc["lat"], "lon": loc["lon"], "kind": "home", "label": "Searched location"}]
            for i, rec in enumerate(recs):
                markers.append({"lat": rec.lat, "lon": rec.lon, "kind": "predator" if rec.predator else "offender", "label": rec.name, "index": i})
            self.map.set_markers(markers)
            pts = [(loc["lat"], loc["lon"])] + [(r.lat, r.lon) for r in recs if r.lat is not None and r.lon is not None]
            self.map.fit_points(pts, pad=40, max_zoom=15)
            self.map.set_status(res["message"])
            self.status_label.setText(
                f"{res['message']} Within {res['radius']} mi of {loc['address']} (match {loc.get('score', 0):.0f}%). "
                "Click a pin or a row for the full registry record and charges."
            )
            self.count_label.setText(f"{len(recs)} registered offender(s) · live NC SBI registry")
        else:
            reg = res["registry"]
            dac = res["dac"]
            self.map.hide()
            self._records = list(reg) + list(dac)
            notes = []
            total = res["registry_total"]
            if reg:
                notes.append(f"NC SBI Registry: {len(reg)} of {total} match(es) shown")
            elif res["registry_err"]:
                notes.append(f"NC SBI Registry error: {res['registry_err']}")
            else:
                notes.append("NC SBI Registry: no matches")
            if dac:
                notes.append(f"NC DAC: {len(dac)} of {res['dac_total']} match(es) shown")
            elif res["dac_err"]:
                notes.append(f"NC DAC error: {res['dac_err']}")
            else:
                notes.append("NC DAC: no matches")
            self.status_label.setText(" · ".join(notes) + " · select a record for details")
            self.count_label.setText(f"{len(self._records)} record(s) · live NC SBI + NC DAC")

        self.results_list.blockSignals(True)
        self.results_list.clear()
        for rec in self._records:
            if rec.source.startswith("NC SBI"):
                bits = []
                if rec.age:
                    bits.append(f"age {rec.age}")
                if rec.distance_miles is not None:
                    bits.append(f"{rec.distance_miles:.2f} mi away")
                if rec.registration_status:
                    bits.append(rec.registration_status)
                if rec.offenses:
                    bits.append(f"{len(rec.offenses)} conviction(s): {rec.offenses[0].description or rec.offenses[0].offense}")
                elif rec.address:
                    bits.append(rec.full_address)
                item = QListWidgetItem(f"{rec.name or 'Registry record'}\n" + " · ".join(bits))
                item.setToolTip("NC SBI Sex Offender Registry")
            else:
                bits = []
                if rec.offender_id:
                    bits.append(f"#{rec.offender_id}")
                if rec.age:
                    bits.append(f"age {rec.age}")
                if rec.offenses:
                    bits.append(f"{len(rec.sentence_records)} sentence(s) · {len(rec.offenses)} charge(s)")
                latest = rec.offenses[0].offense if rec.offenses else ""
                if latest:
                    bits.append(latest.title()[:48])
                item = QListWidgetItem(f"{rec.name or 'Offender record'}\nNC DAC · " + " · ".join(bits))
                item.setToolTip("NC DAC Offender Public Information")
            item.setSizeHint(QSize(0, 58))
            self.results_list.addItem(item)
        self.results_list.blockSignals(False)
        if self._records:
            self.results_list.setCurrentRow(0)
            self._on_selected(0)
        else:
            self.photo_label.setPixmap(QPixmap())
            self.photo_label.setText("No photo")
            self.detail.setHtml("<div style='color:#8A96AC; padding:8px;'>No records matched. Check the spelling, try a broader location (city or ZIP), or use the official links: "
                                "NC SBI registry (sexoffender.ncsbi.gov) and NC DAC (webapps.doc.state.nc.us/opi).</div>")

    def _on_search_failed(self, token: int, message: str) -> None:
        if token != self._token:
            return
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Search records")
        self.status_label.setText(f"Search failed: {message}")
        self.count_label.setText("No results")
        self.detail.setHtml(f"<div style='color:#F5B942; padding:8px;'>Search failed: {esc(message)}</div>")

    # ---------------------------------------------------------------- selection
    def _on_selected(self, index: int) -> None:
        if not (0 <= index < len(self._records)):
            return
        rec = self._records[index]
        self._selected = rec
        self._detail_token += 1
        token = self._detail_token
        if rec.source.startswith("NC SBI") and not rec.offenses and not rec.notes:
            # Nearby pins don't include charges yet: fetch the official detail page live.
            self.photo_label.setPixmap(QPixmap())
            self.photo_label.setText("Loading…")
            self.detail.setHtml(f"<div style='color:#8A96AC; padding:8px;'>Loading the official registry record for {esc(rec.name)}…</div>")

            def work():
                return offenders.fetch_registry_detail(rec.srn, rec.name, timeout=14)

            def done(detail_rec):
                if token != self._detail_token:
                    return
                if detail_rec is not None:
                    detail_rec.lat, detail_rec.lon = rec.lat, rec.lon
                    detail_rec.distance_miles = rec.distance_miles
                    detail_rec.predator = detail_rec.predator or rec.predator
                    detail_rec.notes = "loaded"
                    current = self.results_list.currentRow()
                    if 0 <= current < len(self._records):
                        self._records[current] = detail_rec
                        self._selected = detail_rec
                    self._show_detail(detail_rec)
                else:
                    rec.notes = "error"
                    self._show_detail(rec, note="The registry detail page could not be loaded right now — the list info below is still from the live map data.")
            run_async(self, work, done, lambda msg: token == self._detail_token and self._show_detail(rec, note=f"Detail unavailable: {msg}"))
        else:
            self._show_detail(rec)
        self._load_photo(rec)

    def _load_photo(self, rec: offenders.OffenderRecord) -> None:
        if not rec.source.startswith("NC SBI") or not rec.srn:
            self.photo_label.setPixmap(QPixmap())
            self.photo_label.setText("NC DAC\n(no photo published)")
            return
        srn = rec.srn
        if srn in self._photo_cache:
            self._set_photo(self._photo_cache[srn])
            return
        self.photo_label.setPixmap(QPixmap())
        self.photo_label.setText("Loading photo…")
        token = self._detail_token

        def work():
            return offenders.fetch_registry_photo(srn, timeout=10)

        def done(data):
            self._photo_cache[srn] = data
            if token == self._detail_token and self._selected is not None and self._selected.srn == srn:
                self._set_photo(data)
        run_async(self, work, done, lambda _msg: None)

    def _set_photo(self, data: Optional[bytes]) -> None:
        if not data:
            self.photo_label.setPixmap(QPixmap())
            self.photo_label.setText("No photo available")
            return
        pm = QPixmap()
        if pm.loadFromData(data):
            self.photo_label.setText("")
            self.photo_label.setPixmap(pm.scaled(146, 188, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            self.photo_label.setText("No photo available")

    def _show_detail(self, rec: offenders.OffenderRecord, note: str = "") -> None:
        body = sbi_detail_html(rec) if rec.source.startswith("NC SBI") else dac_detail_html(rec)
        if note:
            body += f"<div style='margin-top:8px; color:#F5B942;'>{esc(note)}</div>"
        links = []
        if rec.detail_url:
            links.append(f"<a style='color:#60A5FA;' href='{esc(rec.detail_url)}'>Open official record</a>")
        links.append(f"<a style='color:#60A5FA;' href='{esc(rec.map_url())}'>View address on Google Maps</a>")
        if rec.source.startswith("NC DAC"):
            links.append("<a style='color:#60A5FA;' href='https://portal-nc.tylertech.cloud/Portal/'>NC eCourts Portal — case search & documents</a>")
            links.append("<a style='color:#60A5FA;' href='https://www.nccourts.gov/help-topics/court-records'>Clerk of Superior Court — criminal records</a>")
        body += "<div style='margin-top:12px;'>" + " &nbsp;·&nbsp; ".join(links) + "</div>"
        self.detail.setHtml("<div style='padding:6px;'>" + body + "</div>")
        self.detail.verticalScrollBar().setValue(0)

    def _open_selected(self, *_args) -> None:
        rec = self._selected
        if rec is None:
            return
        idx = self.results_list.currentRow()
        if rec.source.startswith("NC SBI"):
            if idx >= 0:
                # Double click opens the official registry record (maps are in the detail links).
                open_url(rec.detail_url or rec.map_url())
        else:
            open_url(rec.detail_url or rec.map_url())


# ---------------------------------------------------------------------------
# Property & utilities
# ---------------------------------------------------------------------------
class PropertyPage(ToolPage):
    page_key = "property"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._token = 0
        self._rows: list[SiteRow] = []
        self._result: Optional[property_lookup.PropertyResult] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(page_header(
            "Property & Utilities",
            "Live NC OneMap parcel, ownership, tax values and boundary map — plus nearby power lines, water/pipeline features and 811 dig info. Public records only; use lawfully.",
        ))

        search = card()
        sl = QVBoxLayout(search)
        sl.setContentsMargins(16, 14, 16, 12)
        sl.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("Property address, city/ZIP, or “lat, lon” (e.g. 1 E Edenton St, Raleigh, NC 27601)")
        self.query_edit.setFixedHeight(44)
        self.query_edit.setClearButtonEnabled(True)
        self.query_edit.returnPressed.connect(self._search)
        row.addWidget(self.query_edit, 1)
        self.search_btn = button("Look up property", "primary", "Fetch the live parcel record, tax data, map and nearby utilities")
        self.search_btn.setFixedHeight(44)
        self.search_btn.setMinimumWidth(160)
        self.search_btn.clicked.connect(self._search)
        row.addWidget(self.search_btn)
        sl.addLayout(row)
        sl.addWidget(label("NC OneMap parcel data covers North Carolina counties (updated by county sources). Utility lines come from OpenStreetMap; "
                           "owner photos are not public record — property imagery and public owner contact (mailing address) are shown instead.", 8.8, color=theme.MUTED, wrap=True))
        lay.addWidget(search)

        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)

        left = card("panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)
        self.status_label = label("Enter a property address to begin.", 9.2, QFont.Weight.DemiBold, theme.TEXT_SOFT, wrap=True)
        ll.addWidget(self.status_label)
        self.rows_list = QListWidget()
        self.rows_list.setObjectName("hitList")
        self.rows_list.setWordWrap(True)
        self.rows_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.rows_list.currentRowChanged.connect(self._show_row)
        self.rows_list.itemDoubleClicked.connect(lambda *_: self._open_selected())
        ll.addWidget(self.rows_list, 1)
        self.count_label = label("No search yet", 8.5, color=theme.FAINT)
        ll.addWidget(self.count_label)
        body.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(10)
        self.map = MapView(self)
        self.map.setMinimumHeight(300)
        rl.addWidget(self.map, 5)
        self.map.set_status("Live map — parcel boundary, property pin and utility lines appear here")

        info = card("panel")
        il = QVBoxLayout(info)
        il.setContentsMargins(14, 12, 14, 12)
        il.setSpacing(8)
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        self.detail.setMinimumHeight(120)
        self.detail.setHtml("<div style='color:#8A96AC; padding:6px;'>Select a record on the left to see its full details here. "
                            "Tax bills and payments are handled by the county tax office; building permits and deed recordings by the county Register of Deeds.</div>")
        il.addWidget(self.detail, 1)
        bar = QHBoxLayout()
        self.open_btn = button("Open selected link", "ghostAccent", "Open the selected record's official link")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_selected)
        self.legend = label("Map pins: gold = property · amber = power line · cyan = water/pipeline · blue = searched location", 8.3, color=theme.FAINT, wrap=True)
        bar.addWidget(self.open_btn)
        bar.addWidget(self.legend, 1)
        il.addLayout(bar)
        rl.addWidget(info, 3)
        body.addWidget(right)
        body.setStretchFactor(0, 4)
        body.setStretchFactor(1, 7)
        body.setSizes([420, 760])
        lay.addWidget(body, 1)

    def _on_shutdown(self) -> None:
        try:
            self.map.shutdown()
        except Exception:
            pass

    def _search(self) -> None:
        text = self.query_edit.text().strip()
        if not text:
            self.status_label.setText("Enter a property address, city/ZIP or “lat, lon” first.")
            return
        self._token += 1
        token = self._token
        self.search_btn.setEnabled(False)
        self.search_btn.setText("Looking up…")
        self.status_label.setText("Geocoding address, querying NC OneMap parcels and OpenStreetMap utilities…")
        self.rows_list.clear()
        self._rows = []
        self._result = None
        self.count_label.setText("Searching…")
        self.map.clear()
        self.map.set_markers([])
        self.map.set_polygons([])
        self.map.set_status("Loading live parcel and utility data…")
        run_async(self, lambda: property_lookup.lookup_property(text, timeout=18),
                  lambda res: self._done(token, res),
                  lambda msg: self._failed(token, msg))

    def _done(self, token: int, res: property_lookup.PropertyResult) -> None:
        if token != self._token:
            return
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Look up property")
        self._result = res
        if res.error:
            self.status_label.setText(res.error)
            self.count_label.setText("No results")
            self.map.set_status("No property located")
            self.detail.setHtml(f"<div style='color:#F5B942; padding:8px;'>{esc(res.error)}</div>")
            return
        self._rows = list(res.rows)
        self.rows_list.blockSignals(True)
        self.rows_list.clear()
        for row in self._rows:
            item = QListWidgetItem(f"{row.site}\n{_short(row.context or '', 130)}")
            item.setToolTip(_short(row.context or "", 600))
            item.setSizeHint(QSize(0, 54))
            self.rows_list.addItem(item)
        self.rows_list.blockSignals(False)

        parcel = res.parcel or {}
        loc = res.location or {}
        util = res.utilities or {}
        n_power = len(util.get("power") or [])
        n_water = len(util.get("pipelines") or []) + len(util.get("water") or [])
        self.count_label.setText(f"{len(self._rows)} record(s) · {n_power} power line(s) · {n_water} water/pipeline feature(s)")

        # map markers + parcel outline
        markers = []
        if loc.get("lat") is not None:
            markers.append({"lat": loc["lat"], "lon": loc["lon"], "kind": "home", "label": "Property location"})
        for p in util.get("power") or []:
            if p.get("lat") is not None:
                markers.append({"lat": p["lat"], "lon": p["lon"], "kind": "power", "label": p.get("name") or "Power line"})
        for p in (util.get("pipelines") or []) + (util.get("water") or []):
            if p.get("lat") is not None:
                markers.append({"lat": p["lat"], "lon": p["lon"], "kind": "water", "label": p.get("name") or "Water feature"})
        self.map.set_markers(markers)
        self.map.set_polygons(res.geometry or [])
        pts = [(m["lat"], m["lon"]) for m in markers if m.get("lat") is not None and m.get("lon") is not None]
        for ring in res.geometry or []:
            pts.extend(ring)
        if pts:
            self.map.fit_points(pts, pad=46, max_zoom=16)
        if parcel:
            self.status_label.setText(f"Parcel found: {parcel.get('owner') or 'owner not listed'} · {parcel.get('site_address') or loc.get('address')}"
                                      + (f" · {parcel.get('county')} County" if parcel.get("county") else ""))
            self.map.set_status(f"{parcel.get('owner') or 'Parcel'} · {parcel.get('parcel_id') or ''} · live OSM + NC OneMap")
        else:
            self.status_label.setText("Location found, but no NC OneMap parcel matched (NC parcels only). Utilities and official links are shown.")
            self.map.set_status("Live map · no NC parcel matched this point")
        if self._rows:
            self.rows_list.setCurrentRow(0)
            self._show_row(0)

    def _failed(self, token: int, message: str) -> None:
        if token != self._token:
            return
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Look up property")
        self.status_label.setText(f"Lookup failed: {message}")
        self.count_label.setText("No results")
        self.map.set_status("Lookup failed")
        self.detail.setHtml(f"<div style='color:#F5B942; padding:8px;'>Lookup failed: {esc(message)}</div>")

    def _show_row(self, index: int) -> None:
        if not (0 <= index < len(self._rows)):
            self.open_btn.setEnabled(False)
            return
        row = self._rows[index]
        self.detail.setHtml("<div style='padding:6px;'>" + row_html(row) + "</div>")
        self.open_btn.setEnabled(bool(row.url))

    def _open_selected(self) -> None:
        idx = self.rows_list.currentRow()
        if 0 <= idx < len(self._rows) and self._rows[idx].url:
            open_url(self._rows[idx].url)


# ---------------------------------------------------------------------------
# IMEI lookup
# ---------------------------------------------------------------------------
class ImeiPage(ToolPage):
    page_key = "imei"

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(page_header(
            "IMEI & Device Lookup",
            "Validate an IMEI and identify the phone or device model from its TAC using the open TAC database. Real IMEI validation — no owner identity is exposed.",
        ))

        search = card()
        sl = QVBoxLayout(search)
        sl.setContentsMargins(16, 14, 16, 12)
        sl.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("Enter a 15-digit IMEI (dial *#06# on the phone, or check the box / SIM tray)")
        self.query_edit.setFixedHeight(44)
        self.query_edit.setClearButtonEnabled(True)
        self.query_edit.returnPressed.connect(self._check)
        row.addWidget(self.query_edit, 1)
        self.search_btn = button("Check IMEI", "primary", "Validate the IMEI and resolve its TAC to a device model")
        self.search_btn.setFixedHeight(44)
        self.search_btn.setMinimumWidth(140)
        self.search_btn.clicked.connect(self._check)
        row.addWidget(self.search_btn)
        sl.addLayout(row)
        self.status_label = label("The first IMEI check downloads the open TAC database (~12 MB) once and caches it for 7 days. "
                                  "IMEI 15 digits · TAC 8 · serial 6 · check digit 1 (IMEISV has 16).", 8.8, color=theme.MUTED, wrap=True)
        sl.addWidget(self.status_label)
        lay.addWidget(search)

        panel = card("panel")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(12, 12, 12, 12)
        self.browser = RowBrowser("Enter an IMEI above. Results include validity, device model/specs, TAC breakdown and manual-check links.", self)
        self.browser._workers = self._workers  # share the page's worker list so shutdown handles them
        pl.addWidget(self.browser, 1)
        lay.addWidget(panel, 1)

    def _check(self) -> None:
        text = self.query_edit.text().strip()
        if not text:
            self.status_label.setText("Enter an IMEI number first (15 digits, e.g. 353915110000009).")
            return
        self.search_btn.setEnabled(False)
        self.search_btn.setText("Checking…")
        self.status_label.setText("Validating IMEI and resolving the TAC against the open TAC database…")
        self.browser.set_empty("Checking IMEI…")
        run_async(self, lambda: imei_lookup.lookup_imei(text, timeout=45),
                  lambda rows: self._done(rows),
                  lambda msg: self._failed(msg))

    def _done(self, rows: list[SiteRow]) -> None:
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Check IMEI")
        self.browser.set_rows(rows)
        model = next((r for r in rows if r.site == "Device model"), None)
        if model and model.status == "claimed":
            self.status_label.setText("Device identified from the live open TAC database.")
        elif model and model.label == "Not listed":
            self.status_label.setText("IMEI format checked, but this TAC is not in the open TAC database. Use the manual check links.")
        else:
            self.status_label.setText("IMEI check finished — review the rows for details.")

    def _failed(self, message: str) -> None:
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Check IMEI")
        self.status_label.setText(f"IMEI check failed: {message}")
        self.browser.set_empty(f"IMEI check failed: {message}")
