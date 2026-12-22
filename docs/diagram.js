// diagram.js: draws the block diagram and lights up the path each port uses.
//
// Everything is drawn as SVG text. Positions are x (from the left) and
// y (from the top) inside a drawing 1120 wide and 706 tall.

function block(x, y, width, height, name, note) {
  const center = x + width / 2;
  const middle = y + height / 2;
  return `<rect x="${x}" y="${y}" width="${width}" height="${height}" rx="8"/>
    <text x="${center}" y="${middle - 3}" text-anchor="middle">${name}</text>
    <text class="note" x="${center}" y="${middle + 15}" text-anchor="middle">${note}</text>`;
}

function label(x, y, text, align = "middle") {
  return `<text class="note" x="${x}" y="${y}" text-anchor="${align}">${text}</text>`;
}

// In a path, M means "start here", H is a horizontal line and V a vertical one.
function arrow(path) {
  return `<path d="${path}" marker-end="url(#arrowhead)"/>`;
}

function twoWayArrow(path) {
  return `<path d="${path}" marker-start="url(#arrowhead)" marker-end="url(#arrowhead)"/>`;
}

// A named group, so highlightDiagram() can find it and light it up.
function group(name, content) {
  return `<g data-part="${name}">${content}</g>`;
}

function drawLeftSide() {
  return block(20, 40, 170, 50, "Desktop app", "Windows and Linux")
    + twoWayArrow("M190 65H270") + label(230, 58, "Wi-Fi, BLE")
    + block(20, 106, 170, 50, "Android app", "later")
    + twoWayArrow("M190 131H270") + label(230, 124, "Wi-Fi, BLE")
    + block(20, 206, 170, 50, "1.3″ OLED", "128 × 64")
    + arrow("M270 231H190") + label(230, 224, "I2C")
    + block(20, 272, 170, 50, "Rotary encoder", "turn and press")
    + arrow("M190 297H270") + label(230, 290, "GPIO")
    + block(20, 336, 170, 50, "Buzzer", "sounds and alerts")
    + arrow("M270 361H190") + label(230, 354, "PWM")
    + block(20, 400, 170, 50, "USB-C", "data and charging")
    + twoWayArrow("M190 425H270") + label(230, 418, "USB data")
    + block(270, 30, 160, 440, "ESP32-S3", "runs everything");
}

function drawPower() {
  return arrow("M105 450V540") + label(115, 500, "5 V", "start")
    + block(20, 540, 170, 50, "MCP73832", "battery charger")
    + twoWayArrow("M105 590V640")
    + block(20, 640, 170, 50, "Battery", "about 250 mAh")
    + arrow("M190 565H270")
    + block(270, 540, 160, 50, "ME6217", "3.3 V supply")
    + arrow("M350 540V470") + label(360, 510, "3.3 V", "start")
    + arrow("M430 565H500")
    + `<text x="512" y="570">3.3 V to every other chip</text>`;
}

function drawVoltageCheck() {
  return block(880, 540, 220, 50, "ADS1015", "measures the terminal voltage")
    + arrow("M1065 462V540")
    + arrow("M930 540V505H405V470") + label(600, 498, "I2C");
}

// Port B is port A turned upside down, so these two helpers flip the y positions.
function drawPort(letter) {
  const isA = letter === "A";
  const lineY = (y) => (isA ? y : 500 - y);
  const blockY = (y, height) => (isA ? y : 500 - y - height);

  const can = twoWayArrow(`M430 ${lineY(60)}H500`) + label(465, lineY(60) - 7, "SPI")
    + block(500, blockY(38, 44), 140, 44, "MCP2518FD", "CAN FD controller")
    + twoWayArrow(`M640 ${lineY(60)}H690`)
    + block(690, blockY(38, 44), 170, 44, "TCAN3413", "CAN transceiver")
    + twoWayArrow(`M860 ${lineY(60)}H1030`);

  const rs485 = twoWayArrow(`M430 ${lineY(114)}H690`)
    + label(560, lineY(114) - 7, "UART and direction")
    + block(690, blockY(92, 44), 170, 44, "THVD2410", "RS485 transceiver")
    + twoWayArrow(`M860 ${lineY(114)}H1030`);

  const uart = twoWayArrow(`M430 ${lineY(168)}H690`) + label(560, lineY(168) - 7, "UART")
    + block(690, blockY(146, 44), 170, 44, "TXU0202", "UART level shifter")
    + twoWayArrow(`M860 ${lineY(168)}H900`);

  const rs232 = twoWayArrow(`M430 ${lineY(236)}H690`)
    + (isA ? label(560, 229, "UART, one channel per port") : "")
    + twoWayArrow(`M860 ${lineY(236)}H880V${lineY(184)}H900`);

  const relays = block(900, blockY(146, 48), 90, 48, "Relays", "protect")
    + twoWayArrow(`M990 ${lineY(170)}H1030`);

  const terminals = block(1030, blockY(38, 156), 70, 156, "Port " + letter, `${letter}1, ${letter}2`);

  return group(letter + "-CAN", can) + group(letter + "-RS485", rs485)
    + group(letter + "-UART", uart) + group(letter + "-RS232", rs232)
    + group(letter + "-relays", relays) + group(letter + "-terminals", terminals);
}

function drawDiagram() {
  const arrowhead = `<defs><marker id="arrowhead" viewBox="0 0 10 10" refX="9" refY="5"
    markerWidth="7" markerHeight="7" orient="auto-start-reverse" markerUnits="userSpaceOnUse">
    <path d="M0 0L10 5L0 10z"/></marker></defs>`;

  document.getElementById("diagram").innerHTML = arrowhead + drawLeftSide()
    + drawPort("A") + drawPort("B")
    + group("RS232-chip", block(690, 220, 170, 60, "SP3232E", "RS232, both ports"))
    + block(1030, 228, 70, 44, "GND", "shared")
    + drawVoltageCheck()
    + drawPower();
}

// ---------- Mode buttons and highlighting ----------

const modeButtonRows = document.querySelectorAll("[data-port]");

function addModeButtons() {
  modeButtonRows.forEach((row) => {
    row.innerHTML = MODES.map((mode) => `<button>${mode}</button>`).join("");
    row.onclick = (event) => {
      const button = event.target.closest("button");
      if (!button) return;
      changeMode(Number(row.dataset.port), button.textContent);
      goHome();
      finishStartUp();
    };
  });
}

function highlightDiagram() {
  const lit = new Set();
  ports.forEach((port, i) => {
    if (!isOn(port)) return; // nothing lights up for a port that is off
    const letter = "AB"[i];
    lit.add(letter + "-" + port.mode);
    lit.add(letter + "-terminals");
    if (port.mode === "UART" || port.mode === "RS232") lit.add(letter + "-relays");
    if (port.mode === "RS232") lit.add("RS232-chip");
  });

  document.querySelectorAll("[data-part]").forEach((part) => {
    part.classList.toggle("on", lit.has(part.dataset.part));
  });
  modeButtonRows.forEach((row, i) => {
    for (const button of row.children) {
      button.setAttribute("aria-pressed", button.textContent === ports[i].mode);
    }
  });
}
