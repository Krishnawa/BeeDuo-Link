// device.js: everything the simulated device knows.
// It holds the two ports, the settings and the sample traffic.

// The modes, and the names of the two terminals in each mode.
// "Off" is also a mode, because most people use only one port at a time.
const TERMINAL_LABELS = {
  UART: ["TX", "RX"],
  RS485: ["A+", "B-"],
  RS232: ["TX", "RX"],
  CAN: ["H", "L"],
  Off: ["-", "-"],
};
const MODES = Object.keys(TERMINAL_LABELS);

// The speeds you can choose in each mode.
const SPEEDS = {
  UART: ["9600", "19200", "115200", "921600"],
  RS485: ["9600", "19200", "115200", "460800"],
  RS232: ["9600", "19200", "115200", "460800"],
  CAN: ["250k", "500k", "500k/2M", "500k/5M"],
  Off: [],
};
const DEFAULT_SPEED = { UART: "115200", RS485: "9600", RS232: "9600", CAN: "500k/2M", Off: "" };

// The signal voltages you can choose for UART. A port starts at the lowest of the common
// ones, so it cannot damage a 1.8 V board before you have picked the right voltage.
const VOLTAGES = ["1.2 V", "1.8 V", "2.5 V", "3.3 V", "5 V"];
const SAFE_VOLTAGE = "1.8 V";

// ports[0] is port A and ports[1] is port B. The simulator starts with only A on.
const ports = [
  { mode: "RS485", speed: "9600", format: "8N1", voltage: SAFE_VOLTAGE, terminator: "On",
    wiredTo: "Matching device", sent: 12, received: 12 },
  { mode: "Off", speed: "", format: "8N1", voltage: SAFE_VOLTAGE, terminator: "Off",
    wiredTo: "Matching device", sent: 0, received: 0 },
];

const settings = { wireless: "Bluetooth", brightness: "High", volume: "Medium" };

const BATTERY_LEVEL = 78; // percent, a made-up number

// The packet list on the display.
const packetView = { packets: [], showHex: true, paused: false, scroll: 0 };

// The small moving dots on the home screen.
let dots = [];

function isOn(port) {
  return port.mode !== "Off";
}

// RS485 and CAN use both wires together. UART and RS232 use one wire each way.
function usesWirePair(port) {
  return port.mode === "RS485" || port.mode === "CAN";
}

// ---------- The voltage check ----------
// The device measures the wires before it connects a port. If the voltage does not suit
// the mode, the port stays disconnected so nothing gets damaged.

// What you can pretend to connect, and the voltage the device would measure.
const WIRED_VOLTAGE = {
  "1.8 V board": 1.8,
  "3.3 V board": 3.3,
  "5 V board": 5,
  "RS232 device": -6,
  "24 V supply": 24,
};
const WIRED_CHOICES = ["Matching device", ...Object.keys(WIRED_VOLTAGE)];
const USUAL_VOLTAGE = { RS485: 2, RS232: -6, CAN: 2.5, Off: 0 };

function measuredVoltage(port) {
  if (port.wiredTo in WIRED_VOLTAGE) return WIRED_VOLTAGE[port.wiredTo];
  return port.mode === "UART" ? parseFloat(port.voltage) : USUAL_VOLTAGE[port.mode];
}

// Says why a port must stay disconnected. An empty answer means it is safe.
function findProblem(port) {
  const measured = measuredVoltage(port);
  if (port.mode === "RS232" && Math.abs(measured) > 13) return measured + " V is too high";
  if (port.mode !== "UART") return ""; // the RS485 and CAN chips survive up to 50 V

  if (measured < 0) return "Looks like RS232";
  if (measured > 5) return measured + " V is too high";
  if (Math.abs(measured - parseFloat(port.voltage)) > 0.3) return "Board uses " + measured + " V";
  return "";
}

// Data only flows when the right kind of device is on the wires.
function canTalk(port) {
  if (!isOn(port) || findProblem(port)) return false;
  if (port.wiredTo === "Matching device" || port.mode === "UART") return true;
  return port.mode === "RS232" && port.wiredTo === "RS232 device";
}

function changeMode(portNumber, newMode) {
  const port = ports[portNumber];
  port.mode = newMode;
  port.speed = DEFAULT_SPEED[newMode];
  port.voltage = SAFE_VOLTAGE;
  port.terminator = usesWirePair(port) ? "On" : "Off";
  dots = dots.filter((dot) => dot.port !== portNumber);
  highlightDiagram(); // in diagram.js
}

// ---------- Sample traffic ----------
// The real device would read the ports. Here we make up packets instead.

function addPacket(portNumber, wasSent, bytes, canId) {
  const now = performance.now();
  if (wasSent) ports[portNumber].sent++;
  else ports[portNumber].received++;

  // Three dots per packet, one shortly after the other.
  dots = dots.filter((dot) => now - dot.start < 900);
  for (let i = 0; i < 3; i++) {
    dots.push({ port: portNumber, wasSent, start: now + i * 160 });
  }

  if (!packetView.paused) {
    packetView.packets.unshift({ port: portNumber, wasSent, bytes, canId });
    packetView.packets.length = Math.min(packetView.packets.length, 60);
  }
}

function textToBytes(text) {
  return [...text].map((letter) => letter.charCodeAt(0));
}

// Modbus messages end with two check bytes, so the receiver can spot errors.
function addModbusCheck(bytes) {
  let check = 0xffff;
  for (const byte of bytes) {
    check ^= byte;
    for (let bit = 0; bit < 8; bit++) {
      check = check & 1 ? (check >> 1) ^ 0xa001 : check >> 1;
    }
  }
  return [...bytes, check & 255, check >> 8];
}

let step = 0;

// A port sends a question and then gets a reply. If both ports are on, they take turns.
function makeSampleTraffic() {
  const portsInUse = [0, 1].filter((number) => canTalk(ports[number]));
  if (portsInUse.length === 0) return;
  const portNumber = portsInUse[(step >> 1) % portsInUse.length];
  const isQuestion = step % 2 === 0;
  const mode = ports[portNumber].mode;

  if (mode === "CAN") {
    const bytes = [step & 255, 16 + (step % 9), 0x7f, (step * 7) & 255];
    if (step % 3 === 0) addPacket(portNumber, true, bytes, "7E0");
    else addPacket(portNumber, false, bytes, "1A" + (step % 8));
  } else if (mode === "RS485") {
    if (isQuestion) addPacket(portNumber, true, addModbusCheck([1, 3, 0, 0, 0, 1]));
    else addPacket(portNumber, false, addModbusCheck([1, 3, 2, 0, 200 + (step % 20)]));
  } else {
    if (isQuestion) addPacket(portNumber, true, textToBytes("READ"));
    else addPacket(portNumber, false, textToBytes("T=24." + (step % 10)));
  }
  step++;
}
