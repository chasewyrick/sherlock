"""Generate the AI Lawyer avatar icon used across Sherlock Desktop.

Drawn procedurally with QPainter (no external art assets) so the icon always
matches the app's navy + gold theme. Output: desktop/assets/lawyer.png (256px).
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)


def draw_lawyer(size: int = 256) -> QImage:
    s = float(size)
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # --- rounded tile background -------------------------------------------
    tile = QPainterPath()
    tile.addRoundedRect(QRectF(0, 0, s, s), s * 0.23, s * 0.23)
    bg = QLinearGradient(0, 0, 0, s)
    bg.setColorAt(0.0, QColor("#22365B"))
    bg.setColorAt(0.55, QColor("#14213A"))
    bg.setColorAt(1.0, QColor("#0A1020"))
    p.fillPath(tile, QBrush(bg))
    p.save()
    p.setClipPath(tile)
    glow = QRadialGradient(QPointF(s * 0.5, s * 0.36), s * 0.62)
    glow.setColorAt(0.0, QColor(245, 185, 66, 60))
    glow.setColorAt(1.0, QColor(245, 185, 66, 0))
    p.fillRect(QRectF(0, 0, s, s), QBrush(glow))

    # --- suit / shoulders --------------------------------------------------
    suit = QPainterPath()
    suit.moveTo(s * 0.03, s * 1.02)
    suit.cubicTo(s * 0.06, s * 0.76, s * 0.22, s * 0.65, s * 0.37, s * 0.61)
    suit.lineTo(s * 0.63, s * 0.61)
    suit.cubicTo(s * 0.78, s * 0.65, s * 0.94, s * 0.76, s * 0.97, s * 1.02)
    suit.closeSubpath()
    suit_brush = QLinearGradient(0, s * 0.6, 0, s)
    suit_brush.setColorAt(0.0, QColor("#2C4268"))
    suit_brush.setColorAt(1.0, QColor("#17253E"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(suit_brush))
    p.drawPath(suit)

    # lapels (darker panels)
    lapel_l = QPolygonF([QPointF(s * 0.37, s * 0.61), QPointF(s * 0.485, s * 0.66),
                         QPointF(s * 0.50, s * 0.95), QPointF(s * 0.30, s * 1.0),
                         QPointF(s * 0.22, s * 1.0)])
    lapel_r = QPolygonF([QPointF(s * 0.63, s * 0.61), QPointF(s * 0.515, s * 0.66),
                         QPointF(s * 0.50, s * 0.95), QPointF(s * 0.70, s * 1.0),
                         QPointF(s * 0.78, s * 1.0)])
    p.setBrush(QColor("#1A2A45"))
    p.drawPolygon(lapel_l)
    p.drawPolygon(lapel_r)
    p.setPen(QPen(QColor(245, 185, 66, 70), max(1.0, s * 0.006)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawLine(QPointF(s * 0.37, s * 0.61), QPointF(s * 0.50, s * 0.95))
    p.drawLine(QPointF(s * 0.63, s * 0.61), QPointF(s * 0.50, s * 0.95))

    # --- shirt + tie -------------------------------------------------------
    pocket = QPolygonF([QPointF(s * 0.50, s * 0.62), QPointF(s * 0.68, s * 0.97),
                        QPointF(s * 0.76, s * 1.02), QPointF(s * 0.50, s * 1.02)])
    shirt = QLinearGradient(0, s * 0.6, 0, s)
    shirt.setColorAt(0.0, QColor("#FFFFFF"))
    shirt.setColorAt(1.0, QColor("#CFD9EA"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(shirt))
    p.drawPolygon(QPolygonF([QPointF(s * 0.50, s * 0.62), QPointF(s * 0.41, s * 0.63),
                             QPointF(s * 0.50, s * 0.88)]))
    p.drawPolygon(QPolygonF([QPointF(s * 0.50, s * 0.62), QPointF(s * 0.59, s * 0.63),
                             QPointF(s * 0.50, s * 0.88)]))
    # tie knot + blade
    p.setBrush(QColor("#FFD166"))
    p.drawPolygon(QPolygonF([QPointF(s * 0.462, s * 0.645), QPointF(s * 0.538, s * 0.645),
                             QPointF(s * 0.522, s * 0.70), QPointF(s * 0.478, s * 0.70)]))
    tie = QLinearGradient(0, s * 0.68, 0, s * 0.95)
    tie.setColorAt(0.0, QColor("#F5B942"))
    tie.setColorAt(1.0, QColor("#D9961F"))
    p.setBrush(QBrush(tie))
    p.drawPolygon(QPolygonF([QPointF(s * 0.478, s * 0.70), QPointF(s * 0.522, s * 0.70),
                             QPointF(s * 0.558, s * 0.865), QPointF(s * 0.50, s * 0.955),
                             QPointF(s * 0.442, s * 0.865)]))
    p.setPen(QPen(QColor(120, 75, 10, 130), max(1.0, s * 0.005)))
    p.drawLine(QPointF(s * 0.482, s * 0.74), QPointF(s * 0.52, s * 0.86))

    # --- neck + head -------------------------------------------------------
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#D9A273"))
    p.drawRoundedRect(QRectF(s * 0.435, s * 0.49, s * 0.13, s * 0.16), s * 0.04, s * 0.04)
    p.setBrush(QColor("#E7B88C"))
    p.drawEllipse(QRectF(s * 0.432, s * 0.57, s * 0.136, s * 0.075))

    # ears
    p.setBrush(QColor("#E7B78B"))
    p.drawEllipse(QRectF(s * 0.300, s * 0.335, s * 0.055, s * 0.085))
    p.drawEllipse(QRectF(s * 0.645, s * 0.335, s * 0.055, s * 0.085))

    # face
    face_rect = QRectF(s * 0.315, s * 0.175, s * 0.37, s * 0.43)
    skin = QLinearGradient(0, s * 0.17, 0, s * 0.61)
    skin.setColorAt(0.0, QColor("#F7D2AD"))
    skin.setColorAt(1.0, QColor("#E3AF80"))
    p.setBrush(QBrush(skin))
    p.drawEllipse(face_rect)

    # hair: full cap, then carve the forehead with a skin-colored ellipse
    hair = QPainterPath()
    hair.addEllipse(QRectF(s * 0.295, s * 0.115, s * 0.41, s * 0.33))
    p.save()
    clip = QPainterPath()
    clip.addRect(QRectF(s * 0.28, s * 0.10, s * 0.44, s * 0.33))
    p.setClipPath(clip, Qt.ClipOperation.IntersectClip)
    p.fillPath(hair, QColor("#2B1D16"))
    p.restore()
    # re-draw forehead/face over the hair cap's lower portion
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(skin))
    p.drawEllipse(QRectF(s * 0.325, s * 0.23, s * 0.35, s * 0.375))
    # side part swoosh
    part = QPainterPath()
    part.moveTo(s * 0.345, s * 0.30)
    part.cubicTo(s * 0.365, s * 0.205, s * 0.51, s * 0.185, s * 0.60, s * 0.225)
    part.cubicTo(s * 0.64, s * 0.243, s * 0.665, s * 0.29, s * 0.675, s * 0.33)
    part.cubicTo(s * 0.63, s * 0.27, s * 0.56, s * 0.245, s * 0.50, s * 0.245)
    part.cubicTo(s * 0.44, s * 0.245, s * 0.39, s * 0.265, s * 0.345, s * 0.30)
    part.closeSubpath()
    p.setBrush(QColor("#3A281E"))
    p.drawPath(part)
    # sideburns
    p.setBrush(QColor("#2B1D16"))
    p.drawRoundedRect(QRectF(s * 0.305, s * 0.30, s * 0.035, s * 0.115), s * 0.015, s * 0.015)
    p.drawRoundedRect(QRectF(s * 0.66, s * 0.30, s * 0.035, s * 0.115), s * 0.015, s * 0.015)
    # ears again on top of hair
    p.setBrush(QColor("#E7B78B"))
    p.drawEllipse(QRectF(s * 0.300, s * 0.36, s * 0.05, s * 0.08))
    p.drawEllipse(QRectF(s * 0.65, s * 0.36, s * 0.05, s * 0.08))

    # eyebrows
    p.setPen(QPen(QColor("#2B1D16"), s * 0.016, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(s * 0.398, s * 0.365), QPointF(s * 0.452, s * 0.355))
    p.drawLine(QPointF(s * 0.548, s * 0.355), QPointF(s * 0.602, s * 0.365))

    # eyes
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QRectF(s * 0.398, s * 0.39, s * 0.055, s * 0.038))
    p.drawEllipse(QRectF(s * 0.547, s * 0.39, s * 0.055, s * 0.038))
    p.setBrush(QColor("#3B2A1E"))
    p.drawEllipse(QRectF(s * 0.419, s * 0.396, s * 0.022, s * 0.024))
    p.drawEllipse(QRectF(s * 0.559, s * 0.396, s * 0.022, s * 0.024))
    p.setBrush(QColor("#FFFFFF"))
    p.drawEllipse(QRectF(s * 0.426, s * 0.400, s * 0.007, s * 0.007))
    p.drawEllipse(QRectF(s * 0.566, s * 0.400, s * 0.007, s * 0.007))

    # glasses (thin rounded frames for the lawyer look)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor("#1B2333"), s * 0.014))
    p.drawRoundedRect(QRectF(s * 0.375, s * 0.372, s * 0.105, s * 0.078), s * 0.028, s * 0.028)
    p.drawRoundedRect(QRectF(s * 0.52, s * 0.372, s * 0.105, s * 0.078), s * 0.028, s * 0.028)
    p.drawLine(QPointF(s * 0.48, s * 0.402), QPointF(s * 0.52, s * 0.402))
    p.drawLine(QPointF(s * 0.375, s * 0.398), QPointF(s * 0.325, s * 0.392))
    p.drawLine(QPointF(s * 0.625, s * 0.398), QPointF(s * 0.675, s * 0.392))

    # nose + smile
    p.setPen(QPen(QColor("#C98F63"), s * 0.012, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawLine(QPointF(s * 0.50, s * 0.425), QPointF(s * 0.492, s * 0.462))
    p.drawLine(QPointF(s * 0.492, s * 0.462), QPointF(s * 0.512, s * 0.466))
    p.setPen(QPen(QColor("#8A4B32"), s * 0.016, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    smile = QPainterPath()
    smile.moveTo(s * 0.452, s * 0.515)
    smile.cubicTo(s * 0.48, s * 0.548, s * 0.522, s * 0.548, s * 0.552, s * 0.512)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(smile)
    # cheek warmth
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(235, 140, 110, 26))
    p.drawEllipse(QRectF(s * 0.36, s * 0.455, s * 0.07, s * 0.045))
    p.drawEllipse(QRectF(s * 0.57, s * 0.455, s * 0.07, s * 0.045))

    # --- scales of justice badge (bottom-right) ----------------------------
    bc = QPointF(s * 0.775, s * 0.775)
    br = s * 0.175
    badge = QRadialGradient(QPointF(bc.x() - br * 0.3, bc.y() - br * 0.35), br * 1.6)
    badge.setColorAt(0.0, QColor("#FFE08A"))
    badge.setColorAt(0.55, QColor("#F5B942"))
    badge.setColorAt(1.0, QColor("#C8881B"))
    p.setPen(QPen(QColor("#0B1220"), s * 0.022))
    p.setBrush(QBrush(badge))
    p.drawEllipse(bc, br, br)
    # scales glyph
    ink = QColor("#1B2333")
    p.setPen(QPen(ink, s * 0.017, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    top = bc.y() - br * 0.42
    p.drawLine(QPointF(bc.x(), top), QPointF(bc.x(), bc.y() + br * 0.52))
    p.drawLine(QPointF(bc.x() - br * 0.55, top), QPointF(bc.x() + br * 0.55, top))
    p.drawLine(QPointF(bc.x() - br * 0.30, bc.y() + br * 0.52), QPointF(bc.x() + br * 0.30, bc.y() + br * 0.52))
    p.drawEllipse(QPointF(bc.x(), top), br * 0.08, br * 0.08)
    for side in (-1, 1):
        px = bc.x() + side * br * 0.50
        p.drawLine(QPointF(px, top), QPointF(px - br * 0.20, top + br * 0.34))
        p.drawLine(QPointF(px, top), QPointF(px + br * 0.20, top + br * 0.34))
        pan = QPainterPath()
        pan.moveTo(px - br * 0.22, top + br * 0.34)
        pan.quadTo(px, top + br * 0.62, px + br * 0.22, top + br * 0.34)
        pan.closeSubpath()
        p.setBrush(ink)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPath(pan)
        p.setPen(QPen(ink, s * 0.017, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))

    # --- gold rim highlight ------------------------------------------------
    p.restore()
    p.setBrush(Qt.BrushStyle.NoBrush)
    rim = QLinearGradient(0, 0, s, s)
    rim.setColorAt(0.0, QColor(255, 255, 255, 70))
    rim.setColorAt(0.45, QColor(255, 255, 255, 8))
    rim.setColorAt(1.0, QColor(245, 185, 66, 110))
    p.setPen(QPen(QBrush(rim), max(1.5, s * 0.018)))
    p.drawRoundedRect(QRectF(s * 0.012, s * 0.012, s * 0.976, s * 0.976), s * 0.22, s * 0.22)
    p.end()
    return img


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    root = Path(__file__).resolve().parents[2]
    out = root / "desktop" / "assets" / "lawyer.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img = draw_lawyer(256)
    if not img.save(str(out), "PNG"):
        print("failed to save", out)
        return 1
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
