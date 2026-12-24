"""Additional desktop pages: Courts, Register of Deeds (living wills & documents),
N.C. Burn Permits and Law Updates."""
from __future__ import annotations

import html
import re
import time
from datetime import date
from typing import Optional

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QFont, QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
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
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from . import burnpermits, courts, deeds, lawupdates, theme
from .tools_ui import (
    ToolPage,
    _short,
    button,
    card,
    divider,
    esc,
    label,
    open_url,
    page_header,
    run_async,
)

BROWSER_HINT = "Public records are provided for information only. Verify every document with the official court, Register of Deeds or agency before relying on it."


def _kicker(text: str) -> QLabel:
    lab = QLabel(text.upper())
    lab.setFont(theme.font(8, QFont.Weight.Bold))
    lab.setStyleSheet(f"color: {theme.MUTED}; background: transparent; letter-spacing: 1px;")
    return lab


def _section_title(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("sectionTitle")
    lab.setFont(theme.font(10.5, QFont.Weight.Bold))
    return lab


def _edit_line(placeholder: str, height: int = 34) -> QLineEdit:
    e = QLineEdit()
    e.setPlaceholderText(placeholder)
    e.setFixedHeight(height)
    e.setClearButtonEnabled(True)
    return e


def _field(caption: str, widget: QWidget) -> QWidget:
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(3)
    lab = QLabel(caption)
    lab.setFont(theme.font(8.2, QFont.Weight.DemiBold))
    lab.setStyleSheet(f"color: {theme.MUTED};")
    v.addWidget(lab)
    v.addWidget(widget)
    return w


def _norm_us_date(text: str) -> tuple[str, bool]:
    """Accept M/D/YYYY or YYYY-MM-DD → return ('M/D/YYYY', True) or (text, False) when blank."""
    t = (text or "").strip()
    if not t:
        return "", True
    import re
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})$", t)
    if m:
        return f"{int(m.group(2))}/{int(m.group(3))}/{int(m.group(1))}", True
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", t)
    if m:
        try:
            date(int(m.group(3)), int(m.group(1)), int(m.group(2)))
            return f"{int(m.group(1))}/{int(m.group(2))}/{m.group(3)}", True
        except ValueError:
            return t, False
    return t, False


def _banner(kind: str, title: str, subtitle: str = "") -> str:
    colors = {"ok": ("#3DDC97", "#123A2E"), "warn": ("#F5B942", "#3A2E12"), "bad": ("#F87171", "#3E1A1A"), "info": ("#60A5FA", "#12243D")}
    fg, bg = colors.get(kind, colors["info"])
    sub = f"<div style='color:#C3CCDC; font-size:9.5pt; margin-top:3px;'>{esc(subtitle)}</div>" if subtitle else ""
    return (f"<div style='padding:10px 12px; background-color:{bg}; border:1px solid {fg}; border-radius:8px;'>"
            f"<div style='color:{fg}; font-size:13pt; font-weight:800;'>{esc(title)}</div>{sub}</div>")


# ===========================================================================
# Court cases
# ===========================================================================
class CourtsPage(ToolPage):
    page_key = "courts"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._token = 0
        self._hits: list[courts.CourtHit] = []
        self._result: Optional[courts.CourtResult] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(page_header(
            "Court Cases — Case Number, Name & Documents",
            "Search NC appellate dockets & opinions and federal/state opinions and RECAP dockets live by case number or a person's name. "
            "Trial-court case files open in the official NC eCourts Portal; criminal sentences are on the Offenders page.",
        ))

        search = card()
        sl = QHBoxLayout(search)
        sl.setContentsMargins(16, 14, 16, 14)
        sl.setSpacing(10)
        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("Case number (e.g. 23-456, 5:24-cv-00123) or a person's name / keywords (e.g. “John Smith”)")
        self.query_edit.setFixedHeight(44)
        self.query_edit.setClearButtonEnabled(True)
        self.query_edit.returnPressed.connect(self._search)
        sl.addWidget(self.query_edit, 1)
        self.search_btn = button("Search cases", "primary", "Search NC Appellate Courts, CourtListener opinions and RECAP dockets")
        self.search_btn.setFixedHeight(44)
        self.search_btn.setMinimumWidth(140)
        self.search_btn.clicked.connect(self._search)
        sl.addWidget(self.search_btn)
        lay.addWidget(search)

        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)
        left = card("panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)
        self.status_label = label("Enter a case number or a person's name to search live court records.", 9.2, QFont.Weight.DemiBold, theme.TEXT_SOFT, wrap=True)
        ll.addWidget(self.status_label)
        self.hits_list = QListWidget()
        self.hits_list.setObjectName("hitList")
        self.hits_list.setWordWrap(True)
        self.hits_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hits_list.currentRowChanged.connect(self._show_hit)
        self.hits_list.itemDoubleClicked.connect(lambda *_: self._open_current())
        ll.addWidget(self.hits_list, 1)
        ll.addWidget(label("Sources: NC Appellate Courts eFiling · CourtListener (Free Law Project) opinions & RECAP dockets", 8.2, color=theme.FAINT, wrap=True))
        body.addWidget(left)

        right = card("panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 12, 12, 12)
        rl.setSpacing(8)
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        self.detail.setHtml("<div style='color:#8A96AC; padding:8px;'>"
                            "<b style='color:#E8EDF7;'>How this works</b><br><br>"
                            "• <b>Case number</b> — e.g. <code>23-456</code>, <code>P26-876</code> or federal <code>5:24-cv-00123</code>: searches the NC appellate docket and federal court dockets/opinions.<br>"
                            "• <b>Person's name</b> — searches NC Supreme Court / Court of Appeals cases and national case law.<br><br>"
                            "Trial-court records (felony/misdemeanor cases, citations, civil filings and case documents) are available from the "
                            "<a style='color:#60A5FA;' href='https://portal-nc.tylertech.cloud/Portal/'>NC eCourts Portal</a> and the "
                            "<a style='color:#60A5FA;' href='https://www.nccourts.gov/help-topics/court-records'>Clerk of Superior Court</a>. "
                            "The <b>Offenders</b> page shows NC DAC charges, sentences and incarceration details.<br><br>"
                            "An arrest or charge is not a conviction; only a court decides guilt. Public records can lag or contain errors — verify with the official court.</div>")
        rl.addWidget(self.detail, 1)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.open_btn = button("Open case", "ghostAccent", "Open the selected case on its official source")
        self.open_btn.setEnabled(False)
        self.open_btn.clicked.connect(self._open_current)
        bar.addWidget(self.open_btn)
        self.docket_btn = button("Docket sheet", "ghost", "Open the NC appellate docket sheet for this case")
        self.docket_btn.setEnabled(False)
        self.docket_btn.clicked.connect(self._open_docket)
        bar.addWidget(self.docket_btn)
        self.ai_btn = button("Ask AI Lawyer about these cases", "ghostAccent", "Switch to AI Lawyer with these court results attached as live research")
        self.ai_btn.setEnabled(False)
        self.ai_btn.clicked.connect(self._ask_ai)
        bar.addWidget(self.ai_btn)
        bar.addStretch(1)
        rl.addLayout(bar)
        body.addWidget(right)
        body.setStretchFactor(0, 5)
        body.setStretchFactor(1, 7)
        body.setSizes([430, 720])
        lay.addWidget(body, 1)

    def _search(self) -> None:
        q = self.query_edit.text().strip()
        if not q:
            self.status_label.setText("Enter a case number (e.g. 23-456) or a person's name first.")
            return
        self._token += 1
        token = self._token
        self.search_btn.setEnabled(False)
        self.search_btn.setText("Searching…")
        self.status_label.setText("Searching NC Appellate Courts, CourtListener opinions and RECAP dockets live… (the NC appellate site can take ~10–20 s)")
        self.hits_list.clear()
        self._hits = []
        self._result = None
        self.open_btn.setEnabled(False)
        self.docket_btn.setEnabled(False)
        self.ai_btn.setEnabled(False)
        self.detail.setHtml("<div style='color:#8A96AC; padding:8px;'>Searching live court sources…</div>")
        run_async(self, lambda: courts.lookup_cases(q, timeout=28),
                  lambda res: self._done(token, res), lambda msg: self._failed(token, msg))

    def _done(self, token: int, res: courts.CourtResult) -> None:
        if token != self._token:
            return
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Search cases")
        self._result = res
        self._hits = res.all_hits()
        self.hits_list.blockSignals(True)
        self.hits_list.clear()
        for h in self._hits:
            meta = " · ".join(x for x in (h.source, h.kind, h.date or h.status or "", ("docket " + h.docket) if h.docket else "") if x)
            item = QListWidgetItem(f"{h.title}\n{meta}")
            item.setToolTip(h.url or h.title)
            item.setSizeHint(QSize(0, 58))
            self.hits_list.addItem(item)
        self.hits_list.blockSignals(False)
        err = (" · errors: " + "; ".join(res.errors)) if res.errors else ""
        if self._hits:
            self.status_label.setText(
                f"NC Appellate: {len(res.nc_appellate)} of {res.nc_total} · CourtListener opinions: {len(res.opinions)} · RECAP dockets: {len(res.dockets)} · {res.elapsed:.1f} s{err}")
            self.ai_btn.setEnabled(True)
            self.hits_list.setCurrentRow(0)
            self._show_hit(0)
        else:
            self.status_label.setText("No cases returned." + err)
            self.detail.setHtml("<div style='color:#8A96AC; padding:8px;'>No cases matched that search. Check the spelling or try just the case number. "
                                "For trial-court records use the <a style='color:#60A5FA;' href='https://portal-nc.tylertech.cloud/Portal/'>NC eCourts Portal</a>.</div>")

    def _failed(self, token: int, message: str) -> None:
        if token != self._token:
            return
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Search cases")
        self.status_label.setText(f"Court search failed: {message}")
        self.detail.setHtml(f"<div style='color:#F5B942; padding:8px;'>Court search failed: {esc(message)}</div>")

    def _show_hit(self, idx: int) -> None:
        if not (0 <= idx < len(self._hits)):
            return
        h = self._hits[idx]
        self.open_btn.setEnabled(bool(h.url))
        self.docket_btn.setEnabled(bool(h.docket_sheet_url))
        parts = [
            f"<div style='font-size:14pt; font-weight:800; color:#E8EDF7;'>{esc(h.title)}</div>",
            f"<div style='color:#F5B942; font-weight:600; margin-top:2px;'>{esc(h.kind)} <span style='color:#8A96AC; font-weight:400;'>· {esc(h.source)}"
            + (f" · filed {esc(h.date)}" if h.date else "") + (f" · docket {esc(h.docket)}" if h.docket else "") + "</span></div>",
        ]
        meta_bits = []
        if h.citation:
            meta_bits.append(f"Citations: {h.citation}")
        if h.court:
            meta_bits.append(h.court)
        if h.status:
            meta_bits.append(f"Status: {h.status}")
        if meta_bits:
            parts.append(f"<div style='color:#C3CCDC; margin-top:4px;'>{esc(' · '.join(meta_bits))}</div>")
        if h.snippet:
            parts.append(f"<div style='margin-top:8px; padding:8px 10px; background-color:#0E1525; border:1px solid #222D42; color:#C3CCDC;'>{esc(h.snippet)}</div>")
        links = []
        if h.url:
            links.append(f"<a style='color:#60A5FA;' href='{esc(h.url)}'>Open case on {esc(h.source)}</a>")
        if h.docket_sheet_url:
            links.append(f"<a style='color:#60A5FA;' href='{esc(h.docket_sheet_url)}'>Appellate docket sheet</a>")
        if h.orders_url:
            links.append(f"<a style='color:#60A5FA;' href='{esc(h.orders_url)}'>Orders in this case</a>")
        for item in h.extra_links[:5]:
            label_txt, _, url = item.rpartition(" — ")
            links.append(f"<a style='color:#60A5FA;' href='{esc(url)}'>{esc(label_txt[:60] or 'Filed document')}</a>")
        links.append("<a style='color:#60A5FA;' href='https://portal-nc.tylertech.cloud/Portal/'>NC eCourts Portal (trial court records)</a>")
        links.append("<a style='color:#60A5FA;' href='https://www.nccourts.gov/help-topics/court-records'>Clerk of Superior Court records</a>")
        parts.append("<div style='margin-top:10px; line-height:170%;'>" + " &nbsp;·&nbsp; ".join(links) + "</div>")
        parts.append(f"<div style='margin-top:10px; color:#5C6880; font-size:8.5pt;'>{esc(BROWSER_HINT)}</div>")
        self.detail.setHtml("<div style='padding:6px;'>" + "".join(parts) + "</div>")
        self.detail.verticalScrollBar().setValue(0)

    def _open_current(self) -> None:
        idx = self.hits_list.currentRow()
        if 0 <= idx < len(self._hits) and self._hits[idx].url:
            open_url(self._hits[idx].url)

    def _open_docket(self) -> None:
        idx = self.hits_list.currentRow()
        if 0 <= idx < len(self._hits) and self._hits[idx].docket_sheet_url:
            open_url(self._hits[idx].docket_sheet_url)

    def _ask_ai(self) -> None:
        if self._result and self._hits:
            self.ai_requested.emit("Court case search — “" + self._result.query + "”", self._result.context_text())


# ===========================================================================
# Register of Deeds — living wills & recorded documents
# ===========================================================================
class AddPortalDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add your own Register of Deeds")
        self.setMinimumWidth(560)
        form = QFormLayout(self)
        form.setContentsMargins(20, 18, 20, 14)
        form.setSpacing(9)
        self.state_combo = QComboBox()
        for abbr, name in lawupdates.US_STATES.items():
            self.state_combo.addItem(f"{name} ({abbr})", abbr)
        self.state_combo.setCurrentIndex(self.state_combo.findData("NC"))
        self.county_edit = _edit_line("e.g. Rowan")
        self.city_edit = _edit_line("e.g. Salisbury (optional)")
        self.name_edit = _edit_line("e.g. Rowan County Register of Deeds")
        self.url_edit = _edit_line("https://… official search page")
        self.cott_edit = _edit_line("optional: https://rod.county.gov — only if it uses Cott eSearch")
        self.note_edit = _edit_line("optional note")
        form.addRow("State", self.state_combo)
        form.addRow("County", self.county_edit)
        form.addRow("City / town", self.city_edit)
        form.addRow("Portal name", self.name_edit)
        form.addRow("Official search URL", self.url_edit)
        form.addRow("Cott eSearch base URL", self.cott_edit)
        form.addRow("Note", self.note_edit)
        info = QLabel(
            "Add the Register of Deeds / county recorder for your own state and city or county. "
            "The portal appears in the directory and opens in your browser. If the county uses the same Cott Systems "
            "eSearch portal as Rowan County (search pages under /external/LandRecords/protected/v4/), enter its base URL "
            "(for example https://rod.rowancountync.gov) to also enable live in-app document searches there."
        )
        info.setWordWrap(True)
        info.setFont(theme.font(8.5))
        info.setStyleSheet(f"color: {theme.MUTED};")
        form.addRow(info)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("Add portal")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self) -> dict:
        return {
            "state": self.state_combo.currentData() or "NC", "county": self.county_edit.text().strip(),
            "city": self.city_edit.text().strip(), "name": self.name_edit.text().strip(),
            "url": self.url_edit.text().strip(), "cott_base": self.cott_edit.text().strip(),
            "note": self.note_edit.text().strip(),
        }


class DeedsPage(ToolPage):
    page_key = "deeds"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._token = 0
        self._result: Optional[dict] = None
        self._rows: list[dict] = []
        self._portal: Optional[dict] = None
        self._portals: list[dict] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(page_header(
            "Register of Deeds — Living Wills & Recorded Documents",
            "Search recorded documents live on Rowan County's official Cott eSearch guest index (deeds, deeds of trust, powers of attorney, declarations, plats and more). "
            "Add your own state and city/county Register of Deeds to keep your local recorder here.",
        ))

        # ---- portal card
        pcard = card()
        pl = QVBoxLayout(pcard)
        pl.setContentsMargins(14, 10, 14, 10)
        pl.setSpacing(7)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(_kicker("Register of Deeds portal"))
        self.portal_combo = QComboBox()
        self.portal_combo.setFixedHeight(34)
        self.portal_combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.portal_combo.setToolTip("Choose the county Register of Deeds / recorder to search")
        self.portal_combo.activated.connect(self._portal_changed)
        row.addWidget(self.portal_combo, 1)
        self.add_portal_btn = button("＋ Add your own", "ghostAccent", "Add the Register of Deeds for your own state and city/county")
        self.add_portal_btn.clicked.connect(self._add_portal)
        row.addWidget(self.add_portal_btn)
        self.remove_portal_btn = button("Remove", "ghost", "Remove your custom portal from the directory")
        self.remove_portal_btn.clicked.connect(self._remove_portal)
        row.addWidget(self.remove_portal_btn)
        self.open_portal_btn = button("Open official site ↗", "ghost", "Open the selected Register of Deeds site in your browser")
        self.open_portal_btn.clicked.connect(self._open_portal)
        row.addWidget(self.open_portal_btn)
        pl.addLayout(row)
        self.portal_note = label("", 8.7, color=theme.MUTED, wrap=True)
        pl.addWidget(self.portal_note)
        lay.addWidget(pcard)

        # ---- search card
        search = card()
        sl = QVBoxLayout(search)
        sl.setContentsMargins(14, 10, 14, 10)
        sl.setSpacing(8)
        r1 = QHBoxLayout()
        r1.setSpacing(8)
        self.query_edit = _edit_line("Person's name — e.g. “Smith, John” or “John Smith”", 38)
        self.query_edit.returnPressed.connect(self._search)
        r1.addWidget(self.query_edit, 1)
        self.first_edit = _edit_line("First name (optional)", 38)
        self.first_edit.setFixedWidth(140)
        r1.addWidget(self.first_edit)
        self.from_edit = _edit_line("From MM/DD/YYYY", 38)
        self.from_edit.setFixedWidth(132)
        self.from_edit.setToolTip("Optional filed-date range (MM/DD/YYYY or YYYY-MM-DD)")
        r1.addWidget(self.from_edit)
        self.to_edit = _edit_line("To MM/DD/YYYY", 38)
        self.to_edit.setFixedWidth(132)
        self.to_edit.setToolTip("Optional filed-date range end (MM/DD/YYYY or YYYY-MM-DD)")
        r1.addWidget(self.to_edit)
        self.index_combo = QComboBox()
        self.index_combo.setFixedHeight(38)
        self.index_combo.setMinimumWidth(200)
        self.index_combo.setToolTip("Record index to search. Consolidated Real Property covers current deeds, powers of attorney and declarations.")
        for value, name in deeds.INDEX_TYPES:
            short = name.split(" (")[0]
            self.index_combo.addItem(short, value)
        r1.addWidget(self.index_combo)
        self.search_btn = button("Search records", "primary", "Run the live Register of Deeds index search")
        self.search_btn.setFixedHeight(38)
        self.search_btn.setMinimumWidth(134)
        self.search_btn.clicked.connect(self._search)
        r1.addWidget(self.search_btn)
        sl.addLayout(r1)
        r2 = QHBoxLayout()
        r2.setSpacing(8)
        self.advance_check = QCheckBox("Living wills & advance directives only")
        self.advance_check.setChecked(True)
        self.advance_check.setToolTip("Flag documents indexed as P/A (power of attorney), DECL (declaration) or WILL, or with advance-directive keywords in the description")
        self.advance_check.toggled.connect(lambda *_: self._apply_filter())
        r2.addWidget(self.advance_check)
        r2.addWidget(label("Flags rows indexed as P/A, DECL or WILL — or whose description mentions living will / advance directive / health care / physician. "
                           "Uncheck to see every recorded document for the name. Entries are index records, not full document text.", 8.6, color=theme.MUTED, wrap=True), 1)
        sl.addLayout(r2)
        lay.addWidget(search)

        # ---- body
        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)
        left = card("panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)
        self.status_label = label("Enter a person's name and press Search records.", 9.2, QFont.Weight.DemiBold, theme.TEXT_SOFT, wrap=True)
        ll.addWidget(self.status_label)
        self.results_list = QListWidget()
        self.results_list.setObjectName("hitList")
        self.results_list.setWordWrap(True)
        self.results_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.results_list.currentRowChanged.connect(self._show_row)
        self.results_list.itemDoubleClicked.connect(lambda *_: self._ask_ai())
        ll.addWidget(self.results_list, 1)
        self.count_label = label("No search yet", 8.5, color=theme.FAINT)
        ll.addWidget(self.count_label)
        body.addWidget(left)

        right = card("panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 12, 12, 12)
        rl.setSpacing(8)
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        rl.addWidget(self.detail, 1)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.ai_btn = button("Ask AI Lawyer about these records", "ghostAccent", "Switch to AI Lawyer with these Register of Deeds results attached as live research")
        self.ai_btn.setEnabled(False)
        self.ai_btn.clicked.connect(self._ask_ai)
        bar.addWidget(self.ai_btn)
        bar.addWidget(label("Double-click a document row to ask the AI about it · document images/copies are ordered from the Register of Deeds.", 8.2, color=theme.FAINT, wrap=True), 1)
        rl.addLayout(bar)
        body.addWidget(right)
        body.setStretchFactor(0, 5)
        body.setStretchFactor(1, 6)
        body.setSizes([480, 680])
        lay.addWidget(body, 1)

        self._reload_portals(deeds.selected_portal().get("id", "rowan-nc"))

    # --------------------------------------------------------------- portals
    def _reload_portals(self, select_id: str = "") -> None:
        self._portals = deeds.all_portals()
        self.portal_combo.blockSignals(True)
        self.portal_combo.clear()
        for p in self._portals:
            label_txt = f"{p['name']}" + ("  ·  live search" if p.get("cott_base") else "  ·  opens in browser")
            self.portal_combo.addItem(label_txt, p.get("id"))
        idx = self.portal_combo.findData(select_id) if select_id else -1
        if idx < 0:
            idx = self.portal_combo.findData(deeds.selected_portal().get("id")) if self._portals else -1
        self.portal_combo.setCurrentIndex(max(0, idx))
        self.portal_combo.blockSignals(False)
        self._portal_changed()

    def _portal_changed(self, *_args) -> None:
        pid = self.portal_combo.currentData()
        self._portal = deeds.get_portal(pid) if pid else None
        if self._portal is None:
            return
        deeds.save_selected_portal(self._portal["id"])
        live = bool(self._portal.get("cott_base"))
        self.remove_portal_btn.setEnabled(bool(self._portal.get("custom")))
        self.search_btn.setEnabled(live)
        for w in (self.query_edit, self.first_edit, self.from_edit, self.to_edit, self.index_combo, self.advance_check):
            w.setEnabled(live)
        self.portal_note.setText(f"{self._portal.get('note', '')}" + ("" if live else "  Live in-app search is not enabled for this portal — use “Open official site”."))
        self._result = None
        self._rows = []
        self.results_list.clear()
        self.ai_btn.setEnabled(False)
        self.count_label.setText("No search yet")
        if live:
            self.status_label.setText(f"Search {self._portal['name']} by name — live guest index search.")
            self.detail.setHtml(self._idle_html(self._portal))
        else:
            self.status_label.setText("This directory entry opens in your browser — live in-app search is not available for it.")
            self.detail.setHtml(self._idle_html(self._portal))

    def _idle_html(self, portal: dict) -> str:
        return (
            "<div style='padding:8px; color:#C3CCDC;'>"
            f"<div style='font-size:13pt; font-weight:800; color:#E8EDF7;'>{esc(portal.get('name', 'Register of Deeds'))}</div>"
            f"<div style='color:#F5B942; margin-top:2px;'>{esc((portal.get('county') or '') + ' ' + (portal.get('state') or ''))}</div>"
            f"<p style='margin-top:8px;'>{esc(portal.get('note', ''))}</p>"
            + ("<p><b style='color:#E8EDF7;'>Search tips</b><br>"
               "• Enter the property owner's name as it appears in county records: <b>Last, First</b> (e.g. <i>Smith, John</i>) or First Last.<br>"
               "• <b>Living wills & advance directives</b>: keep the filter checked to see powers of attorney (P/A), declarations (DECL/WILL) and rows whose description mentions a living will, advance directive, health care or physician. "
               "Uncheck it to see every document recorded under the name — advance directives are sometimes indexed under another kind with no description.<br>"
               "• Too many results? Add a first name, choose an index type, or set a filed-date range (e.g. 01/01/2024 – 12/31/2025).<br>"
               "• The index shows what was recorded (date, kind, parties, book/page). Certified copies of the actual document are available from the Register of Deeds; the app never bypasses paywalls or logins.</p>"
               if portal.get("cott_base") else
               "<p>Use <b>Open official site</b> to search this portal in your browser. You can add a Cott eSearch base URL if the county supports live in-app search.</p>")
            + "<p style='color:#5C6880; font-size:8.5pt;'>" + esc(BROWSER_HINT) + "</p></div>"
        )

    def _add_portal(self) -> None:
        dlg = AddPortalDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        vals = dlg.values()
        portal, err = deeds.add_custom_portal(vals["name"], vals["state"], vals["county"], vals["city"],
                                              vals["url"], vals["cott_base"], vals["note"])
        if err:
            QMessageBox.warning(self, "Add Register of Deeds", err)
            return
        self._reload_portals(portal["id"])
        self.status_label.setText(f"Added {portal['name']} to your directory.")

    def _remove_portal(self) -> None:
        if not self._portal or not self._portal.get("custom"):
            return
        ans = QMessageBox.question(self, "Remove portal", f"Remove “{self._portal['name']}” from your directory?",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if ans != QMessageBox.StandardButton.Yes:
            return
        pid = self._portal["id"]
        deeds.remove_custom_portal(pid)
        self._reload_portals("rowan-nc" if pid != "rowan-nc" else "")
        self.status_label.setText("Removed the portal from your directory.")

    def _open_portal(self) -> None:
        if self._portal:
            open_url(self._portal.get("url") or "")

    # ---------------------------------------------------------------- search
    def _search(self) -> None:
        portal = self._portal
        if portal is None:
            return
        if not portal.get("cott_base"):
            self.status_label.setText("This portal only opens in your browser — click “Open official site”.")
            return
        q = self.query_edit.text().strip()
        first = self.first_edit.text().strip()
        if not q:
            self.status_label.setText("Enter a person's name (e.g. “Smith, John” or “John Smith”) first.")
            return
        date_from, ok1 = _norm_us_date(self.from_edit.text())
        date_to, ok2 = _norm_us_date(self.to_edit.text())
        if not ok1 or not ok2:
            self.status_label.setText("Dates must look like MM/DD/YYYY or YYYY-MM-DD (or leave them blank).")
            return
        self._token += 1
        token = self._token
        self.search_btn.setEnabled(False)
        self.search_btn.setText("Searching…")
        self.status_label.setText(f"Searching {portal['name']} — signing in as guest and querying the recorded index…")
        self.results_list.clear()
        self._rows = []
        self._result = None
        self.ai_btn.setEnabled(False)
        self.count_label.setText("Searching…")
        pid = portal["id"]
        filter_adv = self.advance_check.isChecked()
        index_type = self.index_combo.currentData() or "CRP"
        run_async(self, lambda: deeds.search_deeds(pid, q, first, filter_adv, date_from, date_to, index_type, timeout=36),
                  lambda res: self._done(token, res), lambda msg: self._failed(token, msg))

    def _done(self, token: int, res: dict) -> None:
        if token != self._token:
            return
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Search records")
        self._result = res
        self._rows = list(res.get("rows") or [])
        self.ai_btn.setEnabled(bool(self._rows or res.get("all_rows")))
        self.results_list.blockSignals(True)
        self.results_list.clear()
        for row in self._rows:
            item = QListWidgetItem(f"{deeds.row_title(row)}\n{_short(deeds.row_detail(row), 130)}")
            item.setToolTip(_short(deeds.row_detail(row), 600))
            item.setSizeHint(QSize(0, 58))
            self.results_list.addItem(item)
        self.results_list.blockSignals(False)
        portal = res.get("portal") or {}
        if res.get("ok"):
            total = res.get("total") or len(self._rows)
            bits = [f"{total} recorded document(s) matched"]
            if res.get("filter_advance"):
                bits.append(f"{len(self._rows)} flagged as living will / advance directive / POA")
            else:
                bits.append(f"{len(self._rows)} shown")
            bits.append(f"{res.get('elapsed', 0):.1f} s")
            msg = res.get("message") or ""
            self.status_label.setText(" · ".join(bits) + (f" — {msg}" if msg else ""))
            self.count_label.setText(f"Live guest index search · {portal.get('name', '')}")
            if self._rows:
                self.results_list.setCurrentRow(0)
                self._show_row(0)
            else:
                self.detail.setHtml("<div style='padding:8px; color:#C3CCDC;'>"
                                    + _banner("warn", "No matching documents shown", msg or "No documents matched the current filter.")
                                    + "<p style='margin-top:10px;'>Try unchecking “Living wills & advance directives only” to see every recorded document for this name, "
                                      "add a first name, or set a filed-date range. The portal search itself succeeded — this is not an error.</p></div>")
        else:
            self.status_label.setText(res.get("message") or "Search failed.")
            self.count_label.setText("No results")
            self.detail.setHtml("<div style='padding:8px;'>" + _banner("warn", "Could not run the live search", res.get("message") or "")
                                + f"<p style='margin-top:10px; color:#C3CCDC;'>Open the official portal to search there: <a style='color:#60A5FA;' href='{esc(portal.get('url', ''))}'>{esc(portal.get('url', ''))}</a></p></div>")

    def _failed(self, token: int, message: str) -> None:
        if token != self._token:
            return
        self.search_btn.setEnabled(bool(self._portal and self._portal.get("cott_base")))
        self.search_btn.setText("Search records")
        self.status_label.setText(f"Deeds search failed: {message}")
        self.detail.setHtml("<div style='padding:8px;'>" + _banner("bad", "Search failed", message) + "</div>")

    def _apply_filter(self) -> None:
        """Client-side re-filter of already fetched rows (no network)."""
        res = self._result
        if not res or not res.get("ok"):
            return
        all_rows = res.get("all_rows") or []
        rows = [r for r in all_rows if deeds.is_advance_doc(r)] if self.advance_check.isChecked() else list(all_rows)
        res["rows"] = rows
        res["filter_advance"] = self.advance_check.isChecked()
        self._rows = rows
        self.results_list.blockSignals(True)
        self.results_list.clear()
        for row in rows:
            item = QListWidgetItem(f"{deeds.row_title(row)}\n{_short(deeds.row_detail(row), 130)}")
            item.setToolTip(_short(deeds.row_detail(row), 600))
            item.setSizeHint(QSize(0, 58))
            self.results_list.addItem(item)
        self.results_list.blockSignals(False)
        self._show_row(0) if rows else None
        if rows:
            self.results_list.setCurrentRow(0)

    def _show_row(self, idx: int) -> None:
        if not (0 <= idx < len(self._rows)):
            return
        row = self._rows[idx]
        portal = (self._result or {}).get("portal") or self._portal or {}
        flag = deeds.is_advance_doc(row)
        parts = [
            f"<div style='font-size:14pt; font-weight:800; color:#E8EDF7;'>{esc(deeds.row_title(row))}</div>",
            f"<div style='color:#F5B942; font-weight:600; margin-top:2px;'>Recorded {esc(row.get('date') or 'date unknown')} · index {esc(row.get('index') or '—')} · kind {esc(row.get('kind') or '—')}</div>",
        ]
        if flag:
            parts.append("<div style='margin-top:8px; padding:8px 10px; background-color:#3A2E12; border:1px solid #F5B942; color:#F5B942; font-weight:600;'>"
                         "⚑ Flagged as a living will / advance directive / power of attorney related entry</div>")
        table_rows = []
        if row.get("grantors"):
            table_rows.append(("Grantor(s)", "; ".join(row["grantors"])))
        if row.get("grantees"):
            table_rows.append(("Grantee(s)", "; ".join(row["grantees"])))
        if row.get("description"):
            table_rows.append(("Description", row["description"]))
        if row.get("book_page"):
            table_rows.append(("Book / Page", row["book_page"]))
        if row.get("ref"):
            table_rows.append(("Reference", row["ref"]))
        if row.get("amount"):
            table_rows.append(("Consideration", row["amount"]))
        if table_rows:
            parts.append("<table cellspacing='0' cellpadding='3' style='margin-top:8px;'>" + "".join(
                f"<tr><td style='color:#8A96AC; padding-right:14px; vertical-align:top;'>{esc(k)}</td><td style='color:#E8EDF7;'>{esc(v)}</td></tr>"
                for k, v in table_rows) + "</table>")
        parts.append(f"<div style='margin-top:10px; color:#C3CCDC;'>This is an index entry from the {esc(portal.get('name', 'Register of Deeds'))} public index — not the document image. "
                     "To obtain a copy, contact the Register of Deeds with the book/page reference. "
                     f"<a style='color:#60A5FA;' href='{esc(portal.get('url', ''))}'>Open the official portal</a></div>")
        parts.append(f"<div style='margin-top:8px; color:#5C6880; font-size:8.5pt;'>{esc(BROWSER_HINT)}</div>")
        self.detail.setHtml("<div style='padding:6px;'>" + "".join(parts) + "</div>")
        self.detail.verticalScrollBar().setValue(0)

    def _ask_ai(self) -> None:
        if self._result:
            portal = self._result.get("portal") or self._portal or {}
            self.ai_requested.emit(f"Register of Deeds — {portal.get('name', '')} — “{self._result.get('query', '')}”",
                                   deeds.deeds_context_text(self._result))


# ===========================================================================
# N.C. Burn Permits
# ===========================================================================
class BurnPage(ToolPage):
    page_key = "burn"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._form_loaded = False
        self._token = 0
        self._allowed_dates: Optional[list[str]] = None
        self._loc: Optional[dict] = None
        self._result: Optional[burnpermits.PermitResult] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(page_header(
            "Burn Permits — N.C. Forest Service (Rowan County & Statewide)",
            "Apply for a free online burning permit using the address where you'll burn and what you're burning. "
            "The app checks your address and county, then submits your certified application to the official N.C. Forest Service burning-permit service.",
        ))

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)

        # -------- left: scrollable form
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        form_widget = QWidget()
        form_widget.setStyleSheet("background: transparent;")
        fl = QVBoxLayout(form_widget)
        fl.setContentsMargins(0, 0, 8, 0)
        fl.setSpacing(8)

        # 1 · location
        c1 = card("panel")
        v1 = QVBoxLayout(c1)
        v1.setContentsMargins(14, 12, 14, 12)
        v1.setSpacing(8)
        v1.addWidget(_kicker("1 · Where are you burning?"))
        r = QHBoxLayout()
        r.setSpacing(8)
        self.address_edit = _edit_line("Burn address — e.g. 123 Main St, Salisbury, NC 28144", 38)
        self.address_edit.returnPressed.connect(self._check_address)
        r.addWidget(self.address_edit, 1)
        self.check_btn = button("Check address", "ghostAccent", "Verify the burn address and determine its North Carolina county")
        self.check_btn.setFixedHeight(38)
        self.check_btn.clicked.connect(self._check_address)
        r.addWidget(self.check_btn)
        v1.addLayout(r)
        self.loc_label = label("Enter the address where you will burn and press “Check address” (Rowan County or any NC county).", 9, QFont.Weight.DemiBold, theme.MUTED, wrap=True)
        v1.addWidget(self.loc_label)
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(6)
        self.street_edit = _edit_line("Street address", 34)
        self.town_edit = _edit_line("Town / city", 34)
        self.zip_edit = _edit_line("ZIP code", 34)
        g.addWidget(_field("Street address of burn site *", self.street_edit), 0, 0, 1, 2)
        g.addWidget(_field("Town / city *", self.town_edit), 0, 2)
        g.addWidget(_field("ZIP code *", self.zip_edit), 0, 3)
        g.setColumnStretch(0, 3)
        g.setColumnStretch(1, 2)
        g.setColumnStretch(2, 1)
        g.setColumnStretch(3, 1)
        v1.addLayout(g)
        fl.addWidget(c1)

        # 2 · what are you burning
        c2 = card("panel")
        v2 = QVBoxLayout(c2)
        v2.setContentsMargins(14, 12, 14, 12)
        v2.setSpacing(7)
        v2.addWidget(_kicker("2 · What are you burning?"))
        mg = QGridLayout()
        mg.setHorizontalSpacing(14)
        mg.setVerticalSpacing(4)
        self.material_checks: dict[str, QCheckBox] = {}
        for i, (key, text) in enumerate(burnpermits.MATERIALS):
            cb = QCheckBox(text)
            self.material_checks[key] = cb
            mg.addWidget(cb, i // 2, i % 2)
        v2.addLayout(mg)
        r2 = QHBoxLayout()
        r2.setSpacing(8)
        self.acres_edit = _edit_line("e.g. 0.25", 34)
        self.acres_edit.setFixedWidth(100)
        r2.addWidget(_field("Acres to burn *", self.acres_edit))
        self.comments_edit = _edit_line("Optional comments (pile size, additional plant material, timing…)", 34)
        r2.addWidget(_field("Additional comments", self.comments_edit), 1)
        v2.addLayout(r2)
        v2.addWidget(label("Only plant growth (leaves, grass, branches, yard trimmings, brush) may be burned — burning trash, plastic, tires, construction debris or chemicals is illegal in North Carolina.", 8.4, color=theme.MUTED, wrap=True))
        fl.addWidget(c2)

        # 3 · dates + permittee
        c3 = card("panel")
        v3 = QVBoxLayout(c3)
        v3.setContentsMargins(14, 12, 14, 12)
        v3.setSpacing(8)
        v3.addWidget(_kicker("3 · When will you burn, and who is the permittee?"))
        dr = QHBoxLayout()
        dr.setSpacing(8)
        self.start_combo = QComboBox()
        self.end_combo = QComboBox()
        for combo in (self.start_combo, self.end_combo):
            combo.setFixedHeight(34)
            combo.setMinimumWidth(130)
        dr.addWidget(_field("Start date *", self.start_combo))
        dr.addWidget(_field("End date *", self.end_combo))
        self.date_note = label("Dates load live from the N.C. Forest Service form…", 8.4, color=theme.MUTED, wrap=True)
        dr.addWidget(self.date_note, 1)
        v3.addLayout(dr)
        self._fill_dates(burnpermits.available_dates(), live=False)
        pg = QGridLayout()
        pg.setHorizontalSpacing(8)
        pg.setVerticalSpacing(6)
        self.first_edit = _edit_line("First name", 34)
        self.last_edit = _edit_line("Last name", 34)
        self.email_edit = _edit_line("name@example.com", 34)
        self.phone_edit = _edit_line("10-digit phone", 34)
        self.community_edit = _edit_line("Nearest city / town", 34)
        self.miles_edit = _edit_line("Miles from landmark", 34)
        self.landmark_edit = _edit_line("Landmark or road intersection near the burn site", 34)
        pg.addWidget(_field("Permittee first name *", self.first_edit), 0, 0)
        pg.addWidget(_field("Permittee last name *", self.last_edit), 0, 1)
        pg.addWidget(_field("Email (for the permit) *", self.email_edit), 0, 2, 1, 2)
        pg.addWidget(_field("Phone *", self.phone_edit), 1, 0)
        pg.addWidget(_field("Nearest community *", self.community_edit), 1, 1)
        pg.addWidget(_field("Miles from landmark *", self.miles_edit), 1, 2)
        pg.addWidget(_field("Landmark / road intersection *", self.landmark_edit), 1, 3)
        for col in range(4):
            pg.setColumnStretch(col, 1)
        v3.addLayout(pg)
        v3.addWidget(label("The name on the permit must be the person responsible for the burn (no company/organization names). All fields marked * are required by the N.C. Forest Service form.", 8.4, color=theme.MUTED, wrap=True))
        fl.addWidget(c3)

        # 4 · certify + submit
        c4 = card("panel")
        v4 = QVBoxLayout(c4)
        v4.setContentsMargins(14, 12, 14, 12)
        v4.setSpacing(8)
        self.cert_check = QCheckBox("I certify the information is true and I am the person responsible for this burn.")
        v4.addWidget(self.cert_check)
        v4.addWidget(label("I will burn only plant growth, follow the N.C. burning rules and any local burn ban, and I understand burning without a permit is a violation of the law.", 8.4, color=theme.MUTED, wrap=True))
        r4 = QHBoxLayout()
        r4.setSpacing(8)
        self.submit_btn = button("Request official burn permit", "primary", "Submit your application to the N.C. Forest Service online permit system")
        self.submit_btn.setFixedHeight(42)
        self.submit_btn.setMinimumWidth(230)
        self.submit_btn.setEnabled(False)
        self.submit_btn.clicked.connect(self._submit)
        r4.addWidget(self.submit_btn)
        self.submit_label = label("Check your burn address to enable submission.", 9, QFont.Weight.DemiBold, theme.MUTED, wrap=True)
        r4.addWidget(self.submit_label, 1)
        v4.addLayout(r4)
        fl.addStretch(1)
        scroll.setWidget(form_widget)
        split.addWidget(scroll)

        # -------- right: result / guidance
        right = card("panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 12, 12, 12)
        rl.setSpacing(8)
        self.result = QTextBrowser()
        self.result.setOpenExternalLinks(True)
        self.result.setHtml(self._initial_html())
        rl.addWidget(self.result, 1)
        rl.addWidget(c4)
        bar = QHBoxLayout()
        bar.setSpacing(8)
        b1 = button("Official NCFS burn permit site ↗", "ghostAccent", "Open apps.ncagr.gov/burnpermits (N.C. Forest Service)")
        b1.clicked.connect(lambda: open_url(burnpermits.ENDPOINTS["ncfs"] + "/"))
        bar.addWidget(b1)
        b2 = button("Rowan County burning-permit info ↗", "ghost", "Open Rowan County's official burning permit page (Fire Marshal / municipal rules)")
        b2.clicked.connect(lambda: open_url(burnpermits.ENDPOINTS["rowan_permit_page"]))
        bar.addWidget(b2)
        bar.addStretch(1)
        rl.addLayout(bar)
        split.addWidget(right)
        split.setStretchFactor(0, 11)
        split.setStretchFactor(1, 9)
        split.setSizes([640, 560])
        lay.addWidget(split, 1)

    def _initial_html(self) -> str:
        items = "".join(f"<li style='margin-bottom:4px;'>{esc(x)}</li>" for x in burnpermits.safety_checklist())
        return (
            "<div style='padding:8px; color:#C3CCDC;'>"
            + _banner("info", "Free N.C. Forest Service burn permit", "Online permits are valid for up to 30 days from today. Burning without a permit is a violation of the law.")
            + "<p style='margin-top:10px;'><b style='color:#E8EDF7;'>How this page works</b></p>"
            "<ol style='margin-left:-20px;'>"
            "<li>Enter the burn address and press <b>Check address</b>. We verify it, find your NC county (Rowan County is the default service area; other NC counties work too) and pre-fill the site fields.</li>"
            "<li>Choose what you're burning, the acres and the start/end dates.</li>"
            "<li>Enter the permittee's name and contact details, tick the certification and press <b>Request official burn permit</b>. Your application is sent directly to the official N.C. Forest Service online burning-permit service and its response is shown here.</li>"
            "</ol>"
            "<p style='margin-top:10px;'><b style='color:#E8EDF7;'>Safety & legal checklist</b></p>"
            f"<ul style='margin-left:-18px;'>{items}</ul>"
            "<p style='margin-top:10px; color:#8A96AC;'>Rowan County notes: if your burn site is inside a city or town, check with that town's office — municipalities may require their own permit or ban open burning. The "
            "<a style='color:#60A5FA;' href='" + burnpermits.ENDPOINTS["rowan_permit_page"] + "'>Rowan County burning-permit page</a> lists local authorized permit agents and rules. "
            "Official information: <a style='color:#60A5FA;' href='" + burnpermits.ENDPOINTS["ncfs_info"] + "'>N.C. Forest Service — open burning permits</a>.</p>"
            "</div>"
        )

    def _fill_dates(self, dates: list[str], live: bool) -> None:
        dates = [d for d in dates if d]
        if not dates:
            return
        cur_start = self.start_combo.currentText()
        cur_end = self.end_combo.currentText()
        for combo in (self.start_combo, self.end_combo):
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(dates)
        if cur_start in dates and cur_end in dates and dates.index(cur_end) >= dates.index(cur_start):
            self.start_combo.setCurrentText(cur_start)
            self.end_combo.setCurrentText(cur_end)
        else:
            self.start_combo.setCurrentIndex(0)
            self.end_combo.setCurrentIndex(min(2, len(dates) - 1))
        for combo in (self.start_combo, self.end_combo):
            combo.blockSignals(False)
        self.date_note.setText(
            f"Live dates from the N.C. Forest Service form: {dates[0]} – {dates[-1]}." if live else
            "Dates: today through 29 days ahead. The official form's live date range is confirmed when you submit.")

    def activated(self) -> None:
        if self._form_loaded:
            return
        self._form_loaded = True
        self.date_note.setText("Loading the live date range from the N.C. Forest Service…")
        run_async(self, lambda: burnpermits.fetch_form_dates("Rowan", timeout=18),
                  self._dates_loaded, lambda _msg: self.date_note.setText("Dates: today through 29 days ahead (live date range will be confirmed on submit)."))

    def _dates_loaded(self, dates: list[str]) -> None:
        if dates:
            self._allowed_dates = list(dates)
            self._fill_dates(dates, live=True)
        else:
            self.date_note.setText("Dates: today through 29 days ahead (live date range will be confirmed on submit).")

    # --------------------------------------------------------------- location
    def _check_address(self) -> None:
        text = self.address_edit.text().strip()
        if not text:
            self.loc_label.setText("Enter the burn address first.")
            return
        self._token += 1
        token = self._token
        self.check_btn.setEnabled(False)
        self.check_btn.setText("Checking…")
        self.loc_label.setText("Looking up the address and its North Carolina county…")
        self.loc_label.setStyleSheet(f"color: {theme.TEXT_SOFT}; background: transparent;")
        run_async(self, lambda: burnpermits.locate_burn_address(text, timeout=12),
                  lambda loc: self._loc_done(token, loc), lambda msg: self._loc_failed(token, msg))

    def _loc_done(self, token: int, loc: dict) -> None:
        if token != self._token:
            return
        self.check_btn.setEnabled(True)
        self.check_btn.setText("Check address")
        self._loc = loc
        in_nc = bool(loc.get("in_nc"))
        is_rowan = bool(loc.get("is_rowan"))
        color = "#3DDC97" if is_rowan else ("#F5B942" if in_nc else "#F87171")
        prefix = "✓" if in_nc else "✗"
        self.loc_label.setText(f"{prefix} {loc['address']} — {loc['county']} County, {loc.get('state') or 'NC'}. {loc.get('note', '')}")
        self.loc_label.setStyleSheet(f"color: {color}; background: transparent;")
        if in_nc:
            # pre-fill fields from the verified address (still editable)
            first_part = loc["address"].split(",")[0].strip()
            looks_street = bool(re.match(r"^\d+[A-Za-z0-9\-]*\s+\S", first_part)) and not re.fullmatch(r"\d{5}(?:-\d{4})?", first_part)
            if looks_street and not self.street_edit.text().strip():
                self.street_edit.setText(first_part)
            if loc.get("city"):
                self.town_edit.setText(loc["city"])
                if not self.community_edit.text().strip() or loc.get("city") != self.community_edit.text().strip():
                    self.community_edit.setText(loc["city"])
            if loc.get("zip"):
                self.zip_edit.setText(loc["zip"])
        self.submit_btn.setEnabled(in_nc)
        self.submit_label.setText(("Ready — complete the form, tick the certification and request your permit." if in_nc else "This address is outside North Carolina — N.C. Forest Service online permits are for NC locations only."))
        self.result.setHtml(
            "<div style='padding:8px; color:#C3CCDC;'>"
            + _banner("ok" if is_rowan else ("info" if in_nc else "bad"), f"{loc['county']} County, {(loc.get('state') or 'NC')}",
                      loc["address"] + (f" · geocoder match {loc.get('score', 0):.0f}%" if loc.get("score") else ""))
            + f"<p style='margin-top:10px;'>{esc(loc.get('note', ''))}</p>"
            + ("<p><b style='color:#E8EDF7;'>County selected for the N.C. Forest Service form:</b> " + esc(loc["county"]) + ". "
               "The site street, town, ZIP and nearest community were filled from the verified address — check them and add the landmark, what you are burning, dates and your contact details on the left.</p>" if in_nc else "")
            + "<p style='color:#8A96AC; margin-top:8px;'>Permits are issued by the N.C. Forest Service through its official online burning-permit service. The app only submits the details you enter and shows the agency's response.</p>"
            + "</div>")

    def _loc_failed(self, token: int, message: str) -> None:
        if token != self._token:
            return
        self.check_btn.setEnabled(True)
        self.check_btn.setText("Check address")
        self._loc = None
        self.submit_btn.setEnabled(False)
        self.loc_label.setText(f"Address check failed: {message}")
        self.loc_label.setStyleSheet("color: #F87171; background: transparent;")
        self.submit_label.setText("Check your burn address to enable submission.")

    # ----------------------------------------------------------------- submit
    def _fields(self) -> dict:
        county = (self._loc or {}).get("county") or "Rowan"
        fields = {
            "county": county, "first_name": self.first_edit.text(), "last_name": self.last_edit.text(),
            "community": self.community_edit.text(), "miles": self.miles_edit.text(), "landmark": self.landmark_edit.text(),
            "datestart": self.start_combo.currentText(), "dateend": self.end_combo.currentText(),
            "acres": self.acres_edit.text(), "comments": self.comments_edit.text(),
            "street": self.street_edit.text(), "town": self.town_edit.text(), "zipcode": self.zip_edit.text(),
            "email": self.email_edit.text(), "phone": self.phone_edit.text(),
        }
        for key, cb in self.material_checks.items():
            fields[key] = cb.isChecked()
        return fields

    def _submit(self) -> None:
        loc = self._loc
        if loc is None or not loc.get("in_nc"):
            self.submit_label.setText("Check a North Carolina burn address first — the permit can only be issued for a verified NC location.")
            return
        fields = self._fields()
        _data, errors = burnpermits.prepare_permit(fields, allowed_dates=self._allowed_dates)
        if not self.cert_check.isChecked():
            errors = ["Tick the certification checkbox to confirm you are responsible for the burn and will follow the rules."] + errors
        if errors:
            self.submit_label.setText("Please fix: " + " ".join(errors))
            self.submit_label.setStyleSheet("color: #F5B942; background: transparent;")
            self.result.setHtml("<div style='padding:8px;'>" + _banner("warn", "Check the form before submitting", " ".join(errors)) + "</div>")
            return
        self.submit_btn.setEnabled(False)
        self.submit_btn.setText("Submitting…")
        self.submit_label.setStyleSheet(f"color: {theme.TEXT_SOFT}; background: transparent;")
        self.submit_label.setText("Submitting your application to the N.C. Forest Service…")
        self.result.setHtml("<div style='padding:8px;'>" + _banner("info", "Submitting to the N.C. Forest Service…", "Contacting apps.ncagr.gov/burnpermits — this usually takes a few seconds.") + "</div>")
        allowed = list(self._allowed_dates) if self._allowed_dates else None
        run_async(self, lambda: burnpermits.request_permit(fields, certification=True, timeout=30, allowed_dates=allowed),
                  self._submit_done, self._submit_failed)

    def _submit_done(self, res: burnpermits.PermitResult) -> None:
        self._result = res
        self.submit_btn.setEnabled(bool(self._loc and self._loc.get("in_nc")))
        self.submit_btn.setText("Request official burn permit")
        kind = {"issued": "ok", "rejected": "bad", "review": "warn"}.get(res.status, "bad")
        title = {"issued": "PERMIT ISSUED", "rejected": "APPLICATION NOT ACCEPTED", "review": "APPLICATION SUBMITTED — REVIEW THE OFFICIAL RESPONSE"}.get(res.status, "PERMIT REQUEST FAILED")
        subtitle = res.message
        parts = ["<div style='padding:8px; color:#C3CCDC;'>", _banner(kind, title, ""),
                 f"<div style='margin-top:8px; color:#E8EDF7; font-size:10.5pt;'>{esc(subtitle[:900])}</div>"]
        if res.permit_number:
            parts.append(f"<div style='margin-top:10px; padding:10px 12px; background-color:#0E1525; border:1px solid #222D42; border-radius:8px;'>"
                         f"<span style='color:#8A96AC;'>Permit number</span><br><span style='color:#3DDC97; font-size:16pt; font-weight:800;'>{esc(res.permit_number)}</span></div>")
        if res.errors:
            parts.append("<ul style='margin-top:8px;'>" + "".join(f"<li>{esc(e)}</li>" for e in res.errors) + "</ul>")
        if res.response_text:
            parts.append(f"<div style='margin-top:10px; color:#8A96AC; font-size:8.5pt;'>Official N.C. Forest Service response ({esc(res.response_url or 'apps.ncagr.gov')})</div>"
                         f"<div style='margin-top:4px; padding:8px 10px; background-color:#0E1525; border:1px solid #222D42; color:#C3CCDC; font-size:8.8pt;'>{esc(res.response_text[:2200])}</div>")
        if res.links:
            parts.append("<div style='margin-top:8px;'>" + "<br>".join(f"<a style='color:#60A5FA;' href='{esc(u)}'>{esc(lbl[:80])}</a>" for lbl, u in res.links[:8]) + "</div>")
        parts.append("<div style='margin-top:10px; color:#5C6880; font-size:8.5pt;'>Issued by the N.C. Forest Service online burning-permit system. Keep the permit (and any email confirmation) with you while burning, follow the permit dates, and never leave a fire unattended.</div></div>")
        self.result.setHtml("".join(parts))
        if res.status == "issued":
            self.submit_label.setStyleSheet("color: #3DDC97; background: transparent;")
            self.submit_label.setText(f"Permit issued{(' — #' + res.permit_number) if res.permit_number else ''}. See the official response on the right.")
        elif res.status == "review":
            self.submit_label.setStyleSheet("color: #F5B942; background: transparent;")
            self.submit_label.setText("Application submitted — check the official response on the right.")
        else:
            self.submit_label.setStyleSheet("color: #F87171; background: transparent;")
            self.submit_label.setText("Not accepted — see the official response on the right and correct the form.")

    def _submit_failed(self, message: str) -> None:
        self.submit_btn.setEnabled(bool(self._loc and self._loc.get("in_nc")))
        self.submit_btn.setText("Request official burn permit")
        self.submit_label.setStyleSheet("color: #F87171; background: transparent;")
        self.submit_label.setText(f"Submission failed: {message}")
        self.result.setHtml("<div style='padding:8px;'>" + _banner("bad", "Submission failed", message) + "</div>")


# ===========================================================================
# Law Updates
# ===========================================================================
class UpdatesPage(ToolPage):
    page_key = "updates"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loaded = False
        self._token = 0
        self._result: Optional[dict] = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(page_header(
            "Law Updates — Guns, Driving & More",
            "Live updates on new gun laws, driving laws and more for your city, county, state and the whole U.S. "
            "News comes from Google News RSS; federal rules come from the official Federal Register.",
        ))

        ctrl = card()
        cl = QVBoxLayout(ctrl)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(8)
        r1 = QHBoxLayout()
        r1.setSpacing(8)
        r1.addWidget(_kicker("My location"))
        self.state_combo = QComboBox()
        self.state_combo.setFixedHeight(34)
        for abbr, name in lawupdates.US_STATES.items():
            self.state_combo.addItem(f"{name} ({abbr})", abbr)
        self.state_combo.setMinimumWidth(190)
        r1.addWidget(self.state_combo)
        self.county_edit = _edit_line("County — e.g. Rowan", 34)
        self.county_edit.setFixedWidth(150)
        self.county_edit.setToolTip("Your county (optional) — local news searches include it")
        r1.addWidget(self.county_edit)
        self.city_edit = _edit_line("City / town — e.g. Salisbury", 34)
        self.city_edit.setFixedWidth(170)
        self.city_edit.setToolTip("Your city or town (optional)")
        r1.addWidget(self.city_edit)
        self.save_btn = button("Save location", "ghost", "Save this location for law updates, deeds and other local features")
        self.save_btn.clicked.connect(self._save_location)
        r1.addWidget(self.save_btn)
        r1.addStretch(1)
        cl.addLayout(r1)
        r2 = QHBoxLayout()
        r2.setSpacing(8)
        r2.addWidget(_kicker("Topics"))
        self.topic_combo = QComboBox()
        self.topic_combo.setFixedHeight(34)
        self.topic_combo.addItem("All topics", "all")
        for key, title, _desc in lawupdates.TOPICS:
            self.topic_combo.addItem(title, key)
        self.topic_combo.setMinimumWidth(190)
        r2.addWidget(self.topic_combo)
        self.get_btn = button("Get updates", "primary", "Fetch fresh live law updates for this location")
        self.get_btn.setFixedHeight(38)
        self.get_btn.setMinimumWidth(130)
        self.get_btn.clicked.connect(self._load)
        r2.addWidget(self.get_btn)
        self.ai_btn = button("Ask AI to summarize", "ghostAccent", "Switch to the AI Lawyer with this live update feed attached as research")
        self.ai_btn.setEnabled(False)
        self.ai_btn.clicked.connect(self._ask_ai)
        r2.addWidget(self.ai_btn)
        self.status_label = label("Set your location and press “Get updates”.", 8.9, QFont.Weight.DemiBold, theme.TEXT_SOFT, wrap=True)
        r2.addWidget(self.status_label, 1)
        cl.addLayout(r2)
        lay.addWidget(ctrl)

        panel = card("panel")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(12, 10, 12, 10)
        self.feed = QTextBrowser()
        self.feed.setOpenExternalLinks(True)
        self.feed.setHtml(self._empty_html())
        pl.addWidget(self.feed, 1)
        lay.addWidget(panel, 1)

    def _empty_html(self) -> str:
        return ("<div style='padding:10px; color:#C3CCDC;'>"
                "<div style='font-size:13.5pt; font-weight:800; color:#E8EDF7;'>Live law updates for your area</div>"
                "<p>Choose your state, county and city, pick a topic (or all topics) and press <b>Get updates</b>.</p>"
                "<ul style='margin-left:-18px;'>"
                "<li><b style='color:#F5B942;'>Gun laws</b> — new firearm bills, carry rules, ATF/Federal Register actions and court rulings.</li>"
                "<li><b style='color:#F5B942;'>Driving & traffic laws</b> — speed limits, DMV/license/plate rules, DWI and road-safety changes.</li>"
                "<li><b style='color:#F5B942;'>More</b> — criminal justice, property/deeds & estates, consumer/employment and civil-rights rules.</li>"
                "</ul>"
                "<p style='color:#8A96AC;'>Each update shows whether it is <b>Local</b> (your city/county), <b>State</b> or <b>National</b>, the source and the date, with a link to read the full story or official document. "
                "Use “Ask AI to summarize” to have the AI Lawyer explain what changed and how it may affect you.</p>"
                "<p style='color:#5C6880; font-size:8.5pt;'>News headlines are leads, not legal advice. Confirm every change with the official statute, rule or agency before acting on it.</p>"
                "</div>")

    def activated(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        loc = lawupdates.load_location()
        idx = self.state_combo.findData(loc.get("state", "NC"))
        if idx >= 0:
            self.state_combo.setCurrentIndex(idx)
        self.county_edit.setText(loc.get("county", ""))
        self.city_edit.setText(loc.get("city", ""))
        self._load()

    def _save_location(self) -> None:
        loc = lawupdates.save_location(self.state_combo.currentData() or "NC", self.city_edit.text(), self.county_edit.text())
        self.status_label.setText(f"Saved location: {lawupdates.location_text(loc)}.")

    def _load(self) -> None:
        state = self.state_combo.currentData() or "NC"
        city = self.city_edit.text().strip()
        county = self.county_edit.text().strip()
        lawupdates.save_location(state, city, county)
        topic = self.topic_combo.currentData()
        topics = [topic] if topic and topic != "all" else None
        self._token += 1
        token = self._token
        self.get_btn.setEnabled(False)
        self.get_btn.setText("Updating…")
        self.status_label.setText(f"Fetching live law updates for {lawupdates.location_text({'state': state, 'city': city, 'county': county})}…")
        run_async(self, lambda: lawupdates.fetch_updates(state, city, county, topics=topics, timeout=14),
                  lambda res: self._done(token, res), lambda msg: self._failed(token, msg))

    def _done(self, token: int, res: dict) -> None:
        if token != self._token:
            return
        self.get_btn.setEnabled(True)
        self.get_btn.setText("Get updates")
        self._result = res
        self._render()
        total = sum(len(v) for v in (res.get("topics") or {}).values())
        err = (" · some sources failed: " + "; ".join(res["errors"][:2])) if res.get("errors") else ""
        self.status_label.setText(f"Updated {res.get('fetched_at', '')} · {total} live update(s) for {res.get('location_text', '')}{err}")
        self.ai_btn.setEnabled(total > 0)

    def _failed(self, token: int, message: str) -> None:
        if token != self._token:
            return
        self.get_btn.setEnabled(True)
        self.get_btn.setText("Get updates")
        self.status_label.setText(f"Could not fetch law updates: {message}")
        self.feed.setHtml("<div style='padding:10px;'>" + _banner("bad", "Could not fetch updates", message) + "</div>")

    def _render(self) -> None:
        res = self._result or {}
        topics = res.get("topics") or {}
        total = sum(len(v) for v in topics.values())
        parts = ["<div style='padding:10px; font-family:Segoe UI;'>"]
        parts.append(f"<div style='font-size:15pt; font-weight:800; color:#E8EDF7;'>Law updates for {esc(res.get('location_text', ''))}</div>")
        parts.append(f"<div style='color:#8A96AC; margin-top:2px;'>Updated {esc(res.get('fetched_at', ''))} · {total} item(s) · Google News RSS + Federal Register (live)</div>")
        if res.get("errors"):
            parts.append(f"<div style='color:#F5B942; margin-top:4px;'>Some sources did not answer: {esc('; '.join(res['errors'][:3]))}</div>")
        if not total:
            parts.append("<p style='color:#C3CCDC; margin-top:12px;'>No recent law-update items matched. Try clearing the county/city (for statewide/national updates) or choosing “All topics”.</p>")
        scope_colors = {"local": ("#F5B942", "LOCAL"), "state": ("#60A5FA", "STATE"), "national": ("#3DDC97", "NATIONAL")}
        for key, title, desc in lawupdates.TOPICS:
            items = topics.get(key) or []
            if not items:
                continue
            parts.append(f"<div style='margin-top:18px; padding-top:10px; border-top:1px solid #222D42;'>"
                         f"<span style='font-size:12.5pt; font-weight:800; color:#E8EDF7;'>{esc(title)}</span>"
                         f" <span style='color:#8A96AC; font-size:9pt;'>· {esc(desc)}</span></div>")
            for it in items:
                fg, tag = scope_colors.get(it.get("scope"), ("#8A96AC", "NEWS"))
                kind_color = "#F5B942" if it.get("kind") != "News" else "#8A96AC"
                meta = f"<span style='color:{fg}; font-weight:700;'>[{tag}]</span> <span style='color:{kind_color};'>{esc(it.get('kind') or 'News')}</span>"
                if it.get("date"):
                    meta += f" · {esc(it['date'])}"
                if it.get("source"):
                    meta += f" · {esc(it['source'])}"
                parts.append(
                    f"<div style='margin-top:10px; padding:9px 11px; background-color:#0E1525; border:1px solid #222D42;'>"
                    f"<a href='{esc(it.get('link', ''))}' style='color:#E8EDF7; font-weight:700; font-size:10.5pt; text-decoration:none;'>{esc(it.get('title', ''))}</a>"
                    f"<div style='color:#8A96AC; font-size:8.6pt; margin-top:3px;'>{meta}</div>"
                    + (f"<div style='color:#C3CCDC; font-size:9pt; margin-top:4px;'>{esc(it.get('summary') or '')}</div>" if (it.get("summary") and not str(it.get("summary")).lower().startswith(str(it.get("title") or "")[:30].lower())) else "")
                    + "</div>")
        parts.append("<div style='margin-top:18px; padding-top:10px; border-top:1px solid #222D42;'><b style='color:#E8EDF7;'>Official sources to verify</b><br>")
        links = lawupdates.official_links(res.get("location", {}).get("state", "NC"))
        parts.append("<div style='margin-top:6px; line-height:180%;'>" + " &nbsp;·&nbsp; ".join(
            f"<a style='color:#60A5FA;' href='{esc(u)}'>{esc(t)}</a>" for t, u in links) + "</div></div>")
        parts.append(f"<div style='margin-top:10px; color:#5C6880; font-size:8.5pt;'>{esc(BROWSER_HINT)} News headlines are leads, not legal advice.</div>")
        parts.append("</div>")
        self.feed.setHtml("".join(parts))
        self.feed.verticalScrollBar().setValue(0)

    def _ask_ai(self) -> None:
        if self._result and any(self._result.get("topics", {}).values()):
            self.ai_requested.emit("Law updates — " + self._result.get("location_text", ""), lawupdates.updates_context_text(self._result))
