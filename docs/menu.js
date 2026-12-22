// menu.js: what turning and pressing the knob does.
//
// Every menu is a title and a list of items. An item can have:
//   text       the words on the left
//   value      the current value on the right
//   isCurrent  true puts a star beside it
//   open       the name of the screen to open when the knob is pressed
//   action     something to do when the knob is pressed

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
      { text: "Volume", value: settings.volume, open: "volume" },
      { text: "About", open: "about" },
      BACK,
    ],
  }),

  brightness: () =>
    choiceMenu("Brightness", ["Low", "Medium", "High"], settings.brightness,
      (choice) => { settings.brightness = choice; }),

  volume: () =>
    choiceMenu("Volume", ["Off", "Low", "Medium", "High"], settings.volume,
      (choice) => {
        settings.volume = choice;
        playSound("done"); // so you hear the new volume
      }),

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
    if (isOn(port)) {
      items.push({ text: "Measured", value: measuredVoltage(port) + " V" });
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
          playSound("warning");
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
        playSound("done"); // in sounds.js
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
          playSound("warning");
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
        playSound("done");
        goBack(2);
      } },
    ],
  });

  // Opens by itself when the voltage on the wires does not suit the mode.
  MENUS["stopped" + letter] = () => {
    const items = [{ text: findProblem(port) || "Now connected" }];
    const boardVoltage = measuredVoltage(port) + " V";
    if (findProblem(port) && port.mode === "UART" && VOLTAGES.includes(boardVoltage)) {
      items.push({ text: "Switch to " + boardVoltage, action: () => {
        port.voltage = boardVoltage;
        playSound("done");
        goBack();
      } });
    }
    items.push({ text: "Turn port off", action: () => {
      changeMode(number, "Off");
      goBack();
    } });
    return { title: "Port " + letter + " stopped", items: [...items, BACK] };
  };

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

// ---------- The knob ----------

// movement is "left", "press" or "right". Turning right moves down a list.
function useKnob(movement) {
  if (isStartingUp()) return finishStartUp(); // any movement skips the animation

  const screen = currentScreen();
  if (screen.name === "home") {
    if (movement === "press") openScreen("menu");
  } else if (screen.name === "packets") {
    if (movement === "press") openScreen("packetOptions");
    else if (packetView.paused) scrollPackets(movement === "right" ? 1 : -1);
  } else {
    useMenu(screen, movement);
  }
  showHelp(); // in main.js
}

function scrollPackets(amount) {
  const last = Math.max(0, packetView.packets.length - 5);
  packetView.scroll = Math.max(0, Math.min(last, packetView.scroll + amount));
}

function useMenu(screen, movement) {
  const items = MENUS[screen.name]().items;
  if (movement === "left") screen.selected = (screen.selected + items.length - 1) % items.length;
  if (movement === "right") screen.selected = (screen.selected + 1) % items.length;
  if (movement === "press") {
    const item = items[screen.selected];
    if (item.open) openScreen(item.open);
    else if (item.action) item.action();
  }
}
