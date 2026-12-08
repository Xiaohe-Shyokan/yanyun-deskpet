"""Draw small original props around the placeholder lantern."""

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF

PROPS = {
    "study": QRectF(31, 99, 82, 39),
    "work": QRectF(24, 99, 96, 41),
    "rest": QRectF(34, 115, 76, 24),
}


def tint_frame(frame: Image.Image, offset: int) -> Image.Image:
    if not offset:
        return frame
    hue, saturation, brightness = frame.convert("RGB").convert("HSV").split()
    shifted = hue.point([(value + offset) % 256 for value in range(256)])
    result = Image.merge("HSV", (shifted, saturation, brightness)).convert("RGBA")
    result.putalpha(frame.getchannel("A"))
    return result


def _polygon(painter: QPainter, points: list[tuple[float, float]]) -> None:
    painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))


def _book(painter: QPainter, turn: float) -> None:
    painter.setPen(QPen(QColor("#3d2824"), 1.8))
    painter.setBrush(QColor("#ba7453"))
    _polygon(painter, [(40, 109), (72, 114), (104, 109), (111, 132), (72, 137), (33, 132)])
    painter.setBrush(QColor("#fff2d8"))
    _polygon(painter, [(43, 104), (72, 110), (101, 104), (107, 128), (72, 134), (37, 128)])
    painter.drawLine(QPointF(72, 110), QPointF(72, 132))
    painter.setPen(QPen(QColor("#c69879"), 1.3))
    for y in (114, 119, 124):
        painter.drawLine(QPointF(46, y - 2), QPointF(65, y + 2))
        painter.drawLine(QPointF(79, y + 2), QPointF(98, y - 2))
    if turn > 0:
        painter.setPen(QPen(QColor("#a88367"), 1.1))
        painter.setBrush(QColor("#fff8e6"))
        edge = 101 - 58 * turn
        lift = 16 * (1 - abs(2 * turn - 1))
        _polygon(painter, [(72, 110), (edge, 104 - lift), (edge, 129 - lift / 2), (72, 134)])


def _keyboard(painter: QPainter, hand: int) -> None:
    painter.setPen(QPen(QColor("#442c26"), 1.8))
    painter.setBrush(QColor("#ab6a49"))
    painter.drawRoundedRect(QRectF(25, 119, 94, 19), 4, 4)
    painter.setBrush(QColor("#54413f"))
    painter.drawRoundedRect(QRectF(36, 113, 72, 18), 3, 3)
    painter.setPen(Qt.PenStyle.NoPen)
    for row in range(2):
        for column in range(9):
            side = -1 if column < 4 else 1
            painter.setBrush(QColor("#ffd59d" if hand == side else "#a88d85"))
            painter.drawRoundedRect(QRectF(41 + column * 7, 116 + row * 6, 5, 4), 1, 1)
    painter.setBrush(QColor("#eba76b"))
    painter.drawEllipse(QRectF(49, 105 + (4 if hand == -1 else 0), 12, 9))
    painter.drawEllipse(QRectF(83, 105 + (4 if hand == 1 else 0), 12, 9))


def draw_prop(painter: QPainter, scene: str, turn: float, hand: int) -> None:
    if scene == "study":
        _book(painter, turn)
    elif scene == "work":
        _keyboard(painter, hand)
    elif scene == "rest":
        painter.setPen(QPen(QColor("#695269"), 1.6))
        painter.setBrush(QColor("#d8a8c3"))
        painter.drawRoundedRect(QRectF(35, 117, 74, 20), 10, 10)
        painter.drawLine(QPointF(43, 131), QPointF(101, 131))
