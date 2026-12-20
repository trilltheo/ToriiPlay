from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import (
    QGraphicsBlurEffect,
    QLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


BG_OBSIDIAN = "#111113"
BG_SURFACE = "#18181b"
BG_HOVER = "#232329"
TEXT_PRIMARY = "#f4f4f5"
TEXT_SECONDARY = "#a1a1aa"
ACCENT_CRIMSON = "#e11d48"


def make_rounded_pixmap(raw_bytes: bytes, width: int, height: int, radius: int = 10) -> QPixmap | None:
    """Decode image bytes, cover-crop at high DPI (2x), and apply crisp rounded corners."""
    img = QImage.fromData(raw_bytes)
    if img.isNull():
        return None

    scale = 2
    tw, th = width * scale, height * scale
    scaled = img.scaled(
        tw, th, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation
    )
    x = max(0, (scaled.width() - tw) // 2)
    y = max(0, (scaled.height() - th) // 2)
    cropped = scaled.copy(x, y, tw, th)

    out = QPixmap(tw, th)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    path = QPainterPath()
    path.addRoundedRect(0, 0, tw, th, radius * scale, radius * scale)
    painter.setClipPath(path)
    painter.drawImage(0, 0, cropped)
    painter.end()

    out.setDevicePixelRatio(scale)
    return out


class FlowLayout(QLayout):
    """Responsive Qt flow layout that smoothly wraps cards on window resize."""

    def __init__(self, parent: QWidget | None = None, margin: int = 0, h_spacing: int = 18, v_spacing: int = 22):
        super().__init__(parent)
        self._items: list = []
        self._h_spacing = h_spacing
        self._v_spacing = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = eff.x()
        y = eff.y()
        line_height = 0

        for item in self._items:
            w = item.sizeHint().width()
            h = item.sizeHint().height()
            next_x = x + w + self._h_spacing
            if next_x - self._h_spacing > eff.right() and line_height > 0:
                x = eff.x()
                y = y + line_height + self._v_spacing
                next_x = x + w + self._h_spacing
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), item.sizeHint()))
            x = next_x
            line_height = max(line_height, h)

        return y + line_height - rect.y() + m.bottom()


class PosterWidget(QWidget):
    """Frameless rounded poster with subtle bottom vignette, corner tag, and hover ring."""

    def __init__(
        self,
        width: int = 180,
        height: int = 258,
        radius: int = 10,
        badge_text: str = "",
        ep_text: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._w = width
        self._h = height
        self._radius = radius
        self._badge = badge_text
        self._ep = ep_text
        self._pixmap: QPixmap | None = None
        self._hovered = False
        self.setFixedSize(width, height)

    def set_pixmap(self, pixmap: QPixmap | None) -> None:
        self._pixmap = pixmap
        self.update()

    def set_hovered(self, hovered: bool) -> None:
        if self._hovered != hovered:
            self._hovered = hovered
            self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        rect = self.rect()
        path = QPainterPath()
        path.addRoundedRect(0.5, 0.5, rect.width() - 1, rect.height() - 1, self._radius, self._radius)
        p.setClipPath(path)

        if self._pixmap and not self._pixmap.isNull():
            p.drawPixmap(0, 0, self._pixmap)
        else:
            p.fillRect(rect, QColor("#1c1c21"))

        # Subtle bottom gradient scrim for legibility
        if self._badge or self._ep:
            grad = QLinearGradient(0, rect.height() * 0.62, 0, rect.height())
            grad.setColorAt(0.0, QColor(0, 0, 0, 0))
            grad.setColorAt(1.0, QColor(0, 0, 0, 175))
            p.fillRect(rect, grad)

        # Bottom-left subtle source tag
        font = QFont("Segoe UI", 8)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        fm = p.fontMetrics()

        if self._badge:
            bw = fm.horizontalAdvance(self._badge) + 14
            bh = 20
            bx, by = 8, rect.height() - bh - 8
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(17, 17, 19, 195))
            p.drawRoundedRect(bx, by, bw, bh, 5, 5)
            p.setPen(QColor("#e4e4e7"))
            p.drawText(QRect(bx, by, bw, bh), Qt.AlignmentFlag.AlignCenter, self._badge)

        if self._ep:
            ew = fm.horizontalAdvance(self._ep) + 14
            eh = 20
            ex, ey = rect.width() - ew - 8, rect.height() - eh - 8
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(225, 29, 72, 220))
            p.drawRoundedRect(ex, ey, ew, eh, 5, 5)
            p.setPen(QColor("#ffffff"))
            p.drawText(QRect(ex, ey, ew, eh), Qt.AlignmentFlag.AlignCenter, self._ep)

        # Hover highlight border (clean, minimal)
        p.setClipping(False)
        if self._hovered:
            pen = p.pen()
            pen.setColor(QColor(255, 255, 255, 110))
            pen.setWidthF(1.6)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(1, 1, rect.width() - 2, rect.height() - 2, self._radius, self._radius)
        else:
            pen = p.pen()
            pen.setColor(QColor(255, 255, 255, 18))
            pen.setWidthF(1.0)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(0.5, 0.5, rect.width() - 1, rect.height() - 1, self._radius, self._radius)
        p.end()


class PosterCard(QWidget):
    """Cinema-style frameless anime card: rounded poster + crisp 2-line title."""

    clicked = Signal(dict)

    def __init__(self, item: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item = item
        self.setFixedSize(180, 306)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        ep_val = item.get("last_episode") or item.get("episode")
        ep_text = f"Сер. {ep_val}" if ep_val else ""

        self.poster = PosterWidget(
            width=180,
            height=258,
            radius=10,
            badge_text=item.get("source_label", ""),
            ep_text=ep_text,
            parent=self,
        )
        lay.addWidget(self.poster)

        title = item.get("title", "Без названия")
        if len(title) > 46:
            title = title[:44] + "…"
        self.title_lbl = QLabel(title, self)
        self.title_lbl.setWordWrap(True)
        self.title_lbl.setFixedHeight(38)
        self.title_lbl.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.title_lbl.setStyleSheet(
            "color: #f4f4f5; font-family: 'Segoe UI'; font-size: 13px; font-weight: 600; background: transparent;"
        )
        lay.addWidget(self.title_lbl)

    def set_poster_bytes(self, raw: bytes) -> None:
        pm = make_rounded_pixmap(raw, 180, 258, radius=10)
        if pm is not None:
            self.poster.set_pixmap(pm)

    def enterEvent(self, event) -> None:
        self.poster.set_hovered(True)
        self.title_lbl.setStyleSheet(
            "color: #ffffff; font-family: 'Segoe UI'; font-size: 13px; font-weight: 600; background: transparent;"
        )
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.poster.set_hovered(False)
        self.title_lbl.setStyleSheet(
            "color: #f4f4f5; font-family: 'Segoe UI'; font-size: 13px; font-weight: 600; background: transparent;"
        )
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.item)
        super().mouseReleaseEvent(event)


class HeroBackdrop(QWidget):
    """Cinema blurred & darkened poster backdrop that fades seamlessly into obsidian."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_image_bytes(self, raw: bytes) -> None:
        img = QImage.fromData(raw)
        if img.isNull():
            self._pixmap = None
            self.update()
            return
        # Downscale + upscale softly for cheap, zero-lag cinema backdrop blur
        small = img.scaled(48, 28, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self._pixmap = QPixmap.fromImage(small)
        self.update()

    def clear_image(self) -> None:
        self._pixmap = None
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = self.rect()
        p.fillRect(rect, QColor(BG_OBSIDIAN))

        if self._pixmap and not self._pixmap.isNull():
            p.setOpacity(0.32)
            p.drawPixmap(rect, self._pixmap)
            p.setOpacity(1.0)

        # Smooth fade into #111113 at bottom and edges
        grad = QLinearGradient(0, 0, 0, rect.height())
        grad.setColorAt(0.0, QColor(17, 17, 19, 90))
        grad.setColorAt(0.65, QColor(17, 17, 19, 200))
        grad.setColorAt(1.0, QColor(17, 17, 19, 255))
        p.fillRect(rect, grad)
        p.end()
