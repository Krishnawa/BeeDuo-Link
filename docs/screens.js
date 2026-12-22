// screens.js: draws each screen of the 128 x 64 display.
//
// "pixels" is a list of 128 x 64 dots, where 1 is lit and 0 is dark.
// The functions below fill that list. showPixels() then puts it on the page.

const WIDTH = 128;
const HEIGHT = 64;
let pixels = new Uint8Array(WIDTH * HEIGHT);

// ---------- Drawing tools ----------

function drawDot(x, y, lit = 1) {
  x = Math.floor(x);
  y = Math.floor(y);
  if (x >= 0 && y >= 0 && x < WIDTH && y < HEIGHT) pixels[y * WIDTH + x] = lit;
}

function drawBox(x, y, width, height, lit = 1) {
  for (let row = 0; row < height; row++) {
    for (let column = 0; column < width; column++) drawDot(x + column, y + row, lit);
  }
}

function drawText(x, y, text, lit = 1) {
  for (const letter of String(text)) {
    const shape = FONT[letter.charCodeAt(0) - FIRST_LETTER] || FONT[0];
    for (let column = 0; column < 5; column++) {
      const bits = parseInt(shape.substr(column * 2, 2), 16);
      for (let row = 0; row < 8; row++) {
        if ((bits >> row) & 1) drawDot(x + column, y + row, lit);
      }
    }
    x += 6; // 5 dots for the letter and 1 dot of space
  }
}

function drawCenteredText(centerX, y, text) {
  const textWidth = text.length * 6 - 1;
  drawText(Math.round(centerX - textWidth / 2), y, text);
}

function drawTitleBar(title, rightText = "") {
  drawBox(0, 0, WIDTH, 10);
  drawText(2, 1, title, 0);
  drawText(WIDTH - 2 - rightText.length * 6, 1, rightText, 0);
}

// ---------- Home screen ----------

// Where each terminal sits above the display, from left to right.
const TERMINAL_X = [20, 42, 64, 86, 108];

function drawHome(now) {
  const labels = [...TERMINAL_LABELS[ports[0].mode], "GND", ...TERMINAL_LABELS[ports[1].mode]];
  labels.forEach((label, i) => drawCenteredText(TERMINAL_X[i], 1, label));

  // A dotted line under every terminal in use, except ground.
  for (const i of [0, 1, 3, 4]) {
    const port = ports[i < 2 ? 0 : 1];
    if (!isOn(port) || findProblem(port)) continue;
    for (let y = 11; y < 24; y += 4) drawDot(TERMINAL_X[i], y);
  }

  for (const dot of dots) drawMovingDot(dot, now);

  drawBox(0, 25, WIDTH, 1);
  const portsOn = ports.filter(isOn);
  if (portsOn.length === 2) drawBothPorts();
  else if (portsOn.length === 1) drawOnePort(portsOn[0]);
  else drawCenteredText(64, 36, "Both ports off");

  drawBox(0, 54, WIDTH, 1);
  drawText(0, 56, settings.wireless === "Off" ? "USB only" : settings.wireless);
  drawBattery();
}

function drawBattery() {
  drawText(92, 56, BATTERY_LEVEL + "%");
  drawBox(112, 56, 14, 7);
  drawBox(113, 57, 12, 5, 0);
  drawBox(126, 58, 2, 3);
  drawBox(114, 58, Math.round(BATTERY_LEVEL / 10), 3);
}

// With one port on, its details use the full width.
function drawOnePort(port) {
  drawText(0, 28, "Port " + "AB"[ports.indexOf(port)] + "  " + port.mode);
  if (findProblem(port)) {
    drawText(0, 37, "Not connected");
    drawText(0, 46, findProblem(port));
    return;
  }
  let details = port.speed;
  if (port.mode !== "CAN") details += "  " + port.format;
  if (port.mode === "UART") details += "  " + port.voltage;
  drawText(0, 37, details);
  drawText(0, 46, "Sent " + (port.sent % 1000) + "  Got " + (port.received % 1000));
}

// With both ports on, each gets half of the display.
function drawBothPorts() {
  drawBox(63, 25, 1, 29);
  ports.forEach((port, i) => {
    const x = i * 66;
    drawText(x, 28, "AB"[i] + " " + port.mode);
    if (findProblem(port)) {
      drawText(x, 37, "Stopped");
      drawText(x, 46, measuredVoltage(port) + " V");
      return;
    }
    drawText(x, 37, port.speed);
    drawText(x, 46, "T" + (port.sent % 1000) + " R" + (port.received % 1000));
  });
}

// Dots move up when data is sent and down when it is received.
function drawMovingDot(dot, now) {
  const progress = (now - dot.start) / 700; // 0 at the start, 1 at the end
  if (progress < 0 || progress > 1) return;

  const y = dot.wasSent ? 22 - progress * 12 : 10 + progress * 12;
  const firstTerminal = dot.port * 3; // port A starts at 0 and port B at 3
  const bothWires = usesWirePair(ports[dot.port]);
  if (bothWires || dot.wasSent) drawBox(TERMINAL_X[firstTerminal] - 1, y, 3, 3);
  if (bothWires || !dot.wasSent) drawBox(TERMINAL_X[firstTerminal + 1] - 1, y, 3, 3);
}

// ---------- Packet screen ----------

function bytesAsHex(bytes) {
  return bytes.map((byte) => byte.toString(16).toUpperCase().padStart(2, "0")).join(" ");
}

// Bytes that are not readable letters are shown as a dot.
function bytesAsText(bytes) {
  return bytes.map((byte) => (byte > 31 && byte < 123 ? String.fromCharCode(byte) : ".")).join("");
}

function drawPackets() {
  drawTitleBar("Packets", packetView.paused ? "Paused" : "Live");
  if (packetView.packets.length === 0) {
    drawCenteredText(64, 32, "Waiting for data");
    return;
  }

  const visible = packetView.packets.slice(packetView.scroll, packetView.scroll + 5);
  visible.forEach((packet, row) => {
    let text = packetView.showHex ? bytesAsHex(packet.bytes) : bytesAsText(packet.bytes);
    if (packet.canId) text = packet.canId + " " + text;
    if (text.length > 18) text = text.slice(0, 17).trimEnd() + "+"; // "+" means there is more
    const direction = packet.wasSent ? ">" : "<";
    drawText(1, 13 + row * 10, "AB"[packet.port] + direction + " " + text);
  });
}

// ---------- Menu lists ----------

// "highlight" is where the bright bar is. It can be between two rows while it slides.
function drawList(list, selected, highlight) {
  drawTitleBar(list.title);
  const count = list.items.length;
  const firstRow = Math.max(0, Math.min(selected - 2, count - 4)); // 4 rows fit

  list.items.slice(firstRow, firstRow + 4).forEach((item, row) => {
    const y = 14 + row * 13;
    drawText(6, y, item.text);
    if (item.value) drawText(118 - item.value.length * 6, y, item.value);
    if (item.isCurrent) drawText(108, y, "*");
  });

  // Swap lit and dark dots to make the bright bar.
  const barY = Math.round(Math.max(12, Math.min(51, 12 + (highlight - firstRow) * 13)));
  for (let y = barY; y < barY + 12; y++) {
    for (let x = 0; x < 122; x++) pixels[y * WIDTH + x] ^= 1;
  }

  // Scroll bar, only when the list is longer than the screen.
  if (count > 4) {
    drawBox(125, 12, 1, 51);
    drawBox(124, 12 + (firstRow / count) * 51, 3, (4 / count) * 51);
  }
}

// ---------- Start-up animation ----------

const BEE = [
  "....##...##.....",
  "...#..#.#..#....",
  "...#...#...#....",
  "....#..#..#.....",
  "..##########....",
  ".##.##.##.###...",
  "###.##.##.####..",
  "###.##.##.###.#.",
  ".##.##.##.####..",
  "..##########....",
];

function drawStartUp(progress) {
  const beeX = -18 + progress * 82;
  const beeY = 14 + Math.sin(progress * 14) * 4;
  const wingsUp = Math.floor(progress * 40) % 2 === 0;

  BEE.forEach((line, row) => {
    if (row < 2 && !wingsUp) return; // hiding the wing tips makes them flap
    [...line].forEach((mark, column) => {
      if (mark === "#") drawDot(beeX + column, beeY + row);
    });
  });

  for (let x = 0; x < beeX - 4; x += 7) drawDot(x, 20 + Math.sin(x / 9) * 4); // trail

  const name = "BeeDuo-Link";
  const lettersShown = Math.ceil(progress * 1.4 * name.length);
  drawCenteredText(64, 42, name.slice(0, lettersShown).padEnd(name.length));
}

// ---------- Choosing a screen and showing it ----------

function drawScreen(name, selected, now, highlight = selected) {
  pixels.fill(0);
  if (name === "home") drawHome(now);
  else if (name === "packets") drawPackets();
  else drawList(MENUS[name](), selected, highlight); // MENUS is in menu.js
}

function showPixels(canvas, brightness = 1) {
  const context = canvas.getContext("2d");
  const image = context.createImageData(WIDTH, HEIGHT);
  const litColor = [223, 246, 255];
  const darkColor = [5, 7, 8];
  for (let i = 0; i < pixels.length; i++) {
    for (let c = 0; c < 3; c++) {
      image.data[i * 4 + c] = pixels[i] ? litColor[c] * brightness : darkColor[c];
    }
    image.data[i * 4 + 3] = 255; // fully solid
  }
  context.putImageData(image, 0, 0);
}
