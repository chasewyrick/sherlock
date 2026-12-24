"""Main window of Sherlock Desktop."""
from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, QSize, QThread, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication, QIcon, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import exports, history, lookups, preview, resources, theme
from .engine import (
    ExclusionsWorker,
    SearchWorker,
    SiteRow,
    UpdateSitesWorker,
    filter_nsfw,
    load_site_data,
    normalize_username,
    popular_subset,
)
from .widgets import (
    ROW_ROLE,
    ResultModel,
    ResultProxy,
    ResultTableView,
    SitePickerDialog,
    StatCard,
)

FILTERS = [("all", "All"), ("claimed", "Claimed"), ("available", "Available"), ("issues", "Issues")]
OPEN_ALL_LIMIT = 12

# Workers that were still blocked in an HTTP request when the window closed.
# They are detached from the window and kept alive here until the process exits
# (app.py calls os._exit once the Qt event loop returns), so Qt never destroys a
# running QThread.
_LINGERING_WORKERS: list[SearchWorker] = []


def fmt_elapsed(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60}:{seconds % 60:02d}"


def _opt_label(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("muted")
    lab.setFont(theme.font(9, QFont.Weight.DemiBold))
    return lab


class PreviewWorker(QThread):
    """Fetches a live page preview (+ preview image bytes) off the GUI thread."""

    loaded = Signal(object)

    def __init__(self, url: str, timeout: float = 10, proxy: str | None = None, parent=None):
        super().__init__(parent)
        self.url = url
        self.timeout = timeout
        self.proxy = proxy

    def run(self) -> None:  # worker thread
        page = preview.fetch_preview(self.url, timeout=self.timeout, proxy=self.proxy)
        image = None
        if page.image_url and not page.error:
            image = preview.fetch_image(page.image_url, timeout=min(self.timeout, 8), proxy=self.proxy)
        self.loaded.emit({"preview": page, "image": image})


class MainWindow(QMainWindow):
    SCOPE_ALL, SCOPE_POPULAR, SCOPE_CUSTOM = 0, 1, 2

    def __init__(self, site_data: dict[str, dict] | None = None):
        super().__init__()
        self.setWindowTitle("Sherlock — OSINT Lookup, Public Records, Property, IMEI, Laws & Live Scanner")
        icon_path = resources.asset("sherlock.ico")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.setMinimumSize(1120, 760)
        self.resize(1300, 900)

        self.site_data: dict[str, dict] = site_data if site_data is not None else load_site_data()
        self.exclusions: set[str] = set()
        self.custom_sites: set[str] | None = None
        self._last_scope = self.SCOPE_ALL
        self.worker: SearchWorker | None = None
        self.update_worker: UpdateSitesWorker | None = None
        self.excl_worker: ExclusionsWorker | None = None
        self.current_username = ""
        self.current_mode = "username"
        self.current_rows: list[SiteRow] = []
        self.scope_count = 0
        self.last_summary: dict | None = None
        self.started_at = 0.0
        self.history = history.load_history()
        self._flash_seq = 0
        self._persistent_footer = ""
        self._chrome_done = False
        self.preview_worker: PreviewWorker | None = None
        self._preview_cache: dict[str, dict] = {}
        self._preview_token = 0

        self._build_ui()
        self.tick_timer = QTimer(self)
        self.tick_timer.setInterval(100)
        self.tick_timer.timeout.connect(self._on_tick)

        self._refresh_site_count()
        self._refresh_recent_empty()
        self._set_running(False)
        self._update_actions()
        self._start_exclusions_fetch()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        root_lay = QVBoxLayout(root)
        root_lay.setContentsMargins(30, 12, 30, 12)
        root_lay.setSpacing(8)

        # App-wide navigation bar: Lookup + tool pages + the AI Lawyer shortcut (always visible)
        self.nav_bar = QHBoxLayout()
        self.nav_bar.setSpacing(3)
        root_lay.addLayout(self.nav_bar)

        self.lookup_page = QWidget()
        outer = QVBoxLayout(self.lookup_page)
        outer.setContentsMargins(0, 4, 0, 0)
        outer.setSpacing(14)

        # ---- header --------------------------------------------------------
        header = QHBoxLayout()
        header.setSpacing(12)
        logo = QLabel()
        logo_pix = QPixmap(str(resources.asset("sherlock.png")))
        if not logo_pix.isNull():
            logo.setPixmap(logo_pix.scaled(46, 46, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        header.addWidget(logo)

        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        wordmark = QLabel("SHERLOCK")
        wordmark.setObjectName("wordmark")
        wordmark.setFont(theme.spaced_font(17, QFont.Weight.Black, 3.4))
        tagline = QLabel("OSINT lookups, public records, property, devices, laws & live radio")
        tagline.setObjectName("tagline")
        tagline.setFont(theme.font(9))
        title_col.addWidget(wordmark)
        title_col.addWidget(tagline)
        header.addLayout(title_col)
        header.addStretch(1)

        self.chip = QFrame()
        self.chip.setObjectName("chip")
        self.chip.setToolTip("Active site list. Use “Update sites” to pull the newest manifest from GitHub.")
        chip_lay = QHBoxLayout(self.chip)
        chip_lay.setContentsMargins(12, 6, 14, 6)
        chip_lay.setSpacing(6)
        dot = QLabel("●")
        dot.setObjectName("chipDot")
        dot.setFont(theme.font(8))
        self.chip_label = QLabel("")
        self.chip_label.setObjectName("chipText")
        self.chip_label.setFont(theme.font(9.5, QFont.Weight.DemiBold))
        chip_lay.addWidget(dot)
        chip_lay.addWidget(self.chip_label)
        header.addWidget(self.chip)

        self.update_btn = QPushButton("↻  Update sites")
        self.update_btn.setObjectName("ghost")
        self.update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_btn.setToolTip("Download the newest site manifest from the Sherlock project on GitHub")
        self.update_btn.clicked.connect(self._update_sites)
        header.addWidget(self.update_btn)
        outer.addLayout(header)

        # ---- search card ---------------------------------------------------
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 16, 16, 14)
        cl.setSpacing(12)

        row1 = QHBoxLayout()
        row1.setSpacing(12)
        self.username_edit = QLineEdit()
        self.username_edit.setObjectName("username")
        self.username_edit.setPlaceholderText("Enter a username, email, phone, address, or IP address…")
        self.username_edit.setFixedHeight(52)
        self.username_edit.setClearButtonEnabled(True)
        self.username_edit.setToolTip("Username, email, phone number, address or IP address — press Enter to look up (Ctrl+K)")
        self.username_edit.returnPressed.connect(self._on_return_pressed)
        self.username_edit.textChanged.connect(self._on_username_edited)
        row1.addWidget(self.username_edit, 1)

        self.hunt_btn = QPushButton("Hunt")
        self.hunt_btn.setObjectName("primary")
        self.hunt_btn.setFixedHeight(52)
        self.hunt_btn.setMinimumWidth(168)
        self.hunt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hunt_btn.setToolTip("Start the hunt or lookup (Enter)")
        self.hunt_btn.clicked.connect(self._start_hunt)
        row1.addWidget(self.hunt_btn)
        cl.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(9)
        row2.addWidget(_opt_label("Look up"))
        self.type_combo = QComboBox()
        self.type_combo.addItems(lookups.TYPE_CHOICES)
        self.type_combo.setFixedHeight(34)
        self.type_combo.setMinimumWidth(112)
        self.type_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.type_combo.setToolTip("What to look up. Auto detects emails, phone numbers, addresses and IP addresses; pick a type to force it.")
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        row2.addWidget(self.type_combo)
        row2.addSpacing(8)
        row2.addWidget(_opt_label("Sites"))
        self.scope_combo = QComboBox()
        self.scope_combo.addItems(["All sites", "Popular sites", "Custom sites…"])
        self.scope_combo.setFixedHeight(34)
        self.scope_combo.setMinimumWidth(156)
        self.scope_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        self.scope_combo.setToolTip("All sites, a curated list of popular ones, or your own selection")
        self.scope_combo.activated.connect(self._on_scope_activated)
        row2.addWidget(self.scope_combo)
        row2.addSpacing(8)
        row2.addWidget(_opt_label("Timeout"))
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(5, 180)
        self.timeout_spin.setValue(30)
        self.timeout_spin.setSuffix(" s")
        self.timeout_spin.setFixedHeight(34)
        self.timeout_spin.setFixedWidth(82)
        self.timeout_spin.setToolTip("Seconds to wait for each site before giving up (5–180)")
        row2.addWidget(self.timeout_spin)
        row2.addSpacing(8)
        row2.addWidget(_opt_label("Proxy"))
        self.proxy_edit = QLineEdit()
        self.proxy_edit.setPlaceholderText("optional — e.g. socks5://127.0.0.1:1080")
        self.proxy_edit.setFixedHeight(34)
        self.proxy_edit.setClearButtonEnabled(True)
        self.proxy_edit.setToolTip("Route requests through an HTTP/SOCKS proxy")
        row2.addWidget(self.proxy_edit, 1)
        row2.addSpacing(8)
        self.nsfw_check = QCheckBox("Include NSFW sites")
        self.nsfw_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.nsfw_check.setToolTip("Also check adult sites (excluded by default)")
        self.nsfw_check.toggled.connect(self._refresh_site_count)
        row2.addWidget(self.nsfw_check)
        cl.addLayout(row2)
        outer.addWidget(card)

        # ---- progress row --------------------------------------------------
        self.progress_widget = QWidget()
        pl = QHBoxLayout(self.progress_widget)
        pl.setContentsMargins(4, 0, 4, 0)
        pl.setSpacing(12)
        self.activity_label = QLabel("Ready")
        self.activity_label.setFont(theme.font(9.5, QFont.Weight.DemiBold))
        self.activity_label.setStyleSheet(f"color: {theme.TEXT_SOFT};")
        self.activity_label.setMinimumWidth(260)
        pl.addWidget(self.activity_label)
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        pl.addWidget(self.progress_bar, 1)
        self.elapsed_label = QLabel("0:00")
        self.elapsed_label.setObjectName("muted")
        self.elapsed_label.setFont(theme.font(9.5, QFont.Weight.DemiBold))
        self.elapsed_label.setMinimumWidth(42)
        self.elapsed_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        pl.addWidget(self.elapsed_label)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setObjectName("danger")
        self.cancel_btn.setFixedHeight(32)
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setToolTip("Stop the current hunt and keep the results collected so far")
        self.cancel_btn.clicked.connect(self._cancel_hunt)
        pl.addWidget(self.cancel_btn)
        self.progress_widget.hide()
        outer.addWidget(self.progress_widget)

        # ---- stats ---------------------------------------------------------
        stats = QHBoxLayout()
        stats.setSpacing(12)
        self.stats_claimed = StatCard("Claimed", theme.STATUS["claimed"][1])
        self.stats_available = StatCard("Available", theme.STATUS["available"][1])
        self.stats_issues = StatCard("Unknown / blocked", theme.STATUS["unknown"][1])
        self.stats_checked = StatCard("Sites checked", theme.TEXT)
        for card_widget in (self.stats_claimed, self.stats_available, self.stats_issues, self.stats_checked):
            stats.addWidget(card_widget, 1)
        outer.addLayout(stats)

        # ---- results card --------------------------------------------------
        self.results_card = QFrame()
        self.results_card.setObjectName("card")
        rl = QVBoxLayout(self.results_card)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)

        top = QWidget()
        tl = QHBoxLayout(top)
        tl.setContentsMargins(16, 12, 16, 10)
        tl.setSpacing(8)
        self.filter_buttons: dict[str, QPushButton] = {}
        for key, label in FILTERS:
            btn = QPushButton(label)
            btn.setObjectName("filter")
            btn.setCheckable(True)
            btn.setAutoExclusive(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(f"Show {label.lower()} results")
            btn.clicked.connect(lambda checked=False, k=key: self._on_filter(k))
            self.filter_buttons[key] = btn
            tl.addWidget(btn)
        tl.addStretch(1)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("search")
        self.search_edit.setPlaceholderText("Filter results…")
        self.search_edit.setToolTip("Filter results by site, source or details (Ctrl+F)")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(210)
        self.search_edit.setFixedHeight(32)
        self.search_edit.textChanged.connect(self._on_search_changed)
        tl.addWidget(self.search_edit)

        self.history_btn = QPushButton("Recent  ▾")
        self.history_btn.setObjectName("ghost")
        self.history_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.history_btn.setToolTip("Re-run one of your recent hunts")
        self.history_btn.clicked.connect(self._show_history_menu)
        tl.addWidget(self.history_btn)

        self.open_all_btn = QPushButton("Open all found")
        self.open_all_btn.setObjectName("ghostAccent")
        self.open_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_all_btn.setToolTip("Open the claimed profiles in your default browser")
        self.open_all_btn.clicked.connect(self._open_all_found)
        tl.addWidget(self.open_all_btn)
        rl.addWidget(top)

        self.results_stack = QStackedWidget()

        # empty state
        empty = QWidget()
        el = QVBoxLayout(empty)
        el.setContentsMargins(24, 10, 24, 28)
        el.setSpacing(8)
        el.addStretch(1)
        hero = QLabel()
        hero_pix = QPixmap(str(resources.asset("sherlock_256.png")))
        if not hero_pix.isNull():
            hero.setPixmap(hero_pix.scaled(132, 132, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            hero.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            el.addWidget(hero)
        self.empty_title = QLabel("No hunts yet")
        self.empty_title.setFont(theme.font(16, QFont.Weight.Bold))
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        el.addWidget(self.empty_title)
        self.empty_sub = QLabel("")
        self.empty_sub.setObjectName("muted")
        self.empty_sub.setFont(theme.font(9.5))
        self.empty_sub.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.empty_sub.setWordWrap(True)
        el.addWidget(self.empty_sub)
        self.recent_container = QWidget()
        self.recent_layout = QGridLayout(self.recent_container)
        self.recent_layout.setContentsMargins(0, 14, 0, 0)
        self.recent_layout.setHorizontalSpacing(8)
        self.recent_layout.setVerticalSpacing(8)
        self.recent_container.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        wrapper = QHBoxLayout()
        wrapper.addStretch(1)
        wrapper.addWidget(self.recent_container)
        wrapper.addStretch(1)
        el.addLayout(wrapper)
        el.addStretch(1)
        self.empty_page = empty
        self.results_stack.addWidget(empty)

        # table page
        self.model = ResultModel(self)
        self.proxy = ResultProxy(self)
        self.proxy.setSourceModel(self.model)
        self.table = ResultTableView()
        self.table.setModel(self.proxy)
        self.table.sortByColumn(1, Qt.SortOrder.AscendingOrder)
        self.table.linkClicked.connect(self._open_row)
        self.table.rowActivated.connect(self._open_row)
        self.table.selectionModel().currentRowChanged.connect(self._refresh_details)
        self.model.rowsInserted.connect(lambda *_: self._refresh_no_match())
        self.model.modelReset.connect(self._refresh_no_match)
        self.proxy.rowsInserted.connect(lambda *_: self._refresh_no_match())
        self.proxy.rowsRemoved.connect(lambda *_: self._refresh_no_match())
        self.proxy.layoutChanged.connect(self._refresh_no_match)
        self.results_stack.addWidget(self.table)
        rl.addWidget(self.results_stack, 1)

        # detail strip: full context + link of the highlighted row, plus live page preview
        self.details_bar = QFrame()
        self.details_bar.setObjectName("detailsBar")
        dl = QHBoxLayout(self.details_bar)
        dl.setContentsMargins(16, 9, 16, 10)
        dl.setSpacing(12)
        self.preview_thumb = QLabel()
        self.preview_thumb.setFixedSize(64, 64)
        self.preview_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_thumb.setStyleSheet(f"background-color: {theme.SURFACE_2}; border: 1px solid {theme.BORDER}; border-radius: 8px;")
        self.preview_thumb.hide()
        dl.addWidget(self.preview_thumb, 0, Qt.AlignmentFlag.AlignTop)
        detail_col = QVBoxLayout()
        detail_col.setSpacing(3)
        self.detail_title = QLabel("Details")
        self.detail_title.setObjectName("detailTitle")
        self.detail_title.setFont(theme.font(9.5, QFont.Weight.Bold))
        self.detail_title.setWordWrap(True)
        self.details_label = QLabel("Select a result row to see its full details here.")
        self.details_label.setObjectName("detailText")
        self.details_label.setFont(theme.font(9))
        self.details_label.setWordWrap(True)
        self.details_label.setTextFormat(Qt.TextFormat.PlainText)
        self.details_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.preview_label = QLabel("")
        self.preview_label.setObjectName("detailText")
        self.preview_label.setFont(theme.font(9))
        self.preview_label.setWordWrap(True)
        self.preview_label.setTextFormat(Qt.TextFormat.PlainText)
        self.preview_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.preview_label.hide()
        detail_col.addWidget(self.detail_title)
        detail_col.addWidget(self.details_label)
        detail_col.addWidget(self.preview_label)
        dl.addLayout(detail_col, 1)
        self.preview_btn = QPushButton("Live preview")
        self.preview_btn.setObjectName("ghostAccent")
        self.preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview_btn.setToolTip("Fetch the page title, description and image live")
        self.preview_btn.clicked.connect(self._start_preview)
        dl.addWidget(self.preview_btn, 0, Qt.AlignmentFlag.AlignTop)
        self.details_bar.hide()
        rl.addWidget(self.details_bar)
        outer.addWidget(self.results_card, 1)

        # ---- footer --------------------------------------------------------
        footer = QHBoxLayout()
        footer.setSpacing(4)
        self.footer_label = QLabel("Ready")
        self.footer_label.setObjectName("faint")
        self.footer_label.setFont(theme.font(9))
        self.footer_label.setMinimumWidth(80)
        self.footer_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        footer.addWidget(self.footer_label, 1)

        self.copy_btn = QPushButton("Copy links")
        self.copy_btn.setObjectName("ghost")
        self.copy_btn.setToolTip("Copy the claimed profile URLs to the clipboard")
        self.copy_btn.clicked.connect(self._copy_links)
        self.csv_btn = QPushButton("Export CSV")
        self.csv_btn.setObjectName("ghost")
        self.csv_btn.setToolTip("Save every result as a spreadsheet-friendly CSV file")
        self.csv_btn.clicked.connect(self._export_csv)
        self.json_btn = QPushButton("Export JSON")
        self.json_btn.setObjectName("ghost")
        self.json_btn.setToolTip("Save every result as a JSON file")
        self.json_btn.clicked.connect(self._export_json)
        self.html_btn = QPushButton("HTML report")
        self.html_btn.setObjectName("ghostAccent")
        self.html_btn.setToolTip("Save a polished, shareable HTML report")
        self.html_btn.clicked.connect(self._export_html)
        for b in (self.copy_btn, self.csv_btn, self.json_btn, self.html_btn):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            footer.addWidget(b)
        outer.addLayout(footer)

        self.filter_buttons["all"].setChecked(True)

        # keyboard shortcuts (Ctrl+K / Ctrl+F / Ctrl+1..4 / Esc)
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self._focus_search_box)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self._focus_search_box)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_filter_box)
        for number, key in enumerate(("all", "claimed", "available", "issues"), start=1):
            QShortcut(QKeySequence(f"Ctrl+{number}"), self, activated=lambda k=key: self._on_filter(k) if self.worker is None else None)
        QShortcut(QKeySequence("Escape"), self, activated=self._on_escape)

        self.pages = QStackedWidget()
        self.pages.addWidget(self.lookup_page)
        root_lay.addWidget(self.pages, 1)
        self._current_page = "lookup"
        self.tool_pages = {}
        self._build_navigation()
        self._build_tool_pages()

    # ---------------------------------------------------- pages / navigation
    def _build_navigation(self) -> None:
        self.nav_buttons: dict[str, QPushButton] = {}
        entries = [
            ("lookup", "🔎 Lookup"),
            ("offenders", "Offenders"),
            ("courts", "Courts"),
            ("property", "Property"),
            ("deeds", "Deeds"),
            ("burn", "Burn Permits"),
            ("updates", "Law Updates"),
            ("imei", "IMEI"),
            ("legal", "Laws & AI"),
            ("radio", "Radio Scanner"),
        ]
        for key, text in entries:
            b = QPushButton(text)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setAutoExclusive(False)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(f"Open {text.replace('🔎  ', '')}")
            b.clicked.connect(lambda checked=False, k=key: self._select_page(k))
            self.nav_buttons[key] = b
            self.nav_bar.addWidget(b)
        self.nav_bar.addStretch(1)
        self.ai_btn = QPushButton("  AI Lawyer")
        self.ai_btn.setObjectName("aiPill")
        self.ai_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.ai_btn.setToolTip("Ask the AI Lawyer a legal question — legal information assistant available on every page")
        icon_path = resources.asset("lawyer.png")
        if icon_path.exists():
            self.ai_btn.setIcon(QIcon(str(icon_path)))
            self.ai_btn.setIconSize(QSize(28, 28))
        self.ai_btn.clicked.connect(self._open_ai_lawyer)
        self.nav_bar.addWidget(self.ai_btn)
        self.nav_buttons["lookup"].setChecked(True)

    def _build_tool_pages(self) -> None:
        from .tools_ai_radio import create_tool_pages
        self.tool_pages = create_tool_pages()
        for key, page in self.tool_pages.items():
            self.pages.addWidget(page)
            try:
                page.ai_requested.connect(self._open_ai_with_research)
            except (AttributeError, TypeError):
                pass

    def _select_page(self, key: str) -> None:
        if key != "lookup" and key not in self.tool_pages:
            key = "lookup"
        for k, b in self.nav_buttons.items():
            b.setChecked(k == key)
        page = self.lookup_page if key == "lookup" else self.tool_pages[key]
        self._current_page = key
        self.pages.setCurrentWidget(page)
        titles = {
            "lookup": "OSINT Lookup, Public Records, Property, IMEI, Laws & Live Scanner",
            "offenders": "Offenders & Criminal Records",
            "courts": "Court Cases — Case Number & Name Search",
            "property": "Property & Utilities",
            "deeds": "Register of Deeds — Living Wills & Documents",
            "burn": "Burn Permits — N.C. Forest Service",
            "updates": "Law Updates — Guns, Driving & More",
            "imei": "IMEI & Device Lookup",
            "legal": "Laws & AI Lawyer",
            "radio": "Live Scanner — Police, Fire & EMS",
        }
        self.setWindowTitle("Sherlock — " + titles.get(key, "Tools"))
        if key != "lookup":
            try:
                page.activated()
            except Exception:
                pass

    def _open_ai_lawyer(self) -> None:
        self._select_page("legal")
        page = self.tool_pages.get("legal")
        if page is not None and hasattr(page, "show_ai_tab"):
            page.show_ai_tab()

    def _open_ai_with_research(self, label_text: str, context: str) -> None:
        """Open the AI Lawyer tab with live research results attached as context."""
        self._select_page("legal")
        page = self.tool_pages.get("legal")
        if page is not None and hasattr(page, "attach_research"):
            page.attach_research(label_text, context, switch=True)

    # ------------------------------------------------------- window chrome
    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._chrome_done:
            self._chrome_done = True
            self._apply_window_chrome()

    def _apply_window_chrome(self) -> None:
        """Use a dark Windows 11 title bar that matches the app background."""
        if os.name != "nt":
            return
        try:
            import ctypes

            hwnd = int(self.winId())
            dwmapi = ctypes.windll.dwmapi
            set_attr = dwmapi.DwmSetWindowAttribute
            set_attr.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
            set_attr.restype = ctypes.c_long

            on = ctypes.c_int(1)
            for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (Win11 22H2+ / older Win10)
                if set_attr(hwnd, attr, ctypes.byref(on), ctypes.sizeof(on)) == 0:
                    break
            caption = ctypes.c_uint(0x00170F0B)  # COLORREF 0x00BBGGRR for #0B0F17
            set_attr(hwnd, 35, ctypes.byref(caption), ctypes.sizeof(caption))
            text_color = ctypes.c_uint(0x00F7EDE8)  # #E8EDF7
            set_attr(hwnd, 36, ctypes.byref(text_color), ctypes.sizeof(text_color))
        except Exception:
            pass

    # ------------------------------------------------------ sites / scope
    def _refresh_site_count(self, *_args) -> None:
        active = filter_nsfw(self.site_data, self.nsfw_check.isChecked())
        self.chip_label.setText(f"{len(active)} sites")
        self.chip.setToolTip(
            f"{len(active)} sites active ({len(self.site_data)} total). "
            "Use “Update sites” to pull the newest manifest from GitHub."
        )

    def _active_site_data(self) -> dict[str, dict]:
        data = filter_nsfw(self.site_data, self.nsfw_check.isChecked())
        scope = self.scope_combo.currentIndex()
        if scope == self.SCOPE_POPULAR:
            return popular_subset(data)
        if scope == self.SCOPE_CUSTOM:
            if not self.custom_sites:
                return {}
            return {name: info for name, info in data.items() if name in self.custom_sites}
        return data

    def _on_scope_activated(self, index: int) -> None:
        if self.worker is not None:
            self.scope_combo.setCurrentIndex(self._last_scope)
            return
        if index == self.SCOPE_CUSTOM:
            dlg = SitePickerDialog(self.site_data, self.custom_sites, self.nsfw_check.isChecked(), self)
            if dlg.exec() == QDialog.DialogCode.Accepted:
                chosen = dlg.selected()
                if chosen:
                    self.custom_sites = chosen
                    self._set_custom_scope_text(f"Custom sites ({len(chosen)})…")
                    self._last_scope = self.SCOPE_CUSTOM
                    self._flash(f"Custom site selection: {len(self._active_site_data())} sites will be checked.", timeout_ms=3500)
                    return
                self.scope_combo.setCurrentIndex(self._last_scope)
                self._flash("No sites selected — keeping the previous scope.", error=True, timeout_ms=3000)
                return
            self.scope_combo.setCurrentIndex(self._last_scope)
            return
        self._last_scope = index
        if index == self.SCOPE_POPULAR:
            self._flash(f"Scope set to popular sites — {len(self._active_site_data())} sites will be checked.", timeout_ms=3000)
        else:
            self._flash(f"Scope set to all sites — {len(self._active_site_data())} sites will be checked.", timeout_ms=3000)

    def _set_custom_scope_text(self, text: str) -> None:
        """Set the Custom scope label and grow the combo so the text is never clipped."""
        self.scope_combo.setItemText(self.SCOPE_CUSTOM, text)
        needed = self.scope_combo.fontMetrics().horizontalAdvance(text) + 58
        self.scope_combo.setMinimumWidth(max(156, needed))

    def _start_exclusions_fetch(self) -> None:
        if os.environ.get("SHERLOCK_OFFLINE") == "1":
            return
        self.excl_worker = ExclusionsWorker(self)
        self.excl_worker.loaded.connect(self._on_exclusions_loaded)
        self.excl_worker.start()

    def _on_exclusions_loaded(self, names: set) -> None:
        if self.excl_worker is not None:
            self.excl_worker.wait(200)
            self.excl_worker.deleteLater()
            self.excl_worker = None
        removed = 0
        for name in names:
            if name in self.site_data:
                self.site_data.pop(name, None)
                removed += 1
        self.exclusions = set(names)
        if removed:
            self._refresh_site_count()

    # ---------------------------------------------------------- hunt flow
    def _on_username_edited(self, _text: str) -> None:
        self._refresh_mode_controls()
        if self.worker is None:
            self._flash_seq += 1
            self.footer_label.setStyleSheet("")
            self.footer_label.setText(self._persistent_footer or "Ready")

    # ---------------------------------------------------- target type / mode
    def _mode_is_username(self) -> bool:
        return lookups.resolve_mode(self.username_edit.text(), self.type_combo.currentIndex()) == "username"

    def _on_type_changed(self, _index: int = 0) -> None:
        self._refresh_mode_controls()
        self._apply_placeholder()

    def _apply_placeholder(self) -> None:
        idx = self.type_combo.currentIndex()
        placeholders = {
            0: "Enter a username, email, phone, address, or IP address…",
            1: "Enter a username to hunt…",
            2: "Enter an email address to look up (name@example.com)…",
            3: "Enter a phone number (e.g. +1 415 555 2671)…",
            4: "Enter a street address, city, or “lat, lon” coordinates…",
            5: "Enter an IPv4 or IPv6 address (e.g. 8.8.8.8)…",
        }
        self.username_edit.setPlaceholderText(placeholders.get(idx, placeholders[0]))

    def _refresh_mode_controls(self) -> None:
        """Site-only controls apply to username hunts; lookups use live checks instead."""
        idle = self.worker is None
        is_user = self._mode_is_username()
        self.scope_combo.setEnabled(idle and is_user)
        self.nsfw_check.setEnabled(idle and is_user)
        self.scope_combo.setToolTip(
            "All sites, a curated list of popular ones, or your own selection"
            if is_user else "Site scope applies to username hunts only — this target uses live lookups"
        )
        self.nsfw_check.setToolTip(
            "Also check adult sites (excluded by default)"
            if is_user else "NSFW filter applies to username hunts only"
        )

    def _focus_search_box(self) -> None:
        self.username_edit.setFocus()
        self.username_edit.selectAll()

    def _focus_filter_box(self) -> None:
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _on_escape(self) -> None:
        if self.worker is not None:
            self._cancel_hunt()
        elif self.search_edit.hasFocus() and self.search_edit.text():
            self.search_edit.clear()
        elif self.username_edit.hasFocus() and self.username_edit.text():
            self.username_edit.clear()
        else:
            self.search_edit.clear()
            self._on_filter("all")

    def _on_return_pressed(self) -> None:
        if self.worker is None:
            self._start_hunt()

    def _start_hunt(self, username: str | None = None, mode_hint: str | None = None) -> None:
        if self.worker is not None:
            return
        if mode_hint in lookups.MODES:
            idx = lookups.TYPE_TO_MODE.index(mode_hint)
            self.type_combo.blockSignals(True)
            self.type_combo.setCurrentIndex(idx)
            self.type_combo.blockSignals(False)
            self._apply_placeholder()
        raw = self.username_edit.text() if username is None else username
        mode = lookups.resolve_mode(raw, self.type_combo.currentIndex())

        sites: dict[str, dict] | None = None
        if mode == "username":
            target, err = normalize_username(raw)
            if err:
                self._flash(err, error=True, timeout_ms=2800)
                self.username_edit.setFocus()
                self.username_edit.selectAll()
                return
            sites = self._active_site_data()
            if not sites:
                QMessageBox.information(
                    self, "No sites selected",
                    "There are no sites in the current scope. Pick another scope or update the site list.",
                )
                return
            planned = len(sites)
        else:
            target, err = lookups.validate_target(mode, raw)
            if err:
                self._flash(err, error=True, timeout_ms=3200)
                self.username_edit.setFocus()
                self.username_edit.selectAll()
                return
            planned = lookups.check_count(mode)

        self.username_edit.setText(target)
        self.current_username = target
        self.current_mode = mode
        self.current_rows = []
        self.last_summary = None
        self.scope_count = planned
        self.model.clear()
        self._set_mode_labels(mode)
        self.stats_claimed.set_value(0)
        self.stats_available.set_value(0)
        self.stats_issues.set_value(0)
        self.stats_checked.set_value(f'0<span style="font-size:10pt;color:{theme.FAINT};"> / {planned}</span>')
        if self.search_edit.text():
            self.search_edit.blockSignals(True)
            self.search_edit.clear()
            self.search_edit.blockSignals(False)
            self.proxy.set_search("")
        self._on_filter("all")
        self._refresh_mode_controls()

        self.results_stack.setCurrentIndex(1)
        self.progress_widget.show()
        self.progress_bar.setRange(0, planned)
        self.progress_bar.setValue(0)
        start_activity = self._running_text(planned)
        self.activity_label.setText(start_activity)
        self.elapsed_label.setText("0:00")
        self.started_at = time.monotonic()
        self._persistent_footer = ""

        if mode == "username":
            worker = SearchWorker(
                target, sites, timeout=int(self.timeout_spin.value()),
                proxy=self.proxy_edit.text().strip() or None, parent=self,
            )
        else:
            worker = SearchWorker(
                target, None, timeout=int(self.timeout_spin.value()),
                proxy=self.proxy_edit.text().strip() or None, parent=self, mode=mode,
            )
        worker.site_done.connect(self._on_site_done)
        worker.hunt_done.connect(self._on_hunt_done)
        worker.hunt_failed.connect(self._on_hunt_failed)
        worker.hunt_cancelled.connect(self._on_hunt_cancelled)
        worker.finished.connect(worker.deleteLater)
        self.worker = worker
        self._set_running(True)
        self._flash(start_activity, timeout_ms=0)
        self.tick_timer.start()
        worker.start()
        self._update_actions()
        self._refresh_details()

    def _running_text(self, total: int) -> str:
        if self.current_mode == "username":
            return f"Hunting \u2018{self.current_username}\u2019 across {total} sites\u2026"
        label = "IP" if self.current_mode == "ip" else lookups.mode_label(self.current_mode)
        return f"Looking up {label} \u2018{self.current_username}\u2019 \u2014 {total} live checks\u2026"

    def _set_mode_labels(self, mode: str) -> None:
        if mode == "username":
            captions = ("Claimed", "Available", "Unknown / blocked", "Sites checked")
            filters = ("All", "Claimed", "Available", "Issues")
        else:
            captions = ("Found", "Not found", "Warnings", "Checks run")
            filters = ("All", "Found", "Not found", "Issues")
        for card, cap in zip((self.stats_claimed, self.stats_available, self.stats_issues, self.stats_checked), captions):
            card.set_caption(cap)
        for (key, _old), text in zip(FILTERS, filters):
            self.filter_buttons[key].setText(text)
        self.open_all_btn.setText("Open all found" if mode == "username" else "Open all links")

    def _set_running(self, running: bool) -> None:
        self.hunt_btn.setEnabled(not running)
        if running:
            self.hunt_btn.setText("Looking up…" if self.current_mode != "username" else "Hunting…")
        else:
            self.hunt_btn.setText("Hunt")
        self.username_edit.setEnabled(not running)
        self.type_combo.setEnabled(not running)
        idle = not running
        is_user = self._mode_is_username()
        self.scope_combo.setEnabled(idle and is_user)
        self.timeout_spin.setEnabled(not running)
        self.proxy_edit.setEnabled(not running)
        self.nsfw_check.setEnabled(idle and is_user)
        self.update_btn.setEnabled(not running)
        self.cancel_btn.setEnabled(running)
        self.cancel_btn.setText("Cancel")
        self.cancel_btn.setVisible(running)
        self.history_btn.setEnabled(not running)
        if running:
            self.progress_widget.show()

    def _cancel_hunt(self) -> None:
        if self.worker is None:
            return
        self.worker.cancel()
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setText("Cancelling…")
        self.activity_label.setText("Cancelling — wrapping up collected results…")

    def _on_site_done(self, row: SiteRow) -> None:
        self.current_rows.append(row)
        self.model.add_row(row)
        c = exports.counts(self.current_rows)
        self.stats_claimed.set_value(c["claimed"])
        self.stats_available.set_value(c["available"])
        self.stats_issues.set_value(c["issues"])
        self.stats_checked.set_value(
            f'{c["total"]}<span style="font-size:10pt;color:{theme.FAINT};"> / {self.scope_count}</span>'
        )
        self.progress_bar.setValue(c["total"])
        # Keep the "Cancelling…" message visible while late results trickle in.
        if self.worker is None or not self.worker.cancelled:
            if self.current_mode == "username":
                self.activity_label.setText(f"Hunting \u2018{self.current_username}\u2019 \u2014 {c['total']} of {self.scope_count} checked")
            else:
                label = "IP" if self.current_mode == "ip" else lookups.mode_label(self.current_mode)
                self.activity_label.setText(
                    f"Looking up {label} \u2018{self.current_username}\u2019 \u2014 {c['total']} of {self.scope_count} checks"
                )
        self._refresh_no_match()

    def _on_tick(self) -> None:
        if self.worker is not None:
            self.elapsed_label.setText(fmt_elapsed(time.monotonic() - self.started_at))

    def _on_hunt_done(self, summary: dict) -> None:
        self._finish_hunt(summary, cancelled=False)

    def _on_hunt_cancelled(self) -> None:
        worker = self.worker
        rows = list(self.current_rows)
        c = exports.counts(rows)
        elapsed = worker.elapsed if worker is not None else (time.monotonic() - self.started_at)
        summary = {
            "username": self.current_username,
            "total_sites": self.scope_count,
            "scanned": len(rows),
            "mode": self.current_mode,
            "counts": {k: c[k] for k in ("claimed", "available", "unknown", "illegal", "waf", "info")},
            "claimed": c["claimed"],
            "elapsed": elapsed,
        }
        self._finish_hunt(summary, cancelled=True)

    def _on_hunt_failed(self, message: str) -> None:
        self.tick_timer.stop()
        worker = self.worker
        self.worker = None
        if worker is not None:
            worker.wait(800)
        self._set_running(False)
        self.progress_widget.hide()
        self._update_actions()
        self._refresh_no_match()
        self._persistent_footer = ""
        self._flash("Hunt failed — see the message for details.", error=True, timeout_ms=5000)
        QMessageBox.critical(self, "Hunt failed", f"Sherlock could not complete the hunt:\n\n{message}")

    def _finish_hunt(self, summary: dict, cancelled: bool) -> None:
        elapsed = summary.get("elapsed") or (time.monotonic() - self.started_at)
        self.elapsed_label.setText(fmt_elapsed(elapsed))
        self.tick_timer.stop()
        worker = self.worker
        self.worker = None
        if worker is not None:
            worker.wait(800)
        self.last_summary = summary
        # A cancelled hunt keeps the partial bar where it stopped; a finished one fills up.
        if not cancelled:
            self.progress_bar.setValue(self.progress_bar.maximum())
        self._set_running(False)
        c = summary["counts"]
        total = summary["total_sites"]
        scanned = summary["scanned"]
        mode = self.current_mode
        if mode == "username":
            base = summary.get("base_sites") or total
            if cancelled:
                activity = f"Hunt cancelled \u2014 {scanned} of {total} checks done, {c['claimed']} claimed"
                footer = f"Hunt cancelled \u2014 partial results kept ({scanned} of {total} checks done)."
            else:
                activity = f"Hunt complete \u2014 {c['claimed']} claimed across {base} sites + related people"
                footer = (f"Hunt complete \u2014 {c['claimed']} claimed across {base} sites (+ related people) "
                          f"in {exports.format_time(elapsed)}.")
        else:
            warnings = c.get("issues", c.get("unknown", 0) + c.get("waf", 0) + c.get("illegal", 0))
            if cancelled:
                activity = f"Lookup cancelled \u2014 {scanned} of {total} checks run, {c['claimed']} found"
                footer = f"Lookup cancelled \u2014 partial results kept ({scanned} of {total} checks run)."
            else:
                activity = (
                    f"Lookup complete \u2014 {c['claimed']} found \u00b7 {c.get('info', 0)} info \u00b7 "
                    f"{warnings} warning{'s' if warnings != 1 else ''}"
                )
                footer = (
                    f"Lookup complete \u2014 {c['claimed']} found, {warnings} warning{'s' if warnings != 1 else ''}, "
                    f"{c.get('info', 0)} info across {total} checks in {exports.format_time(elapsed)}."
                )
        self.activity_label.setText(activity)
        self._persistent_footer = footer
        self._flash(footer, timeout_ms=0)
        self.history = history.add_entry(
            self.current_username, c["claimed"], total, elapsed, cancelled, mode=mode
        )
        self._refresh_recent_empty()
        self._update_actions()
        self._refresh_no_match()

    def _update_actions(self) -> None:
        done = self.worker is None and bool(self.current_rows)
        claimed = [r for r in self.current_rows if r.status == "claimed" and r.url] if self.worker is None else []
        for b in (self.copy_btn, self.csv_btn, self.json_btn, self.html_btn):
            b.setEnabled(done)
        self.open_all_btn.setEnabled(bool(claimed))
        noun = "claimed profile" if self.current_mode == "username" else "found link"
        self.open_all_btn.setToolTip(
            f"Open {len(claimed)} {noun}{'s' if len(claimed) != 1 else ''} in your default browser"
            if claimed else f"Open the {noun}s in your default browser"
        )

    # --------------------------------------------------- filter / search
    def _on_filter(self, key: str) -> None:
        self.proxy.set_category(key)
        for k, b in self.filter_buttons.items():
            b.setChecked(k == key)
        self._refresh_no_match()

    def _on_search_changed(self, text: str) -> None:
        self.proxy.set_search(text)
        self._refresh_no_match()

    def _refresh_no_match(self, *_args) -> None:
        if self.model.rowCount() > 0 and self.proxy.rowCount() == 0:
            self.table.set_no_match_visible(True, "No rows match the current filter.")
        else:
            self.table.set_no_match_visible(False)
        self._refresh_details()

    def _selected_row(self) -> SiteRow | None:
        idx = self.table.currentIndex()
        if idx.isValid():
            row = idx.data(ROW_ROLE)
            if row is not None:
                return row
        if self.proxy.rowCount() > 0:
            return self.proxy.index(0, 0).data(ROW_ROLE)
        return None

    def _refresh_details(self, *_args) -> None:
        """Show the full context + link of the selected (or first visible) row."""
        has_rows = self.proxy.rowCount() > 0 and self.results_stack.currentIndex() == 1
        self.details_bar.setVisible(has_rows)
        self._preview_token += 1
        self.preview_label.hide()
        self.preview_label.setText("")
        self.preview_thumb.hide()
        self.preview_thumb.clear()
        self.preview_btn.setEnabled(False)
        if not has_rows:
            return
        row = self._selected_row()
        if row is None:
            return
        self.detail_title.setText(f"{row.site}  \u00b7  {row.display_label}")
        lines = []
        if row.context:
            lines.append(str(row.context))
        if row.url:
            lines.append(row.url)
        self.details_label.setText("\n".join(lines) if lines else "No additional details for this row.")
        can_preview = preview.is_previewable(row.url) and self.worker is None
        self.preview_btn.setEnabled(can_preview)
        self.preview_btn.setToolTip(
            "Fetch the page title, description and image live" if can_preview
            else ("Preview becomes available when the hunt finishes" if preview.is_previewable(row.url) else "This row has no web page to preview")
        )
        if can_preview and row.url in self._preview_cache:
            self._display_preview(self._preview_cache[row.url], cached=True)

    def _start_preview(self) -> None:
        row = self._selected_row()
        if row is None or not preview.is_previewable(row.url) or self.worker is not None:
            return
        url = row.url
        if url in self._preview_cache:
            self._display_preview(self._preview_cache[url], cached=True)
            return
        if self.preview_worker is not None and self.preview_worker.isRunning():
            return
        token = self._preview_token
        self.preview_btn.setEnabled(False)
        self.preview_label.setText("Fetching live preview\u2026")
        self.preview_label.show()
        worker = PreviewWorker(url, timeout=float(self.timeout_spin.value()),
                               proxy=self.proxy_edit.text().strip() or None, parent=self)
        worker.loaded.connect(lambda payload, u=url, t=token: self._on_preview_loaded(u, t, payload))
        worker.finished.connect(worker.deleteLater)
        self.preview_worker = worker
        worker.start()

    def _on_preview_loaded(self, url: str, token: int, payload: dict) -> None:
        self.preview_worker = None
        self._preview_cache[url] = payload
        row = self._selected_row()
        if token == self._preview_token and row is not None and row.url == url:
            self._display_preview(payload, cached=False)

    def _display_preview(self, payload: dict, cached: bool = False) -> None:
        page: preview.PagePreview | None = payload.get("preview") if isinstance(payload, dict) else None
        image = payload.get("image") if isinstance(payload, dict) else None
        if page is None:
            return
        if page.error:
            self.preview_label.setText(f"Live preview failed \u2014 {page.error}")
            self.preview_thumb.hide()
            self.preview_thumb.clear()
        else:
            meta = " \u00b7 ".join(x for x in (page.site_name, page.host, f"HTTP {page.status}" if page.status else "") if x)
            lines = [("Live preview: " if not cached else "Live preview (cached): ") + page.title]
            if page.description:
                lines.append(page.description)
            if meta:
                lines.append(meta)
            self.preview_label.setText("\n".join(lines))
            if image:
                pix = QPixmap()
                if pix.loadFromData(image):
                    self.preview_thumb.setPixmap(pix.scaled(60, 60, Qt.AspectRatioMode.KeepAspectRatio,
                                                           Qt.TransformationMode.SmoothTransformation))
                    self.preview_thumb.show()
            else:
                self.preview_thumb.hide()
        self.preview_label.show()
        row = self._selected_row()
        self.preview_btn.setEnabled(bool(row is not None and preview.is_previewable(row.url) and self.worker is None))

    # ---------------------------------------------------------- footer
    def _flash(self, text: str, error: bool = False, timeout_ms: int = 4000) -> None:
        """Show a transient message in the footer; it reverts to the persistent status afterwards."""
        self._flash_seq += 1
        seq = self._flash_seq
        self.footer_label.setStyleSheet("color: #F87171;" if error else f"color: {theme.TEXT_SOFT};")
        self.footer_label.setText(text)
        if timeout_ms:
            QTimer.singleShot(timeout_ms, lambda: self._end_flash(seq))

    def _end_flash(self, seq: int) -> None:
        if seq == self._flash_seq and self.worker is None:
            self.footer_label.setStyleSheet("")
            self.footer_label.setText(self._persistent_footer or "Ready")

    # ---------------------------------------------------------- history
    def _refresh_recent_empty(self) -> None:
        if self.history:
            self.empty_title.setText("Ready for another lookup")
            self.empty_sub.setText(
                "Pick a recent lookup below, or type a username, email, phone number, address or IP address above.\n"
                "Username hunts probe hundreds of sites in parallel; lookups run live email, phone, address and IP checks."
            )
        else:
            self.empty_title.setText("No hunts yet")
            self.empty_sub.setText(
                "Type a username, email, phone number, address or IP address above and press Hunt.\n"
                "Username hunts probe hundreds of sites in parallel; lookups run live email, phone, address and IP checks."
            )
        lay = self.recent_layout
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        if not self.history:
            self.recent_container.hide()
            return
        self.recent_container.show()
        for col in range(3):
            lay.setColumnStretch(col, 0)
        for i, entry in enumerate(self.history[:6]):
            kind = entry.get("type", "username")
            unit = "claimed" if kind == "username" else "found"
            shown = entry["username"] if len(entry["username"]) <= 24 else entry["username"][:23] + "\u2026"
            btn = QPushButton(f"{shown}  \u00b7  {entry['claimed']} {unit}")
            btn.setObjectName("filter")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(f"Look up \u201c{entry['username']}\u201d again ({history.relative_time(entry)})")
            btn.clicked.connect(lambda checked=False, u=entry["username"], m=kind: self._start_hunt(u, mode_hint=m))
            lay.addWidget(btn, i // 3, i % 3, Qt.AlignmentFlag.AlignCenter)

    def _show_history_menu(self) -> None:
        menu = QMenu(self)
        if not self.history:
            act = menu.addAction("No searches yet")
            act.setEnabled(False)
        else:
            head = menu.addAction("Recent lookups")
            head.setEnabled(False)
            for entry in self.history:
                kind = entry.get("type", "username")
                unit = "claimed" if kind == "username" else "found"
                label = f"{entry['username']}  \u2014  {entry['claimed']} {unit}"
                if kind != "username":
                    label = f"[{kind}] {label}"
                if entry.get("cancelled"):
                    label += " (cancelled)"
                rel = history.relative_time(entry)
                if rel:
                    label += f"  \u00b7  {rel}"
                act = menu.addAction(label)
                act.triggered.connect(lambda checked=False, u=entry["username"], m=kind: self._start_hunt(u, mode_hint=m))
            menu.addSeparator()
            clear = menu.addAction("Clear history")
            clear.triggered.connect(lambda checked=False: self._clear_history())
        pos = self.history_btn.mapToGlobal(QPoint(0, self.history_btn.height() + 4))
        menu.exec(pos)

    def _clear_history(self) -> None:
        history.clear_history()
        self.history = []
        self._refresh_recent_empty()
        self._flash("Search history cleared.", timeout_ms=2500)

    # ---------------------------------------------------------- actions
    def _open_url(self, url: str) -> bool:
        if not url:
            return False
        return QDesktopServices.openUrl(QUrl(url))

    def _open_row(self, row: SiteRow) -> None:
        if self._open_url(row.url):
            self._flash(f"Opening {row.site} ↗", timeout_ms=2500)

    def _copy_links(self) -> None:
        if self.worker is not None:
            return
        found = [r for r in exports.found_rows(self.current_rows) if r.url]
        lookup = self.current_mode != "username"
        if not found:
            self._flash("No links to copy yet." if lookup else "No claimed profiles to copy.", error=True, timeout_ms=2500)
            return
        text = "\n".join(r.url for r in found if r.url)
        QGuiApplication.clipboard().setText(text)
        noun = "link" if lookup else "profile link"
        self._flash(f"Copied {len(found)} {noun}{'s' if len(found) != 1 else ''} to the clipboard.", timeout_ms=3500)

    def _open_all_found(self) -> None:
        if self.worker is not None:
            return
        found = [r for r in exports.found_rows(self.current_rows) if r.url]
        lookup = self.current_mode != "username"
        noun = "found link" if lookup else "claimed profile"
        if not found:
            self._flash("No links to open yet." if lookup else "No claimed profiles to open.", error=True, timeout_ms=2500)
            return
        opening = found[:OPEN_ALL_LIMIT]
        if len(found) > OPEN_ALL_LIMIT:
            question = (
                f"Open the first {OPEN_ALL_LIMIT} of {len(found)} {noun}s in your default browser?"
            )
        else:
            question = f"Open {len(found)} {noun}{'s' if len(found) != 1 else ''} in your default browser?"
        answer = QMessageBox.question(
            self, "Open claimed profiles", question,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        for row in opening:
            self._open_url(row.url)
        note = f"Opening {len(opening)} profile{'s' if len(opening) != 1 else ''} in your browser…"
        if len(found) > OPEN_ALL_LIMIT:
            note += f" ({len(found) - OPEN_ALL_LIMIT} more available via Copy links)"
        self._flash(note, timeout_ms=3500)

    def _default_export_path(self, ext: str) -> str:
        safe_user = "".join(ch for ch in self.current_username if ch.isalnum() or ch in "-_.") or "username"
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        base = Path.home() / "Documents"
        if not base.exists():
            base = Path.home()
        return str(base / f"sherlock_{safe_user}_{stamp}.{ext}")

    def _export(self, kind: str) -> None:
        if self.worker is not None or not self.current_rows:
            self._flash("Nothing to export yet — run a hunt first.", error=True, timeout_ms=2500)
            return
        username = self.current_username
        rows = list(self.current_rows)
        elapsed = self.last_summary.get("elapsed") if self.last_summary else None
        if kind == "html":
            title, flt, ext, fn = "Save HTML report", "HTML report (*.html)", "html", exports.export_html
        elif kind == "csv":
            title, flt, ext, fn = "Export CSV", "CSV file (*.csv)", "csv", exports.export_csv
        else:
            title, flt, ext, fn = "Export JSON", "JSON file (*.json)", "json", exports.export_json
        path, _ = QFileDialog.getSaveFileName(self, title, self._default_export_path(ext), flt)
        if not path:
            return
        if not Path(path).suffix:
            path += "." + ext
        try:
            if kind == "csv":
                out = fn(path, username, rows)
            else:
                out = fn(path, username, rows, elapsed=elapsed, mode=self.current_mode)
        except OSError as exc:
            QMessageBox.warning(self, "Export failed", f"Could not write the file:\n\n{exc}")
            return
        self.footer_label.setToolTip(str(out))
        self._flash(f"Saved {title.replace('Save ', '').replace('Export ', '')} — {Path(out).name}", timeout_ms=5000)

    def _export_csv(self) -> None:
        self._export("csv")

    def _export_json(self) -> None:
        self._export("json")

    def _export_html(self) -> None:
        self._export("html")

    # ---------------------------------------------------- site updates
    def _update_sites(self) -> None:
        if self.worker is not None or self.update_worker is not None:
            return
        self.update_btn.setEnabled(False)
        self.update_btn.setText("Updating…")
        self.footer_label.setToolTip("")
        self._flash("Downloading the latest site list from GitHub…", timeout_ms=0)
        worker = UpdateSitesWorker(self)
        self.update_worker = worker
        worker.updated.connect(self._on_sites_updated)
        worker.failed.connect(self._on_sites_update_failed)
        worker.start()

    def _reset_update_button(self) -> None:
        if self.update_worker is not None:
            self.update_worker.wait(200)
            self.update_worker.deleteLater()
            self.update_worker = None
        self.update_btn.setText("↻  Update sites")
        self.update_btn.setEnabled(self.worker is None)

    def _on_sites_updated(self, data: dict) -> None:
        self._reset_update_button()
        for name in self.exclusions:
            data.pop(name, None)
        self.site_data = data
        if self.custom_sites is not None:
            self.custom_sites = {n for n in self.custom_sites if n in data} or None
            if self.custom_sites is None:
                self.scope_combo.setCurrentIndex(self.SCOPE_ALL)
                self._set_custom_scope_text("Custom sites…")
                self._last_scope = self.SCOPE_ALL
            else:
                self._set_custom_scope_text(f"Custom sites ({len(self.custom_sites)})…")
        self._refresh_site_count()
        self._flash(f"Site list updated — {len(self.site_data)} sites from the latest upstream manifest.", timeout_ms=5000)

    def _on_sites_update_failed(self, message: str) -> None:
        self._reset_update_button()
        self._flash("Site list update failed.", error=True, timeout_ms=4000)
        QMessageBox.warning(
            self, "Update failed",
            "Could not download the latest site list. Check your connection and try again.\n\n"
            f"Details: {message}",
        )

    # ------------------------------------------------------------- exit
    def closeEvent(self, event):  # noqa: N802
        self.tick_timer.stop()
        for page in getattr(self, "tool_pages", {}).values():
            try:
                page.shutdown()
            except Exception:
                pass
        worker = self.worker
        if worker is not None:
            self.worker = None
            worker.cancel()
            if not worker.wait(1500):
                # A request can stay blocked until its timeout even after cancel;
                # never let the window/Qt destroy a running QThread. Detach it and
                # let the process exit handle it (see _LINGERING_WORKERS).
                worker.setParent(None)
                for signal in (worker.site_done, worker.hunt_done, worker.hunt_failed,
                               worker.hunt_cancelled, worker.finished):
                    try:
                        signal.disconnect()
                    except (RuntimeError, TypeError):
                        pass
                _LINGERING_WORKERS.append(worker)
        pworker = self.preview_worker
        if pworker is not None and pworker.isRunning():
            pworker.setParent(None)
            try:
                pworker.loaded.disconnect()
            except (RuntimeError, TypeError):
                pass
            _LINGERING_WORKERS.append(pworker)
        for w in (self.update_worker, self.excl_worker):
            if w is not None:
                w.wait(800)
        super().closeEvent(event)
