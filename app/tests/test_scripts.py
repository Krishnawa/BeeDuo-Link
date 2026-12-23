"""Runs scripts on the Scripts tab, with the simulated device, the way a user would."""

import re
import time

import pytest
from PySide6.QtWidgets import QMessageBox

from beeduo.device_protocol import PortSettings
from beeduo.ui.scripts_tab import EXAMPLES
from test_window import allow, press, wait, window  # noqa: F401  (pytest uses "window" by its name)


def run(w, code, seconds=6):
    """Run a script to its end and return what it printed."""
    w.scripts.editor.setPlainText(code)
    press(w.scripts.run_or_stop)
    wait(lambda: w.scripts.run is None, seconds)
    return w.scripts.output.toPlainText()


def example(name):
    return next(EXAMPLES.glob(f"{name} *.py")).read_text(encoding="utf-8").replace("wait(1)", "wait(0)")


def test_examples_that_only_listen(window, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setenv("HOME", str(tmp_path))         # Linux
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # Windows
    assert "3\n2\n1\nDone\nFinished." in run(window, example(1))
    assert "The engine is warm" in run(window, example(2))
    assert "Finished. 5 of 5 checks passed." in run(window, example(3))
    assert "Saved in" in run(window, example(5))
    assert len((tmp_path / "engine speed.csv").read_text().splitlines()) == 11


def test_examples_that_send(window):  # noqa: F811
    text = run(window, example(4))
    assert 'Line 6: Tick "Allow sending" for port B first.' in text  # nothing is sent by surprise
    assert not any(e.frame.sent for e in window.trace.model.entries)
    allow(window)
    text = run(window, example(4))
    speeds = [line.split(": ")[1] for line in text.splitlines() if line.startswith(("That", "By hand"))]
    assert len(speeds) == 2 and speeds[0] == speeds[1]
    assert "1 of 1 checks passed" in text
    window.session.set_port("B", PortSettings("UART", 115200))
    wait(lambda: window.session.settings["B"].mode == "UART")
    window.session.allow_sending("B", True)
    text = run(window, example(6))
    assert "You said: hello" in text and "PASS" in text


@pytest.mark.parametrize("code, line, message", [
    ("print('a')\nprnt('b')", 2, "NameError: name 'prnt' is not defined"),
    ("print('a')\nif True\n  pass", 2, "is not valid Python"),
    ("send('hello')", 1, "must be a hex number"),
    ("send('7DF', '00 11 22 33 44 55 66 77 88')", 1, ""),
    ("send('7DF', port='C')", 1, 'The port must be "A" or "B".'),
    ("wait(0.3)\nread('Engine sped', seconds=0.2)", 2, "Engine speed"),  # it lists the real names
    ("name = input('Name?')", 1, "top of your script"),
    ("check(1 > 0, 'wrong way round')", 1, "Write the name first"),
])
def test_mistakes_are_explained(window, code, line, message):  # noqa: F811
    text = run(window, code)
    assert f"Line {line}" in text and message in text
    assert window.scripts.editor.extraSelections()  # the line is marked


def test_failed_check(window):  # noqa: F811
    text = run(window, "check('Good', True)\ncheck('Bad', 1 > 2)")
    assert "PASS  Good\nFAIL  Bad" in text and "1 of 2 checks passed. Failed: Bad." in text


@pytest.mark.parametrize("code", [
    "while True: pass", "while True: print('x')", "wait(1000)", "wait_for('123', seconds=1000)",
    "while True:\n  try:\n    wait(1)\n  except Exception:\n    pass"])
def test_stop_button(window, code):  # noqa: F811
    window.scripts.editor.setPlainText(code)
    press(window.scripts.run_or_stop)
    end = time.monotonic() + 0.3
    wait(lambda: time.monotonic() > end)
    assert window.scripts.run
    press(window.scripts.run_or_stop)
    wait(lambda: window.scripts.run is None, 3)
    assert "Stopped." in window.scripts.output.toPlainText()


def test_answers_are_not_lost_and_old_messages_do_not_count(window):  # noqa: F811
    allow(window)
    text = run(window, """
send("7DF", "02 01 05", port="B")
wait(0.5)                                  # the answer comes in while we wait
print("coolant", wait_for("7E8", seconds=0.1).values)
wait(0.5)
print("again", wait_for("7E8", seconds=0.1))
start = wait_for("0CF00400").time
wait(0.6)
print("fresh", wait_for("0CF00400").time - start > 0.5)
""")
    assert "coolant {'Coolant temperature': 85}" in text
    assert "again None" in text and "fresh True" in text


def test_disconnecting_stops_the_script(window):  # noqa: F811
    window.scripts.editor.setPlainText("wait(1000)")
    press(window.scripts.run_or_stop)
    window.session.disconnect()
    wait(lambda: window.scripts.run is None)


def test_changes_are_not_thrown_away(window, monkeypatch):  # noqa: F811
    monkeypatch.setattr(QMessageBox, "question", lambda *_: QMessageBox.StandardButton.No)
    window.scripts.editor.insertPlainText("my own work")
    window.scripts.examples.setCurrentIndex(2)
    window.scripts.example_chosen(2)
    assert "my own work" in window.scripts.editor.toPlainText()


def test_scripts_in_the_guide(window):  # noqa: F811
    """Every ```python block in the guide must really work."""
    allow(window)
    guide = (EXAMPLES.parents[2] / "docs" / "app-scripting.md").read_text(encoding="utf-8")
    blocks = re.findall(r"```python\n(.*?)```", guide, re.S)
    assert len(blocks) >= 8
    for block in blocks:
        text = run(window, block.replace("wait(0.5)", "wait(0.35)").replace("wait(1)", "wait(0)"), 15)
        assert "Finished." in text and "Line " not in text and "FAIL" not in text, block + text
