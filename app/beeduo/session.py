"""session.py: the middle of the app. It sits between the link and the window.

It passes received messages to everyone who asked for them, and it is the one place that
decides whether sending is allowed.
"""

import queue
import time
from dataclasses import replace

from . import links
from .device_protocol import PortSettings
from .frames import CanFrame, check_frame

MOST_EVENTS_AT_ONCE = 3000  # so a very busy bus cannot freeze the window


class NotAllowed(Exception):
    """The message was not sent. The text says why, for the user to read."""


class Session:
    def __init__(self):
        self.link = None
        self.connected = False
        self.settings = {"A": PortSettings(), "B": PortSettings()}
        self.sending_on = {"A": False, "B": False}
        # Functions to call when something happens. The window fills these in.
        self.on_frame = []     # called with a CanFrame
        self.on_serial = []    # called with a SerialData
        self.on_change = []    # called with Connected, Closed, Problem and so on
        self.on_tick = []      # called with the time, many times a second

    def connect(self, link):
        self.disconnect()
        self.link = link
        link.start()

    def disconnect(self):
        if self.link:
            link, self.link = self.link, None
            link.stop()
            self._lost(links.Closed())

    def _lost(self, event):
        self.connected = False
        self.link = None
        self.settings = {"A": PortSettings(), "B": PortSettings()}
        self.sending_on = {"A": False, "B": False}  # so nothing starts sending by surprise
        self._tell(event)

    def _tell(self, event):
        for function in self.on_change:
            function(event)

    def set_port(self, port, settings):
        """Ask the device to change a port. Sending goes off, to be safe."""
        if not self.connected:
            raise NotAllowed("Connect to a device first.")
        self.sending_on[port] = False
        self.link.set_port(port, replace(settings, listen_only=True))

    def allow_sending(self, port, allowed):
        if not self.connected or self.settings[port].mode == "Off":
            raise NotAllowed("Connect to a device and set up the port first.")
        self.sending_on[port] = allowed
        self.link.set_port(port, replace(self.settings[port], listen_only=not allowed))

    def set_filters(self, filters):
        if self.connected:
            for port in self.link.ports:
                self.link.set_filters(port, filters)

    def check_can_send(self, port):
        if not self.connected:
            raise NotAllowed("Connect to a device first.")
        if not self.settings[port].is_can:
            raise NotAllowed(f"Port {port} is not in CAN mode.")
        if not self.sending_on[port]:
            raise NotAllowed(f'Tick "Allow sending" for port {port} first.')

    def send_can(self, frame):
        self.check_can_send(frame.port)
        if frame.fd and self.settings[frame.port].mode != "CAN FD":
            raise NotAllowed("Set the port to CAN FD to send CAN FD messages.")
        check_frame(frame)
        self.link.send_can(frame)

    def send_all(self, outbox, port):
        """Send everything in an outbox. If sending is off, throw it away and return False."""
        frames = outbox[:]
        outbox.clear()  # "clear" keeps the same list, which its owner still uses
        try:
            for frame in frames:
                self.send_can(replace(frame, port=port))
        except NotAllowed:
            return False
        return True

    def send_serial(self, port, data):
        if not self.connected:
            raise NotAllowed("Connect to a device first.")
        if self.settings[port].mode not in ("UART", "RS232", "RS485"):
            raise NotAllowed(f"Port {port} is not in a serial mode.")
        if not self.sending_on[port]:
            raise NotAllowed(f'Tick "Allow sending" for port {port} first.')
        self.link.send_serial(port, data)

    def poll(self):
        """Called many times a second by the window. Handles everything that came in."""
        for _ in range(MOST_EVENTS_AT_ONCE):
            if self.link is None:
                break
            try:
                event = self.link.events.get_nowait()
            except queue.Empty:
                break
            self._handle(event)
        now = time.monotonic()
        for function in self.on_tick:
            function(now)

    def _handle(self, event):
        if isinstance(event, CanFrame):
            for function in self.on_frame:
                function(event)
        elif isinstance(event, links.SerialData):
            for function in self.on_serial:
                function(event)
        elif isinstance(event, links.Closed):
            self._lost(event)
        else:
            if isinstance(event, links.Connected):
                self.connected = True
            elif isinstance(event, links.SettingsChanged):
                self.settings[event.port] = event.settings
            self._tell(event)
