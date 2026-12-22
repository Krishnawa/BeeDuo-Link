"""logfile.py: saves and opens recordings.

The free python-can library does the work. It picks the format from the file name:
    .asc and .blf  Vector CANalyzer and CANoe     .log  Linux candump and SavvyCAN
    .trc           PEAK PCAN-View                 .csv  spreadsheets
"""

from .links import from_python_can, to_python_can

SAVE_TYPES = ("Vector text (*.asc);;Vector binary (*.blf);;Linux candump (*.log);;"
              "PEAK trace (*.trc);;Spreadsheet (*.csv)")
OPEN_TYPES = "CAN recordings (*.asc *.blf *.log *.trc *.csv)"


def save(path, frames):
    import can

    frames = list(frames)
    with can.Logger(path) as log:
        for frame in frames:
            log(to_python_can(frame))


def load(path):
    import can

    with can.LogReader(path) as log:
        messages = [m for m in log if not m.is_error_frame]
    second = sorted({str(m.channel) for m in messages})[1:2]
    return [from_python_can(m, "B" if [str(m.channel)] == second else "A") for m in messages]
