"""signals_tab.py: the Graphs tab. A list of named values, and graphs of the ones you tick."""

import csv

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QLabel, QSplitter, QVBoxLayout, QWidget

from .graphs import Graphs, Series
from .widgets import button, choice, row, set_row, table

SPANS = {"5 seconds": 5, "10 seconds": 10, "30 seconds": 30, "1 minute": 60, "5 minutes": 300,
         "30 minutes": 1800}
FAVORITES = ("Engine speed", "Vehicle speed", "Coolant temperature")  # ticked without asking
MOST_GRAPHS = 8
HELP = "Turn the mouse wheel to zoom. Drag to go back in time."


class SignalsTab(QWidget):
    def __init__(self, database):
        super().__init__()
        self.database = database
        self.series = {}  # (port, message, name) -> Series, in the order of the table rows
        self.table = table(["Value", "Now", "Unit", "Message", "Port"], stretch=3, widths=[170, 65, 50, 0, 40])
        self.table.itemChanged.connect(self.tick_changed)
        self.graphs = Graphs()
        self.graphs.moved.connect(self.show_state)
        self.span = choice(list(SPANS))
        self.span.setCurrentText("30 seconds")
        self.span.currentTextChanged.connect(self.span_chosen)
        self.follow_button = button("Pause", self.pause_or_follow)
        self.file = QLabel(HELP)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(self.table)
        split.addWidget(self.graphs)
        split.setSizes([430, 830])
        layout = QVBoxLayout(self)
        layout.addWidget(row("Show", self.span, self.follow_button,
                             button("Open DBC file…", self.open), button("Save values…", self.save_values),
                             button("Save picture…", self.save_picture), button("Clear", self.clear),
                             self.file, None))
        layout.addWidget(split, 1)

    # --- New values ---
    def add(self, entry):
        self.graphs.newest = max(self.graphs.newest, entry.frame.time)
        for name, value, unit in entry.signals:
            key = (entry.frame.port, entry.name, name)
            series = self.series.get(key)
            if series is None:
                series = self.series[key] = Series(*key, unit)
                if name in FAVORITES and not any(s.shown and s.name == name for s in self.series.values()):
                    series.shown = True
                self.choose_graphs()
            series.add(entry.frame.time, value)

    def clear(self):
        self.series = {}
        self.table.setRowCount(0)
        self.graphs.newest, self.graphs.end = 0.0, None
        self.choose_graphs()
        self.show_state()

    def show_recording(self, entries):
        """Show the graphs of a whole opened recording at once."""
        self.clear()
        for entry in entries:
            self.add(entry)
        if entries:
            first, last = entries[0].frame.time, entries[-1].frame.time
            self.graphs.span = max(last - first, 0.1) * 1.02
            self.graphs.end = last
            self.show_state()

    # --- Which graphs to show ---
    def choose_graphs(self):
        self.graphs.series = [s for s in self.series.values() if s.shown]
        self.graphs.update()

    def tick_changed(self, item):
        if item.column() != 0:
            return
        series = list(self.series.values())[item.row()]
        wanted = item.checkState() == Qt.CheckState.Checked
        if wanted == series.shown:
            return
        if wanted and len(self.graphs.series) >= MOST_GRAPHS:
            item.setCheckState(Qt.CheckState.Unchecked)
            self.file.setText(f"There is room for {MOST_GRAPHS} graphs. Untick one first.")
            return
        series.shown = wanted
        self.choose_graphs()

    # --- Time ---
    def span_chosen(self, text):
        self.graphs.span = SPANS[text]
        self.graphs.update()

    def pause_or_follow(self):
        self.graphs.end = self.graphs.newest if self.graphs.end is None else None
        self.show_state()

    def show_state(self):
        self.follow_button.setText("Pause" if self.graphs.end is None else "Follow live")
        self.graphs.update()

    # --- Files ---
    def open(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open signal names", "", "Signal files (*.dbc *.kcd *.sym *.arxml)")
        if path:
            self.load(path)

    def load(self, path):
        count = self.database.load(path)
        self.clear()
        self.file.setText(f"{path.rsplit('/', 1)[-1]}: {count} messages")

    def shown_or_complain(self):
        if not self.graphs.series:
            raise ValueError("Tick at least one value first.")
        return self.graphs.series

    def save_values(self):
        self.shown_or_complain()
        path, _ = QFileDialog.getSaveFileName(self, "Save values", "values.csv", "Spreadsheet (*.csv)")
        if path:
            self.write_values(path)

    def write_values(self, path):
        with open(path, "w", newline="", encoding="utf-8") as file:
            out = csv.writer(file)
            out.writerow(["Time (s)", "Port", "Message", "Value", "Number", "Unit"])
            for s in self.graphs.series:
                out.writerows([t, s.port, s.message, s.name, v, s.unit] for t, v in zip(s.times, s.values))

    def save_picture(self):
        self.shown_or_complain()
        path, _ = QFileDialog.getSaveFileName(self, "Save picture", "graphs.png", "Picture (*.png)")
        if path:
            self.graphs.grab().save(path)

    def refresh(self):
        self.table.blockSignals(True)
        for number, s in enumerate(self.series.values()):
            is_new = number >= self.table.rowCount()
            set_row(self.table, number, [s.name, s.text, s.unit, s.message, s.port])
            if is_new:
                item = self.table.item(number, 0)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setData(Qt.ItemDataRole.CheckStateRole,
                             Qt.CheckState.Checked if s.shown else Qt.CheckState.Unchecked)
        self.table.blockSignals(False)
        self.graphs.update()
