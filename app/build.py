"""build.py: packs the app into one program file that runs without installing Python.

Run it with:  python build.py      The result appears in the "dist" folder.
Windows makes an .exe, and Linux makes a Linux program.
"""

import PyInstaller.__main__

PyInstaller.__main__.run([
    "main.py", "--name", "BeeDuo-Link-Analyzer", "--onefile", "--windowed", "--noconfirm",
    # These libraries load some of their parts only when needed, so name them here.
    "--collect-submodules", "can", "--collect-submodules", "bleak", "--copy-metadata", "python-can",
])
