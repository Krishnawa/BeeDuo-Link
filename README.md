# 🐝 BeeDuo-Link

**A pocket-sized, battery-powered adapter for UART, RS485, RS232 and CAN FD, with a second port when you need it.**

![The BeeDuo-Link simulator, showing the device with its five-terminal connector, display and turning knob](docs/images/simulator.png)

BeeDuo-Link connects a computer or phone to serial and CAN devices over USB, Wi-Fi or Bluetooth LE. Its small display shows what each terminal is for and what data is moving, so you can set it up and check a connection without opening an app.

> **Status: planning.** The simulator and the first desktop app work today, without hardware. The circuit board and firmware have not been built yet, so sizes, parts and battery life below are targets, not measurements.

## Try the simulator

The simulator is a web page that behaves like the planned device. Turn and press the knob, change the port modes and watch sample packets arrive. To see the voltage check, set port A to UART and connect it to a 3.3 V board.

1. Download this repository (**Code → Download ZIP**) and unzip it.
2. Open `docs/index.html` in your browser. There is nothing to install.

To put it on a website, upload the `docs` folder and add this where you want the device to appear:

```html
<iframe src="docs/index.html?device" title="BeeDuo-Link simulator" width="100%" height="760" style="border:0"></iframe>
```

`?device` shows only the device and its help text. Leave it out to show the whole page, including the 3D view, block diagram and menu map.

## Try the desktop app

![The BeeDuo-Link Analyzer showing live CAN messages explained in plain words](docs/images/app-trace.png)

The BeeDuo-Link Analyzer runs on Windows and Linux. It shows, sends and simulates CAN, CAN FD, J1939, CANopen, OBD-II and UDS messages, and it is a terminal for UART, RS232, RS485 and Modbus. It has a dashboard with dials, live graphs, a logic view, and small Python scripts for automatic tests. Until the hardware exists, it connects to a simulated device.

![The dashboard with warning lights and dials for engine speed, vehicle speed, coolant temperature, oil pressure, battery voltage and fuel](docs/images/app-dashboard.png)

- [How to start it](app/README.md)
- [Guide to every part of the app](docs/app-guide.md)
- [Write your own scripts](docs/app-scripting.md), for beginners

## What it will do

- **One port or two.** Most jobs need only one port, so either port can be turned off. When both are on, any mix works, including CAN on both.
- **Live terminal labels.** The display sits beside the connector and names each terminal for the mode in use.
- **Packets on the display.** Moving dots show sent and received data, and a packet list shows the contents as hex or text.
- **One simple knob.** Turn it to move and press it to select. Nothing needs to be held down.
- **A small buzzer.** It plays short sounds and alerts, with a volume setting.
- **Voltage check.** The device measures the wires before it connects a UART or RS232 port. If the voltage is not safe for that mode, the port stays disconnected and a warning appears.
- **Three ways to connect.** USB-C, Wi-Fi or Bluetooth LE.
- **Desktop app.** Windows and Linux first, with an Android app later.
- **Small.** The target is about 50 × 40 × 18 mm, including the case and battery.

## The display screens

![All the display screens: home with one port, home with both ports, main menu, packets, packet options, port setup, choose mode, confirm, choose speed, choose voltage, wireless, settings, volume and voltage warning](docs/images/screens.png)

Press the knob on the home screen to open the menu. Every list ends with Back. These pictures come from the simulator, so you can try each screen yourself.

## What is inside

![The device taken apart: knob, front cover, display, circuit board, battery and back cover](docs/images/exploded-view.png)

On the website this is a 3D view that you can turn around and take apart. It shows an example board with guessed sizes. The real board will replace it once it is designed.

## The connector

Both ports share one connector with five screw terminals. The display shows a dash beside the terminals of a port that is off.

| Mode | A1 | A2 | GND | B1 | B2 |
| --- | --- | --- | --- | --- | --- |
| UART | TX | RX | GND | TX | RX |
| RS485 | A+ | B- | GND | A+ | B- |
| RS232 | TX | RX | GND | TX | RX |
| CAN / CAN FD | H | L | GND | H | L |

UART boards use different signal voltages. You will be able to set each UART port to 1.2, 1.8, 2.5, 3.3 or 5 V on the display. It starts at 1.8 V, and the device asks you to confirm before it changes.

RS232 uses higher voltages than UART. Because the modes share terminals, the design needs protection parts so that choosing the wrong mode does not damage the device.

## How it works

![Block diagram of BeeDuo-Link with port A in RS485 mode and port B turned off](docs/images/block-diagram.png)

The ESP32-S3 is the main chip. It runs the display, knob, USB and wireless, and passes data to the chip that matches each port's mode. The chips for a port that is off stay switched off, which saves battery.

| Part | Job |
| --- | --- |
| ESP32-S3-MINI-1 | Main controller with Wi-Fi, Bluetooth LE and USB |
| MCP2518FD (one per port) | CAN FD controller |
| TCAN3413 (one per port) | Connects the CAN controller to the CAN wires |
| THVD2410 (one per port) | Connects to the RS485 wires |
| SP3232E (shared) | Converts to RS232 voltages for both ports |
| TXU0202 (one per port) | Shifts UART signals to the voltage you choose |
| ADS1015 | Measures the terminal voltage before a port connects |
| TLV9062 | Makes the chosen voltage for each port |
| TPS60150 | 5 V supply for the voltage setting |
| Relays | Connect and protect the UART and RS232 lines |
| 1.3" OLED, 128 × 64 | Display |
| Rotary encoder with push button | The knob for the menus |
| Small buzzer | Sounds and alerts |
| MCP73832 and ME6217 | Battery charging and the 3.3 V supply |
| Lithium cell, about 250 mAh | Estimated 1 to 2 hours on Wi-Fi |

## Wireless and privacy

- **Local mode is the default.** The device uses USB, Bluetooth or its own Wi-Fi network, and sends nothing to the internet.
- **Internet access is optional.** It stays off until the owner turns it on. The first version is planned to work through a VPN to the owner's home network.
- **Protection.** Bluetooth pairing and a separate Wi-Fi password for each device are planned, because the device can send data to real equipment.

## Roadmap

- [x] Plan the hardware
- [x] Build the display and menu simulator
- [ ] Prototype on an ESP32-S3 development board
- [x] Build a first Windows and Linux app that works with a simulated device
- [ ] Test the app with the real device over USB, Wi-Fi and Bluetooth
- [ ] Test the battery and charging
- [ ] Design and test the circuit board in KiCad
- [ ] Finish the firmware, case and user guide
- [ ] Build the Android app

## What is in this repository

| Path | What it is |
| --- | --- |
| `README.md` | This page |
| `hardware/` | The first draft of the circuit. Its [README](hardware/README.md) explains the files |
| `app/` | The Windows and Linux app. Its [README](app/README.md) explains every file |
| `.github/workflows/app.yml` | Tests and builds the app on GitHub |
| `docs/app-guide.md`, `docs/app-scripting.md` | The guides to the desktop app |
| `docs/index.html` | The simulator's text and drawings |
| `docs/style.css` | Colors, sizes and layout |
| `docs/device.js` | What the simulated device knows: ports, settings and sample traffic |
| `docs/screens.js` | Draws each screen on the display |
| `docs/menu.js` | Decides what turning and pressing the knob does |
| `docs/sounds.js` | The buzzer sounds. Change the numbers to make your own |
| `docs/diagram.js` | Draws the block diagram |
| `docs/exploded.js` | The 3D view that takes the device apart |
| `docs/lib/three.js` | [three.js](https://threejs.org), a free library that draws the 3D view. No need to read or change it |
| `docs/main.js` | Starts everything and handles animation |
| `docs/font.js` | Letter shapes for the display |
| `docs/images/` | Pictures used on this page |
| `Kicad/KiCadoodle` | KiCad symbol and footprint library, linked from [its own repository](https://github.com/Krishnawa/KiCadoodle) |

**New to the code?** Read `device.js` first, then `menu.js`, then `screens.js`. Each file starts with a short note on what it does. For an easy first change, edit the choices in `SPEEDS` in `device.js` and reload the page.

## License

Everything here is open source. You may use, change, share and sell it, as long as you keep the copyright notices and the licence texts.

- **Software, website and documents:** the [MIT licence](LICENSE).
- **Hardware design, in the `hardware` folder:** the [CERN Open Hardware Licence, Permissive](hardware/LICENSE). It works like MIT, but is written for circuits and physical products.

Some parts belong to others and keep their own licences: the libraries inside the [desktop app](app/README.md#licence), [three.js](docs/lib/LICENSE-three.txt) in the simulator, and the KiCad library in its own repository.
