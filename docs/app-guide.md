# Guide to the BeeDuo-Link Analyzer

This guide shows what each part of the app is for. You need no hardware and no knowledge of CAN. [How to start the app](../app/README.md#start-the-app) is explained separately.

## A few words first

| Word | Meaning |
| --- | --- |
| CAN | Two wires that many devices in a vehicle or machine share. Every device hears every message |
| Message | A short packet with an ID and up to 8 bytes of data (up to 64 with CAN FD) |
| ID | A number that says what the message is about |
| Hex | A way to write bytes with the digits 0 to 9 and A to F. `FF` is 255 |
| J1939 | The language of trucks, buses and heavy machines on CAN |
| CANopen | The language of many factory machines on CAN |
| OBD-II, UDS | The languages for diagnosing cars |
| UART, RS232, RS485 | Simpler serial connections between two or more devices |
| Modbus | A language that many RS485 devices speak |
| DBC file | A list that says which bytes mean what. Vehicle and device makers write them |

## Your first five minutes

1. Press **Connect**. "Simulated device" is already chosen.
2. Look at the **Trace** tab. Messages come in, with their meaning in plain words.
3. Open the **Dashboard** and the **Graphs** tab to see the same data as pictures.
4. Open the **Scripts** tab and press **Run**.

Port A has a pretend truck engine. Port B has a pretend motor and a pretend car computer.

## The top of the window

**Connect with** chooses how to reach the device: simulated, USB, Wi-Fi, Bluetooth, or an adapter from another maker.

Each port then has its own line. Choose the **mode** and the **speed**, and press **Apply**. All devices on a CAN bus must use the same speed. If you see no messages, try 250000 and 500000 first, which are the most common.

- **120 Ω terminator:** a CAN bus needs one resistor at each end. Leave this off on a vehicle, which already has them.
- **Allow sending:** off at first, so the app only listens. Tick it when you want to send. **A command can move or stop a real machine**, so practise with the simulated device.
- **Explain as:** the language to use for the explanations. "Automatic" is usually right.

## Trace: every message

![The Trace tab](images/app-trace.png)

A list of everything that happens. Switch to the latest message of each ID for a calmer view. Type an ID in the filter box to see only that one, with `x` for "any digit". **Save…** and **Open…** work with recordings from other tools as well. Opened recordings also appear on the Graphs and Logic tabs.

Double-click a message to see its bits on the Logic tab.

## Dashboard: dials and warning lights

![The Dashboard tab with six warning lights and six dials](images/app-dashboard.png)

The newest values at a glance. The red part of a dial is the warning area. When the needle is there, the dial says "Too high" or "Too low".

- **Add a dial:** press **Add dial** and choose a value. The list has every value the app knows, and every value that came in, including those from your DBC file. There is room for 12 dials.
- **Change or remove a dial:** click it. You can choose another value, the scale and the warning limits, or press **Remove dial**.
- **Start again:** **Reset dials** brings the first six back.

The app remembers your dials. The warning lights keep working without them.

| Light | Comes on when |
| --- | --- |
| Stop engine | The engine itself asks for it (the red lamp in the J1939 message DM1) |
| Check engine | The engine reports a fault (the amber or exhaust lamp in DM1) |
| Engine hot | The coolant is above 105 °C |
| Low oil pressure | The oil pressure is below 100 kPa while the engine runs |
| Low battery | Below 11.8 V, or below 23.6 V on a 24 V truck |
| Low fuel | Less than 10% is left |

"No data" means that nobody sent this value in the last 5 seconds. The limits are common ones, not those of your engine, so set your own. **Do not use this dashboard as the only warning on a running machine.**

Trucks send most values by themselves. A car must be asked: tick **Read live values** on the OBD-II / UDS tab.

## Graphs: values over time

![The Graphs tab with engine speed, vehicle speed and coolant temperature](images/app-graphs.png)

Every value that comes in is listed on the left. Tick one to add its graph, and untick it to remove the graph. Up to 8 fit at a time. Turn the mouse wheel to zoom and drag to go back in time. Point at a graph to read the value at that moment. **Follow live** returns to now.

**Save values…** makes a file for Excel, and **Save picture…** makes an image. For names that the app does not know, open a **DBC file**.

## Logic: the bits of a message

![The Logic tab with messages on a time line and the CAN H and CAN L lines of one message](images/app-logic.png)

The upper part shows when each message was on the wire. Click one to see its bits below, as a logic analyzer would show them. Shaded bits are extra ones that CAN adds to keep all devices in step.

The app works these bits out from the message. **They are not a measurement**, so this view cannot show noise, a wrong voltage or a bad cable. For that you need an oscilloscope or a real logic analyzer.

## Send: your own messages

Write an ID and data, then press **Send once**. Or give it a name, add it to the list, and tick **Repeat** to send it again and again. The app keeps the list for next time.

## J1939: trucks and heavy machines

![The J1939 tab](images/app-j1939.png)

Choose a question, such as the vehicle identification number, and press **Ask**. The lower part lists the devices on the bus and their active faults. You can also send any message number (PGN).

## CANopen: factory machines

See the devices (nodes), start and stop them, and read or change their settings.

## OBD-II / UDS: cars

![The OBD-II / UDS tab with two fault codes, a VIN and live values](images/app-diagnostics.png)

Read fault codes, the VIN and live values. Clearing fault codes erases them for good, so write them down first.

## Simulate: stand in for a device

Let the app behave like a truck engine, a motor or a car computer. You can also answer a message automatically, or play a recording back. This is useful for testing one device on your desk.

## Scripts: let the app do the work

![The Scripts tab](images/app-scripts.png)

Write a small Python program that reads values, sends messages and checks the results. [Write your own scripts](app-scripting.md) explains it from the very beginning.

## Serial A and Serial B: UART, RS232 and RS485

![The Serial B tab](images/app-serial-b.png)

Each port has its own tab, so you can use both at the same time. First set the port's mode at the top of the window. Then type text and press Enter. The lower part asks a Modbus device on RS485 for its values.

## If something does not work

| Problem | Try this |
| --- | --- |
| No messages | Check the mode, the speed, and that H and L are not swapped |
| "Tick Allow sending" | Tick it in the line of that port |
| A message has no meaning beside it | The app does not know it. Open a DBC file on the Graphs tab |
| The device is not in the list | Press **Search** again, and check the cable or that Bluetooth is on |
| Not sure what a yellow line means | Read it, then click it to close it |
