"""graphs.py: draws the chosen values as graphs, one below the other, on one time axis."""

from bisect import bisect_left, bisect_right

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QPainter, QPen, QPolygonF

from .time_view import BLUE, BOTTOM, RIGHT, TimeView

NAME_WIDTH = 190       # room at the left for the name and the big number
SCALE_WIDTH = 62       # room for the numbers beside the graph
MOST_POINTS = 200_000  # for each value. Older points are forgotten
BREAK_AFTER = 5.0      # leave a gap in the line if nothing came for this many seconds


class Series:
    """One value over time."""

    def __init__(self, port, message, name, unit):
        self.port, self.message, self.name, self.unit = port, message, name, unit
        self.times, self.values = [], []
        self.text = ""        # the newest value, as text
        self.shown = False    # does it have a graph?

    def add(self, moment, value):
        number = getattr(value, "value", value)  # DBC files can give a number a name
        is_number = isinstance(number, (int, float))
        self.text = short(value) if isinstance(value, (int, float)) else str(value)
        if not is_number:
            return
        if self.times and moment < self.times[-1]:  # the clock started again
            self.times, self.values = [], []
        self.times.append(moment)
        self.values.append(number)
        if len(self.times) > MOST_POINTS:
            del self.times[:MOST_POINTS // 10], self.values[:MOST_POINTS // 10]

    def at(self, moment):
        """The value at a moment, or None if there was none yet."""
        position = bisect_right(self.times, moment) - 1
        return self.values[position] if position >= 0 else None


def short(number):
    """A number that is comfortable to read: 1234, 706, 85.3, 0.125."""
    if isinstance(number, int) or abs(number) >= 100:
        return f"{number:.0f}"
    return f"{number:.1f}" if abs(number) >= 10 else f"{number:.3g}"


class Graphs(TimeView):
    def __init__(self):
        super().__init__(span=30, shortest=0.05, left=NAME_WIDTH + SCALE_WIDTH)
        self.series = []  # the ones to draw
        self.setMinimumSize(520, 260)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self.palette().base())
        if not self.series:
            painter.setPen(self.soft(170))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             "Tick a value on the left to see its graph")
            return
        self.draw_time_axis(painter)
        height = (self.height() - BOTTOM) / len(self.series)
        inside = self.mouse and self.left <= self.mouse.x() <= self.width() - RIGHT
        moment = self.time_at(self.mouse.x()) if inside else None
        for number, series in enumerate(self.series):
            self.draw_lane(painter, series, number * height, height, moment)
        if inside:
            x = int(self.mouse.x())
            painter.setPen(QPen(self.soft(150), 1))
            painter.drawLine(x, 0, x, self.height() - BOTTOM)

    def draw_lane(self, painter, series, top, height, moment):
        normal = painter.font()
        painter.setPen(self.soft(60))
        painter.drawLine(0, int(top + height), self.width(), int(top + height))

        # Left: the name and the number, large enough to read from a distance
        value = series.text if moment is None else None
        if moment is not None:
            number = series.at(moment)
            value = short(number) if number is not None else "–"
        painter.setPen(self.soft(190))
        painter.drawText(QRectF(12, top + 8, NAME_WIDTH - 16, 18), Qt.AlignmentFlag.AlignLeft,
                         painter.fontMetrics().elidedText(series.name, Qt.TextElideMode.ElideRight,
                                                          NAME_WIDTH - 16))
        big = QFont(normal)
        big.setPixelSize(int(min(34, max(16, height * 0.3))))
        big.setBold(True)
        painter.setFont(big)
        painter.setPen(self.palette().text().color())
        width = painter.fontMetrics().horizontalAdvance(value)
        baseline = top + 28 + painter.fontMetrics().ascent()
        painter.drawText(QPointF(12, baseline), value)
        painter.setFont(normal)
        painter.setPen(self.soft(190))
        painter.drawText(QPointF(18 + width, baseline), series.unit)

        first = max(0, bisect_left(series.times, self.left_time) - 1)
        last = bisect_right(series.times, self.right_time) + 1
        times, values = series.times[first:last], series.values[first:last]
        if not times:
            return
        low, high = min(values), max(values)
        if height > 95:
            painter.drawText(QRectF(12, top + height - 24, NAME_WIDTH - 16, 18), Qt.AlignmentFlag.AlignLeft,
                             f"{short(low)} to {short(high)}")
        if high - low < 1e-9:
            low, high = low - 1, high + 1
        space = (high - low) * 0.08
        low, high = low - space, high + space
        graph_top, graph_bottom = top + 10, top + height - 10

        def y_of(v):
            return graph_bottom - (v - low) / (high - low) * (graph_bottom - graph_top)

        for part in (0.1, 0.9) if height < 90 else (0.1, 0.5, 0.9):
            level = low + (high - low) * part
            y = int(y_of(level))
            painter.setPen(self.soft(35))
            painter.drawLine(self.left, y, self.width() - RIGHT, y)
            painter.setPen(self.soft(170))
            painter.drawText(QRectF(NAME_WIDTH, y - 9, SCALE_WIDTH - 8, 18),
                             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, short(float(level)))

        painter.save()
        painter.setClipRect(QRectF(self.left, top, self.width() - self.left - RIGHT, height))
        painter.setPen(QPen(self.color(BLUE), 2))
        for line in self.lines(times, values, y_of):
            if line.size() == 1:
                painter.drawEllipse(line[0], 2, 2)
            painter.drawPolyline(line)
        if moment is not None and series.at(moment) is not None:
            painter.setBrush(self.color(BLUE))
            painter.setPen(QPen(self.palette().base().color(), 2))
            painter.drawEllipse(QPointF(self.x_of(moment), y_of(series.at(moment))), 5, 5)
        painter.restore()

    def lines(self, times, values, y_of):
        """The points to connect. Of many points in one pixel, only the lowest and highest count."""
        lines, line, column = [], QPolygonF(), []
        last_time = times[0]

        def finish_column():
            if column:
                for x, y in sorted({min(column, key=lambda p: p[1]), max(column, key=lambda p: p[1])}):
                    line.append(QPointF(x, y))
                column.clear()

        for moment, value in zip(times, values):
            x = self.x_of(moment)
            if column and int(x) != int(column[0][0]):
                finish_column()
            if moment - last_time > BREAK_AFTER:
                finish_column()
                lines.append(line)
                line = QPolygonF()
            column.append((x, y_of(value)))
            last_time = moment
        finish_column()
        lines.append(line)
        return lines
