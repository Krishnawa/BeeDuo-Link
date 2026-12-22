"""Checks the connection to the device: packets, USB, Wi-Fi, Bluetooth and recordings."""

import os
import socket
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from beeduo import device_protocol as dp
from beeduo import links, logfile
from beeduo.frames import CanFrame, check_frame, parse_hex
from beeduo.session import NotAllowed, Session
from beeduo.simulator import SimulatedDevice


def test_packets_survive_noise_and_small_pieces():
    writer, reader = dp.PacketWriter(), dp.PacketReader()
    frame = CanFrame(0x18FEF100, bytes(range(8)), True, port="B", time=12.5)
    stream = b"noise\xbe\xbe" + writer.build(*dp.pack_can(frame)) + writer.build(dp.HELLO)
    packets = [p for byte in stream for p in reader.feed(bytes([byte]))]
    assert [p[0] for p in packets] == [dp.CAN_FRAME, dp.HELLO]
    assert dp.unpack_can(*packets[0][1:]) == frame


def test_damaged_and_missing_packets():
    writer, reader = dp.PacketWriter(), dp.PacketReader()
    good, damaged, last = (writer.build(dp.PROBLEM, "A", bytes([65 + i]) * 4) for i in range(3))
    damaged = damaged[:-1] + bytes([damaged[-1] ^ 1])
    assert [p[2] for p in reader.feed(good + damaged + last)] == [b"AAAA", b"CCCC"]
    assert reader.missing == 1


def test_settings_status_and_filters_round_trip():
    settings = dp.PortSettings("UART", 460800, 8_000_000, False, True, "Even", 2, 3.3)
    assert dp.unpack_settings(dp.pack_settings("A", settings)[2]) == settings
    status = dp.PortStatus(True, "24 V is too high", 55, 1, 2, 70000, 24.1, -3.25)
    assert dp.unpack_status(dp.pack_status("A", status)[2]) == status
    filters = [(0x18FEF100, 0x1FFFFF00, True), (0x7E8, 0x7FF, False)]
    assert dp.unpack_filters(dp.pack_filters("A", filters)[2]) == filters
    assert dp.matches(CanFrame(0x18FEF133, extended=True), filters)
    assert not dp.matches(CanFrame(0x7E9), filters)


def test_impossible_frames_are_refused():
    for frame in (CanFrame(0x800), CanFrame(1, bytes(9)), CanFrame(1, bytes(9), fd=True),
                  CanFrame(0x20000000, extended=True)):
        with pytest.raises(ValueError):
            check_frame(frame)


class Recorder:
    """A session, plus lists of everything that came in."""

    def __init__(self, link):
        self.session = Session()
        self.frames, self.serial, self.changes = [], [], []
        self.session.on_frame.append(self.frames.append)
        self.session.on_serial.append(self.serial.append)
        self.session.on_change.append(self.changes.append)
        self.session.connect(link)

    def wait(self, condition, seconds=8):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.session.poll()
            if condition():
                return
            time.sleep(0.01)
        raise AssertionError(f"Waited too long. Changes: {self.changes[-5:]}")

    def set_port(self, port, **settings):
        settings = dp.PortSettings(**settings)
        self.session.set_port(port, settings)
        self.wait(lambda: self.session.settings[port] == settings)

    def allow(self, port):
        self.session.allow_sending(port, True)
        self.wait(lambda: not self.session.settings[port].listen_only)

    def got(self, kind):
        return [c for c in self.changes if isinstance(c, kind)]


def exercise(link):
    """The same check for every kind of link: receive, send, serial, disconnect."""
    r = Recorder(link)
    s = r.session
    r.wait(lambda: s.connected)
    r.set_port("A", mode="CAN", speed=250_000)
    r.wait(lambda: any(f.id == 0x0CF00400 for f in r.frames))
    with pytest.raises(NotAllowed):  # sending must be off at first
        s.send_can(CanFrame(0x18EA00F9, parse_hex("EB FE 00"), True))
    r.allow("A")
    s.send_can(CanFrame(0x18EAFFF9, parse_hex("E5 FE 00"), True))  # ask for engine hours
    r.wait(lambda: any(f.sent for f in r.frames))
    r.wait(lambda: any(f.id >> 8 & 0xFFFF == 65253 for f in r.frames))
    r.set_port("B", mode="RS485", speed=9600)
    r.allow("B")
    s.send_serial("B", parse_hex("01 03 00 00 00 01 84 0A"))
    r.wait(lambda: any(d.port == "B" and not d.sent and d.data[:3] == b"\x01\x03\x02" for d in r.serial))
    s.disconnect()
    assert not s.connected and s.sending_on == {"A": False, "B": False}


def test_simulated_link():
    exercise(links.SimulatedLink())


def test_wrong_speed_and_filter():
    r = Recorder(links.SimulatedLink())
    r.wait(lambda: r.session.connected)
    r.set_port("A", mode="CAN", speed=500_000)
    r.wait(lambda: any(c.status.receive_errors > 127 for c in r.got(links.StatusChanged)))
    assert not r.frames
    r.session.set_filters([(0x0CF00400, 0x1FFFFFFF, True)])
    r.set_port("A", mode="CAN", speed=250_000)
    r.wait(lambda: len(r.frames) > 20)
    assert {f.id for f in r.frames} == {0x0CF00400}
    r.session.disconnect()


def serve(device, read, write, stop):
    while not stop.is_set():
        try:
            data = read()
            if data:
                device.receive(data)
            output = device.tick(time.monotonic())
            if output:
                write(output)
        except OSError:
            return


def test_wifi_link():
    stop = threading.Event()
    with socket.create_server(("127.0.0.1", 0)) as server:
        def run():
            client, _ = server.accept()
            client.settimeout(0.005)

            def read():
                try:
                    return client.recv(4096)
                except TimeoutError:
                    return b""

            serve(SimulatedDevice(), read, client.sendall, stop)
            client.close()

        threading.Thread(target=run, daemon=True).start()
        exercise(links.WifiLink(f"127.0.0.1:{server.getsockname()[1]}"))
        stop.set()


def test_wifi_device_goes_away():
    with socket.create_server(("127.0.0.1", 0)) as server:
        r = Recorder(links.WifiLink(f"127.0.0.1:{server.getsockname()[1]}"))
        client, _ = server.accept()
        client.sendall(dp.build_packet(dp.HELLO, "A", bytes([dp.VERSION]) + b"test"))
        r.wait(lambda: r.session.connected)
        client.close()
        r.wait(lambda: r.got(links.Closed))
        assert r.got(links.Closed)[0].reason and not r.session.connected


def test_something_else_answers():
    with socket.create_server(("127.0.0.1", 0)) as server:
        r = Recorder(links.WifiLink(f"127.0.0.1:{server.getsockname()[1]}"))
        client, _ = server.accept()
        client.sendall(b"I am a printer")
        r.wait(lambda: r.got(links.Closed))
        assert "did not answer" in r.got(links.Closed)[0].reason
        client.close()


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no pretend serial ports")
def test_usb_link():
    import pty
    import select
    import tty

    device_end, app_end = pty.openpty()
    tty.setraw(app_end)
    stop = threading.Event()

    def read():
        ready, _, _ = select.select([device_end], [], [], 0.005)
        return os.read(device_end, 4096) if ready else b""

    threading.Thread(target=serve, daemon=True, args=(
        SimulatedDevice(), read, lambda data: os.write(device_end, data), stop)).start()
    exercise(links.UsbLink(os.ttyname(app_end)))
    stop.set()


def test_bluetooth_link(monkeypatch):
    """There is no Bluetooth radio in a test, so this replaces only the Bluetooth library."""
    import asyncio

    import bleak

    device = SimulatedDevice()

    class FakeClient:
        def __init__(self, address):
            self.is_connected = True
            self.services = SimpleNamespace(get_characteristic=lambda uuid: SimpleNamespace(
                max_write_without_response_size=20))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            self.task.cancel()

        async def start_notify(self, uuid, callback):
            async def run():
                while True:
                    output = device.tick(time.monotonic())
                    for i in range(0, len(output), 20):
                        callback(None, bytearray(output[i:i + 20]))
                    await asyncio.sleep(0.005)

            self.task = asyncio.create_task(run())

        async def write_gatt_char(self, characteristic, data, response):
            assert len(data) <= 20
            device.receive(data)

    monkeypatch.setattr(bleak, "BleakClient", FakeClient)
    exercise(links.BluetoothLink("AA:BB"))


def test_other_can_adapter():
    """python-can's own pretend bus stands in for a Vector, PEAK or Kvaser adapter."""
    import can

    r = Recorder(links.OtherCanAdapter("virtual", "beeduo-test"))
    r.wait(lambda: r.session.connected)
    r.set_port("A", mode="CAN", speed=250_000)
    with can.Bus(interface="virtual", channel="beeduo-test") as other:
        time.sleep(0.1)
        other.send(can.Message(arbitration_id=0x123, data=b"\x01", is_extended_id=False))
        r.wait(lambda: any(f.id == 0x123 and not f.sent for f in r.frames))
        r.allow("A")
        time.sleep(0.1)
        r.session.send_can(CanFrame(0x18EAFFF9, b"\x00\xEE\x00", True))
        r.wait(lambda: any(f.sent for f in r.frames))
        assert other.recv(1).arbitration_id == 0x18EAFFF9
    r.session.disconnect()


def test_plain_serial_port():
    r = Recorder(links.PlainSerialLink("loop://"))  # pyserial's port that echoes everything
    r.wait(lambda: r.session.connected)
    r.set_port("A", mode="UART", speed=9600)
    r.allow("A")
    r.session.send_serial("A", b"hello")
    r.wait(lambda: any(not d.sent and b"hello" in d.data for d in r.serial))
    r.session.disconnect()


@pytest.mark.parametrize("ending", ["asc", "blf", "log", "trc", "csv"])
def test_recordings(tmp_path, ending):
    frames = [CanFrame(0x123, b"\x01\x02", time=1000.0),
              CanFrame(0x18FEF100, bytes(range(8)), True, time=1000.25, sent=True)]
    path = str(tmp_path / f"test.{ending}")
    logfile.save(path, frames)
    loaded = logfile.load(path)
    assert [(f.id, f.data, f.extended) for f in loaded] == [(f.id, f.data, f.extended) for f in frames]
    assert loaded[1].time - loaded[0].time == pytest.approx(0.25, abs=0.002)


def test_recording_keeps_ports_and_can_fd(tmp_path):
    frames = [CanFrame(0x1, b"\x01", port="A", time=1.0),
              CanFrame(0x2, bytes(64), fd=True, brs=True, port="B", time=1.5)]
    path = str(tmp_path / "test.asc")
    logfile.save(path, frames)
    assert [(f.port, f.fd, len(f.data)) for f in logfile.load(path)] == [("A", False, 1), ("B", True, 64)]
