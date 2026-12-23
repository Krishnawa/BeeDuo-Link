"""dashboard.py: decides what the dials and warning lights show. ui/dashboard_tab.py draws them."""

import time
from dataclasses import dataclass, replace

from . import j1939, uds

TOO_OLD = 5.0        # seconds. After this, a value that stopped coming is no longer shown
MOST_DIALS = 12
ENGINE_RUNS = 400    # rpm. A stopped engine has no oil pressure, and that is normal
LOW_12V, LOW_24V = 11.8, 23.6  # volts. Below this, a car or truck battery is getting empty

OTHER_NAMES = {"Control module voltage": "Battery voltage"}  # cars call it something else


@dataclass
class Dial:
    name: str                         # which value it shows
    unit: str
    lowest: float                     # the number where the scale starts
    highest: float                    # the number where the scale ends
    warn_below: float | None = None   # None means: no warning
    warn_above: float | None = None


DIALS = [
    Dial("Engine speed", "rpm", 0, 4000),
    Dial("Vehicle speed", "km/h", 0, 160),
    Dial("Coolant temperature", "°C", 0, 140, warn_above=105),
    Dial("Oil pressure", "kPa", 0, 1000, warn_below=100),
    Dial("Battery voltage", "V", 8, 32, warn_below=LOW_12V),
    Dial("Fuel level", "%", 0, 100, warn_below=10),
]

# A sensible end of the scale for each unit, for values that are not in the list above
SCALES = {"%": 100, "°C": 140, "rpm": 4000, "km/h": 160, "kPa": 1000, "V": 32, "L/h": 100, "g/s": 500}


def known_units():
    """Every value the app can read without a DBC file: {name: unit}."""
    found = {name: unit for signals in j1939.SIGNALS.values() for name, unit, *_ in signals}
    found |= {name: unit for name, unit, *_ in uds.PIDS.values()}
    return {OTHER_NAMES.get(name, name): unit for name, unit in found.items()}


# Light name -> (color, the value it watches). The first two come from the engine itself.
LIGHTS = {
    "Stop engine": ("red", None),
    "Check engine": ("amber", None),
    "Engine hot": ("red", "Coolant temperature"),
    "Low oil pressure": ("red", "Oil pressure"),
    "Low battery": ("amber", "Battery voltage"),
    "Low fuel": ("amber", "Fuel level"),
}


@dataclass
class Reading:
    value: float
    unit: str
    source: tuple   # (port, message name)
    moment: float


class Dashboard:
    def __init__(self):
        self.dials = [replace(d) for d in DIALS]
        self.usual = [replace(d) for d in DIALS]  # limits for the lights if a dial was removed
        self.readings = {}  # value name -> its newest Reading
        self.lamps = {}     # (port, sender) -> (stop lamp, warning lamp, moment)

    def take(self, entry, now=None):
        """Look at one explained message, and remember what is useful."""
        now = time.monotonic() if now is None else now
        source = (entry.frame.port, entry.name)
        for name, value, unit in entry.signals:
            name = OTHER_NAMES.get(name, name)
            value = getattr(value, "value", value)  # DBC files can give a number a name
            old = self.readings.get(name)
            # Two devices may send the same value. Stay with one, or the needle would jump.
            if old and old.source != source and now - old.moment < TOO_OLD:
                continue
            if isinstance(value, (int, float)):
                self.readings[name] = Reading(value, unit, source, now)
                if name == "Battery voltage":
                    self.check_battery_type(value)
        if entry.whole and entry.whole.pgn == 65226 and entry.whole.data:
            # DM1 starts with the engine's own lamps, 2 bits for each. 01 means "on".
            lamps = entry.whole.data[0]
            stop, warning, exhaust = (lamps >> shift & 3 == 1 for shift in (4, 2, 6))
            self.lamps[(entry.frame.port, entry.whole.source)] = (stop, warning or exhaust, now)

    def check_battery_type(self, volts):
        """Trucks have 24 V batteries. If we see such a voltage, warn at 23.6 V instead of 11.8 V."""
        for dial in self.dials + self.usual:
            if volts > 18 and dial.name == "Battery voltage" and dial.warn_below == LOW_12V:
                dial.warn_below = LOW_24V

    def clear(self):
        self.readings, self.lamps = {}, {}
        for dial in self.dials + self.usual:
            if dial.name == "Battery voltage" and dial.warn_below == LOW_24V:
                dial.warn_below = LOW_12V  # the next vehicle may be a car

    def value(self, name, now=None):
        """The newest value, or None if there is none or it is too old."""
        now = time.monotonic() if now is None else now
        reading = self.readings.get(name)
        return reading.value if reading and now - reading.moment < TOO_OLD else None

    def warning(self, dial, now=None):
        """'Too low', 'Too high', or '' when all is well."""
        value = self.value(dial.name, now)
        if value is None:
            return ""
        if dial.warn_above is not None and value > dial.warn_above:
            return "Too high"
        if dial.warn_below is not None and value < dial.warn_below:
            speed = self.value("Engine speed", now)
            if dial.name == "Oil pressure" and speed is not None and speed < ENGINE_RUNS:
                return ""
            return "Too low"
        return ""

    def light(self, name, now=None):
        """True: on. False: off. None: we do not know, because nothing about it came in."""
        now = time.monotonic() if now is None else now
        watches = LIGHTS[name][1]
        if watches is None:
            position = 0 if name == "Stop engine" else 1
            known = [lamps for lamps in self.lamps.values() if now - lamps[2] < TOO_OLD]
            return any(lamps[position] for lamps in known) if known else None
        if self.value(watches, now) is None:
            return None
        dial = next(d for d in self.dials + self.usual if d.name == watches)  # your limits come first
        return self.warning(dial, now) != ""
