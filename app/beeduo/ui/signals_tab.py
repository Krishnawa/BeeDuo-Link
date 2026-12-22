"""signals_tab.py: named values such as engine speed, with a graph of the one you click."""

import time
from collections import deque

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QFileDialog, QLabel, QSplitter, QVBoxLayout, QWidget

from .widgets import button, row, set_row, table

SECONDS = 30


class Graph(QWidget):
    """Draws the last 30 seconds of one value."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(180)
        self.title = "Click a value to see its graph"
        self.points = deque()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors = self.palette()
        painter.fillRect(self.rect(), colors.base())
        painter.setPen(colors.text().color())
        painter.drawText(12, 22, self.title)
        if len(self.points) < 2:
            return
        values = [v for _, v in self.points]
        low, high = min(values), max(values)
        if low == high:
            low, high = low - 1, high + 1
        left, top, right, bottom = 80, 36, self.width() - 16, self.height() - 26
        for part in (0, 0.5, 1):  # three lines across, each with its value
            y = bottom - (bottom - top) * part
            painter.setPen(QPen(colors.mid().color(), 1))
            painter.drawLine(left, int(y), right, int(y))
            painter.setPen(colors.text().color())
            painter.drawText(0, int(y) - 8, left - 8, 16, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                             f"{low + (high - low) * part:.5g}")
        painter.drawText(left, self.height() - 8, f"{SECONDS} seconds ago")
        painter.drawText(right - 60, self.height() - 22, 60, 18, Qt.AlignmentFlag.AlignRight, "now")
        now = time.monotonic()
        line = QPolygonF([QPointF(right - (now - t) / SECONDS * (right - left),
                                  bottom - (v - low) / (high - low) * (bottom - top))
                          for t, v in self.points])
        painter.setPen(QPen(colors.highlight().color(), 2))
        painter.drawPolyline(line)


class SignalsTab(QWidget):
    def __init__(self, database):
        super().__init__()
        self.database = database
        self.values = {}  # (port, message, signal) -> [value, unit, points, table row]
        self.chosen = None
        self.table = table(["Port", "Message", "Value name", "Now", "Unit"], stretch=2)
        self.table.setColumnWidth(1, 220)
        self.table.cellClicked.connect(self.clicked)
        self.graph = Graph()
        self.file = QLabel("Common J1939 values are built in. Open a DBC file to name others.")
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.table)
        split.addWidget(self.graph)
        split.setSizes([300, 220])
        layout = QVBoxLayout(self)
        layout.addWidget(row(button("Open DBC file…", self.open), button("Clear", self.clear), self.file, None))
        layout.addWidget(split)

    def open(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open signal names", "", "Signal files (*.dbc *.kcd *.sym *.arxml)")
        if path:
            self.load(path)

    def load(self, path):
        count = self.database.load(path)
        self.file.setText(f"{path.rsplit('/', 1)[-1]}: {count} messages")
        self.clear()

    def clear(self):
        self.values, self.chosen = {}, None
        self.table.setRowCount(0)
        self.graph.points = deque()
        self.graph.title = "Click a value to see its graph"
        self.graph.update()

    def add(self, entry):
        now = time.monotonic()
        for name, value, unit in entry.signals:
            key = (entry.frame.port, entry.name, name)
            if key not in self.values:
                self.values[key] = [value, unit, deque(), len(self.values)]
            line = self.values[key]
            line[0] = value
            if isinstance(value, (int, float)):
                points = line[2]
                # 50 points a second is more than the graph can show
                if not points or now - points[-1][0] >= 0.02:
                    points.append((now, value))
                while now - points[0][0] > SECONDS:
                    points.popleft()

    def clicked(self, number, _column):
        for key, line in self.values.items():
            if line[3] == number:
                self.chosen = key

    def refresh(self):
        for (port, message, name), (value, unit, _, number) in self.values.items():
            text = f"{value:.6g}" if isinstance(value, float) else str(value)
            set_row(self.table, number, [port, message, name, text, unit])
        if self.chosen in self.values:
            value, unit, points, _ = self.values[self.chosen]
            self.graph.title = f"{self.chosen[2]} ({unit})" if unit else self.chosen[2]
            self.graph.points = points
            self.graph.update()
