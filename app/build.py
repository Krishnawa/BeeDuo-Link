"""build.py: packs the app into one program file that runs without installing Python.

Run it with:  python build.py      The result appears in the "dist" folder.
Windows makes an .exe, and Linux makes a Linux program. LICENSES.txt lands next to it. Always
share the two together, because the libraries inside the program require it.
"""

import ast
import os
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import PyInstaller.__main__

NAME = "BeeDuo-Link-Analyzer"
HERE = Path(__file__).parent
FOR_SCRIPTS = ["csv", "datetime", "json", "math", "pathlib", "random", "re", "statistics", "struct", "time"]


def build_program():
    PyInstaller.__main__.run([
        "main.py", "--name", NAME, "--onefile", "--windowed", "--noconfirm",
        "--add-data", f"beeduo/NOTICES.txt{os.pathsep}beeduo",
        "--add-data", f"beeduo/examples{os.pathsep}beeduo/examples",
        # The app does not need all of these itself, but people's own scripts may.
        *[word for name in FOR_SCRIPTS for word in ("--hidden-import", name)],
        # These libraries load some of their parts only when needed, so name them here.
        "--collect-submodules", "can", "--collect-submodules", "bleak", "--copy-metadata", "python-can",
    ])


def packed_files():
    """Every file that PyInstaller put into the program. It keeps two lists of them."""
    files = set()
    for name in ("PKG-00.toc", "PYZ-00.toc"):
        contents = ast.literal_eval((HERE / "build" / NAME / name).read_text(encoding="utf-8"))
        for part in contents:
            if isinstance(part, list):
                files |= {Path(item[1]).resolve() for item in part if item[1]}
    return files


def python_libraries(files):
    """The installed Python libraries that own at least one of the packed files."""
    return [library for library in metadata.distributions()
            if any(Path(library.locate_file(f)).resolve() in files for f in library.files or [])]


def library_texts(library):
    """The licence files that came with one library."""
    texts = []
    for file in library.files or []:
        words = file.name.lower()
        if "licen" in words or "copying" in words or "notice" in words:
            path = Path(library.locate_file(file))
            if path.suffix not in (".py", ".pyc", ".h") and path.is_file():
                texts.append(path.read_text(encoding="utf-8", errors="replace"))
    return texts


def linux_packages(files):
    """On Linux, some system files are packed too. Returns {package: licence text}."""
    if not sys.platform.startswith("linux"):
        return {}
    system_files = [str(f) for f in files if ".so" in f.name and "site-packages" not in f.parts]
    # The same file can be known as /lib/... or as /usr/lib/...
    names = system_files + [f.removeprefix("/usr") for f in system_files]
    answer = subprocess.run(["dpkg", "-S", *names], capture_output=True, text=True).stdout
    found = {}
    for line in answer.splitlines():
        package = line.split(":")[0]
        text = Path("/usr/share/doc") / package / "copyright"
        if text.is_file():
            found[package] = text.read_text(encoding="utf-8", errors="replace")
    return found


def write_licenses():
    files = packed_files()
    parts = [("ABOUT THIS PROGRAM", (HERE / "beeduo" / "NOTICES.txt").read_text(encoding="utf-8")),
             ("BeeDuo-Link Analyzer", (HERE.parent / "LICENSE").read_text(encoding="utf-8"))]
    for file in sorted((HERE / "licenses").glob("*.txt")):
        parts.append((file.stem, file.read_text(encoding="utf-8")))
    for place in (Path(sys.base_prefix), Path(os.__file__).parent):  # Windows, Linux
        if (place / "LICENSE.txt").is_file():
            parts.append(("Python", (place / "LICENSE.txt").read_text(encoding="utf-8")))
            break
    for library in sorted(python_libraries(files), key=lambda d: d.name.lower()):
        about = library.metadata
        licence = about.get("License-Expression") or about.get("License") or "see its website"
        texts = library_texts(library)
        title = f"{library.name} {library.version}"
        parts.append((title, "\n\n".join(texts) or f"Licence: {licence}"))
    for package, text in sorted(linux_packages(files).items()):
        parts.append((f"{package} (from Linux)", text))
    line = "=" * 78
    (HERE / "dist" / "LICENSES.txt").write_text(
        "\n\n".join(f"{line}\n{title}\n{line}\n\n{text}" for title, text in parts), encoding="utf-8")
    print("LICENSES.txt covers:", ", ".join(title for title, _ in parts))


if __name__ == "__main__":
    os.chdir(HERE)
    build_program()
    write_licenses()
