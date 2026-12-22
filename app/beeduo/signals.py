"""signals.py: turns raw bytes into named values, such as "Engine speed = 1200 rpm".

Common J1939 values are built in. For everything else, open a DBC file. That is a list of
message and signal names, which vehicle and device makers use.
"""

from . import j1939


class SignalDatabase:
    def __init__(self):
        self.messages = {}  # (ID, extended) -> message from the DBC file
        self.by_pgn = {}    # J1939 message number -> message from the DBC file

    def load(self, path):
        """Open a DBC, KCD, SYM or ARXML file. Returns how many messages it describes."""
        import cantools

        try:
            found = cantools.database.load_file(path, strict=False).messages
        except Exception as error:
            raise ValueError(f"Could not read this file: {error}") from None
        self.messages = {(m.frame_id, m.is_extended_frame): m for m in found}
        self.by_pgn = {j1939.split_id(m.frame_id)[0]: m for m in found if m.is_extended_frame}
        return len(found)

    def read(self, frame, whole):
        """Return (message name, [(signal, value, unit)]).

        whole is the complete J1939 message, or None if this is not J1939.
        """
        message = self.messages.get((frame.id, frame.extended))
        data = frame.data
        if whole:
            message = message or self.by_pgn.get(whole.pgn)
            data = whole.data
        if message is None:
            if not whole:
                return "", []
            return "", j1939.read_signals(whole.pgn, data)
        try:
            values = message.decode(data, allow_truncated=True)
        except Exception:  # the data does not fit the description in the file
            return message.name, []
        units = {s.name: s.unit or "" for s in message.signals}
        return message.name, [(name, value, units.get(name, "")) for name, value in values.items()]
