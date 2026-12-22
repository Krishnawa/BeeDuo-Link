// exploded.js: the 3D view that takes the device apart.
//
// This is an example board. The real one is not designed yet, so every size and
// position here is a guess, in millimeters. To change the example, edit SIZE and CHIPS.
//
// x goes from left to right, y from the USB end to the connector end, and z from the
// back cover to the knob. The middle of the device is 0, 0, 0.
//
// The 3D drawing itself is done by three.js, a free library in lib/three.js.

const SIZE = {
  case: { width: 40, length: 50, height: 18, corner: 4.5, wall: 1.3 },
  board: { width: 36.6, length: 46.6, height: 1.6, z: -1.2 },
  battery: { width: 30, length: 20, height: 5, y: 8, z: -5 },
  display: { width: 34.5, length: 23, height: 1.5, y: 8.4, z: 6.6 },
  knob: { width: 13, height: 7, y: -13.5, z: 13 },
  connector: { width: 26.8, length: 11, height: 9, y: 23.5 },
};

// How far each layer moves when the device comes apart, and its label.
const LAYERS = [
  { name: "knob", moves: 60, label: "Knob" },
  { name: "front", moves: 45, label: "Front cover" },
  { name: "display", moves: 24, label: "1.3″ display" },
  { name: "board", moves: 0, label: "Circuit board" },
  { name: "battery", moves: -20, label: "Battery" },
  { name: "back", moves: -38, label: "Back cover" },
];

// The chips on the board: [name, x, y, width, length, height, side].
const CHIPS = [
  ["ESP32-S3-MINI-1", -10.6, -13, 15.4, 20.5, 2.4, "back"],
  ["MCP73832 charger", 8, -7, 2.9, 2.8, 1.1, "back"],
  ["ME6217 3.3 V supply", 13, -7, 2.9, 2.8, 1.1, "back"],
  ["MCP2518FD, port A", 11, 11, 4.5, 3, 0.9, "front"],
  ["MCP2518FD, port B", 11, 7, 4.5, 3, 0.9, "front"],
  ["TCAN3413, port A", 16, 11, 2.9, 2.8, 1, "front"],
  ["TCAN3413, port B", 16, 7, 2.9, 2.8, 1, "front"],
  ["TXU0202, port A", 11, -0.5, 2.3, 2, 0.8, "front"],
  ["TXU0202, port B", 15.5, -0.5, 2.3, 2, 0.8, "front"],
  ["THVD2410, port A", -12.5, -8, 4.9, 6, 1.5, "front"],
  ["THVD2410, port B", 12.5, -8, 4.9, 6, 1.5, "front"],
  ["SP3232E", -12.5, -17, 5, 6.4, 1.1, "front"],
  ["TLV9062", 11, -17, 3, 4.9, 1, "front"],
  ["TPS60150", 15.5, -17, 2, 2, 0.8, "front"],
];

// Five relays for each port, in two rows.
for (let i = 0; i < 5; i++) {
  CHIPS.push(["Relay, port A", -15.5 + i * 5.2, 9, 4.4, 7, 2, "front"]);
  CHIPS.push(["Relay, port B", -15.5 + i * 5.2, 1.2, 4.4, 7, 2, "front"]);
}

const COLORS = {
  case: 0x3a3d46, board: 0x0f7a53, chip: 0x17181b, metal: 0xc4c7ce, battery: 0xffc42e,
  connector: 0x1c9a57, knob: 0xf3f1ea, glass: 0x08090b, mark: 0xe0523a, gold: 0xd9b45b,
};

// ---------- Small building tools ----------

function paint(color, roughness = 0.65) {
  return new THREE.MeshStandardMaterial({ color, roughness });
}

// A box with its middle at x, y, z.
function box(width, length, height, color, x = 0, y = 0, z = 0) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, length, height), paint(color));
  mesh.position.set(x, y, z);
  return mesh;
}

// A round part that stands up along z.
function cylinder(width, height, color, x = 0, y = 0, z = 0) {
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(width / 2, width / 2, height, 48), paint(color));
  mesh.rotation.x = Math.PI / 2;
  mesh.position.set(x, y, z);
  return mesh;
}

// Pushes a flat outline into a solid part, starting at height z.
function solid(outline, height, color, z) {
  const shape = new THREE.ExtrudeGeometry(outline, { depth: height, bevelEnabled: false, curveSegments: 20 });
  const mesh = new THREE.Mesh(shape, paint(color));
  mesh.position.z = z;
  return mesh;
}

// The corners of a rounded rectangle, going around from the top middle.
function roundedRectangle(width, length, corner) {
  const x = width / 2;
  const y = length / 2;
  const outline = new THREE.Shape();
  outline.moveTo(0, y);
  outline.lineTo(x - corner, y);
  outline.quadraticCurveTo(x, y, x, y - corner);
  outline.lineTo(x, corner - y);
  outline.quadraticCurveTo(x, -y, x - corner, -y);
  outline.lineTo(corner - x, -y);
  outline.quadraticCurveTo(-x, -y, -x, corner - y);
  outline.lineTo(-x, y - corner);
  outline.quadraticCurveTo(-x, y, corner - x, y);
  outline.closePath();
  return outline;
}

// ---------- The parts ----------

// The side walls of the case, with a gap at the top for the screw connector.
function makeWalls(z, height) {
  const { width, length, corner, wall } = SIZE.case;
  const gap = SIZE.connector.width / 2 + 0.4;
  const outer = roundedRectangle(width, length, corner).getPoints(10);
  const inner = roundedRectangle(width - wall * 2, length - wall * 2, corner - wall).getPoints(10);
  const outsideGap = (point) => point.y < 0 || Math.abs(point.x) > gap;

  const outline = new THREE.Shape();
  outline.moveTo(gap, length / 2);
  outer.filter(outsideGap).forEach((point) => outline.lineTo(point.x, point.y));
  outline.lineTo(-gap, length / 2);
  outline.lineTo(-gap, length / 2 - wall);
  inner.filter(outsideGap).reverse().forEach((point) => outline.lineTo(point.x, point.y));
  outline.lineTo(gap, length / 2 - wall);
  outline.closePath();
  return solid(outline, height, COLORS.case, z);
}

function makeFront() {
  const { width, length, height, corner, wall } = SIZE.case;
  const { display, knob } = SIZE;

  // The flat top, with a gap for the screw connector.
  const gap = SIZE.connector.width / 2 + 0.4;
  const plate = new THREE.Shape();
  plate.moveTo(gap, length / 2);
  roundedRectangle(width, length, corner).getPoints(10)
    .filter((point) => point.y < 0 || Math.abs(point.x) > gap)
    .forEach((point) => plate.lineTo(point.x, point.y));
  plate.lineTo(-gap, length / 2);
  plate.lineTo(-gap, 17.8);
  plate.lineTo(gap, 17.8);
  plate.closePath();

  const screenHole = new THREE.Path(); // the part of the display you can see
  const left = -15.4;
  const bottom = display.y - 8.2;
  screenHole.moveTo(left, bottom);
  screenHole.lineTo(left, bottom + 16.4);
  screenHole.lineTo(-left, bottom + 16.4);
  screenHole.lineTo(-left, bottom);
  screenHole.closePath();

  const knobHole = new THREE.Path();
  knobHole.absarc(0, knob.y, 3.8, 0, Math.PI * 2, true);
  plate.holes.push(screenHole, knobHole);

  const front = new THREE.Group();
  front.add(solid(plate, wall, COLORS.case, height / 2 - wall), makeWalls(0, height / 2 - wall));
  return front;
}

function makeBack() {
  const { width, length, height, corner, wall } = SIZE.case;
  const back = new THREE.Group();
  back.add(solid(roundedRectangle(width, length, corner), wall, COLORS.case, -height / 2));
  back.add(makeWalls(-height / 2 + wall, height / 2 - wall));
  return back;
}

function makeKnob() {
  const { width, height, y, z } = SIZE.knob;
  const part = new THREE.Group();
  part.add(cylinder(width, height, COLORS.knob, 0, y, z));
  part.add(box(0.9, 3.4, 0.3, COLORS.mark, 0, y + 4, z + height / 2));
  return part;
}

// The display shows the same picture as the simulator at the top of the page.
function makeDisplay() {
  const { width, length, height, y, z } = SIZE.display;
  const part = new THREE.Group();
  part.add(box(width, length, height, COLORS.glass, 0, y, z));

  screenPicture = new THREE.CanvasTexture(document.getElementById("display"));
  screenPicture.magFilter = THREE.NearestFilter;
  screenPicture.colorSpace = THREE.SRGBColorSpace;
  const picture = new THREE.Mesh(
    new THREE.PlaneGeometry(29.4, 14.7),
    new THREE.MeshBasicMaterial({ map: screenPicture }),
  );
  picture.position.set(0, y, z + height / 2 + 0.05);
  part.add(picture);
  return part;
}

function makeBattery() {
  const { width, length, height, y, z } = SIZE.battery;
  const part = new THREE.Group();
  part.add(box(width, length, height, COLORS.battery, 0, y, z));
  part.add(box(2.5, length, height + 0.1, COLORS.metal, width / 2 - 1.2, y, z));
  return part;
}

function makeBoard() {
  const { width, length, height, z } = SIZE.board;
  const top = z + height / 2;
  const bottom = z - height / 2;
  const part = new THREE.Group();
  part.add(solid(roundedRectangle(width, length, 3), height, COLORS.board, bottom));

  for (const [name, x, y, chipWidth, chipLength, chipHeight, side] of CHIPS) {
    const chipZ = side === "front" ? top + chipHeight / 2 : bottom - chipHeight / 2;
    if (name.startsWith("ESP32")) {
      // The module is a small green board with a metal lid. The antenna end has no lid.
      part.add(box(chipWidth, chipLength, 0.8, COLORS.chip, x, y, bottom - 0.4));
      part.add(box(chipWidth - 1, chipLength - 6, chipHeight - 0.8, COLORS.metal, x, y + 2.5, bottom - 1.6));
      continue;
    }
    // Two strips of metal legs, then the black body on top.
    part.add(box(chipWidth * 0.8, chipLength, 0.25, COLORS.metal, x, y, side === "front" ? top + 0.13 : bottom - 0.13));
    part.add(box(chipWidth, chipLength * 0.68, chipHeight, COLORS.chip, x, y, chipZ));
  }

  // Tiny resistors and capacitors.
  for (let i = 0; i < 9; i++) {
    part.add(box(1, 0.5, 0.5, COLORS.gold, -7.6, -5 - i * 1.7, top + 0.25));
    part.add(box(1, 0.5, 0.5, COLORS.gold, 7.8, -5 - i * 1.7, top + 0.25));
  }

  // The rotary encoder that the knob sits on.
  const knobY = SIZE.knob.y;
  part.add(box(12, 12, 6.5, COLORS.metal, 0, knobY, top + 3.25));
  part.add(cylinder(6, 8, COLORS.metal, 0, knobY, top + 10));

  // The USB-C connector.
  part.add(box(9, 7.4, 3.2, COLORS.metal, 7, -length / 2 + 2.6, bottom - 1.6));

  // The buzzer, with its sound hole.
  part.add(cylinder(8.5, 3.5, COLORS.chip, 12.5, -13, bottom - 1.75));
  part.add(cylinder(1.6, 0.2, COLORS.metal, 12.5, -13, bottom - 3.55));

  // The five-way screw connector.
  const c = SIZE.connector;
  part.add(box(c.width, c.length, c.height, COLORS.connector, 0, c.y, top + c.height / 2));
  for (let i = -2; i <= 2; i++) {
    part.add(cylinder(3.6, 0.4, COLORS.metal, i * 5.08, c.y - 1, top + c.height));
    part.add(box(2.8, 0.5, 0.2, COLORS.chip, i * 5.08, c.y - 1, top + c.height + 0.2));
    part.add(box(3.6, 0.3, 4, COLORS.chip, i * 5.08, c.y + c.length / 2, top + 3.4));
  }
  return part;
}

// ---------- The scene ----------

const viewer = document.getElementById("exploded");
const slider = document.getElementById("apart");
const toggleButton = document.getElementById("take-apart");
const PART_MAKERS = {
  knob: makeKnob, front: makeFront, display: makeDisplay,
  board: makeBoard, battery: makeBattery, back: makeBack,
};

let screenPicture; // the display picture, refreshed while you watch
let renderer, scene, camera, controls;
let animation = null; // the movement in progress, if any
let isVisible = false;

function buildScene() {
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  viewer.prepend(renderer.domElement);

  scene = new THREE.Scene();
  scene.add(new THREE.HemisphereLight(0xffffff, 0x8b8674, 2.2));
  const sun = new THREE.DirectionalLight(0xffffff, 2.4);
  sun.position.set(40, 90, 60);
  scene.add(sun);
  const lampBelow = new THREE.DirectionalLight(0xffffff, 1.6); // lights the back of the board
  lampBelow.position.set(-30, -90, 50);
  scene.add(lampBelow);

  const device = new THREE.Group();
  device.rotation.x = -Math.PI / 2; // lay the device on its back
  scene.add(device);

  for (const layer of LAYERS) {
    layer.part = PART_MAKERS[layer.name]();
    device.add(layer.part);
    layer.tag = document.createElement("span");
    layer.tag.textContent = layer.label;
    viewer.append(layer.tag);
  }

  camera = new THREE.PerspectiveCamera(28, 1, 1, 1000);
  camera.position.set(-62, 75, 95); // where you look from at the start
  controls = new THREE.OrbitControls(camera, renderer.domElement);
  controls.enableZoom = false; // so the page still scrolls
  controls.enablePan = false;
  controls.minPolarAngle = 0.5;
  controls.maxPolarAngle = 2.4;
  renderer.domElement.style.touchAction = "pan-y"; // a finger can still scroll the page
}

function fitToPage() {
  const width = viewer.clientWidth;
  const height = viewer.clientHeight;
  renderer.setSize(width, height);
  camera.aspect = width / height;
}

// amount is 0 when the device is together and 1 when it is fully apart.
function moveParts(amount) {
  for (const layer of LAYERS) layer.part.position.z = layer.moves * amount;
}

// The camera moves back as the parts spread out, so everything stays in view.
function moveCamera(amount) {
  const width = viewer.clientWidth;
  const height = viewer.clientHeight;
  const phoneExtra = Math.max(1, 0.75 / camera.aspect); // step back more on a narrow screen
  controls.minDistance = controls.maxDistance = (170 + 135 * amount) * phoneExtra;
  controls.target.y = 14 * amount;
  controls.update();
  // Shift the picture left to leave room for the labels.
  camera.setViewOffset(width, height, amount * 60, 0, width, height);
}

// Lines the labels up on the right, each with a thin line to its part.
function placeLabels(amount) {
  const width = viewer.clientWidth;
  const height = viewer.clientHeight;
  const sideways = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0); // to your right

  // Finds the place on the page that is `reach` millimeters to the right of a part's middle.
  function placeBeside(layer, reach) {
    const spot = new THREE.Box3().setFromObject(layer.part).getCenter(new THREE.Vector3());
    spot.addScaledVector(sideways, reach).project(camera);
    return { x: (spot.x + 1) * width / 2, y: (1 - spot.y) * height / 2 };
  }

  const spots = LAYERS.map((layer) => placeBeside(layer, (SIZE[layer.name] || SIZE.case).width / 2));
  const column = placeBeside(LAYERS[1], 34).x; // just past the edge of the front cover
  LAYERS.forEach((layer, i) => {
    const x = Math.min(column, width - layer.tag.offsetWidth - 6);
    const y = spots[i].y - layer.tag.offsetHeight / 2;
    layer.tag.style.transform = `translate(${x}px, ${y}px)`;
    layer.tag.style.setProperty("--line", Math.max(0, x - spots[i].x) + "px");
    layer.tag.style.opacity = Math.max(0, amount * 2 - 1); // appears in the second half
  });
}

function startMoving(target) {
  toggleButton.textContent = target === 1 ? "Put it together" : "Take it apart";
  if (lessMotion) slider.value = target; // no animation for people who turned it off
  else animation = { from: Number(slider.value), target, start: performance.now() };
}

function drawExploded(now) {
  if (!isVisible) return; // rest while the view is off the screen
  if (animation) {
    const time = Math.min(1, (now - animation.start) / 2000);
    const eased = time * time * (3 - 2 * time); // slow, fast, slow
    slider.value = animation.from + (animation.target - animation.from) * eased;
    if (time === 1) animation = null;
  }
  const amount = Number(slider.value);
  moveParts(amount);
  moveCamera(amount);
  screenPicture.needsUpdate = true;
  renderer.render(scene, camera);
  placeLabels(amount);
  requestAnimationFrame(drawExploded);
}

function startExplodedView() {
  try {
    buildScene();
  } catch (error) {
    viewer.textContent = "This browser cannot show the 3D view.";
    viewer.classList.add("no-3d");
    return;
  }
  fitToPage();
  new ResizeObserver(fitToPage).observe(viewer);

  toggleButton.onclick = () => startMoving(toggleButton.textContent === "Take it apart" ? 1 : 0);
  slider.oninput = () => {
    animation = null;
    toggleButton.textContent = Number(slider.value) > 0.5 ? "Put it together" : "Take it apart";
  };

  // Start drawing when you scroll to it. The first time, it comes apart by itself.
  let isFirstTime = true;
  new IntersectionObserver(([entry]) => {
    const wasVisible = isVisible;
    isVisible = entry.isIntersecting;
    if (!isVisible || wasVisible) return;
    if (isFirstTime) startMoving(1);
    isFirstTime = false;
    requestAnimationFrame(drawExploded);
  }, { threshold: 0.35 }).observe(viewer);
}

if (!document.body.classList.contains("device-only")) startExplodedView();
