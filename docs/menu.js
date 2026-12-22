// menu.js: what each button press does.
//
// Every menu is a title and a list of items. An item can have:
//   text       the words on the left
//   value      the current value on the right
//   isCurrent  true puts a star beside it
//   open       the name of the screen to open when OK is pressed
//   action     something to do when OK is pressed

const BACK = { text: "Back", action: () => goBack() };

// The path of screens you opened. The last one is on the display.
let openScreens = [{ name: "home", selected: 0 }];

let wantedMode = "CAN"; // the mode waiting for "Yes, change"
let wantedVoltage = "3.3 V"; // the voltage waiting for "Yes, change"

function currentScreen() {
  return openScreens[openScreens.length - 1];
}

// ---------- The menus ----------

// A list of choices. Picking one saves it and goes back.
function choiceMenu(title, choices, current, save) {
  const items = choices.map((choice) => ({
    text: choice,
    isCurrent: choice === current,
    action: () => {
      save(choice);
      goBack();
    },
  }));
  return { title, items: [...items, BACK] };
}

const MENUS = {
  menu: () => ({
    title: "Menu",
    items: [
      { text: "Packets", open: "packets" },
      { text: "Port A", value: ports[0].mode, open: "portA" },
      { text: "Port B", value: ports[1].mode, open: "portB" },
      { text: "Wireless", open: "wireless" },
      { text: "Settings", open: "settings" },
      BACK,
    ],
  }),

  wireless: () =>
    choiceMenu("Wireless", ["Off", "Bluetooth", "Own Wi-Fi", "Home Wi-Fi"], settings.wireless,
      (choice) => { settings.wireless = choice; }),

  settings: () => ({
    title: "Settings",
    items: [
      { text: "Brightness", value: settings.brightness, open: "brightness" },
      { text: "About", open: "about" },
      BACK,
    ],
  }),

  brightness: () =>
    choiceMenu("Brightness", ["Low", "Medium", "High"], settings.brightness,
      (choice) => { settings.brightness = choice; }),

  about: () => ({
    title: "About",
    items: [{ text: "BeeDuo-Link" }, { text: "Firmware", value: "0.1" }, BACK],
  }),

  packetOptions: () => ({
    title: "Packets",
    items: [
      { text: packetView.paused ? "Resume" : "Pause", action: togglePause },
      { text: packetView.showHex ? "Show as text" : "Show as hex", action: toggleHex },
      { text: "Clear", action: clearPackets },
      { text: "Back", action: leavePackets },
    ],
  }),
};

// Ports A and B have the same menus, so we make them in one place.
["A", "B"].forEach((letter, number) => {
  const port = ports[number];

  MENUS["port" + letter] = () => {
    const items = [{ text: "Mode", value: port.mode, open: "mode" + letter }];
    if (isOn(port)) {
      items.push({ text: "Speed", value: port.speed, open: "speed" + letter });
    }
    if (port.mode === "UART") {
      items.push({ text: "Voltage", value: port.voltage, open: "voltage" + letter });
    }
    if (isOn(port) && port.mode !== "CAN") {
      items.push({ text: "Format", value: port.format, open: "format" + letter });
    }
    if (usesWirePair(port)) {
      items.push({ text: "Terminator", value: port.terminator, action: () => {
        port.terminator = port.terminator === "On" ? "Off" : "On";
      } });
    }
    return { title: "Port " + letter, items: [...items, BACK] };
  };

  // Changing the mode asks for confirmation first.
  MENUS["mode" + letter] = () => ({
    title: "Port " + letter + " mode",
    items: [
      ...MODES.map((mode) => ({
        text: mode,
        isCurrent: mode === port.mode,
        action: () => {
          if (mode === port.mode) return goBack();
          wantedMode = mode;
          openScreen("confirm" + letter);
        },
      })),
      BACK,
    ],
  });

  MENUS["confirm" + letter] = () => ({
    title: wantedMode === "Off" ? "Turn port " + letter + " off?" : "Port " + letter + " to " + wantedMode + "?",
    items: [
      { text: "No, keep " + port.mode, action: () => goBack() },
      { text: "Yes, change", action: () => {
        changeMode(number, wantedMode);
        goBack(2);
      } },
    ],
  });

  // Changing the voltage also asks first, because too much can damage the other board.
  MENUS["voltage" + letter] = () => ({
    title: "Port " + letter + " voltage",
    items: [
      ...VOLTAGES.map((voltage) => ({
        text: voltage,
        isCurrent: voltage === port.voltage,
        action: () => {
          if (voltage === port.voltage) return goBack();
          wantedVoltage = voltage;
          openScreen("confirmVoltage" + letter);
        },
      })),
      BACK,
    ],
  });

  MENUS["confirmVoltage" + letter] = () => ({
    title: "Port " + letter + " to " + wantedVoltage + "?",
    items: [
      { text: "No, keep " + port.voltage, action: () => goBack() },
      { text: "Yes, change", action: () => {
        port.voltage = wantedVoltage;
        goBack(2);
      } },
    ],
  });

  MENUS["speed" + letter] = () =>
    choiceMenu("Port " + letter + " speed", SPEEDS[port.mode], port.speed,
      (choice) => { port.speed = choice; });

  MENUS["format" + letter] = () =>
    choiceMenu("Port " + letter + " format", ["8N1", "8E1", "8O1"], port.format,
      (choice) => { port.format = choice; });
});

// ---------- Packet options ----------

function togglePause() {
  packetView.paused = !packetView.paused;
  packetView.scroll = 0;
  goBack();
}

function toggleHex() {
  packetView.showHex = !packetView.showHex;
  goBack();
}

function clearPackets() {
  packetView.packets = [];
  packetView.scroll = 0;
  goBack();
}

function leavePackets() {
  packetView.paused = false;
  packetView.scroll = 0;
  goBack(2);
}

// ---------- Moving between screens ----------

function openScreen(name) {
  slideTo(() => openScreens.push({ name, selected: 0 }), "left"); // slideTo is in main.js
}

function goBack(steps = 1) {
  slideTo(() => {
    openScreens.length = Math.max(1, openScreens.length - steps);
  }, "right");
}

function goHome() {
  openScreens = [{ name: "home", selected: 0 }];
}

// ---------- The three buttons ----------

// button is "up", "ok" or "down".
function pressButton(button) {
  if (isStartingUp()) return finishStartUp(); // any button skips the animation

  const screen = currentScreen();
  if (screen.name === "home") {
    if (button === "ok") openScreen("menu");
  } else if (screen.name === "packets") {
    if (button === "ok") openScreen("packetOptions");
    else if (packetView.paused) scrollPackets(button === "down" ? 1 : -1);
  } else {
    useMenu(screen, button);
  }
  showHelp(); // in main.js
}

function scrollPackets(amount) {
  const last = Math.max(0, packetView.packets.length - 5);
  packetView.scroll = Math.max(0, Math.min(last, packetView.scroll + amount));
}

function useMenu(screen, button) {
  const items = MENUS[screen.name]().items;
  if (button === "up") screen.selected = (screen.selected + items.length - 1) % items.length;
  if (button === "down") screen.selected = (screen.selected + 1) % items.length;
  if (button === "ok") {
    const item = items[screen.selected];
    if (item.open) openScreen(item.open);
    else if (item.action) item.action();
  }
}
