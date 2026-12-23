"""logic_tab.py: shows messages on a time line, and the bits of one message, like a logic analyzer.

The bits are worked out from the message (see bits.py). They are not a measurement, so this view
cannot show a bad cable, noise or a wrong voltage. That needs a real logic analyzer or oscilloscope.
"""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QLabel, QSplitter, QVBoxLayout, QWidget

from ..bits import can_bits, serial_bits
from ..frames import CanFrame, frame_bits, hex_text
from .time_view import BLUE, BOTTOM, ORANGE, TimeView, time_text
from .widgets import button, choice, row

MOST_BLOCKS = 50_000
SPANS = {"1 ms": 0.001, "10 ms": 0.01, "100 ms": 0.1, "1 second": 1, "10 seconds": 10}
LANE_NAMES = 74  # pixels


@dataclass
class Block:
    """One message on the time line."""
    start: float
    seconds: float
    title: str
    detail: str
    item: object     # the CanFrame or SerialData itself
    settings: object  # the port settings at that time


class TimeLine(TimeView):
    """One lane for each port, with a block for every message."""
    chosen = Signal(object)

    def __init__(self):
        super().__init__(span=0.1, shortest=0.0001, longest=600, left=LANE_NAMES)
        self.lanes = {}  # name -> (start times, blocks)
        self.selected = None
        self.setMinimumHeight(150)

    def add(self, lane, block):
        starts, blocks = self.lanes.setdefault(lane, ([], []))
        if starts and block.start < starts[-1] - 1:  # the clock started again
            starts.clear()
            blocks.clear()
        elif starts and block.start < starts[-1]:
            block.start = starts[-1]
        starts.append(block.start)
        blocks.append(block)
        if len(blocks) > MOST_BLOCKS:
            del starts[:MOST_BLOCKS // 10], blocks[:MOST_BLOCKS // 10]
        self.newest = max(self.newest, block.start + block.seconds)

    def lane_box(self, number):
        height = min(64, (self.height() - BOTTOM - 8) / max(1, len(self.lanes)))
        return 8 + number * height, height

    def visible(self, lane):
        starts, blocks = self.lanes[lane]
        return blocks[max(0, bisect_left(starts, self.left_time) - 1):bisect_right(starts, self.right_time)]

    def block_at(self, position):
        for number, lane in enumerate(sorted(self.lanes)):
            top, height = self.lane_box(number)
            if top <= position.y() < top + height:
                near = [(max(self.x_of(b.start) - position.x(),
                             position.x() - self.x_of(b.start + b.seconds), 0), b) for b in self.visible(lane)]
                best = min(near, key=lambda pair: pair[0], default=(99, None))
                return best[1] if best[0] <= 6 else None
        return None

    def clicked(self, position):
        block = self.block_at(position)
        if block:
            self.selected = block
            self.chosen.emit(block)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().base())
        self.draw_time_axis(painter)
        for number, lane in enumerate(sorted(self.lanes)):
            top, height = self.lane_box(number)
            painter.setPen(self.palette().text().color())
            painter.drawText(QRectF(8, top, LANE_NAMES - 12, height), Qt.AlignmentFlag.AlignVCenter, lane)
            painter.save()
            painter.setClipRect(QRectF(self.left, top, self.width() - self.left, height))
            painter.setPen(self.soft(60))
            painter.drawLine(self.left, int(top + height - 8), self.width(), int(top + height - 8))
            last_x = -1
            for block in self.visible(lane):
                x = self.x_of(block.start)
                width = max(1.5, block.seconds / self.span * self.drawing_width)
                if x + width < last_x + 1 and block is not self.selected:
                    continue  # it would be on top of the previous block
                last_x = x + width
                self.draw_block(painter, block, QRectF(x, top + 6, width, height - 14))
            painter.restore()
        block = self.block_at(self.mouse) if self.mouse and not self.drag else None
        if block:
            self.draw_note(painter, f"{block.title}   {block.detail}   takes {time_text(block.seconds, 1e-5)}")

    def draw_block(self, painter, block, box):
        sent = block.item.sent
        color = self.color(ORANGE if sent else BLUE)
        if box.width() > 8:
            box.setWidth(box.width() - 2)  # a small gap, so two messages do not look like one
        painter.fillRect(box, color)
        if block is self.selected:
            painter.setPen(QPen(self.palette().text().color(), 2))
            painter.drawRect(box)
        text = ("sent " if sent else "") + block.title
        if box.width() > painter.fontMetrics().horizontalAdvance(text):
            painter.setPen(Qt.GlobalColor.black if sent else Qt.GlobalColor.white)
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def draw_note(self, painter, text):
        width = min(painter.fontMetrics().horizontalAdvance(text) + 20, self.width() - 10)
        x = min(max(5, self.mouse.x() + 14), self.width() - width - 5)
        y = self.mouse.y() - 34 if self.mouse.y() > 44 else self.mouse.y() + 20
        box = QRectF(x, y, width, 26)
        painter.fillRect(box, self.palette().toolTipBase())
        painter.setPen(self.soft(120))
        painter.drawRect(box)
        painter.setPen(self.palette().toolTipText().color())
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


class BitView(TimeView):
    """The bits of one message, with the name of each part."""

    def __init__(self):
        super().__init__(span=0.001, shortest=0.00001, longest=1, left=LANE_NAMES)
        self.setMinimumHeight(220)
        self.bits, self.starts, self.is_can = [], [], True

    def show_bits(self, bits, is_can):
        self.bits, self.is_can = bits, is_can
        self.starts, moment = [], 0.0
        for bit in bits:
            self.starts.append(moment)
            moment += bit.seconds
        self.end = moment * 1.01
        self.span = moment * 1.02
        self.longest = max(moment * 1.5, self.shortest)
        self.update()

    def groups(self):
        """Neighbouring bits of the same part: (name, start, end)."""
        found = []
        for bit, start in zip(self.bits, self.starts):
            if found and found[-1][0] == bit.field and bit.field != "Start":
                found[-1][2] = start + bit.seconds
            else:
                found.append([bit.field, start, start + bit.seconds])
        return found

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().base())
        if not self.bits:
            painter.setPen(self.soft(170))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Click a message above to see its bits")
            return
        self.draw_time_axis(painter, top=34)
        bottom = self.height() - BOTTOM
        painter.setClipRect(QRectF(self.left, 0, self.width() - self.left, self.height()))
        for number, (name, start, end) in enumerate(self.groups()):
            box = QRectF(self.x_of(start), 6, self.x_of(end) - self.x_of(start) - 2, 26)
            painter.fillRect(box, self.soft(50 if number % 2 else 28))
            if box.width() > painter.fontMetrics().horizontalAdvance(name) + 6:
                painter.setPen(self.palette().text().color())
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, name)
        room = bottom - 62
        if self.is_can:
            # A 0 pushes the two wires apart. A 1 lets them rest at the same voltage.
            middle = 56 + room / 2
            swing = room * 0.42
            self.draw_wire(painter, lambda v: middle - 3 - (swing if v == 0 else 0), BLUE)
            self.draw_wire(painter, lambda v: middle + 3 + (swing if v == 0 else 0), ORANGE)
            names = [("CAN H", middle - swing / 2 - 9), ("CAN L", middle + swing / 2 - 9)]
        else:
            self.draw_wire(painter, lambda v: 62 + (room * 0.8 if v == 0 else 0), BLUE)
            names = [("Data line", 62 + room * 0.4 - 9)]
        self.draw_values(painter)
        painter.setClipping(False)
        painter.setPen(self.palette().text().color())
        for name, y in names:
            painter.drawText(QRectF(8, y, LANE_NAMES - 10, 18), Qt.AlignmentFlag.AlignVCenter, name)

    def draw_wire(self, painter, height_of, color):
        line = QPolygonF()
        for bit, start in zip(self.bits, self.starts):
            y = height_of(bit.value)
            line.append(QPointF(self.x_of(start), y))
            line.append(QPointF(self.x_of(start + bit.seconds), y))
        painter.setPen(QPen(self.color(color), 2))
        painter.drawPolyline(line)

    def draw_values(self, painter):
        """The 0 or 1 of each bit, once there is room for it."""
        for bit, start in zip(self.bits, self.starts):
            x, width = self.x_of(start), bit.seconds / self.span * self.drawing_width
            box = QRectF(x, 35, width, 17)
            if bit.stuffed:
                painter.fillRect(QRectF(x, 35, width, self.height() - BOTTOM - 35), self.soft(40))
            if width >= 9:
                painter.setPen(self.soft(130) if bit.stuffed else self.palette().text().color())
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, str(bit.value))


class LogicTab(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.timeline, self.bit_view = TimeLine(), BitView()
        self.timeline.chosen.connect(self.show_block)
        self.timeline.moved.connect(self.show_state)
        self.span = choice(list(SPANS))
        self.span.setCurrentText("100 ms")
        self.span.currentTextChanged.connect(self.span_chosen)
        self.follow_button = button("Pause", self.pause_or_follow)
        self.about = QLabel("Blue is received, orange is sent. Turn the mouse wheel to zoom, and drag to move.")
        self.note = QLabel("These bits are worked out from the message. They are not a measurement, so they "
                           "cannot show noise or a bad cable. Shaded bits are extra ones that CAN adds.")
        self.note.setWordWrap(True)
        lower = QWidget()
        lower_layout = QVBoxLayout(lower)
        lower_layout.setContentsMargins(0, 6, 0, 0)
        self.title = QLabel()
        self.title.setObjectName("title")
        lower_layout.addWidget(self.title)
        lower_layout.addWidget(self.bit_view, 1)
        lower_layout.addWidget(self.note)
        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(self.timeline)
        split.addWidget(lower)
        split.setSizes([230, 370])
        layout = QVBoxLayout(self)
        layout.addWidget(row("Show", self.span, self.follow_button, button("Clear", self.clear),
                             self.about, None))
        layout.addWidget(split, 1)
        session.on_serial.append(self.serial_arrived)

    # --- New messages ---
    def make_block(self, frame, name):
        settings = self.session.settings[frame.port]
        speed = settings.speed if settings.is_can else 250_000  # a recording does not say its speed
        title = frame.id_text()
        return Block(frame.time, frame_bits(frame) / speed, title,
                     f"{name}   {hex_text(frame.data)}", frame, settings)

    def add(self, entry):
        self.add_block(f"CAN {entry.frame.port}", self.make_block(entry.frame, entry.name))

    def add_block(self, lane, block):
        self.timeline.add(lane, block)
        if not self.bit_view.bits:  # show the first message, so the lower part is not empty
            self.timeline.selected = block
            self.show_block(block)

    def serial_arrived(self, item):
        s = self.session.settings[item.port]
        bits_per_byte = 9 + s.stop_bits + (s.parity != "None")
        text = item.data.decode("ascii", "replace").strip()
        self.add_block(f"Serial {item.port}", Block(
            item.time, len(item.data) * bits_per_byte / s.speed, text if text.isprintable() else
            hex_text(item.data), "", item, s))

    def show_recording(self, entries):
        self.clear()
        for entry in entries:
            self.add(entry)
        if entries:
            self.timeline.end = entries[0].frame.time + self.timeline.span
            self.show_state()

    # --- The bits of one message ---
    def show_block(self, block):
        item, s = block.item, block.settings
        if isinstance(item, CanFrame):
            speed = s.speed if s.is_can else 250_000
            bits = can_bits(item, speed, s.data_speed)
            self.title.setText(f"{'Sent' if item.sent else 'Received'} on port {item.port}: "
                               f"{block.title}   {block.detail}   ({len(bits)} bits at {speed:,} bits per second)")
        else:
            bits = serial_bits(item.data[:64], s.speed, s.parity, s.stop_bits)
            more = ", first 64 bytes" if len(item.data) > 64 else ""
            self.title.setText(f"{'Sent' if item.sent else 'Received'} on port {item.port}: {block.title}{more}")
        self.bit_view.show_bits(bits, isinstance(item, CanFrame))

    def show_frame(self, entry):
        """Used by the Trace tab: go to one message and show its bits."""
        block = self.make_block(entry.frame, entry.name)
        self.timeline.selected = next(
            (b for b in self.timeline.lanes.get(f"CAN {entry.frame.port}", ([], []))[1]
             if b.item is entry.frame), None)
        self.timeline.end = block.start + self.timeline.span / 2
        self.show_state()
        self.show_block(block)

    # --- Time ---
    def span_chosen(self, text):
        middle = self.timeline.right_time - self.timeline.span / 2
        self.timeline.span = SPANS[text]
        if self.timeline.end is not None:
            self.timeline.end = middle + self.timeline.span / 2
        self.timeline.update()

    def pause_or_follow(self):
        self.timeline.end = self.timeline.newest if self.timeline.end is None else None
        self.show_state()

    def show_state(self):
        self.follow_button.setText("Pause" if self.timeline.end is None else "Follow live")
        self.timeline.update()

    def clear(self):
        self.timeline.lanes, self.timeline.selected = {}, None
        self.timeline.newest, self.timeline.end = 0.0, None
        self.title.clear()
        self.bit_view.show_bits([], True)
        self.show_state()

    def refresh(self):
        self.timeline.update()
