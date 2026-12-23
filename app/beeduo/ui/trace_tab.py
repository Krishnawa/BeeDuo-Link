"""trace_tab.py: the live list of CAN messages, with filtering and recording."""

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QCheckBox, QFileDialog, QLabel, QTableView, QVBoxLayout, QWidget

from .. import links, logfile
from ..device_protocol import matches
from ..frames import hex_text
from .widgets import button, choice, field, guarded, row

MOST_ROWS = 100_000  # older messages are forgotten, so memory cannot run out

EVERY = ["Time", "Port", "", "ID", "Type", "Len", "Data", "Name", "Meaning"]
LATEST = ["Count", "Port", "", "ID", "Every (ms)", "Changed", "Data", "Name", "Meaning"]


def parse_filter(text):
    """'18FEF1xx 7E8' becomes [(ID, mask, extended)]. An x stands for any digit."""
    filters = []
    for word in text.replace(",", " ").split():
        word = word.lower()
        if len(word) not in (3, 8) or any(c not in "0123456789abcdefx" for c in word):
            raise ValueError("Write whole IDs of 3 or 8 digits. An x means any digit: 18FEF1xx 7E8")
        can_id = int(word.replace("x", "0"), 16)
        mask = int("".join("0" if c == "x" else "f" for c in word), 16)
        filters.append((can_id, mask, len(word) == 8))
    return filters


class TraceModel(QAbstractTableModel):
    """Holds the rows. The table on screen asks it only for the rows you can see."""

    def __init__(self):
        super().__init__()
        self.entries = []      # every message
        self.latest = []       # one [entry, count, milliseconds, changed bytes] for each ID
        self.latest_index = {}
        self.show_latest = False
        self.new = []
        self.font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.latest if self.show_latest else self.entries)

    def columnCount(self, parent=QModelIndex()):
        return len(EVERY)

    def headerData(self, number, direction, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and direction == Qt.Orientation.Horizontal:
            return (LATEST if self.show_latest else EVERY)[number]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        column = index.column()
        if role == Qt.ItemDataRole.FontRole and column in (0, 3, 6):
            return self.font
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        if self.show_latest:
            entry, count, gap, changed = self.latest[index.row()]
        else:
            entry = self.entries[index.row()]
        frame = entry.frame
        if column == 0:
            return str(count) if self.show_latest else f"{frame.time:.4f}"
        if column == 4:
            if self.show_latest:
                return f"{gap:.0f}" if gap is not None else ""
            return "CAN FD" if frame.fd else "CAN"
        if column == 5:
            return changed if self.show_latest else str(len(frame.data))
        return [None, frame.port, "sent" if frame.sent else "received", frame.id_text(), None, None,
                hex_text(frame.data), entry.name, entry.meaning][column]

    def entry(self, number):
        return self.latest[number][0] if self.show_latest else self.entries[number]

    def add(self, entry):
        self.new.append(entry)

    def refresh(self):
        """Show what arrived since last time. Doing it in one go is much faster."""
        new, self.new = self.new[-MOST_ROWS:], []
        if not new:
            return
        new_ids = []
        for entry in new:
            frame = entry.frame
            key = (frame.port, frame.id, frame.extended, frame.sent)
            old = self.latest_index.get(key)
            if old is None:
                self.latest_index[key] = line = [entry, 1, None, ""]
                new_ids.append(line)
            else:
                before = old[0].frame
                changed = [str(i + 1) for i, (a, b) in enumerate(zip(before.data, frame.data)) if a != b]
                old[:] = [entry, old[1] + 1, (frame.time - before.time) * 1000, " ".join(changed)]
        if self.show_latest:
            if new_ids:
                self.beginInsertRows(QModelIndex(), len(self.latest), len(self.latest) + len(new_ids) - 1)
                self.latest += new_ids
                self.endInsertRows()
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.latest) - 1, len(EVERY) - 1))
        else:
            self.latest += new_ids
        extra = len(self.entries) + len(new) - MOST_ROWS
        if self.show_latest:
            self.entries += new
            if extra > 0:
                del self.entries[:extra]
            return
        if extra > 0:
            self.beginRemoveRows(QModelIndex(), 0, extra - 1)
            del self.entries[:extra]
            self.endRemoveRows()
        self.beginInsertRows(QModelIndex(), len(self.entries), len(self.entries) + len(new) - 1)
        self.entries += new
        self.endInsertRows()

    def set_latest(self, show_latest):
        self.beginResetModel()
        self.show_latest = show_latest
        self.endResetModel()

    def clear(self):
        self.beginResetModel()
        self.entries, self.latest, self.latest_index, self.new = [], [], {}, []
        self.endResetModel()


class TraceTab(QWidget):
    def __init__(self, session, open_recording, show_bits):
        super().__init__()
        self.session = session
        self.open_recording = open_recording  # the window explains the opened messages
        self.filters = []
        self.model = TraceModel()
        self.view = QTableView()
        self.view.setModel(self.model)
        self.view.setAlternatingRowColors(True)
        self.view.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.view.setWordWrap(False)
        self.view.verticalHeader().hide()
        self.view.verticalHeader().setDefaultSectionSize(24)
        self.view.horizontalHeader().setStretchLastSection(True)
        for column, width in enumerate([95, 45, 75, 90, 80, 75, 210, 230]):
            self.view.setColumnWidth(column, width)

        self.how = choice(["Every message", "Latest of each ID"])
        self.how.currentIndexChanged.connect(lambda i: self.model.set_latest(i == 1))
        self.filter_box = field(hint="Show only these IDs, such as 18FEF1xx 7E8")
        self.filter_box.editingFinished.connect(guarded(self.apply_filter))
        self.on_device = QCheckBox("Filter in the device")
        self.on_device.setToolTip("The device skips the other messages. This helps over Bluetooth, "
                                  "which is slower.")
        self.on_device.clicked.connect(guarded(self.apply_filter))
        self.pause = QCheckBox("Pause")
        self.follow = QCheckBox("Follow")
        self.follow.setChecked(True)
        self.count = QLabel()
        self.view.setToolTip("Double-click a message to see its bits")
        self.view.doubleClicked.connect(lambda index: show_bits(self.model.entry(index.row())))
        layout = QVBoxLayout(self)
        layout.addWidget(row(self.how, self.filter_box, self.on_device, self.pause, self.follow,
                             button("Clear", self.model.clear), button("Save…", self.save),
                             button("Open…", self.open), self.count))
        layout.addWidget(self.view)
        session.on_change.append(self.changed)

    def changed(self, event):
        if isinstance(event, links.Connected) and self.on_device.isChecked():
            self.session.set_filters(self.filters)

    def apply_filter(self):
        self.filters = parse_filter(self.filter_box.text())
        self.session.set_filters(self.filters if self.on_device.isChecked() else [])

    def add(self, entry):
        if not self.pause.isChecked() and matches(entry.frame, self.filters):
            self.model.add(entry)

    def refresh(self):
        had_new = bool(self.model.new)
        self.model.refresh()
        if had_new:
            self.count.setText(f"{len(self.model.entries):,} messages")
            if self.follow.isChecked() and not self.model.show_latest:
                self.view.scrollToBottom()

    def save(self):
        if not self.model.entries:
            raise ValueError("There is nothing to save yet.")
        path, kind = QFileDialog.getSaveFileName(self, "Save messages", "recording.asc", logfile.SAVE_TYPES)
        if path:
            ending = kind[kind.rfind("."):-1]
            if "." not in path.replace("\\", "/").rsplit("/", 1)[-1]:
                path += ending
            logfile.save(path, [e.frame for e in self.model.entries])

    def open(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a recording", "", logfile.OPEN_TYPES)
        if path:
            self.pause.setChecked(True)  # so live messages do not mix with the old ones
            self.show_recording(path)

    def show_recording(self, path):
        try:
            frames = logfile.load(path)
        except Exception as error:  # a damaged file can fail in many ways
            raise ValueError(f"Could not open this recording: {error}") from None
        self.model.clear()
        for entry in self.open_recording(frames):
            self.model.add(entry)
        self.refresh()
