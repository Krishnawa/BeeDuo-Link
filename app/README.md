# BeeDuo-Link Analyzer

A CAN and serial analyzer for Windows and Linux. It works today with a simulated device, so you can try everything before the BeeDuo-Link hardware exists.

![The Trace tab, with live J1939 and CANopen messages explained in plain words](../docs/images/app-trace.png)

## Start the app

**The easy way:** on GitHub, open **Actions**, choose the newest green **Desktop app** run, and download the Windows or Linux file under **Artifacts**. Unzip it and start it. Keep `LICENSES.txt` with the program if you share it. You need to be signed in to GitHub. Windows may warn about an unknown program, because the file is not signed.

**From the code:** install [Python](https://www.python.org/downloads/) 3.10 or newer, open a terminal in this `app` folder, then type:

```
python -m venv .venv
.venv\Scripts\activate            (Windows)
source .venv/bin/activate         (Linux)
pip install -r requirements.txt
python main.py
```

Then press **Connect**. "Simulated device" is already chosen. Port A has a pretend truck engine, and port B has a pretend motor and car computer.

**New here?** Read the [guide to the app](../docs/app-guide.md), with pictures of every part. To automate your work, read [Write your own scripts](../docs/app-scripting.md).

## What each tab does

| Tab | What you can do | Similar to |
| --- | --- | --- |
| Trace | See every message with its meaning, or the latest one of each ID. Filter, save and open recordings | CANalyzer, PCAN-View |
| Dashboard | Dials and warning lights for engine speed, temperature, oil pressure and more. Add, change and remove dials | CANalyzer panels |
| Graphs | Tick values to see them as live graphs. Zoom, go back in time, save. Open DBC files for your own names | canAnalyser, SavvyCAN |
| Logic | See messages on a time line, and the bits of each message | DSView, PulseView |
| Send | Send a message once or on repeat, and keep a list of saved commands | PCAN-View, CANalyzer |
| J1939 | Send a PGN, ask for one, and see devices and active faults. Long messages work both ways | CANalyzer's J1939 option |
| CANopen | See nodes, start and stop them, and read or write their settings | CANopen setup tools |
| OBD-II / UDS | Read and clear fault codes, read the VIN and live values, or send any request | Diagnostic testers |
| Simulate | Stand in for a missing device, reply automatically, and play recordings back | CANoe, BUSMASTER |
| Scripts | Write small Python scripts that read values, send messages and check the results | CANoe test scripts |
| Serial A, Serial B | One tab for each port, so both can work at the same time. Send and receive on UART, RS232 and RS485, with help for Modbus RTU | PuTTY, Modbus tools |

The ideas come from those tools. None of their code was copied.

Recordings use the same file formats as other tools: `.asc` and `.blf` (Vector), `.trc` (PEAK), `.log` (Linux candump and SavvyCAN) and `.csv`.

## Staying safe

Every port starts in listen-only mode. Nothing is sent until you tick **Allow sending** for that port, and it turns off again when you change the port or disconnect. **A CAN command can move or stop real machinery**, so practise on the simulated device first. Leave the terminator off on a vehicle that already has its own.

## Ways to connect

| Choice | For | Tested so far |
| --- | --- | --- |
| Simulated device | Learning and trying the app | Yes |
| USB | BeeDuo-Link with a cable | With a simulated device on a pretend USB port |
| Wi-Fi | BeeDuo-Link over the network | With a simulated device over a real network connection |
| Bluetooth | BeeDuo-Link nearby | Only with a stand-in for the Bluetooth radio |
| Other CAN adapter | Vector VN1610, PEAK, Kvaser, CANable and Linux SocketCAN, through [python-can](https://python-can.readthedocs.io) | With python-can's pretend adapter, not real ones |
| Other serial adapter | Any COM port, such as a USB-to-RS485 cable | With a pretend port |

To try the Wi-Fi choice, run `python -m beeduo.simulator` in a second terminal, then connect to `127.0.0.1:3333`.

Other adapters need their maker's driver. A NEXIQ adapter does not work with this app, because it uses a different kind of driver (RP1210).

## What it cannot do

- **Show the real electrical signal.** The Logic tab works the bits out from each message. Noise, wrong voltages and bad cables need an oscilloscope or a real logic analyzer.
- **LIN, K-Line, J1850 and FlexRay** need extra chips that BeeDuo-Link does not have.
- **Vector's own programs** do not work with BeeDuo-Link. They need Vector's hardware.
- **Bluetooth** is much slower than USB. Use USB for a busy CAN bus, or tick "Filter in the device".
- **Very fast answers:** some long messages need an answer within a fraction of a second. Over Bluetooth that may fail until the device handles it by itself.
- The J1939 names cover common messages only. The full list is sold by SAE, so open a DBC file for others.

## What each file does

New to the code? Read them in this order.

| File | What it does |
| --- | --- |
| `main.py` | Starts the app |
| `beeduo/frames.py` | Describes one CAN message |
| `beeduo/session.py` | Connects everything, and decides if sending is allowed |
| `beeduo/links.py` | USB, Wi-Fi, Bluetooth and other adapters |
| `beeduo/device_protocol.py` | The language between the app and the device. **The firmware must follow this file** |
| `beeduo/simulator.py` | The pretend BeeDuo-Link |
| `beeduo/nodes.py` | The pretend truck engine, motor and car computer |
| `beeduo/j1939.py` | J1939, for trucks and heavy machines |
| `beeduo/canopen.py` | CANopen, for factory machines |
| `beeduo/isotp.py` | Cuts long car-diagnostic messages into pieces and joins them |
| `beeduo/uds.py` | UDS and OBD-II, for car diagnostics |
| `beeduo/modbus.py` | Modbus RTU, for RS485 |
| `beeduo/explain.py` | Gives each message a name and a meaning |
| `beeduo/signals.py` | Named values, and DBC files |
| `beeduo/dashboard.py` | Decides what the dials and warning lights show |
| `beeduo/bits.py` | Works out the bits of a message, for the Logic tab |
| `beeduo/scripting.py` | Runs the scripts that users write, and holds words such as `send` and `read` |
| `beeduo/examples/` | The example scripts |
| `beeduo/simulation.py` | Repeated messages, automatic replies and playback |
| `beeduo/logfile.py` | Saves and opens recordings |
| `beeduo/ui/window.py` | The main window |
| `beeduo/ui/connect_bar.py` | The top part, with the connection and port settings |
| `beeduo/ui/..._tab.py` | One file for each tab. `signals_tab.py` is the Graphs tab |
| `beeduo/ui/graphs.py` | Draws the graphs |
| `beeduo/ui/time_view.py` | Zooming, dragging and the time axis, for graphs and the Logic tab |
| `beeduo/ui/widgets.py` | Small parts that all tabs share |
| `tests/` | Checks that everything works |
| `build.py` | Makes the single program file, and `LICENSES.txt` with the licences of everything inside |
| `beeduo/NOTICES.txt` | The text behind the **About** button |
| `licenses/` | Licence texts that some libraries do not bring along |

An easy first change: add a message to `PGN_NAMES` in `j1939.py`, then start the app again.

## Run the tests

```
pip install -r requirements-dev.txt
python -m pytest
```

J1939, CANopen and ISO-TP are also checked against independent free libraries, so our code is not only tested against itself. GitHub runs all tests on Windows and Linux after every change to the app.

## Licence

The app is open source under the [MIT licence](../LICENSE). Anyone may use, change, share and sell it, as long as they keep the copyright notice and the licence text.

It uses other people's libraries, which keep their own licences. Most are MIT or BSD. **PySide6** and **python-can** use the LGPL. If you share or sell the app:

- Keep `LICENSES.txt` with the program, and keep the **About** button.
- Let people replace those two libraries with their own versions. Sharing the source code, as this repository does, makes that possible. To swap one, install your version with `pip`, then run `python main.py` or `python build.py`.
