// main.js: starts the simulator, connects the knob and redraws the display.

const display = document.getElementById("display");
const BRIGHTNESS = { Low: 0.45, Medium: 0.7, High: 1 };

// Some people turn off animations on their computer. We respect that.
const lessMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

// "index.html?device" shows only the device, for use inside another website.
if (location.search === "?device") document.body.classList.add("device-only");

// ---------- Start-up animation ----------

const START_UP_TIME = 1900; // milliseconds
let startUpBegan = null; // null means the animation is not running

function isStartingUp() {
  return startUpBegan !== null;
}

function beginStartUp() {
  goHome();
  slide = null;
  startUpBegan = performance.now();
  showHelp();
}

function finishStartUp() {
  startUpBegan = null;
  slide = null;
  showHelp();
}

// ---------- Sliding from one screen to the next ----------

let slide = null; // the slide in progress, if any
let highlight = 0; // position of the bright menu bar

function slideTo(changeScreen, direction) {
  drawScreen(currentScreen().name, currentScreen().selected, performance.now(), highlight);
  const oldPixels = pixels.slice();
  changeScreen();
  highlight = currentScreen().selected;
  if (!lessMotion) slide = { oldPixels, direction, start: performance.now() };
  showHelp();
}

function applySlide(now) {
  const time = (now - slide.start) / 180;
  if (time >= 1) {
    slide = null;
    return;
  }
  const eased = 1 - (1 - time) ** 2; // fast at first, then slower
  const shift = Math.round(eased * WIDTH);
  const newPixels = pixels.slice();

  for (let y = 0; y < HEIGHT; y++) {
    for (let x = 0; x < WIDTH; x++) {
      const from = slide.direction === "left" ? x + shift : x - shift;
      const rowStart = y * WIDTH;
      let dot;
      if (from >= 0 && from < WIDTH) dot = slide.oldPixels[rowStart + from];
      else dot = newPixels[rowStart + ((from + WIDTH) % WIDTH)];
      pixels[rowStart + x] = dot;
    }
  }
}

// ---------- The help box beside the device ----------

const HELP = {
  home: ["Home", "Each terminal is labelled for its current mode, and a dash means that port is off. Dots move up when data is sent and down when it is received. Press the knob for the menu."],
  menu: ["Main menu", "Turn the knob to move, press it to select."],
  packets: ["Packets", "Newest first. A or B is the port, > is sent and < is received. Press to pause, switch to text or go back."],
  paused: ["Packets", "Paused. Turn the knob to scroll through packets. Press it to resume."],
  packetOptions: ["Packet options", "After you pause, turning the knob scrolls through older packets."],
  wireless: ["Wireless", "Own Wi-Fi keeps the device off other networks. Home Wi-Fi is the option that allows internet access."],
  port: ["Port setup", "Measured is the voltage on the wires. Only settings that apply to the chosen mode appear."],
  mode: ["Choose a mode", "The star marks the current mode. Choose Off for a port you are not using."],
  confirm: ["Confirm the change", "The first choice is No, so an accidental press changes nothing."],
  voltage: ["Choose the voltage", "Match the voltage of the board you are connecting. If you are not sure, check its manual first."],
  confirmVoltage: ["Confirm the voltage", "Too high a voltage can damage the other board, so the first choice is No."],
  volume: ["Buzzer volume", "You hear a sample when you pick a volume. Off silences every sound."],
  stopped: ["Port stopped", "The voltage on the wires does not suit this mode, so the port stays disconnected and nothing gets damaged."],
  startUp: ["Starting up", "The bee flies across while the device starts."],
  other: ["Settings", "Turn to a value and press, or choose Back."],
};

function showHelp() {
  const name = currentScreen().name;
  let help = HELP[name] || HELP[name.replace(/[AB]$/, "")] || HELP.other;
  if (name === "packets" && packetView.paused) help = HELP.paused;
  if (isStartingUp()) help = HELP.startUp;
  document.getElementById("help").innerHTML = `<b>${help[0]}</b>${help[1]}`;
}

// ---------- The knob and the keyboard ----------

const knob = document.getElementById("knob");
let knobAngle = 0; // in degrees

function moveKnob(movement) {
  if (movement === "left") knobAngle -= 18; // a real knob clicks 20 times per turn
  if (movement === "right") knobAngle += 18;
  knob.style.setProperty("--angle", knobAngle + "deg");
  if (movement === "press") {
    knob.classList.add("pressed"); // looks pressed for a moment
    setTimeout(() => knob.classList.remove("pressed"), 110);
  }
  playSound(movement === "press" ? "press" : "turn"); // in sounds.js
  useKnob(movement); // in menu.js
}

const CONTROLS = { "turn-left": "left", "knob": "press", "turn-right": "right" };

for (const name in CONTROLS) {
  const button = document.getElementById(name);
  button.onclick = () => moveKnob(CONTROLS[name]);
  button.onmousedown = (event) => event.preventDefault(); // keeps Enter working as a press
}

const KEYS = {
  ArrowUp: "left", ArrowLeft: "left", ArrowDown: "right", ArrowRight: "right", Enter: "press",
};

addEventListener("keydown", (event) => {
  const movement = KEYS[event.key];
  const onAButton = event.target.closest && event.target.closest("button");
  if (!movement || (movement === "press" && onAButton)) return; // Enter already clicks that button
  event.preventDefault();
  moveKnob(movement);
});

// The shortcut buttons under the help box.
const SHORTCUTS = {
  "Home screen": () => jumpTo(["home"]),
  "Packets": () => jumpTo(["home", "menu", "packets"]),
  "Port A setup": () => jumpTo(["home", "menu", "portA"]),
  "Replay start-up": () => {
    playSound("startUp");
    beginStartUp();
  },
};

function jumpTo(names) {
  startUpBegan = null;
  packetView.paused = false;
  packetView.scroll = 0;
  slideTo(() => {
    openScreens = names.map((name) => ({ name, selected: 0 }));
  }, "left");
}

const shortcutRow = document.getElementById("shortcuts");
shortcutRow.innerHTML = Object.keys(SHORTCUTS).map((name) => `<button>${name}</button>`).join("");
shortcutRow.onclick = (event) => {
  const button = event.target.closest("button");
  if (button) SHORTCUTS[button.textContent]();
};

// ---------- Pretending to connect something ----------

document.querySelectorAll("[data-wires]").forEach((list) => {
  list.innerHTML = WIRED_CHOICES.map((choice) => `<option>${choice}</option>`).join("");
  list.value = WIRED_CHOICES[0]; // some browsers remember the last choice after a reload
  list.onchange = () => {
    ports[Number(list.dataset.wires)].wiredTo = list.value;
    showHelp();
  };
});

// Sounds the alarm and opens the warning once, when a problem first appears.
function warnAboutVoltage() {
  ports.forEach((port, number) => {
    const problem = findProblem(port);
    const isNew = problem !== port.lastProblem || port.mode !== port.lastMode;
    if (problem && isNew) {
      playSound("alarm");
      openScreen("stopped" + "AB"[number]);
    }
    port.lastProblem = problem;
    port.lastMode = port.mode;
  });
}

// ---------- Small drawings on the device ----------

function drawConnector() {
  const wireColors = ["#e0523a", "#2f6fd0", "#1c1a14", "#e9e4d2", "#7c4a9e"];
  let wires = "";
  let screws = "";
  wireColors.forEach((color, i) => {
    const x = 20 + (i - 2) * 5.08; // terminals are 5.08 mm apart
    wires += `<path d="M${x} 1V-8" stroke="${color}"/>`;
    screws += `<circle cx="${x}" cy="5.4" r="1.75" fill="#d6d8dc"/>
      <path d="M${x - 1.1} 6.3L${x + 1.1} 4.5" stroke="#6d7077" stroke-width=".5"/>`;
  });
  document.getElementById("wires").innerHTML = wires;
  document.getElementById("screws").innerHTML = screws;
}

// ---------- The menu map ----------

const MENU_MAP = [
  { name: "home", selected: 0, title: "Home, one port", note: "The usual setup, with the other port off" },
  { name: "home", selected: 0, title: "Home, both ports", note: "Each port gets half the display", portB: "CAN" },
  { name: "menu", selected: 0, title: "Main menu", note: "Packets, both ports, wireless and settings" },
  { name: "packets", selected: 0, title: "Packets", note: "Live list of sent and received data" },
  { name: "packetOptions", selected: 0, title: "Packet options", note: "Pause, hex or text, clear" },
  { name: "portA", selected: 0, title: "Port setup", note: "Mode, measured voltage, speed, terminator" },
  { name: "modeA", selected: 1, title: "Choose mode", note: "UART, RS485, RS232, CAN or Off" },
  { name: "confirmA", selected: 0, title: "Confirm", note: "No is always first" },
  { name: "speedB", selected: 2, title: "Choose speed", note: "CAN lists FD speeds too", portB: "CAN" },
  { name: "voltageA", selected: 1, title: "Choose voltage", note: "Only for UART, 1.2 V to 5 V", portA: "UART" },
  { name: "wireless", selected: 1, title: "Wireless", note: "Off, Bluetooth or Wi-Fi" },
  { name: "settings", selected: 0, title: "Settings", note: "Brightness, volume and device details" },
  { name: "volume", selected: 2, title: "Volume", note: "Off, Low, Medium or High" },
  { name: "stoppedA", selected: 1, title: "Voltage warning", note: "Opens if the voltage is not safe", portA: "UART", wiredTo: "3.3 V board" },
];

function drawMenuMap() {
  const map = document.getElementById("menu-map");
  map.innerHTML = MENU_MAP.map((screen) => `<figure>
    <canvas width="128" height="64" role="img" aria-label="${screen.title} screen"></canvas>
    <figcaption><b>${screen.title}</b>${screen.note}</figcaption></figure>`).join("");

  map.querySelectorAll("canvas").forEach((canvas, i) => {
    changeMode(0, MENU_MAP[i].portA || "RS485"); // some pictures need another mode
    changeMode(1, MENU_MAP[i].portB || "Off");
    ports[0].wiredTo = MENU_MAP[i].wiredTo || "Matching device";
    drawScreen(MENU_MAP[i].name, MENU_MAP[i].selected, performance.now());
    showPixels(canvas);
  });
  ports[0].wiredTo = "Matching device";
  changeMode(0, "RS485");
  changeMode(1, "Off");
}

// ---------- Redraw the display, about 60 times a second ----------

function redraw(now) {
  const screen = currentScreen();

  // Move the bright bar a little closer to the selected row each time.
  highlight += (screen.selected - highlight) * (lessMotion ? 1 : 0.35);
  if (Math.abs(screen.selected - highlight) < 0.04) highlight = screen.selected;

  if (isStartingUp() && now - startUpBegan > START_UP_TIME) finishStartUp();

  if (!isStartingUp() && !slide) warnAboutVoltage();

  if (isStartingUp()) {
    pixels.fill(0);
    drawStartUp(lessMotion ? 1 : Math.max(0, (now - startUpBegan) / START_UP_TIME));
  } else {
    drawScreen(screen.name, screen.selected, now, highlight);
    if (slide) applySlide(now);
  }

  showPixels(display, BRIGHTNESS[settings.brightness]);
  requestAnimationFrame(redraw);
}

// ---------- Start everything ----------

drawConnector();
drawDiagram();
addModeButtons();
highlightDiagram();

for (let i = 0; i < 8; i++) makeSampleTraffic(); // so the packet list is not empty
drawMenuMap();
dots = [];

showHelp();
setInterval(makeSampleTraffic, 750);
requestAnimationFrame(redraw);
