"""time_view.py: the shared part of all graphs: a time axis that you can zoom and drag.

Turn the mouse wheel to zoom, and drag to move back in time. While "end" is None, the picture
follows the newest data.
"""

import math

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

LEFT, RIGHT, BOTTOM = 14, 14, 26  # empty space around the drawing, in pixels

# Checked for good contrast and for color-blind readers: (light screen, dark screen)
BLUE = ("#257de0", "#338ced")
ORANGE = ("#f47230", "#e76624")


def time_text(seconds, step):
    """Choose a unit that is easy to read for this zoom level."""
    if step < 0.0005:
        return f"{seconds * 1_000_000:,.0f} µs"
    if step < 0.5:
        return f"{seconds * 1000:,.4g} ms" if abs(seconds) < 10 else f"{seconds:.3f} s"
    return f"{seconds:,.0f} s"


def round_step(size):
    """The next bigger round number: 1, 2 or 5, with zeros."""
    power = 10 ** math.floor(math.log10(size))
    return next(power * n for n in (1, 2, 5, 10) if power * n >= size)


class TimeView(QWidget):
    moved = Signal()          # the visible time changed because of the mouse

    def __init__(self, span, shortest=0.001, longest=36000, left=LEFT):
        super().__init__()
        self.span = span      # how many seconds are visible
        self.shortest, self.longest = shortest, longest
        self.left = left
        self.end = None       # time at the right edge, or None to follow
        self.newest = 0.0
        self.mouse = None     # where the mouse is, or None
        self.drag = None
        self.setMouseTracking(True)

    # --- Between time and pixels ---
    @property
    def right_time(self):
        return self.newest if self.end is None else self.end

    @property
    def left_time(self):
        return self.right_time - self.span

    @property
    def drawing_width(self):
        return max(1, self.width() - self.left - RIGHT)

    def x_of(self, moment):
        return self.left + (moment - self.left_time) / self.span * self.drawing_width

    def time_at(self, x):
        return self.left_time + (x - self.left) / self.drawing_width * self.span

    # --- The mouse ---
    def wheelEvent(self, event):
        x = event.position().x()
        under_mouse = self.time_at(x)
        factor = 0.8 if event.angleDelta().y() > 0 else 1.25
        self.span = min(max(self.span * factor, self.shortest), self.longest)
        if self.end is not None or self.span < 0.5:  # keep the same moment under the mouse
            share = (x - self.left) / self.drawing_width
            self.end = under_mouse + (1 - share) * self.span
        self.moved.emit()
        self.update()

    def mousePressEvent(self, event):
        self.drag = (event.position().x(), self.right_time)

    def mouseReleaseEvent(self, event):
        was_click = self.drag and abs(event.position().x() - self.drag[0]) < 4
        self.drag = None
        if was_click:
            self.clicked(event.position())

    def mouseMoveEvent(self, event):
        self.mouse = event.position()
        if self.drag and abs(self.mouse.x() - self.drag[0]) >= 4:
            self.end = self.drag[1] - (self.mouse.x() - self.drag[0]) / self.drawing_width * self.span
            self.moved.emit()
        self.update()

    def leaveEvent(self, _event):
        self.mouse = None
        self.update()

    def clicked(self, position):
        """A click without dragging. The Logic tab uses it."""

    # --- Shared drawing ---
    def is_dark(self):
        return self.palette().base().color().lightness() < 128

    def color(self, pair):
        return QColor(pair[self.is_dark()])

    def soft(self, strength=60):
        """The text color, but faint. Used for lines in the background."""
        c = self.palette().text().color()
        c.setAlpha(strength)
        return c

    def draw_time_axis(self, painter, top=0):
        """Lines from top to bottom with the time below them. Shows time before the right edge."""
        step = round_step(self.span / max(2, self.drawing_width / 130))
        bottom = self.height() - BOTTOM
        start = self.zero_time()
        number = math.ceil((self.left_time - start) / step)
        while start + number * step <= self.right_time + step * 0.001:
            moment = number * step
            x = self.x_of(start + moment)
            painter.setPen(self.soft(35))
            painter.drawLine(int(x), top, int(x), bottom)
            painter.setPen(self.soft(170))
            box_left = min(max(int(x) - 60, 0), self.width() - 120)
            side = (Qt.AlignmentFlag.AlignLeft if box_left == 0 else Qt.AlignmentFlag.AlignRight
                    if box_left == self.width() - 120 else Qt.AlignmentFlag.AlignHCenter)
            painter.drawText(box_left, bottom + 5, 120, 18, side, time_text(moment, step))
            number += 1

    def zero_time(self):
        """Which moment is called 0 on the axis."""
        return 0.0
