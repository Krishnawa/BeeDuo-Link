"""main.py: starts the BeeDuo-Link Analyzer. Run it with:  python main.py

python main.py --check  opens the app for a few seconds and tests it. The automatic build uses
this to make sure the finished .exe really works.
"""

import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from beeduo.ui.window import MainWindow


def check(window):
    """End the program with 0 if messages arrive and all parts were packed, else with 1."""
    import bleak  # noqa: F401  (only tests that it is there)
    import can
    import cantools  # noqa: F401

    can.interface._get_class_for_interface("slcan")
    sys.exit(0 if len(window.trace.model.entries) > 20 else 1)


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("BeeDuo-Link Analyzer")
    app.setStyle("Fusion")  # the same look on Windows and Linux
    window = MainWindow()
    window.show()
    if "--check" in sys.argv:
        window.bar.connect_or_disconnect()
        QTimer.singleShot(5000, lambda: check(window))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
