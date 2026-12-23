"""scripting.py: runs the Python scripts that users write on the Scripts tab.

ScriptTools holds the functions a script can use, such as send() and check().
docs/app-scripting.md explains them for users, so change both together.

A script runs in its own thread, so it can wait without freezing the window. It never touches
the session itself. It leaves a job for tick(), which runs with the window.
"""

import ctypes
import queue
import sys
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass, field, replace

from .frames import CanFrame, parse_hex, parse_number

FILE = "your script"
MOST_WAITING = 20_000     # messages kept for a script that is busy with something else
MOST_OUTPUT = 2_000       # pieces of text that may wait before the script has to pause
KILL_AFTER = 0.5          # seconds a script gets to stop by itself


class Stopped(BaseException):
    """Ends a script. It is not an Exception, so "except Exception" in a script cannot catch it."""


class ScriptProblem(Exception):
    """Something a script did wrong. The text is meant for the user."""


@dataclass
class Message:
    """What wait_for() gives to a script."""
    id: str                 # as shown on the Trace tab, such as "0CF00400"
    data: bytes             # message.data[0] is the first byte
    port: str
    time: float
    name: str
    meaning: str
    values: dict = field(default_factory=dict)  # such as {"Engine speed": 1200.0}


class ScriptTools:
    """Every function here without a "_" in front can be used in a script."""

    def __init__(self, run):
        self._run = run

    def print(self, *things, sep=" ", end="\n"):
        """Show text in the output."""
        self._run.write(sep.join(str(t) for t in things) + end)

    def input(self, *_):
        """Python's own input() needs a terminal, which the app does not have."""
        raise ScriptProblem("input() does not work here. Write the value at the top of your script instead.")

    def wait(self, seconds):
        """Do nothing for some time."""
        self._run.pause(seconds)
        self._run.forget_old()

    def send(self, id, data="", port="A", extended=None, fd=False):
        """Send one CAN message. id and data are text in hex, such as send("7DF", "02 01 0C")."""
        text = id if isinstance(id, str) else f"{id:X}"
        number = parse_number(text, "The ID")
        if extended is None:  # the same rule as everywhere: a long ID has 29 bits
            extended = number > 0x7FF or len(text.strip().lower().removeprefix("0x")) > 3
        data = parse_hex(data) if isinstance(data, str) else bytes(data)
        frame = CanFrame(number, data, extended, fd, fd, port=_port(port))
        self._run.ask_window(lambda: self._run.send(frame))

    def wait_for(self, id=None, seconds=5, port=None):
        """Wait for a message. Returns it, or None if it did not come in time."""
        wanted = None
        if id is not None:
            wanted = parse_number(id, "The ID") if isinstance(id, str) else id
        return self._run.next_message(
            seconds, lambda m: (wanted is None or int(m.id, 16) == wanted) and port in (None, m.port))

    def read(self, name, seconds=5, port=None):
        """Wait for a value, such as read("Engine speed"), and return its number."""
        message = self._run.next_message(seconds, lambda m: name in m.values and port in (None, m.port))
        if message is None:
            known = ", ".join(sorted(self._run.names_seen)) or "none"
            raise ScriptProblem(f'No "{name}" arrived within {seconds} seconds. Values seen so far: {known}.')
        return message.values[name]

    def check(self, name, passed):
        """Note a test result, such as check("Engine is warm", temperature > 70)."""
        if not isinstance(name, str):
            raise ScriptProblem('Write the name first, such as check("Engine is warm", temperature > 70).')
        self._run.results.append((name, bool(passed)))
        self._run.write(f"{'PASS' if passed else 'FAIL'}  {name}\n")
        return bool(passed)

    def send_serial(self, data, port="A"):
        """Send text, or bytes such as b"\\x01\\x02", on a serial port."""
        data = data.encode() if isinstance(data, str) else bytes(data)
        port = _port(port)
        self._run.ask_window(lambda: self._run.send_serial(port, data))

    def wait_for_serial(self, text="\n", seconds=5, port="A"):
        """Wait until some text arrives. Returns everything up to there, or None."""
        return self._run.next_text(text, seconds, _port(port))


def _port(port):
    if port not in ("A", "B"):
        raise ScriptProblem('The port must be "A" or "B".')
    return port


class ScriptRun:
    """One run of one script."""

    def __init__(self, session, code):
        self.session, self.code = session, code
        self.output = queue.Queue()          # text to show on the Scripts tab
        self.jobs = queue.Queue()            # things to do in the window's own thread
        self.messages = deque(maxlen=MOST_WAITING)
        self.serial = {"A": deque(), "B": deque()}  # pieces of text that came in
        self.unread = {"A": "", "B": ""}            # the same, once the script looked at it
        self.names_seen = set()
        self.results = []                    # (name, passed) of each check
        self.just_sent = False
        self.stopping = threading.Event()
        self.stop_time = None
        self.failed_line = None              # where the script went wrong, to mark it on the screen
        self.thread = threading.Thread(target=self._main, daemon=True)

    # --- Used by the window ---
    def start(self):
        # Python does one thing at a time and switches between threads. Switch more often than
        # usual, or a script that is busy calculating would make the window slow.
        sys.setswitchinterval(0.0001)
        self.thread.start()

    @property
    def running(self):
        return self.thread.is_alive()

    def stop(self):
        if not self.stopping.is_set():
            self.stopping.set()
            self.stop_time = time.monotonic()

    def entry_arrived(self, entry):
        frame = entry.frame
        if frame.sent:
            return
        values = {name: getattr(value, "value", value) for name, value, _unit in entry.signals}
        self.names_seen.update(values)
        self.messages.append(Message(frame.id_text(), frame.data, frame.port, frame.time,
                                     entry.name, entry.meaning, values))

    def serial_arrived(self, item):
        if not item.sent:
            self.serial[item.port].append(item.data.decode("utf-8", "replace"))

    def tick(self):
        """Called many times a second. Does what the script asked for."""
        try:
            while True:
                function, answer = self.jobs.get_nowait()
                try:
                    function()
                    answer.put(None)
                except Exception as problem:  # give it to the script, which will show it
                    answer.put(problem)
        except queue.Empty:
            pass
        if self.stop_time and time.monotonic() - self.stop_time > KILL_AFTER and self.running:
            # The script is in a loop without wait(). This makes Python raise Stopped inside it.
            ctypes.pythonapi.PyThreadState_SetAsyncExc(
                ctypes.c_ulong(self.thread.ident), ctypes.py_object(Stopped))
            self.stop_time = time.monotonic()

    def send(self, frame):
        self.session.check_can_send(frame.port)
        self.messages.clear()  # from now on, wait_for() should only see answers to this message
        self.just_sent = True
        self.session.send_can(replace(frame))

    def send_serial(self, port, data):
        self.serial[port].clear()
        self.unread[port] = ""
        self.session.send_serial(port, data)

    # --- Used by the script, in its own thread ---
    def _main(self):
        try:
            tools = ScriptTools(self)
            names = {name: getattr(tools, name) for name in dir(tools) if not name.startswith("_")}
            exec(compile(self.code, FILE, "exec"), {"__name__": "__main__", **names})
        except Stopped:
            self.output.put("Stopped.\n")
        except SystemExit:
            pass
        except BaseException as problem:
            self.output.put(self._explain(problem))
        self.output.put(self._summary())

    def _explain(self, problem):
        if isinstance(problem, SyntaxError) and problem.filename == FILE:
            self.failed_line = problem.lineno
            return f"Line {problem.lineno} is not valid Python: {problem.msg}\n"
        lines = [part.lineno for part in traceback.extract_tb(problem.__traceback__) if part.filename == FILE]
        self.failed_line = lines[-1] if lines else None
        text = str(problem)
        # Our own explanations need no extra words. For the rest, show what Python calls it.
        if type(problem).__name__ not in ("ScriptProblem", "NotAllowed", "ValueError"):
            text = f"{type(problem).__name__}: {text}"
        return f"Line {self.failed_line}: {text}\n" if lines else f"{text}\n"

    def _summary(self):
        if not self.results:
            return "Finished.\n"
        failed = [name for name, passed in self.results if not passed]
        text = f"\nFinished. {len(self.results) - len(failed)} of {len(self.results)} checks passed."
        return text + (f" Failed: {', '.join(failed)}.\n" if failed else "\n")

    def write(self, text):
        while self.output.qsize() > MOST_OUTPUT:
            self.pause(0.01)
        self.check_stop()
        self.output.put(text)

    def check_stop(self):
        if self.stopping.is_set():
            raise Stopped

    def pause(self, seconds):
        if self.stopping.wait(max(0, seconds)):
            raise Stopped

    def ask_window(self, function):
        """Let the window do something, and wait until it is done."""
        self.check_stop()
        answer = queue.Queue()
        self.jobs.put((function, answer))
        while True:
            try:
                problem = answer.get(timeout=0.05)
                break
            except queue.Empty:
                self.check_stop()
        if problem:
            raise problem

    def forget_old(self):
        """After a wait, only new messages count. But keep the answers to what was just sent."""
        if not self.just_sent:
            self.messages.clear()

    def next_message(self, seconds, fits):
        end = time.monotonic() + seconds
        try:
            while True:
                while self.messages:
                    message = self.messages.popleft()
                    if fits(message):
                        return message
                if time.monotonic() >= end:
                    return None
                self.pause(0.005)
        finally:
            self.just_sent = False

    def next_text(self, text, seconds, port):
        end = time.monotonic() + seconds
        while True:
            while self.serial[port]:
                self.unread[port] += self.serial[port].popleft()
            before, found, after = self.unread[port].partition(text)
            if found:
                self.unread[port] = after
                return before + found
            if time.monotonic() >= end:
                return None
            self.pause(0.005)
