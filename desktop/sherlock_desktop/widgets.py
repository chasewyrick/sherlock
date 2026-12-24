"""Reusable widgets: result model, filter proxy, table delegate, stat cards, site picker."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QEvent, QModelIndex, QPointF, QRectF, QSize, QSortFilterProxyModel, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
)

from . import exports, theme
from .engine import SiteRow

ROW_ROLE = Qt.ItemDataRole.UserRole + 1


# ---------------------------------------------------------------------------
# Model / proxy
# ---------------------------------------------------------------------------
class ResultModel(QAbstractTableModel):
    HEADERS = ("SITE", "STATUS", "TIME", "PROFILE")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[SiteRow] = []

    def rowCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:  # noqa: N802
        return 0 if parent.isValid() else len(self.HEADERS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):  # noqa: N802
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.HEADERS[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        col = index.column()
        if role == ROW_ROLE:
            return row
        if role == Qt.ItemDataRole.DisplayRole:
            if col == 0:
                return row.site
            if col == 1:
                return row.label or theme.STATUS.get(row.status, theme.STATUS["unknown"])[0]
            if col == 2:
                return exports.format_time(row.query_time)
            return row.url
        if role == Qt.ItemDataRole.ToolTipRole:
            if col == 0:
                if row.context:
                    return str(row.context)
                return row.url or row.url_main or row.site
            if col == 1 and row.context:
                text = str(row.context)
                return text if len(text) < 500 else text[:497] + "…"
            if col == 3 and row.url:
                return f"Open {row.url} in your browser"
        return None

    def add_row(self, row: SiteRow) -> None:
        self.beginInsertRows(QModelIndex(), len(self.rows), len(self.rows))
        self.rows.append(row)
        self.endInsertRows()

    def clear(self) -> None:
        self.beginResetModel()
        self.rows = []
        self.endResetModel()


class ResultProxy(QSortFilterProxyModel):
    """Filters by status category + text; sorts by column with Sherlock-aware keys."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.category = "all"
        self.search = ""
        self.setDynamicSortFilter(True)
        self.setSortRole(Qt.ItemDataRole.DisplayRole)

    def set_category(self, category: str) -> None:
        self.category = category
        self.invalidateFilter()

    def set_search(self, text: str) -> None:
        self.search = (text or "").strip().lower()
        self.invalidateFilter()

    def _row(self, source_row: int) -> SiteRow:
        return self.sourceModel().rows[source_row]

    def filterAcceptsRow(self, source_row, source_parent):  # noqa: N802
        row = self._row(source_row)
        cat = self.category
        if cat == "claimed" and row.status != "claimed":
            return False
        if cat == "available" and row.status != "available":
            return False
        if cat == "issues" and row.status not in ("unknown", "waf", "illegal"):
            return False
        if self.search:
            haystack = " ".join((row.site, exports.site_domain(row), row.url)).lower()
            return self.search in haystack
        return True

    def lessThan(self, left, right):  # noqa: N802
        a = self._row(left.row())
        b = self._row(right.row())
        col = left.column()
        if col == 0:  # site name
            return (a.site.lower(), a.status) < (b.site.lower(), b.status)
        if col == 1:  # status: claimed first, then info, then issues/warnings, then available
            rank = {"claimed": 0, "info": 1, "unknown": 2, "waf": 3, "illegal": 4, "available": 5}
            return ((rank.get(a.status, 9), a.site.lower()) < (rank.get(b.status, 9), b.site.lower()))
        if col == 2:  # response time (missing values last)
            ta = a.query_time if isinstance(a.query_time, (int, float)) else float("inf")
            tb = b.query_time if isinstance(b.query_time, (int, float)) else float("inf")
            return (ta, a.site.lower()) < (tb, b.site.lower())
        return ((a.url or "~"), a.site.lower()) < ((b.url or "~"), b.site.lower())


# ---------------------------------------------------------------------------
# Table view + delegate
# ---------------------------------------------------------------------------
class ResultTableView(QTableView):
    """Table view with a hover-aware cursor, clickable profile links and an empty overlay."""

    rowActivated = Signal(object)
    linkClicked = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setShowGrid(False)
        self.setSortingEnabled(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAlternatingRowColors(False)
        self.setWordWrap(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setDefaultSectionSize(56)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header = self.horizontalHeader()
        header.setFixedHeight(38)
        header.setHighlightSections(False)
        header.setSectionsClickable(True)
        header.setSortIndicatorShown(True)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 132), (2, 98), (3, 104)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.setColumnWidth(col, width)
        self.setItemDelegate(ResultDelegate(self))
        self.doubleClicked.connect(self._on_double_clicked)
        self.clicked.connect(self._on_clicked)

        self._no_match = QLabel("No sites match the current filter.", self.viewport())
        self._no_match.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._no_match.setStyleSheet(f"color: {theme.FAINT}; font-size: 10pt; background: transparent;")
        self._no_match.hide()
        self.viewport().installEventFilter(self)

    def setModel(self, model):  # noqa: N802
        """Re-apply column sizing after a model is attached (Qt resets modes on new models)."""
        super().setModel(model)
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col, width in ((1, 132), (2, 98), (3, 104)):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.setColumnWidth(col, width)

    # -- overlay positioning -------------------------------------------------
    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.viewport() and event.type() == QEvent.Type.Resize:
            self._no_match.setGeometry(self.viewport().rect())
        return super().eventFilter(watched, event)

    def set_no_match_visible(self, visible: bool, text: str | None = None) -> None:
        if text:
            self._no_match.setText(text)
        self._no_match.setGeometry(self.viewport().rect())
        self._no_match.setVisible(visible)

    # -- interaction ---------------------------------------------------------
    def _row_for(self, index):
        if not index.isValid():
            return None
        row = index.data(ROW_ROLE)
        return row

    def _is_link(self, index) -> bool:
        row = self._row_for(index)
        return bool(row and index.column() == 3 and row.url and row.status != "illegal")

    def mouseMoveEvent(self, event):  # noqa: N802
        index = self.indexAt(event.position().toPoint())
        if self._is_link(index):
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        super().leaveEvent(event)

    def _on_clicked(self, index):
        row = self._row_for(index)
        if row is None:
            return
        if self._is_link(index):
            self.linkClicked.emit(row)

    def _on_double_clicked(self, index):
        row = self._row_for(index)
        if row is not None and row.url and row.status != "illegal":
            self.rowActivated.emit(row)


class ResultDelegate(QStyledItemDelegate):
    """Paints rows: bold site + domain, status pill, response time, link affordance."""

    def __init__(self, view: ResultTableView):
        super().__init__(view)
        self.view = view
        self.f_name = theme.font(10.5, QFont.Weight.DemiBold)
        self.f_domain = theme.font(8.5, QFont.Weight.Normal)
        self.f_pill = theme.font(8.5, QFont.Weight.Bold)
        self.f_time = theme.font(9, QFont.Weight.DemiBold)
        self.f_link = theme.font(9, QFont.Weight.Bold)
        self.f_dash = theme.font(9.5, QFont.Weight.Normal)

    def sizeHint(self, option, index):  # noqa: N802
        return QSize(120, 56)

    def paint(self, painter: QPainter, option, index):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(option.rect)
        row: SiteRow | None = index.data(ROW_ROLE)
        if row is None:
            painter.restore()
            return
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        col = index.column()

        # row background
        if selected:
            bg = QColor("#18243B")
        elif hovered:
            bg = QColor("#151E2F")
        elif row.status == "claimed":
            bg = QColor(61, 220, 151, 12)
        else:
            bg = QColor(0, 0, 0, 0)
        if bg.alpha():
            painter.fillRect(rect, bg)
        if col == 0 and row.status == "claimed" and not (hovered or selected):
            painter.fillRect(QRectF(rect.left(), rect.top(), 2.5, rect.height()), QColor(61, 220, 151, 150))

        # row separator — drawn edge-to-edge in every cell so it reads as one continuous line
        painter.setPen(QPen(QColor(34, 45, 66, 120), 1))
        painter.drawLine(QPointF(rect.left(), rect.bottom()), QPointF(rect.right(), rect.bottom()))

        left = rect.left() + 16
        width = rect.width() - 28

        if col == 0:
            name_fm = QFontMetrics(self.f_name)
            name = name_fm.elidedText(row.site, Qt.TextElideMode.ElideRight, int(width))
            painter.setFont(self.f_name)
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(QRectF(left, rect.top() + 9, width, 21), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, name)
            domain = exports.site_domain(row)
            if domain:
                dom_fm = QFontMetrics(self.f_domain)
                domain = dom_fm.elidedText(domain, Qt.TextElideMode.ElideRight, int(width))
                painter.setFont(self.f_domain)
                painter.setPen(QColor(theme.MUTED))
                painter.drawText(QRectF(left, rect.top() + 29, width, 17), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, domain)

        elif col == 1:
            label, fg, bg_hex, dot = theme.STATUS.get(row.status, theme.STATUS["unknown"])
            if row.label:
                label = row.label
            fm = QFontMetrics(self.f_pill)
            tw = fm.horizontalAdvance(label)
            pill_w = tw + 34
            pill_h = 24
            pill = QRectF(left, rect.center().y() - pill_h / 2 + 1, pill_w, pill_h)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(bg_hex))
            painter.drawRoundedRect(pill, pill_h / 2, pill_h / 2)
            painter.setBrush(QColor(dot))
            painter.drawEllipse(QPointF(pill.left() + 12, pill.center().y()), 3.2, 3.2)
            painter.setFont(self.f_pill)
            painter.setPen(QColor(fg))
            painter.drawText(QRectF(pill.left() + 21, pill.top(), tw + 6, pill_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, label)

        elif col == 2:
            if isinstance(row.query_time, (int, float)):
                painter.setFont(self.f_time)
                painter.setPen(QColor(theme.TEXT_SOFT))
                text = exports.format_time(row.query_time)
            else:
                painter.setFont(self.f_dash)
                painter.setPen(QColor(theme.FAINT))
                text = "—"
            painter.drawText(QRectF(left, rect.top(), width, rect.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)

        elif col == 3:
            clickable = bool(row.url) and row.status in ("claimed", "available", "info")
            if clickable:
                hovered_cell = bool(option.state & QStyle.StateFlag.State_MouseOver)
                painter.setFont(self.f_link)
                if row.status == "claimed":
                    color = QColor(theme.ACCENT_HOVER if hovered_cell else theme.ACCENT)
                elif row.status == "info":
                    color = QColor("#93C5FD" if hovered_cell else "#60A5FA")
                else:
                    color = QColor(theme.TEXT if hovered_cell else theme.TEXT_SOFT)
                painter.setPen(color)
                text = "Open ↗"
                fm = QFontMetrics(self.f_link)
                tw = fm.horizontalAdvance(text)
                painter.drawText(QRectF(left, rect.top(), width, rect.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
                if hovered_cell:
                    painter.setPen(QPen(color, 1.2))
                    y = rect.center().y() + 9
                    painter.drawLine(QPointF(left, y), QPointF(left + tw, y))
            else:
                painter.setFont(self.f_dash)
                painter.setPen(QColor(theme.FAINT))
                painter.drawText(QRectF(left, rect.top(), width, rect.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "—")
        painter.restore()


# ---------------------------------------------------------------------------
# Stat cards
# ---------------------------------------------------------------------------
class StatCard(QFrame):
    def __init__(self, label: str, color: str, parent=None):
        super().__init__(parent)
        self.setObjectName("stat")
        self.setFixedHeight(76)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 11, 18, 10)
        lay.setSpacing(2)
        self.value_label = QLabel("0")
        self.value_label.setObjectName("statValue")
        self.value_label.setStyleSheet(f"color: {color}; background: transparent;")
        self.caption = QLabel(label.upper())
        self.caption.setObjectName("statLabel")
        self.caption.setFont(theme.spaced_font(7.5, QFont.Weight.Bold, 1.1))
        self.caption.setStyleSheet(f"color: {theme.MUTED}; background: transparent;")
        lay.addWidget(self.value_label)
        lay.addWidget(self.caption)

    def set_value(self, value) -> None:
        if isinstance(value, str):
            self.value_label.setText(value)
        else:
            self.value_label.setText(str(value))

    def set_caption(self, text: str) -> None:
        self.caption.setText(text.upper())


# ---------------------------------------------------------------------------
# Site picker dialog
# ---------------------------------------------------------------------------
class SitePickerDialog(QDialog):
    """Searchable checklist of sites for the Custom scope."""

    def __init__(self, site_data: dict[str, dict], selected: set[str] | None, include_nsfw: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Choose sites")
        self.setModal(True)
        self.resize(540, 680)
        self._site_data = site_data
        self._include_nsfw = include_nsfw

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)

        title = QLabel("Choose sites to hunt")
        title.setFont(theme.font(16, QFont.Weight.Bold))
        lay.addWidget(title)
        subtitle = QLabel("Pick a focused set, or start from the popular list and tweak it.")
        subtitle.setObjectName("muted")
        lay.addWidget(subtitle)

        search = QLineEdit()
        search.setPlaceholderText("Search sites…")
        search.setClearButtonEnabled(True)
        search.setFixedHeight(36)
        lay.addWidget(search)

        tools = QHBoxLayout()
        tools.setSpacing(6)
        self.btn_all = QPushButton("Select all")
        self.btn_none = QPushButton("Clear")
        self.btn_popular = QPushButton("Popular only")
        for b in (self.btn_all, self.btn_none, self.btn_popular):
            b.setObjectName("ghost")
            tools.addWidget(b)
        tools.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        tools.addWidget(self.count_label)
        lay.addLayout(tools)

        self.list = QListWidget()
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        lay.addWidget(self.list, 1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("ghost")
        self.ok_btn = QPushButton("Use selected sites")
        self.ok_btn.setObjectName("primary")
        self.ok_btn.setMinimumWidth(190)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok_btn)
        lay.addLayout(buttons)

        self._entries: list[tuple[QListWidgetItem, str]] = []
        names = sorted(site_data, key=str.lower)
        for name in names:
            info = site_data[name]
            if info.get("isNSFW") and not include_nsfw:
                continue
            item = QListWidgetItem(name)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsUserCheckable)
            check = selected is not None and name in selected
            item.setCheckState(Qt.CheckState.Checked if check else Qt.CheckState.Unchecked)
            self.list.addItem(item)
            self._entries.append((item, name))

        search.textChanged.connect(self._apply_filter)
        self.list.itemChanged.connect(lambda *_: self._refresh_count())
        self.btn_all.clicked.connect(lambda: self._set_visible(Qt.CheckState.Checked))
        self.btn_none.clicked.connect(lambda: self._set_visible(Qt.CheckState.Unchecked))
        self.btn_popular.clicked.connect(self._select_popular)
        cancel.clicked.connect(self.reject)
        self.ok_btn.clicked.connect(self.accept)
        self._refresh_count()

    def _visible_items(self):
        return [(item, name) for item, name in self._entries if not item.isHidden()]

    def _apply_filter(self, text: str) -> None:
        needle = text.strip().lower()
        for item, name in self._entries:
            item.setHidden(bool(needle) and needle not in name.lower())

    def _set_visible(self, state) -> None:
        for item, _ in self._visible_items():
            item.setCheckState(state)
        self._refresh_count()

    def _select_popular(self) -> None:
        from .engine import popular_subset

        popular = set(popular_subset(self._site_data))
        for item, name in self._entries:
            item.setCheckState(Qt.CheckState.Checked if name in popular else Qt.CheckState.Unchecked)
        self._refresh_count()

    def _refresh_count(self) -> None:
        n = sum(1 for item, _ in self._entries if item.checkState() == Qt.CheckState.Checked)
        self.count_label.setText(f"{n} selected")
        self.ok_btn.setText(f"Use {n} site{'s' if n != 1 else ''}")
        self.ok_btn.setEnabled(n > 0)

    def selected(self) -> set[str]:
        return {name for item, name in self._entries if item.checkState() == Qt.CheckState.Checked}
