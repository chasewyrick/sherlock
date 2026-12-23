"""Main window of Sherlock Desktop."""
from __future__ import annotations

import os
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QGuiApplication, QIcon, QPixmap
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

from . import exports, history, resources, theme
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


class MainWindow(QMainWindow):
    SCOPE_ALL, SCOPE_POPULAR, SCOPE_CUSTOM = 0, 1, 2

    def __init__(self, site_data: dict[str, dict] | None = None):
        super().__init__()
        self.setWindowTitle("Sherlock — Username Intelligence")
        icon_path = resources.asset("sherlock.ico")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.setMinimumSize(1040, 740)
        self.resize(1260, 880)

        self.site_data: dict[str, dict] = site_data if site_data is not None else load_site_data()
        self.exclusions: set[str] = set()
        self.custom_sites: set[str] | None = None
        self._last_scope = self.SCOPE_ALL
        self.worker: SearchWorker | None = None
        self.update_worker: UpdateSitesWorker | None = None
        self.excl_worker: ExclusionsWorker | None = None
        self.current_username = ""
        self.current_rows: list[SiteRow] = []
        self.scope_count = 0
        self.last_summary: dict | None = None
        self.started_at = 0.0
        self.history = history.load_history()
        self._flash_seq = 0
        self._persistent_footer = ""
        self._chrome_done = False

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
        outer = QVBoxLayout(root)
        outer.setContentsMargins(30, 22, 30, 16)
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
        tagline = QLabel("Hunt down accounts by username across the web")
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
        self.username_edit.setPlaceholderText("Enter a username to hunt…")
        self.username_edit.setFixedHeight(52)
        self.username_edit.setClearButtonEnabled(True)
        self.username_edit.setToolTip("The username to look up. Press Enter to start the hunt.")
        self.username_edit.returnPressed.connect(self._on_return_pressed)
        self.username_edit.textEdited.connect(self._on_username_edited)
        row1.addWidget(self.username_edit, 1)

        self.hunt_btn = QPushButton("Hunt")
        self.hunt_btn.setObjectName("primary")
        self.hunt_btn.setFixedHeight(52)
        self.hunt_btn.setMinimumWidth(168)
        self.hunt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hunt_btn.setToolTip("Start hunting (Enter)")
        self.hunt_btn.clicked.connect(self._start_hunt)
        row1.addWidget(self.hunt_btn)
        cl.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(9)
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
        self.search_edit.setPlaceholderText("Filter sites…")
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
        self.model.rowsInserted.connect(lambda *_: self._refresh_no_match())
        self.model.modelReset.connect(self._refresh_no_match)
        self.proxy.rowsInserted.connect(lambda *_: self._refresh_no_match())
        self.proxy.rowsRemoved.connect(lambda *_: self._refresh_no_match())
        self.proxy.layoutChanged.connect(self._refresh_no_match)
        self.results_stack.addWidget(self.table)
        rl.addWidget(self.results_stack, 1)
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
        if self.worker is None:
            self._flash_seq += 1
            self.footer_label.setStyleSheet("")
            self.footer_label.setText(self._persistent_footer or "Ready")

    def _on_return_pressed(self) -> None:
        if self.worker is None:
            self._start_hunt()

    def _start_hunt(self, username: str | None = None) -> None:
        if self.worker is not None:
            return
        raw = self.username_edit.text() if username is None else username
        name, err = normalize_username(raw)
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

        self.username_edit.setText(name)
        self.current_username = name
        self.current_rows = []
        self.last_summary = None
        self.scope_count = len(sites)
        self.model.clear()
        self.stats_claimed.set_value(0)
        self.stats_available.set_value(0)
        self.stats_issues.set_value(0)
        self.stats_checked.set_value(f'0<span style="font-size:10pt;color:{theme.FAINT};"> / {len(sites)}</span>')
        if self.search_edit.text():
            self.search_edit.blockSignals(True)
            self.search_edit.clear()
            self.search_edit.blockSignals(False)
            self.proxy.set_search("")
        self._on_filter("all")

        self.results_stack.setCurrentIndex(1)
        self.progress_widget.show()
        self.progress_bar.setRange(0, len(sites))
        self.progress_bar.setValue(0)
        self.activity_label.setText(f"Hunting ‘{name}’ across {len(sites)} sites…")
        self.elapsed_label.setText("0:00")
        self.started_at = time.monotonic()
        self._persistent_footer = ""

        worker = SearchWorker(
            name,
            sites,
            timeout=int(self.timeout_spin.value()),
            proxy=self.proxy_edit.text().strip() or None,
            parent=self,
        )
        worker.site_done.connect(self._on_site_done)
        worker.hunt_done.connect(self._on_hunt_done)
        worker.hunt_failed.connect(self._on_hunt_failed)
        worker.hunt_cancelled.connect(self._on_hunt_cancelled)
        worker.finished.connect(worker.deleteLater)
        self.worker = worker
        self._set_running(True)
        self._flash(f"Hunting ‘{name}’ on {len(sites)} sites…", timeout_ms=0)
        self.tick_timer.start()
        worker.start()
        self._update_actions()

    def _set_running(self, running: bool) -> None:
        self.hunt_btn.setEnabled(not running)
        self.hunt_btn.setText("Hunting…" if running else "Hunt")
        self.username_edit.setEnabled(not running)
        self.scope_combo.setEnabled(not running)
        self.timeout_spin.setEnabled(not running)
        self.proxy_edit.setEnabled(not running)
        self.nsfw_check.setEnabled(not running)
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
            self.activity_label.setText(f"Hunting ‘{self.current_username}’ — {c['total']} of {self.scope_count} checked")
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
            "counts": {k: c[k] for k in ("claimed", "available", "unknown", "illegal", "waf")},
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
        if cancelled:
            activity = f"Hunt cancelled — {scanned} of {total} sites checked, {c['claimed']} claimed"
            footer = f"Hunt cancelled — partial results kept ({scanned} of {total} sites checked)."
        else:
            activity = f"Hunt complete — {c['claimed']} claimed across {total} sites"
            footer = f"Hunt complete — {c['claimed']} claimed across {total} sites in {exports.format_time(elapsed)}."
        self.activity_label.setText(activity)
        self._persistent_footer = footer
        self._flash(footer, timeout_ms=0)
        self.history = history.add_entry(self.current_username, c["claimed"], total, elapsed, cancelled)
        self._refresh_recent_empty()
        self._update_actions()
        self._refresh_no_match()

    def _update_actions(self) -> None:
        done = self.worker is None and bool(self.current_rows)
        claimed = [r for r in self.current_rows if r.status == "claimed" and r.url] if self.worker is None else []
        for b in (self.copy_btn, self.csv_btn, self.json_btn, self.html_btn):
            b.setEnabled(done)
        self.open_all_btn.setEnabled(bool(claimed))
        self.open_all_btn.setToolTip(
            f"Open {len(claimed)} claimed profile{'s' if len(claimed) != 1 else ''} in your default browser"
            if claimed else "Open the claimed profiles in your default browser"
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
            self.table.set_no_match_visible(True, "No sites match the current filter.")
        else:
            self.table.set_no_match_visible(False)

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
            self.empty_title.setText("Ready for another hunt")
            self.empty_sub.setText(
                "Pick a recent hunt below or type a new username above. Sherlock probes hundreds of sites in parallel\n"
                "and streams in every profile it finds — claimed accounts first."
            )
        else:
            self.empty_title.setText("No hunts yet")
            self.empty_sub.setText(
                "Type a username above and press Hunt. Sherlock probes hundreds of sites in parallel\n"
                "and streams in every profile it finds — claimed accounts first."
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
            btn = QPushButton(f"{entry['username']}  ·  {entry['claimed']} claimed")
            btn.setObjectName("filter")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(f"Hunt “{entry['username']}” again ({history.relative_time(entry)})")
            btn.clicked.connect(lambda checked=False, u=entry["username"]: self._start_hunt(u))
            lay.addWidget(btn, i // 3, i % 3, Qt.AlignmentFlag.AlignCenter)

    def _show_history_menu(self) -> None:
        menu = QMenu(self)
        if not self.history:
            act = menu.addAction("No searches yet")
            act.setEnabled(False)
        else:
            head = menu.addAction("Recent searches")
            head.setEnabled(False)
            for entry in self.history:
                label = f"{entry['username']}  —  {entry['claimed']} claimed"
                if entry.get("cancelled"):
                    label += " (cancelled)"
                rel = history.relative_time(entry)
                if rel:
                    label += f"  ·  {rel}"
                act = menu.addAction(label)
                act.triggered.connect(lambda checked=False, u=entry["username"]: self._start_hunt(u))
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
        found = exports.found_rows(self.current_rows)
        if not found:
            self._flash("No claimed profiles to copy.", error=True, timeout_ms=2500)
            return
        text = "\n".join(r.url for r in found if r.url)
        QGuiApplication.clipboard().setText(text)
        self._flash(f"Copied {len(found)} profile link{'s' if len(found) != 1 else ''} to the clipboard.", timeout_ms=3500)

    def _open_all_found(self) -> None:
        if self.worker is not None:
            return
        found = [r for r in exports.found_rows(self.current_rows) if r.url]
        if not found:
            self._flash("No claimed profiles to open.", error=True, timeout_ms=2500)
            return
        opening = found[:OPEN_ALL_LIMIT]
        if len(found) > OPEN_ALL_LIMIT:
            question = (
                f"Open the first {OPEN_ALL_LIMIT} of {len(found)} claimed profiles in your default browser?"
            )
        else:
            question = f"Open {len(found)} claimed profile{'s' if len(found) != 1 else ''} in your default browser?"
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
                out = fn(path, username, rows, elapsed=elapsed)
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
        for w in (self.update_worker, self.excl_worker):
            if w is not None:
                w.wait(800)
        super().closeEvent(event)
