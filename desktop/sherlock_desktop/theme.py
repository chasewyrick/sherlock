"""Colours, fonts and the Qt stylesheet for Sherlock Desktop."""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontDatabase

from . import resources

# ---- palette ---------------------------------------------------------------
BG = "#0B0F17"
BG_DEEP = "#080B11"
SURFACE = "#111827"
SURFACE_2 = "#161F31"
SURFACE_3 = "#1C273C"
BORDER = "#222D42"
BORDER_STRONG = "#2E3B55"
TEXT = "#E8EDF7"
TEXT_SOFT = "#C3CCDC"
MUTED = "#8A96AC"
FAINT = "#5C6880"
ACCENT = "#F5B942"
ACCENT_HOVER = "#FFCB62"
ACCENT_PRESSED = "#DDA232"
ACCENT_INK = "#20160A"
ON_ACCENT = "#1A1305"

# status colours: key -> (label, foreground, background, dot)
STATUS = {
    "claimed": ("Claimed", "#3DDC97", "#123A2E", "#3DDC97"),
    "available": ("Available", "#94A3B8", "#1A2334", "#7C8AA0"),
    "unknown": ("Unknown", "#F5B942", "#3A2E12", "#F5B942"),
    "waf": ("Blocked", "#FB923C", "#3B2513", "#FB923C"),
    "illegal": ("Invalid", "#B49BF5", "#2A2247", "#B49BF5"),
    "info": ("Info", "#60A5FA", "#12243D", "#60A5FA"),
}
STATUS_ORDER = ["claimed", "info", "unknown", "waf", "illegal", "available"]

FONT_FAMILY = "Segoe UI"


def font(size: float = 10, weight: QFont.Weight = QFont.Weight.Normal, family: str = FONT_FAMILY) -> QFont:
    f = QFont(family)
    f.setPointSizeF(size)
    f.setWeight(weight)
    return f


def spaced_font(size: float, weight: QFont.Weight, spacing: float) -> QFont:
    f = font(size, weight)
    f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def available_family(candidates: list[str]) -> str:
    families = set(QFontDatabase.families())
    for name in candidates:
        if name in families:
            return name
    return FONT_FAMILY


def qcolor(hex_str: str, alpha: int | None = None) -> QColor:
    c = QColor(hex_str)
    if alpha is not None:
        c.setAlpha(alpha)
    return c


def _icon_url(name: str) -> str:
    """Absolute, forward-slash path for use inside a QSS ``url(...)``."""
    return resources.asset(name).as_posix()


def stylesheet() -> str:
    chevron_down = _icon_url("chevron_down.png")
    chevron_up = _icon_url("chevron_up.png")
    check = _icon_url("check.png")
    sort_up = _icon_url("sort_up.png")
    sort_down = _icon_url("sort_down.png")
    return f"""
* {{
    font-family: "{FONT_FAMILY}";
    color: {TEXT};
    outline: none;
}}
QWidget#root {{
    background-color: {BG};
}}
QLabel {{ background: transparent; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#faint {{ color: {FAINT}; }}

/* ---- header ---------------------------------------------------------- */
QLabel#wordmark {{
    color: {TEXT};
    letter-spacing: 3px;
}}
QLabel#tagline {{ color: {MUTED}; }}
QFrame#chip {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 15px;
}}
QLabel#chipText {{ color: {TEXT_SOFT}; }}
QLabel#chipDot {{ color: {ACCENT}; }}

/* ---- buttons --------------------------------------------------------- */
QPushButton {{
    background-color: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 14px;
    color: {TEXT_SOFT};
    font-size: 9.5pt;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: {SURFACE_3};
    border-color: {BORDER_STRONG};
    color: {TEXT};
}}
QPushButton:pressed {{ background-color: #131B2B; }}
QPushButton:disabled {{
    color: {FAINT};
    background-color: #0F1522;
    border-color: #1A2334;
}}
QPushButton#ghost {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {MUTED};
    font-weight: 600;
    padding: 6px 10px;
}}
QPushButton#ghost:hover {{
    background-color: {SURFACE_2};
    color: {TEXT};
}}
QPushButton#ghost:disabled {{ color: #3B4559; background: transparent; }}
QPushButton#ghostAccent {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {ACCENT};
    font-weight: 600;
    padding: 6px 10px;
}}
QPushButton#ghostAccent:hover {{ background-color: rgba(245, 185, 66, 0.10); color: {ACCENT_HOVER}; }}
QPushButton#ghostAccent:disabled {{ color: #4A4128; background: transparent; }}

QPushButton#primary {{
    background-color: {ACCENT};
    border: 1px solid {ACCENT};
    border-radius: 10px;
    color: {ON_ACCENT};
    font-size: 11.5pt;
    font-weight: 700;
    padding: 10px 26px;
}}
QPushButton#primary:hover {{ background-color: {ACCENT_HOVER}; border-color: {ACCENT_HOVER}; }}
QPushButton#primary:pressed {{ background-color: {ACCENT_PRESSED}; }}
QPushButton#primary:disabled {{
    background-color: #3A3018;
    border-color: #3A3018;
    color: #8D7640;
}}
QPushButton#danger {{
    background-color: transparent;
    border: 1px solid #5B2B2B;
    color: #F87171;
}}
QPushButton#danger:hover {{ background-color: rgba(248, 113, 113, 0.12); border-color: #B04141; color: #FCA5A5; }}
QPushButton#danger:disabled {{ background-color: transparent; border-color: #2A2330; color: #6B4A4A; }}

/* filter chips */
QPushButton#filter {{
    background-color: transparent;
    border: 1px solid {BORDER};
    border-radius: 15px;
    padding: 5px 14px;
    color: {MUTED};
    font-size: 9pt;
    font-weight: 600;
}}
QPushButton#filter:hover {{ color: {TEXT}; border-color: {BORDER_STRONG}; }}
QPushButton#filter:checked {{
    background-color: rgba(245, 185, 66, 0.12);
    border-color: {ACCENT};
    color: {ACCENT};
}}

/* ---- inputs ---------------------------------------------------------- */
QLineEdit, QSpinBox, QComboBox {{
    background-color: {BG_DEEP};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px 10px;
    color: {TEXT};
    selection-background-color: {ACCENT};
    selection-color: {ON_ACCENT};
}}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover {{ border-color: {BORDER_STRONG}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QLineEdit#username {{
    background-color: {SURFACE};
    border: 1px solid {BORDER_STRONG};
    border-radius: 10px;
    padding: 0px 16px;
    color: {TEXT};
    font-size: 15pt;
    font-weight: 600;
}}
QLineEdit#username:focus {{ border: 1px solid {ACCENT}; background-color: #0E1726; }}
QLineEdit#search {{
    border-radius: 15px;
    padding: 5px 12px;
    font-size: 9pt;
}}
QComboBox {{ padding-right: 28px; font-weight: 600; color: {TEXT_SOFT}; }}
QComboBox::drop-down {{
    border: none;
    width: 28px;
    subcontrol-origin: padding;
    subcontrol-position: center right;
}}
QComboBox::down-arrow {{ image: url({chevron_down}); width: 12px; height: 8px; }}
QComboBox QAbstractItemView {{
    background-color: {SURFACE_2};
    border: 1px solid {BORDER_STRONG};
    border-radius: 8px;
    padding: 4px;
    selection-background-color: {SURFACE_3};
    selection-color: {TEXT};
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    min-height: 28px;
    padding: 2px 10px;
    border-radius: 5px;
    color: {TEXT_SOFT};
}}
QComboBox QAbstractItemView::item:selected {{
    background-color: {SURFACE_3};
    color: {TEXT};
}}
QSpinBox {{ padding-right: 26px; }}
QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border;
    width: 22px;
    height: 15px;
    border: none;
    background: transparent;
}}
QSpinBox::up-button {{ subcontrol-position: top right; margin: 3px 4px 0px 0px; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; margin: 0px 4px 3px 0px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background-color: {SURFACE_3}; border-radius: 4px; }}
QSpinBox::up-arrow {{ image: url({chevron_up}); width: 9px; height: 6px; }}
QSpinBox::down-arrow {{ image: url({chevron_down}); width: 9px; height: 6px; }}
QCheckBox {{ color: {MUTED}; spacing: 8px; font-size: 9.5pt; }}
QCheckBox:hover {{ color: {TEXT_SOFT}; }}
QCheckBox::indicator {{
    width: 16px; height: 16px;
    border: 1px solid {BORDER_STRONG};
    border-radius: 5px;
    background-color: {BG_DEEP};
}}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{ background-color: {ACCENT}; border-color: {ACCENT}; image: url({check}); }}

/* ---- cards ----------------------------------------------------------- */
QFrame#card {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QFrame#stat {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QLabel#statValue {{ font-size: 20pt; font-weight: 700; color: {TEXT}; }}
QLabel#statLabel {{ font-size: 8pt; font-weight: 700; color: {MUTED}; }}
QFrame#divider {{ background-color: {BORDER}; max-height: 1px; min-height: 1px; border: none; }}
QFrame#detailsBar {{
    background-color: #0E1525;
    border-top: 1px solid {BORDER};
    border-bottom-left-radius: 13px;
    border-bottom-right-radius: 13px;
}}
QLabel#detailTitle {{ color: {TEXT}; background: transparent; }}
QLabel#detailText {{ color: {TEXT_SOFT}; background: transparent; }}
QTableCornerButton::section {{ background-color: transparent; border: none; }}

/* ---- progress -------------------------------------------------------- */
QProgressBar {{
    background-color: {SURFACE_2};
    border: none;
    border-radius: 4px;
    height: 8px;
    text-align: center;
}}
QProgressBar::chunk {{
    border-radius: 4px;
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #F0A31E, stop:1 #FFD166);
}}

/* ---- table ----------------------------------------------------------- */
QTableView {{
    background-color: transparent;
    border: none;
    gridline-color: transparent;
    selection-background-color: transparent;
    selection-color: {TEXT};
    alternate-background-color: transparent;
}}
QHeaderView {{ background-color: transparent; border: none; }}
QHeaderView::section {{
    background-color: transparent;
    border: none;
    border-bottom: 1px solid {BORDER};
    color: {FAINT};
    font-size: 8pt;
    font-weight: 700;
    padding: 8px 10px;
    text-align: left;
}}
QHeaderView::section:hover {{ color: {MUTED}; }}
QHeaderView::up-arrow {{ image: url({sort_up}); width: 9px; height: 6px; }}
QHeaderView::down-arrow {{ image: url({sort_down}); width: 9px; height: 6px; }}
QTableCornerButton::section {{ background-color: transparent; border: none; }}
QAbstractScrollArea::corner {{ background: transparent; }}

/* ---- scrollbars ------------------------------------------------------ */
QScrollBar:vertical {{
    background: transparent; width: 10px; margin: 2px 2px 2px 0;
}}
QScrollBar::handle:vertical {{
    background: {BORDER_STRONG}; border-radius: 4px; min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{ background: #3D4C6B; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; }}
QScrollBar::handle:horizontal {{ background: {BORDER_STRONG}; border-radius: 4px; min-width: 32px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}

/* ---- menu / dialogs / tooltips -------------------------------------- */
QMenu {{
    background-color: {SURFACE_2};
    border: 1px solid {BORDER_STRONG};
    border-radius: 10px;
    padding: 6px;
}}
QMenu::item {{ padding: 7px 18px 7px 12px; border-radius: 6px; color: {TEXT_SOFT}; }}
QMenu::item:selected {{ background-color: {SURFACE_3}; color: {TEXT}; }}
QMenu::item:disabled {{ color: {FAINT}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 8px; }}
QToolTip {{
    background-color: {SURFACE_3};
    border: 1px solid {BORDER_STRONG};
    color: {TEXT};
    padding: 5px 8px;
    border-radius: 6px;
}}
QDialog {{ background-color: {BG}; }}
QListWidget {{
    background-color: {BG_DEEP};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 6px;
    outline: none;
}}
QListWidget::item {{ padding: 7px 8px; border-radius: 6px; color: {TEXT_SOFT}; }}
QListWidget::item:hover {{ background-color: {SURFACE_2}; }}
QListWidget::item:selected {{ background-color: rgba(245, 185, 66, 0.12); color: {ACCENT}; }}
QListWidget::indicator {{
    width: 15px; height: 15px; border: 1px solid {BORDER_STRONG}; border-radius: 4px; background: {BG_DEEP};
}}
QListWidget::indicator:checked {{ background-color: {ACCENT}; border-color: {ACCENT}; image: url({check}); }}
QMessageBox {{ background-color: {SURFACE}; }}
QMessageBox QLabel {{ color: {TEXT}; }}

/* ---- tool pages / navigation ----------------------------------------- */
QPushButton#nav {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 7px 13px;
    color: {MUTED};
    font-size: 9.5pt;
    font-weight: 700;
}}
QPushButton#nav:hover {{ background-color: {SURFACE}; color: {TEXT}; }}
QPushButton#nav:checked {{ background-color: rgba(245, 185, 66, 0.13); border-color: rgba(245, 185, 66, 0.55); color: {ACCENT}; }}
QPushButton#aiPill {{
    background-color: rgba(96, 165, 250, 0.10);
    border: 1px solid rgba(96, 165, 250, 0.40);
    border-radius: 17px;
    padding: 4px 14px 4px 6px;
    color: #BFDBFE;
    font-size: 9.5pt;
    font-weight: 700;
}}
QPushButton#aiPill:hover {{ background-color: rgba(96, 165, 250, 0.20); color: #FFFFFF; border-color: #60A5FA; }}
QLabel#pageTitle {{ font-size: 15pt; font-weight: 800; color: {TEXT}; }}
QLabel#sectionTitle {{ font-size: 10pt; font-weight: 700; color: {TEXT}; }}
QLabel#kicker {{ font-size: 8pt; font-weight: 700; color: {MUTED}; }}
QLabel#statusText {{ color: {TEXT_SOFT}; }}
QLabel#pulseDot {{ color: #F87171; font-weight: 800; }}
QFrame#panel {{
    background-color: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#subtle {{
    background-color: #0C1322;
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QFrame#liveBar {{
    background-color: #0E1525;
    border: 1px solid {BORDER_STRONG};
    border-radius: 12px;
}}
QTextBrowser, QPlainTextEdit, QTextEdit {{
    background-color: {BG_DEEP};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 8px;
    color: {TEXT_SOFT};
    selection-background-color: {ACCENT};
    selection-color: {ON_ACCENT};
}}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 12px; background-color: {SURFACE}; top: -1px; }}
QTabBar::tab {{
    background-color: transparent;
    border: 1px solid transparent;
    border-bottom: none;
    padding: 8px 18px;
    margin-right: 4px;
    color: {MUTED};
    font-weight: 700;
    font-size: 9.5pt;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
}}
QTabBar::tab:hover {{ color: {TEXT}; background-color: {SURFACE}; }}
QTabBar::tab:selected {{ color: {ACCENT}; background-color: {SURFACE}; border-color: {BORDER}; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {ACCENT}; width: 14px; height: 14px; margin: -6px 0; border-radius: 7px; }}
QPushButton#chipButton {{
    background-color: {SURFACE_2};
    border: 1px solid {BORDER};
    border-radius: 15px;
    padding: 5px 12px;
    color: {TEXT_SOFT};
    font-size: 9pt;
    font-weight: 600;
}}
QPushButton#chipButton:hover {{ border-color: {ACCENT}; color: {ACCENT}; }}
QPushButton#playButton {{
    background-color: {ACCENT};
    border: 1px solid {ACCENT};
    border-radius: 10px;
    color: {ON_ACCENT};
    font-size: 11pt;
    font-weight: 800;
    padding: 9px 22px;
}}
QPushButton#playButton:hover {{ background-color: {ACCENT_HOVER}; }}
QPushButton#playButton:disabled {{ background-color: #3A3018; border-color: #3A3018; color: #8D7640; }}
QPushButton#favButton {{
    background-color: {SURFACE_2};
    border: 1px solid {BORDER_STRONG};
    border-radius: 9px;
    padding: 8px 14px;
    color: {TEXT_SOFT};
    font-weight: 700;
}}
QPushButton#favButton:hover {{ border-color: {ACCENT}; color: {ACCENT}; }}
QLabel#liveBadge {{ color: #F87171; font-weight: 800; font-size: 9pt; }}
QLabel#photoBox {{ background-color: {BG_DEEP}; border: 1px solid {BORDER}; border-radius: 10px; color: {FAINT}; }}
QListWidget#stationList::item {{ padding: 9px 10px; margin: 3px 0; background-color: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 9px; }}
QListWidget#stationList::item:hover {{ border-color: {BORDER_STRONG}; background-color: {SURFACE_3}; }}
QListWidget#stationList::item:selected {{ border-color: {ACCENT}; background-color: #1B2638; color: {TEXT}; }}
QListWidget#hitList::item {{ padding: 8px 9px; margin: 3px 0; background-color: {SURFACE_2}; border: 1px solid {BORDER}; border-radius: 8px; }}
QListWidget#hitList::item:selected {{ border-color: {ACCENT}; background-color: #1B2638; color: {TEXT}; }}
QListWidget#plainList::item {{ padding: 6px 8px; }}
"""
