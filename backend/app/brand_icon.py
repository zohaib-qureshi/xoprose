"""Shared Precision Monolith & Kinetic Ribbon icon renderer matching `XoProseLogo3D.tsx`."""

from __future__ import annotations

from typing import Literal

from PIL import Image
from PySide6 import QtCore, QtGui

IconState = Literal["idle", "recording", "processing"]


def _color(hex_or_rgba: tuple[int, int, int, int]) -> QtGui.QColor:
    return QtGui.QColor(*hex_or_rgba)


def render_brand_qimage(
    size: int = 256,
    *,
    state: IconState = "idle",
    maskable: bool = False,
) -> QtGui.QImage:
    """Render XoProse's squircle monolith housing + interlocking 3D ribbon at `size`x`size`."""
    img = QtGui.QImage(size, size, QtGui.QImage.Format.Format_RGBA8888)
    img.fill(QtCore.Qt.GlobalColor.transparent)

    painter = QtGui.QPainter(img)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)

    scale = size / 120.0
    if maskable:
        # Full-bleed deep anodized teal housing so iOS/Android adaptive masks never clip corners
        full_grad = QtGui.QLinearGradient(0.0, 0.0, float(size), float(size))
        full_grad.setColorAt(0.0, _color((25, 115, 108, 255)))
        full_grad.setColorAt(0.55, _color((17, 83, 79, 255)))
        full_grad.setColorAt(1.0, _color((9, 51, 48, 255)))
        painter.fillRect(0, 0, size, size, full_grad)
        safe_scale = 0.76
        offset = (size * (1.0 - safe_scale)) / 2.0
        painter.translate(offset, offset)
        painter.scale(scale * safe_scale, scale * safe_scale)
    else:
        painter.scale(scale, scale)

    # 1. Subtle 3D plinth + primary squircle housing (matches viewBox 0..120)
    if not maskable:
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        plinth_color = _color((3, 4, 5, 255)) if state == "recording" else _color((6, 34, 32, 255))
        painter.setBrush(plinth_color)
        painter.drawRoundedRect(QtCore.QRectF(4.0, 6.5, 112.0, 112.0), 32.0, 32.0)

        bg_grad = QtGui.QLinearGradient(14.0, 8.0, 106.0, 112.0)
        if state == "recording":
            bg_grad.setColorAt(0.0, _color((27, 32, 39, 255)))
            bg_grad.setColorAt(0.55, _color((17, 21, 26, 255)))
            bg_grad.setColorAt(1.0, _color((7, 9, 11, 255)))
        elif state == "processing":
            bg_grad.setColorAt(0.0, _color((30, 41, 59, 255)))
            bg_grad.setColorAt(0.55, _color((19, 34, 42, 255)))
            bg_grad.setColorAt(1.0, _color((9, 24, 28, 255)))
        else:
            bg_grad.setColorAt(0.0, _color((25, 115, 108, 255)))
            bg_grad.setColorAt(0.55, _color((17, 83, 79, 255)))
            bg_grad.setColorAt(1.0, _color((9, 51, 48, 255)))

        rim_grad = QtGui.QLinearGradient(10.0, 6.0, 110.0, 114.0)
        if state in ("recording", "processing"):
            rim_grad.setColorAt(0.0, _color((45, 212, 191, 165)))
            rim_grad.setColorAt(0.48, _color((255, 255, 255, 28)))
            rim_grad.setColorAt(1.0, _color((0, 0, 0, 215)))
        else:
            rim_grad.setColorAt(0.0, _color((255, 252, 245, 140)))
            rim_grad.setColorAt(0.48, _color((255, 255, 255, 32)))
            rim_grad.setColorAt(1.0, _color((6, 28, 26, 130)))

        painter.setBrush(bg_grad)
        painter.setPen(QtGui.QPen(rim_grad, 2.2))
        painter.drawRoundedRect(QtCore.QRectF(4.0, 4.0, 112.0, 112.0), 32.0, 32.0)

    # 2. Soft internal radial glow
    ambient = QtGui.QRadialGradient(60.0, 60.0, 42.0)
    ambient.setColorAt(0.0, _color((153, 246, 228, 56)))
    ambient.setColorAt(1.0, _color((153, 246, 228, 0)))
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(ambient)
    painter.drawEllipse(QtCore.QPointF(60.0, 60.0), 42.0, 42.0)

    # 3. Organic Lower Arc: M31 35 C42 26, 61 31, 69 49 C76 66, 85 77, 92 84
    under_path = QtGui.QPainterPath(QtCore.QPointF(31.0, 35.0))
    under_path.cubicTo(42.0, 26.0, 61.0, 31.0, 69.0, 49.0)
    under_path.cubicTo(76.0, 66.0, 85.0, 77.0, 92.0, 84.0)

    under_grad = QtGui.QLinearGradient(31.0, 35.0, 92.0, 84.0)
    under_grad.setColorAt(0.0, _color((153, 246, 228, 255)))
    under_grad.setColorAt(0.32, _color((45, 212, 191, 255)))
    under_grad.setColorAt(0.48, _color((11, 79, 74, 255)))
    under_grad.setColorAt(0.68, _color((45, 212, 191, 255)))
    under_grad.setColorAt(1.0, _color((94, 234, 212, 255)))

    under_pen = QtGui.QPen(
        under_grad,
        12.5,
        QtCore.Qt.PenStyle.SolidLine,
        QtCore.Qt.PenCapStyle.RoundCap,
        QtCore.Qt.PenJoinStyle.RoundJoin,
    )
    painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    painter.setPen(under_pen)
    painter.drawPath(under_path)

    # 4. Primary 3D Flow Ribbon: M25 83 C36 93, 52 84, 60 61 C68 38, 84 27, 95 37
    ribbon_path = QtGui.QPainterPath(QtCore.QPointF(25.0, 83.0))
    ribbon_path.cubicTo(36.0, 93.0, 52.0, 84.0, 60.0, 61.0)
    ribbon_path.cubicTo(68.0, 38.0, 84.0, 27.0, 95.0, 37.0)

    # Subtle 3D cast shadow underneath upper ribbon
    shadow_path = QtGui.QPainterPath(ribbon_path)
    shadow_path.translate(0.0, 3.2)
    painter.setPen(
        QtGui.QPen(
            _color((3, 18, 17, 130)),
            14.0,
            QtCore.Qt.PenStyle.SolidLine,
            QtCore.Qt.PenCapStyle.RoundCap,
            QtCore.Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(shadow_path)

    ribbon_grad = QtGui.QLinearGradient(25.0, 83.0, 95.0, 37.0)
    if state == "processing":
        ribbon_grad.setColorAt(0.0, _color((94, 234, 212, 255)))
        ribbon_grad.setColorAt(0.5, _color((240, 253, 250, 255)))
        ribbon_grad.setColorAt(1.0, _color((45, 212, 191, 255)))
    else:
        ribbon_grad.setColorAt(0.0, _color((204, 251, 241, 255)))
        ribbon_grad.setColorAt(0.48, _color((255, 255, 255, 255)))
        ribbon_grad.setColorAt(1.0, _color((240, 253, 250, 255)))

    painter.setPen(
        QtGui.QPen(
            ribbon_grad,
            13.5,
            QtCore.Qt.PenStyle.SolidLine,
            QtCore.Qt.PenCapStyle.RoundCap,
            QtCore.Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(ribbon_path)

    # 5. Subtle specular crest along the upper ribbon
    crest_path = QtGui.QPainterPath(QtCore.QPointF(27.0, 81.0))
    crest_path.cubicTo(37.0, 90.0, 52.0, 82.0, 60.0, 61.0)
    crest_path.cubicTo(68.0, 40.0, 83.0, 30.0, 93.0, 38.0)

    crest_grad = QtGui.QLinearGradient(25.0, 83.0, 95.0, 37.0)
    crest_grad.setColorAt(0.0, _color((255, 255, 255, 46)))
    crest_grad.setColorAt(0.5, _color((255, 255, 255, 216)))
    crest_grad.setColorAt(1.0, _color((255, 255, 255, 46)))
    painter.setPen(
        QtGui.QPen(
            crest_grad,
            2.2,
            QtCore.Qt.PenStyle.SolidLine,
            QtCore.Qt.PenCapStyle.RoundCap,
            QtCore.Qt.PenJoinStyle.RoundJoin,
        )
    )
    painter.drawPath(crest_path)

    # 6. Recording indicator: central coral pearl + corner dot for small tray readability
    if state == "recording":
        painter.setPen(QtCore.Qt.PenStyle.NoPen)
        painter.setBrush(_color((251, 113, 133, 255)))
        painter.drawEllipse(QtCore.QPointF(60.0, 60.0), 8.0, 8.0)
        painter.setBrush(_color((239, 68, 68, 255)))
        painter.drawEllipse(QtCore.QPointF(98.0, 22.0), 11.0, 11.0)

    painter.end()
    return img


def render_brand_qicon(size: int = 64, *, state: IconState = "idle") -> QtGui.QIcon:
    """Return a crisp `QIcon` of the XoProse emblem for System Tray and Qt windows."""
    return QtGui.QIcon(QtGui.QPixmap.fromImage(render_brand_qimage(size=size, state=state)))


def render_brand_pil_image(size: int = 256, *, maskable: bool = False) -> Image.Image:
    """Render the XoProse emblem into a Pillow RGBA Image (for multi-size .ico & PNG export)."""
    qimg = render_brand_qimage(size=size, state="idle", maskable=maskable)
    ptr = qimg.constBits()
    raw = bytes(ptr)[: qimg.sizeInBytes()]
    return Image.frombytes("RGBA", (size, size), raw)
