"""dashboard_tab.py: dials and warning lights, like the dashboard of a truck or car."""

import json
import math
from dataclasses import asdict, replace

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget)

from ..dashboard import DIALS, LIGHTS, MOST_DIALS, SCALES, Dashboard, Dial, known_units
from .graphs import short
from .time_view import BLUE, round_step
from .widgets import button, choice, field, row, saved_file

LIGHT_COLORS = {"red": ("#d03b3b", "#ffffff"), "amber": ("#fab219", "#1c1a14")}  # (lamp, sign on it)
START, SWEEP = 225, 270  # the scale starts at the lower left and turns 270 degrees


def bold(painter, pixels):
    font = QFont(painter.font())
    font.setPixelSize(int(pixels))
    font.setBold(True)
    return font


class DialView(QWidget):
    """One round dial."""
    clicked = Signal()

    def __init__(self, dashboard, dial):
        super().__init__()
        self.dashboard, self.dial = dashboard, dial
        self.setMinimumSize(180, 150)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to change or remove this dial")

    def mouseReleaseEvent(self, _event):
        self.clicked.emit()

    def ink(self, strength=255):
        c = self.palette().text().color()
        c.setAlpha(strength)
        return c

    def angle(self, number):
        """Where a number is on the scale, in degrees. The needle stops at both ends."""
        d = self.dial
        share = (number - d.lowest) / (d.highest - d.lowest)
        return START - SWEEP * min(max(share, 0), 1)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(self.palette().base())
        painter.setPen(self.ink(40))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        d = self.dial
        value, warning = self.dashboard.value(d.name), self.dashboard.warning(d)
        center = QPointF(self.width() / 2, 40 + (self.height() - 48) * 0.54)
        radius = min(self.width() / 2 - 14, (self.height() - 48) * 0.54)

        painter.setPen(self.ink(200))
        painter.drawText(QRectF(0, 9, self.width(), 20), Qt.AlignmentFlag.AlignCenter, d.name)
        self.draw_scale(painter, center, radius)
        if value is not None:
            self.draw_needle(painter, center, radius, self.angle(value))

        # The number, and below it the unit or a warning
        painter.setPen(self.ink() if value is not None else self.ink(120))
        normal = painter.font()
        painter.setFont(bold(painter, max(20, radius * 0.27)))
        top = center.y() + radius * 0.3
        box = QRectF(center.x() - radius, top, 2 * radius, radius * 0.32)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "–" if value is None else short(value))
        painter.setFont(normal)
        below = QRectF(center.x() - radius, box.bottom(), 2 * radius, 20)
        if warning:
            text = f"⚠ {warning}"
            width = painter.fontMetrics().horizontalAdvance(text) + 18
            lamp, sign = LIGHT_COLORS["red"]
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(lamp))
            painter.drawRoundedRect(QRectF(center.x() - width / 2, below.top(), width, 20), 10, 10)
            painter.setPen(QColor(sign))
            painter.drawText(below, Qt.AlignmentFlag.AlignCenter, text)
        else:
            painter.setPen(self.ink(170))
            painter.drawText(below, Qt.AlignmentFlag.AlignCenter, "no data" if value is None else d.unit)

    def draw_scale(self, painter, center, radius):
        d = self.dial
        band = max(7, radius * 0.09)
        ring = QRectF(center.x() - radius + band / 2, center.y() - radius + band / 2,
                      2 * radius - band, 2 * radius - band)

        def arc(first, last, color):
            painter.setPen(QPen(color, band, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap))
            start, end = self.angle(first), self.angle(last)
            painter.drawArc(ring, int(start * 16), int((end - start) * 16))

        painter.setBrush(Qt.BrushStyle.NoBrush)
        arc(d.lowest, d.highest, self.ink(38))
        red = QColor(LIGHT_COLORS["red"][0])
        if d.warn_below is not None and d.warn_below > d.lowest:
            arc(d.lowest, min(d.warn_below, d.highest), red)
        if d.warn_above is not None and d.warn_above < d.highest:
            arc(max(d.warn_above, d.lowest), d.highest, red)

        step = round_step((d.highest - d.lowest) / 9)
        number = math.ceil(d.lowest / step) * step
        while number <= d.highest + step * 0.001:
            turn = math.radians(self.angle(number))
            way = QPointF(math.cos(turn), -math.sin(turn))
            painter.setPen(QPen(self.ink(150), 1.5))
            painter.drawLine(center + way * (radius - band - 2), center + way * (radius - band - 8))
            place = center + way * (radius - band - 26)
            painter.setPen(self.ink(190))
            painter.drawText(QRectF(place.x() - 25, place.y() - 9, 50, 18),
                             Qt.AlignmentFlag.AlignCenter, f"{number:g}")
            number += step

    def draw_needle(self, painter, center, radius, angle):
        turn = math.radians(angle)
        way = QPointF(math.cos(turn), -math.sin(turn))
        side = QPointF(-way.y(), way.x())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(BLUE[self.palette().base().color().lightness() < 128]))
        painter.drawPolygon(QPolygonF([center + way * radius * 0.86, center + side * 4.5,
                                       center - way * radius * 0.12, center - side * 4.5]))
        painter.setBrush(self.ink())
        painter.drawEllipse(center, 7, 7)


class LightView(QWidget):
    """One warning light, with its name and "ON", "OK" or "no data"."""

    def __init__(self, dashboard, name):
        super().__init__()
        self.dashboard, self.name = dashboard, name
        self.setMinimumSize(150, 58)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.dashboard.light(self.name)
        lamp, sign = LIGHT_COLORS[LIGHTS[self.name][0]]
        ink = self.palette().text().color()
        faint = QColor(ink)
        faint.setAlpha(110)
        painter.setBrush(self.palette().base())
        painter.setPen(QPen(QColor(lamp), 2) if on else QPen(QColor(ink.red(), ink.green(), ink.blue(), 40), 1))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        circle = QRectF(12, self.height() / 2 - 16, 32, 32)
        painter.setBrush(QColor(lamp) if on else Qt.BrushStyle.NoBrush)
        painter.setPen(Qt.PenStyle.NoPen if on else QPen(faint, 1.5))
        painter.drawEllipse(circle)
        normal = painter.font()
        painter.setPen(QColor(sign) if on else faint)
        painter.setFont(bold(painter, 17))
        painter.drawText(circle, Qt.AlignmentFlag.AlignCenter, {True: "!", False: "✓", None: "–"}[on])
        painter.setFont(normal)
        painter.setPen(ink)
        words = QRectF(54, circle.top() - 3, self.width() - 58, 19)
        painter.drawText(words, Qt.AlignmentFlag.AlignVCenter, self.name)
        if on:
            painter.setFont(bold(painter, painter.fontInfo().pixelSize()))
        else:
            painter.setPen(faint)
        painter.drawText(words.translated(0, 19), Qt.AlignmentFlag.AlignVCenter,
                         {True: "ON", False: "OK", None: "no data"}[on])


class DialSettings(QDialog):
    """The small window that opens when you click a dial, or add one."""
    removed = Signal()

    def __init__(self, parent, dial, dashboard, is_new=False):
        super().__init__(parent)
        self.setWindowTitle("Add a dial" if is_new else "Change this dial")
        self.dashboard = dashboard
        # Every value that the app knows, and every value that came in, such as those of a DBC file
        self.units = {dial.name: dial.unit} | known_units() | {
            name: reading.unit for name, reading in dashboard.readings.items()}
        names = sorted(self.units)
        self.value = choice(names)
        self.value.setCurrentText(dial.name)
        self.value.currentTextChanged.connect(self.value_chosen)
        self.boxes = {name: field(width=110) for name in ("lowest", "highest", "warn_below", "warn_above")}
        self.fill(dial)
        self.problem = QLabel()
        form = QFormLayout(self)
        form.addRow("Show", self.value)
        for text, box in zip(("Scale from", "Scale to", "Warn below (may stay empty)",
                              "Warn above (may stay empty)"), self.boxes.values()):
            form.addRow(text, box)
        form.addRow(self.problem)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.check)
        buttons.rejected.connect(self.reject)
        if not is_new:
            remove = QPushButton("Remove dial")
            remove.clicked.connect(lambda: (self.reject(), self.removed.emit()))
            buttons.addButton(remove, QDialogButtonBox.ButtonRole.DestructiveRole)
        form.addRow(buttons)

    def fill(self, dial):
        for name, box in self.boxes.items():
            number = getattr(dial, name)
            box.setText("" if number is None else f"{number:g}")

    def value_chosen(self, name):
        """Suggest a scale that fits the chosen value."""
        known = next((d for d in DIALS if d.name == name), None)
        if known is None:
            reading = self.dashboard.readings.get(name)
            top = SCALES.get(self.units[name]) or round_step(max(abs(reading.value) * 1.5, 1) if reading else 100)
            known = Dial(name, "", -top if reading and reading.value < 0 else 0, top)
        self.fill(known)

    def check(self):
        name = self.value.currentText()
        try:
            numbers = {key: float(box.text().replace(",", ".")) if box.text().strip() else None
                       for key, box in self.boxes.items()}
        except ValueError:
            self.problem.setText("Please type numbers only.")
            return
        low, high = numbers["lowest"], numbers["highest"]
        if low is None or high is None or not math.isfinite(high - low) or high <= low:
            self.problem.setText('"Scale to" must be higher than "Scale from".')
            return
        self.result_dial = Dial(name, self.units[name], **numbers)
        self.accept()


class DashboardTab(QWidget):
    def __init__(self):
        super().__init__()
        self.dashboard = Dashboard()
        self.load()
        self.lights = [LightView(self.dashboard, name) for name in LIGHTS]
        self.dials = []
        self.place = QVBoxLayout()  # holds the grid of dials
        lights = QGridLayout()
        for number, view in enumerate(self.lights):
            lights.addWidget(view, 0, number)
        layout = QVBoxLayout(self)
        layout.addLayout(lights)
        layout.addLayout(self.place, 1)
        layout.addWidget(row(button("Add dial", self.add_dial), "Click a dial to change or remove it.", None,
                             button("Reset dials", self.reset_dials)))
        self.show_dials()

    def add(self, entry):
        self.dashboard.take(entry)

    def clear(self):
        self.dashboard.clear()

    def refresh(self):
        for view in self.dials + self.lights:
            view.update()

    # --- Changing the dials ---
    def show_dials(self):
        """Lay out the dials again, after one was added or removed."""
        if self.place.count():
            self.place.takeAt(0).widget().deleteLater()
        box = QWidget()
        grid = QGridLayout(box)
        grid.setContentsMargins(0, 0, 0, 0)
        self.dials = [DialView(self.dashboard, dial) for dial in self.dashboard.dials]
        columns = min(3 if len(self.dials) <= 6 else 4, max(1, len(self.dials)))
        for number, view in enumerate(self.dials):
            view.clicked.connect(lambda n=number: self.change_dial(n))
            grid.addWidget(view, number // columns, number % columns)
        if not self.dials:
            grid.addWidget(QLabel("Press Add dial to choose a value.", alignment=Qt.AlignmentFlag.AlignCenter))
        self.place.addWidget(box)

    def add_dial(self):
        if len(self.dashboard.dials) >= MOST_DIALS:
            raise ValueError(f"There is room for {MOST_DIALS} dials. Remove one first.")
        shown = {d.name for d in self.dashboard.dials}
        # Suggest a value that comes in right now and has no dial yet
        names = [n for n in [*self.dashboard.readings, *known_units()] if n not in shown] or [DIALS[0].name]
        settings = DialSettings(self, Dial(names[0], "", 0, 100), self.dashboard, is_new=True)
        settings.value_chosen(names[0])
        settings.accepted.connect(lambda: self.change_dials([*self.dashboard.dials, settings.result_dial]))
        settings.open()

    def change_dials(self, dials):
        self.dashboard.dials = dials
        self.show_dials()
        self.save()

    def change_dial(self, number):
        settings = DialSettings(self, self.dashboard.dials[number], self.dashboard)
        settings.accepted.connect(lambda: self.set_dial(number, settings.result_dial))
        settings.removed.connect(lambda: self.change_dials(
            self.dashboard.dials[:number] + self.dashboard.dials[number + 1:]))
        settings.open()

    def set_dial(self, number, dial):
        self.dashboard.dials[number] = self.dials[number].dial = dial
        self.dials[number].update()
        self.save()

    def reset_dials(self):
        self.change_dials([replace(dial) for dial in DIALS])

    # The dials are kept in a small file, so they are the same next time.
    def save(self):
        saved_file("dials.json").write_text(json.dumps([asdict(d) for d in self.dashboard.dials], indent=2))

    def load(self):
        try:
            dials = [Dial(**item) for item in json.loads(saved_file("dials.json").read_text())]
            if len(dials) <= MOST_DIALS and all(d.highest > d.lowest for d in dials):
                self.dashboard.dials = dials
        except (OSError, ValueError, TypeError):
            pass  # nothing saved yet, or a damaged file
