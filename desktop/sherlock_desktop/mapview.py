"""A lightweight live map widget for Sherlock Desktop.

Tiles are fetched live from OpenStreetMap (or the configured tile server) in a
background thread and cached in memory.  Pins, parcel outlines and a property
marker are drawn with QPainter.  Supports drag-to-pan, wheel zoom, automatic
fit-to-points and click-on-pin (``pinClicked``).  No QtWebEngine dependency.
"""
from __future__ import annotations

import math
import queue
import threading
from typing import Iterable, Optional

import requests
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath, QPen, QPixmap, QBrush, QFont, QPolygonF
from PySide6.QtWidgets import QWidget

from . import theme

TILE_SIZE = 256
MAX_LAT = 85.05112878
ATTR_TEXT = "© OpenStreetMap contributors"
USER_AGENT = "SherlockApps/1.0 (+https://github.com/chasewyrick/sherlock)"

# Tile server base; tests can point this at a local fixture server.
TILE_BASE = "https://tile.openstreetmap.org"


def _world_px(lat: float, lon: float, zoom: int) -> tuple[float, float]:
    """Web-Mercator pixel coordinates at ``zoom``."""
    lat = max(-MAX_LAT, min(MAX_LAT, lat))
    n = TILE_SIZE * (2 ** zoom)
    x = (lon + 180.0) / 360.0 * n
    s = math.sin(math.radians(lat))
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


def _lat_lon_from_px(x: float, y: float, zoom: int) -> tuple[float, float]:
    n = TILE_SIZE * (2 ** zoom)
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lat, lon


class _TileFetcher:
    """One daemon thread per map view pulling requested tiles (with a tiny cache)."""

    def __init__(self, on_ready):
        self.on_ready = on_ready
        self.queue: "queue.Queue[Optional[tuple[int, int, int]]]" = queue.Queue()
        self.stop_event = threading.Event()
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": USER_AGENT})
        self.thread = threading.Thread(target=self._run, name="sherlock-map-tiles", daemon=True)
        self.thread.start()

    def request(self, z: int, x: int, y: int) -> None:
        self.queue.put((z, x, y))

    def stop(self) -> None:
        self.stop_event.set()
        self.queue.put(None)

    def _run(self) -> None:
        while not self.stop_event.is_set():
            item = self.queue.get()
            if item is None:
                break
            z, x, y = item
            url = f"{TILE_BASE}/{z}/{x}/{y}.png"
            try:
                r = self._session.get(url, timeout=12)
                if r.status_code == 200 and r.content[:2] == b"\x89P":
                    self.on_ready(z, x, y, bytes(r.content))
            except Exception:
                pass


class MapView(QWidget):
    """Interactive OSM tile map with pins/polygons; paints instantly, loads tiles async."""

    pinClicked = Signal(int)

    def __init__(self, parent=None, interactive: bool = True):
        super().__init__(parent)
        self.setMinimumHeight(240)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self._interactive = interactive
        self.center_lat = 35.7796
        self.center_lon = -78.6382
        self.zoom = 11
        self.markers: list[dict] = []      # {lat, lon, label, kind, radius}
        self.polygons: list[list[tuple[float, float]]] = []
        self.highlight_index = -1
        self._tiles: dict[tuple[int, int, int], QPixmap] = {}
        self._failed: set[tuple[int, int, int]] = set()
        self._pending: set[tuple[int, int, int]] = set()
        self._drag_from: Optional[QPoint] = None
        self._drag_moved = False
        self._tile_incoming.connect(self._store_tile)
        self._fetcher = _TileFetcher(self._tile_ready)
        self._attribution_font = QFont("Segoe UI", 7)
        self._status = ""
        self.setToolTip("Live map — drag to pan, scroll to zoom, click a pin for details")

    # ------------------------------------------------------------------ API
    def set_markers(self, markers: Iterable[dict]) -> None:
        self.markers = [dict(m) for m in markers]
        self.highlight_index = -1
        self.update()

    def set_polygons(self, polygons: Iterable[Iterable[tuple[float, float]]]) -> None:
        self.polygons = [[(float(lat), float(lon)) for lat, lon in ring] for ring in polygons if ring]
        self.update()

    def set_view(self, lat: float, lon: float, zoom: Optional[int] = None) -> None:
        self.center_lat, self.center_lon = float(lat), float(lon)
        if zoom is not None:
            self.zoom = max(2, min(18, int(zoom)))
        self.update()

    def fit_points(self, points: Iterable[tuple[float, float]], pad: int = 46, max_zoom: int = 16) -> None:
        """Center and zoom to show every (lat, lon) with some padding."""
        pts = [(float(a), float(b)) for a, b in points if a is not None and b is not None]
        if not pts:
            return
        if len(pts) == 1:
            self.center_lat, self.center_lon = pts[0]
            self.zoom = min(max_zoom, 15)
            self.update()
            return
        min_lat = max(-MAX_LAT, min(p[0] for p in pts))
        max_lat = min(MAX_LAT, max(p[0] for p in pts))
        min_lon = min(p[1] for p in pts)
        max_lon = max(p[1] for p in pts)
        self.center_lat = (min_lat + max_lat) / 2
        self.center_lon = (min_lon + max_lon) / 2
        w = max(1, self.width() - 2 * pad)
        h = max(1, self.height() - 2 * pad)
        for z in range(18, 1, -1):
            x1, y1 = _world_px(max_lat, min_lon, z)
            x2, y2 = _world_px(min_lat, max_lon, z)
            if abs(x2 - x1) <= w and abs(y2 - y1) <= h:
                self.zoom = z
                break
        else:
            self.zoom = 2
        self.zoom = min(self.zoom, max_zoom)
        self.update()

    def clear(self) -> None:
        self.markers = []
        self.polygons = []
        self.highlight_index = -1
        self.update()

    def set_status(self, text: str) -> None:
        self._status = text or ""
        self.update()

    def shutdown(self) -> None:
        self._fetcher.stop()

    # ------------------------------------------------------------ projection
    def _screen_xy(self, lat: float, lon: float) -> tuple[float, float]:
        cx, cy = _world_px(self.center_lat, self.center_lon, self.zoom)
        x, y = _world_px(lat, lon, self.zoom)
        return x - cx + self.width() / 2.0, y - cy + self.height() / 2.0

    def _latlon_at(self, sx: float, sy: float) -> tuple[float, float]:
        cx, cy = _world_px(self.center_lat, self.center_lon, self.zoom)
        return _lat_lon_from_px(cx + sx - self.width() / 2.0, cy + sy - self.height() / 2.0, self.zoom)

    # -------------------------------------------------------------- tile load
    def _tile_ready(self, z: int, x: int, y: int, data: bytes) -> None:
        # Called from the fetcher thread; hop to the GUI thread via a queued signal.
        self._tile_incoming.emit(z, x, y, data)

    _tile_incoming = Signal(int, int, int, bytes)

    def _store_tile(self, z: int, x: int, y: int, data: bytes) -> None:
        pm = QPixmap()
        if pm.loadFromData(data, "PNG"):
            self._tiles[(z, x, y)] = pm
            if len(self._tiles) > 600:
                # drop oldest-ish keys (dict is insertion ordered)
                for key in list(self._tiles.keys())[:100]:
                    self._tiles.pop(key, None)
            self.update()
        self._pending.discard((z, x, y))

    # ----------------------------------------------------------------- paint
    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(theme.SURFACE_2))
        z = max(2, min(18, int(round(self.zoom))))
        cx, cy = _world_px(self.center_lat, self.center_lon, z)
        ox = cx - w / 2.0
        oy = cy - h / 2.0
        x0 = int(math.floor(ox / TILE_SIZE))
        y0 = int(math.floor(oy / TILE_SIZE))
        x1 = int(math.floor((ox + w) / TILE_SIZE))
        y1 = int(math.floor((oy + h) / TILE_SIZE))
        ntiles = 2 ** z
        for ty in range(y0, y1 + 1):
            if ty < 0 or ty >= ntiles:
                continue
            for tx in range(x0, x1 + 1):
                px = tx * TILE_SIZE - ox
                py = ty * TILE_SIZE - oy
                # wrap horizontally
                key = (z, tx % ntiles, ty)
                pm = self._tiles.get(key)
                if pm is not None:
                    p.drawPixmap(int(round(px)), int(round(py)), TILE_SIZE, TILE_SIZE, pm)
                else:
                    if key not in self._pending and key not in self._failed:
                        self._pending.add(key)
                        self._fetcher.request(z, key[1], key[2])
                    p.fillRect(QRectF(px, py, TILE_SIZE, TILE_SIZE), QColor("#111A2B"))
                    p.setPen(QPen(QColor("#16233A"), 1))
                    p.drawRect(QRectF(px, py, TILE_SIZE, TILE_SIZE))

        # Parcel/outline polygons
        for ring in self.polygons:
            if len(ring) < 2:
                continue
            poly = QPolygonF([QPointF(*self._screen_xy(lat, lon)) for lat, lon in ring])
            p.setBrush(QBrush(QColor(245, 194, 66, 36)))
            p.setPen(QPen(QColor(theme.ACCENT), 2.2))
            p.drawPolygon(poly)

        # Markers
        for i, m in enumerate(self.markers):
            lat, lon = m.get("lat"), m.get("lon")
            if lat is None or lon is None:
                continue
            sx, sy = self._screen_xy(float(lat), float(lon))
            if sx < -40 or sy < -40 or sx > w + 40 or sy > h + 40:
                continue
            kind = m.get("kind", "offender")
            selected = i == self.highlight_index
            self._draw_pin(p, sx, sy, kind, selected)

        # Status pill (top-left)
        if self._status:
            fm = p.fontMetrics()
            self._attribution_font = QFont("Segoe UI", 8)
            p.setFont(self._attribution_font)
            tw = p.fontMetrics().horizontalAdvance(self._status) + 16
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(11, 15, 23, 205))
            p.drawRoundedRect(QRectF(8, 8, tw, 22), 7, 7)
            p.setPen(QColor(theme.TEXT_SOFT))
            p.drawText(QRectF(16, 8, tw - 8, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._status)

        # Attribution pill (bottom-right)
        text = (ATTR_TEXT + " · Live OSM tiles")
        self._attribution_font = QFont("Segoe UI", 7)
        p.setFont(self._attribution_font)
        tw = p.fontMetrics().horizontalAdvance(text) + 12
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(11, 15, 23, 190))
        p.drawRoundedRect(QRectF(w - tw - 6, h - 22, tw, 17), 6, 6)
        p.setPen(QColor(theme.TEXT_SOFT))
        p.drawText(QRectF(w - tw - 6, h - 22, tw, 17), Qt.AlignmentFlag.AlignCenter, text)
        p.end()

    def _draw_pin(self, p: QPainter, x: float, y: float, kind: str, selected: bool) -> None:
        colors = {
            "offender": ("#EF4444", "#FCA5A5"), "predator": ("#B91C1C", "#FCA5A5"),
            "property": (theme.ACCENT, "#FDE68A"), "home": ("#38BDF8", "#BAE6FD"),
            "power": ("#F59E0B", "#FDE68A"), "water": ("#22D3EE", "#A5F3FC"),
        }
        fill, ring = colors.get(kind, colors["offender"])
        scale = 1.28 if selected else 1.0
        r = 8.0 * scale
        # lower tip
        path = QPainterPath()
        path.moveTo(x, y)
        path.cubicTo(x - r * 0.55, y - r * 0.9, x - r, y - r * 1.25, x - r, y - r * 1.9)
        path.arcTo(QRectF(x - r, y - r * 2.9, r * 2, r * 2), 180, -180)
        path.cubicTo(x + r, y - r * 1.25, x + r * 0.55, y - r * 0.9, x, y)
        path.closeSubpath()
        p.setPen(QPen(QColor("#0B0F17"), 2.0 if not selected else 2.8))
        p.setBrush(QColor(fill))
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QPointF(x, y - r * 1.9), r * 0.36, r * 0.36)
        if selected:
            p.setPen(QPen(QColor(ring), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(x, y - r * 1.9), r * 1.35, r * 1.35)

    # --------------------------------------------------------------- events
    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self.update()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._interactive:
            self._drag_from = event.position().toPoint()
            self._drag_moved = False
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._drag_from is not None and self._interactive:
            pos = event.position().toPoint()
            dx, dy = pos.x() - self._drag_from.x(), pos.y() - self._drag_from.y()
            if abs(dx) + abs(dy) > 2:
                self._drag_moved = True
                z = max(2, min(18, int(round(self.zoom))))
                cx, cy = _world_px(self.center_lat, self.center_lon, z)
                self.center_lat, self.center_lon = _lat_lon_from_px(cx - dx, cy - dy, z)
                self._drag_from = pos
                self.update()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._drag_from is not None:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self._drag_from = None
            if not self._drag_moved:
                self._handle_click(event.position())
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._interactive:
            lat, lon = self._latlon_at(event.position().x(), event.position().y())
            QDesktopServices.openUrl(QUrl(f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=16/{lat:.5f}/{lon:.5f}"))
        super().mouseDoubleClickEvent(event)

    def wheelEvent(self, event):  # noqa: N802
        if not self._interactive:
            return
        delta = 1 if event.angleDelta().y() > 0 else -1
        self.zoom = max(2, min(18, int(round(self.zoom)) + delta))
        self.update()
        event.accept()

    def _handle_click(self, pos: QPointF) -> None:
        best, best_d = -1, 18.0
        for i, m in enumerate(self.markers):
            if m.get("lat") is None or m.get("lon") is None:
                continue
            sx, sy = self._screen_xy(float(m["lat"]), float(m["lon"]))
            d = math.hypot(sx - pos.x(), sy - (pos.y() - 8))
            if d < best_d:
                best, best_d = i, d
        if best >= 0:
            self.highlight_index = best
            self.update()
            self.pinClicked.emit(best)
