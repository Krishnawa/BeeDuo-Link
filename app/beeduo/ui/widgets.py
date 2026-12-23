"""widgets.py: small building blocks that all tabs share."""

from pathlib import Path

from PySide6.QtCore import QStandardPaths, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QWidget)

from ..session import NotAllowed


class Banner(QLabel):
    """The yellow line under the settings that explains what went wrong."""

    current = None  # the one banner of the app

    def __init__(self):
        super().__init__()
        Banner.current = self
        self.setObjectName("banner")
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.hide()

    def mousePressEvent(self, _event):
        self.hide()


def show_problem(text):
    Banner.current.setText(f"{text}   (click to close)")
    Banner.current.show()


def guarded(function):
    """Wrap a function so that a mistake by the user shows a message instead of an error."""

    def run(*_):
        try:
            Banner.current.hide()
            function()
        except (NotAllowed, ValueError, OSError) as error:
            show_problem(str(error))

    return run


def saved_file(name):
    """Where the app keeps a small file of its own, such as your list of messages."""
    folder = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
    folder.mkdir(parents=True, exist_ok=True)
    return folder / name


def button(text, function, tip=""):
    b = QPushButton(text)
    b.clicked.connect(guarded(function))
    b.setToolTip(tip)
    return b


def choice(options, width=0):
    c = QComboBox()
    c.addItems(options)
    if width:
        c.setMinimumWidth(width)
    return c


def field(text="", hint="", width=0):
    f = QLineEdit(text)
    f.setPlaceholderText(hint)
    if width:
        f.setFixedWidth(width)
    return f


def row(*items):
    """Put items next to each other. Text becomes a label, None becomes empty space."""
    box = QWidget()
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    for item in items:
        if item is None:
            layout.addStretch(1)
        else:
            layout.addWidget(QLabel(item) if isinstance(item, str) else item)
    return box


def table(headings, stretch=-1, widths=()):
    """An empty table that cannot be typed in.

    The column numbered stretch gets the spare space. widths are for the columns from the left.
    """
    t = QTableWidget(0, len(headings))
    t.setHorizontalHeaderLabels(headings)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setAlternatingRowColors(True)
    t.verticalHeader().hide()
    t.horizontalHeader().setSectionResizeMode(
        stretch % len(headings), QHeaderView.ResizeMode.Stretch)
    for column, width in enumerate(widths):
        t.setColumnWidth(column, width)
    return t


def set_row(t, number, texts):
    """Fill one table row, adding it if it is new."""
    if number >= t.rowCount():
        t.setRowCount(number + 1)
    for column, text in enumerate(texts):
        item = t.item(number, column)
        if item is None:
            t.setItem(number, column, QTableWidgetItem(str(text)))
        elif item.text() != str(text):
            item.setText(str(text))
