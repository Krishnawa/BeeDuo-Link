// sounds.js: the small buzzer.
//
// Each sound is a list of notes. A note is [pitch, length]: a bigger pitch number is a
// higher note, and the length is in milliseconds. Change the numbers to make your own.

const SOUNDS = {
  turn: [[1900, 8]],
  press: [[1500, 25], [2100, 35]],
  warning: [[1200, 90], [900, 140]],
  done: [[1050, 70], [1320, 70], [1570, 120]],
  alarm: [[2400, 120], [1500, 120], [2400, 120], [1500, 120], [2400, 180]],
  startUp: [[780, 90], [1050, 90], [1320, 90], [1570, 200]],
};

const VOLUMES = { Off: 0, Low: 0.01, Medium: 0.04, High: 0.14 }; // from 0 to 1

let audio = null; // browsers only allow sound after you click or press a key
let playing = []; // the notes of the latest sound

function playSound(name) {
  if (settings.volume === "Off" || !window.AudioContext) return;
  audio = audio || new AudioContext();
  audio.resume();

  // A buzzer plays one note at a time, so a new sound cuts off the last one.
  playing.forEach((note) => note.stop());
  playing = [];

  let start = audio.currentTime;
  for (const [pitch, length] of SOUNDS[name]) {
    const note = audio.createOscillator();
    const volume = audio.createGain();
    note.type = "square"; // a buzzer only switches on and off, which sounds like this
    note.frequency.value = pitch;
    volume.gain.value = VOLUMES[settings.volume];
    note.connect(volume).connect(audio.destination);
    note.start(start);
    start += length / 1000;
    note.stop(start);
    playing.push(note);
  }
}
