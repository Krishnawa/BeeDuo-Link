"""scripts_tab.py: write a small Python script, run it, and see what it prints."""

import re
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFontDatabase, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QFileDialog, QLabel, QMessageBox, QPlainTextEdit, QSplitter, QTextEdit, QVBoxLayout, QWidget)

from .. import links
from ..scripting import ScriptRun
from .simulate_tab import group
from .widgets import button, choice, row, saved_file

EXAMPLES = Path(__file__).parent.parent / "examples"
GUIDE = "https://github.com/krishnawa/beeduo-link/blob/main/docs/app-scripting.md"
PICK = "Open an example…"
HELP = """send("7DF", "02 01 0C", port="B")   send a CAN message
wait_for("7E8", seconds=2)          wait for a message
read("Engine speed")                wait for a value
check("Name", value > 5)            note PASS or FAIL
wait(1)                             do nothing for 1 second
print("Hello")                      show text
send_serial("hi", port="B")         send serial text
wait_for_serial("ok", port="B")     wait for serial text"""


class Editor(QPlainTextEdit):
    """A text box that makes writing Python a little easier."""

    def __init__(self):
        super().__init__()
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Tab and not self.textCursor().hasSelection():
            self.insertPlainText("    ")
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # Start the new line as far to the right as this one, and further after a ":"
            line = self.textCursor().block().text()[:self.textCursor().positionInBlock()]
            spaces = re.match(" *", line).group()
            self.insertPlainText("\n" + spaces + ("    " if line.rstrip().endswith(":") else ""))
            self.ensureCursorVisible()
        else:
            super().keyPressEvent(event)

    def mark_line(self, number):
        """Color one line, to show where the script went wrong. None removes the mark."""
        marks = []
        if number:
            block = self.document().findBlockByNumber(number - 1)
            mark = QTextEdit.ExtraSelection()
            mark.cursor = QTextCursor(block)
            mark.format = QTextCharFormat()
            mark.format.setBackground(QColor(208, 59, 59, 70))
            mark.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            marks.append(mark)
            self.setTextCursor(QTextCursor(block))
        self.setExtraSelections(marks)


class ScriptsTab(QWidget):
    def __init__(self, session):
        super().__init__()
        self.session = session
        self.run = None
        self.examples = choice([PICK] + sorted(p.stem for p in EXAMPLES.glob("*.py")))
        self.examples.activated.connect(self.example_chosen)
        self.run_button = button("Run", self.run_or_stop)
        self.run_button.setObjectName("main")
        self.editor = Editor()
        self.editor.textChanged.connect(lambda: self.editor.mark_line(None))
        self.editor.cursorPositionChanged.connect(self.show_line)
        self.line = QLabel()
        self.output = QPlainTextEdit(readOnly=True)
        self.output.setFont(self.editor.font())
        self.output.setMaximumBlockCount(5000)
        words = QLabel(HELP)
        words.setFont(self.editor.font())
        words.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(group("Output", self.output), 1)
        right_layout.addWidget(group("Words you can use", words))
        split = QSplitter(Qt.Orientation.Horizontal)
        split.addWidget(group("Your script", self.editor))
        split.addWidget(right)
        split.setSizes([700, 540])
        layout = QVBoxLayout(self)
        layout.addWidget(row(self.run_button, self.examples, button("Open…", self.open),
                             button("Save…", self.save),
                             button("How to write a script", self.open_guide), self.line, None,
                             "A script is a real program. Only run scripts that you trust."))
        layout.addWidget(split, 1)
        session.on_serial.append(self.serial_arrived)
        session.on_change.append(self.connection_changed)
        session.on_tick.append(self.tick)
        self.load_last()

    # --- Run ---
    def run_or_stop(self):
        if self.run:
            self.run.stop()
            return
        self.keep()
        self.output.clear()
        self.editor.mark_line(None)
        self.run = ScriptRun(self.session, self.editor.toPlainText())
        self.run_button.setText("Stop")
        self.run.start()

    def add(self, entry):
        if self.run:
            self.run.entry_arrived(entry)

    def serial_arrived(self, item):
        if self.run:
            self.run.serial_arrived(item)

    def connection_changed(self, event):
        if self.run and isinstance(event, links.Closed):
            self.run.stop()

    def tick(self, _now):
        if not self.run:
            return
        was_running = self.run.running  # ask this first, so the last words are not missed
        self.run.tick()
        self.show_output()
        if not was_running:
            self.editor.mark_line(self.run.failed_line)
            self.run = None
            self.run_button.setText("Run")

    def show_output(self):
        pieces = [self.run.output.get_nowait() for _ in range(self.run.output.qsize())]
        if not pieces:
            return
        cursor = self.output.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText("".join(pieces))
        bar = self.output.verticalScrollBar()
        bar.setValue(bar.maximum())

    def close_script(self):
        """The window is closing."""
        self.keep()
        if self.run:
            self.run.stop()

    # --- Files ---
    def open_guide(self):
        QDesktopServices.openUrl(QUrl(GUIDE))

    def show_line(self):
        self.line.setText(f"Line {self.editor.textCursor().blockNumber() + 1}")

    def show_script(self, text):
        """Put another script in the editor, but never throw away changes without asking."""
        if self.editor.document().isModified():
            question = "Your script has changes that are not saved. Replace it anyway?"
            if QMessageBox.question(self, "Replace the script", question) != QMessageBox.StandardButton.Yes:
                return
        self.editor.setPlainText(text)
        self.editor.document().setModified(False)

    def example_chosen(self, number):
        if number:
            name = self.examples.currentText()
            self.show_script((EXAMPLES / f"{name}.py").read_text(encoding="utf-8"))
            self.examples.setCurrentIndex(0)

    def open(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a script", "", "Python scripts (*.py)")
        if path:
            self.show_script(Path(path).read_text(encoding="utf-8"))

    def save(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save the script", "my script.py", "Python scripts (*.py)")
        if path:
            Path(path).write_text(self.editor.toPlainText(), encoding="utf-8")
            self.editor.document().setModified(False)

    # The app remembers the text in the editor, so it is still there next time.
    def keep(self):
        saved_file("last script.py").write_text(self.editor.toPlainText(), encoding="utf-8")

    def load_last(self):
        first = sorted(EXAMPLES.glob("*.py"))[0].read_text(encoding="utf-8")
        try:
            text = saved_file("last script.py").read_text(encoding="utf-8")
        except (OSError, ValueError):
            text = ""
        self.editor.setPlainText(text.strip() and text or first)
        known = {p.read_text(encoding="utf-8") for p in EXAMPLES.glob("*.py")}
        self.editor.document().setModified(self.editor.toPlainText() not in known)
        self.show_line()
