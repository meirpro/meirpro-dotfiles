#!/usr/bin/env node
/**
 * The seat in front of the product: the only thing a pretend user may touch. It shows the screen as a picture, presses
 * where it is told, and writes every step down. No page source, no list of buttons, no names: what a person sees.
 *
 *   node seat.mjs <run> look                        the screen now
 *   node seat.mjs <run> tap X Y                     press there; X Y are measured on the last picture
 *   node seat.mjs <run> hold X Y MS                 press and keep holding
 *   node seat.mjs <run> swipe X Y X2 Y2             drag, or scroll a touch screen
 *   node seat.mjs <run> scroll DY                   web: the mouse wheel, + is down
 *   node seat.mjs <run> type "words"                into the field that was pressed
 *   node seat.mjs <run> key Enter|Backspace|Tab|Escape
 *   node seat.mjs <run> back                        the device's or the browser's back
 *   node seat.mjs <run> wait SECONDS
 *   node seat.mjs <run> hands [words...]            what is not on the screen: look at it, or do something to it
 *   node seat.mjs <run> say "what I think now"
 *   node seat.mjs <run> end reached|hard|part|stuck "why, in my own words"
 *
 * <run> is a folder holding seat.json, made by whoever runs the test:
 *   {"screen": {"android": "emulator-5554"}}        an Android device or emulator, named
 *   {"screen": {"web": "http://127.0.0.1:9222"}}    a browser started with --remote-debugging-port=9222, on the product
 *   "hands": ["python3", "/path/world.py"]          optional: called with the words of `hands`; what it prints is shown,
 *                                                   and a last line "PICTURE /path.png" is shown as a picture
 *   "steps": 60                                     optional: after this many presses the person is told to end
 * Steps go to <run>/steps.jsonl and pictures to <run>/NN.png. Needs node 22 or newer; adb for Android; sips (macOS) to
 * make pictures smaller, else they stay full size.
 */
import { execFileSync } from "node:child_process";
import { appendFileSync, copyFileSync, existsSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";

const WIDE = 1280;
const [run, cmd = "look", ...args] = process.argv.slice(2);
if (!run || !existsSync(join(run, "seat.json"))) {
  console.error("usage: node seat.mjs <run folder with a seat.json> look|tap|hold|swipe|scroll|type|key|back|wait|hands|say|end");
  process.exit(2);
}
const seat = JSON.parse(readFileSync(join(run, "seat.json"), "utf8"));
const file = join(run, "steps.jsonl");
const past = existsSync(file) ? readFileSync(file, "utf8").trim().split("\n").filter(Boolean).map((l) => JSON.parse(l)) : [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fail = (m) => (console.error(m), process.exit(2));
const PRESSES = new Set(["tap", "hold", "swipe", "scroll", "type", "key", "back", "hands"]);
if (past.some((s) => s.do === "end")) fail("This person has already ended. Nothing more can be pressed.");

// how many real pixels one picture pixel stands for, from the last picture shown
const scale = past.findLast?.((s) => s.scale)?.scale ?? 1;
const nums = (n) => {
  const v = args.slice(0, n).map(Number);
  return v.length === n && v.every(Number.isFinite) ? v : fail(`${cmd} needs ${n} numbers`);
};
const at = (n) => nums(n).map((v) => Math.round(v * scale));

/** Each kind of screen: a picture, and the few things a finger or a mouse can do. */
async function android(serial) {
  const adb = (...a) => execFileSync("adb", ["-s", serial, ...a], { maxBuffer: 1 << 28, stdio: ["ignore", "pipe", "pipe"] });
  const input = (...a) => adb("shell", "input", ...a.map(String));
  const KEYS = { Enter: 66, Backspace: 67, Tab: 61, Escape: 111 };
  return {
    picture: () => {
      const b = adb("exec-out", "screencap", "-p");
      return b.subarray(b.indexOf(Buffer.from([0x89, 0x50, 0x4e, 0x47])));       // some boards print a warning first
    },
    tap: (x, y) => input("tap", x, y),
    hold: (x, y, ms) => input("swipe", x, y, x, y, ms),
    swipe: (x, y, x2, y2) => input("swipe", x, y, x2, y2, 400),
    type: (t) => input("text", `'${t.replace(/'/g, "'\\''").replace(/ /g, "%s")}'`),
    key: (k) => input("keyevent", KEYS[k] ?? fail(`no key ${k}`)),
    back: () => input("keyevent", 4),
    close() {},
  };
}

async function web(base) {
  const page = (await (await fetch(`${base}/json`)).json()).find((t) => t.type === "page") ?? fail("no page is open in that browser");
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((ok, no) => ((ws.onopen = ok), (ws.onerror = no)));
  let n = 0;
  const open = new Map();
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    const w = open.get(m.id);
    if (w) open.delete(m.id), m.error ? w.no(new Error(m.error.message)) : w.ok(m.result);
  };
  const send = (method, params = {}) => new Promise((ok, no) => (open.set(++n, { ok, no }), ws.send(JSON.stringify({ id: n, method, params }))));
  const mouse = (type, x, y, more = {}) => send("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1, ...more });
  const press = async (x, y, ms) => {
    await mouse("mouseMoved", x, y, { button: "none" });
    await mouse("mousePressed", x, y);
    await sleep(ms);
    await mouse("mouseReleased", x, y);
  };
  return {
    picture: async () => Buffer.from((await send("Page.captureScreenshot", { format: "png" })).data, "base64"),
    tap: (x, y) => press(x, y, 40),
    hold: press,
    swipe: async (x, y, x2, y2) => {
      await mouse("mousePressed", x, y);
      for (let i = 1; i <= 10; i++) await mouse("mouseMoved", x + ((x2 - x) * i) / 10, y + ((y2 - y) * i) / 10, { buttons: 1 });
      await mouse("mouseReleased", x2, y2);
    },
    scroll: (dy) => mouse("mouseWheel", 400, 400, { button: "none", deltaX: 0, deltaY: dy }),
    type: (t) => send("Input.insertText", { text: t }),
    key: async (k) => {
      const code = { Enter: 13, Backspace: 8, Tab: 9, Escape: 27 }[k] ?? fail(`no key ${k}`);
      for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: k, code: k, windowsVirtualKeyCode: code, ...(k === "Enter" && type === "keyDown" ? { text: "\r" } : {}) });
    },
    back: async () => {
      const h = await send("Page.getNavigationHistory");
      if (h.currentIndex > 0) await send("Page.navigateToHistoryEntry", { entryId: h.entries[h.currentIndex - 1].id });
    },
    close: () => ws.close(),
  };
}

const no = past.length + 1;
const step = { n: no, at: new Date().toISOString(), do: cmd, args };
/** Saves [png] as this step's picture, small enough to read, and remembers how it was scaled. */
function show(png, name) {
  const out = resolve(run, name);
  if (typeof png === "string") copyFileSync(png, out);
  else writeFileSync(out, png);
  const wide = readFileSync(out).readUInt32BE(16);
  let k = 1;
  if (wide > WIDE) {
    try {
      execFileSync("sips", ["--resampleWidth", String(WIDE), out], { stdio: "ignore" });
      k = wide / WIDE;
    } catch {}
  }
  console.log(`${name === `${pad(no)}.png` ? "The screen" : "What you see"}: ${out}`);
  return k;
}
const pad = (n) => String(n).padStart(3, "0");

if (cmd === "say") console.log("Noted.");
else if (cmd === "end") {
  if (!["reached", "hard", "part", "stuck"].includes(args[0]) || !args[1]) fail('end needs reached|hard|part|stuck and "why"');
  console.log("Ended.");
} else if (cmd === "hands") {
  if (!seat.hands) fail("There is nothing here but the screen.");
  const said = execFileSync(seat.hands[0], [...seat.hands.slice(1), ...args], { encoding: "utf8" }).trimEnd();
  const pic = said.match(/^PICTURE (.+)$/m)?.[1];
  step.said = said.replace(/^PICTURE .+$/m, "").trim();
  if (step.said) console.log(step.said);
  if (pic) show(pic, (step.picture = `${pad(no)}-hands.png`));
} else {
  const s = await (seat.screen.android ? android(seat.screen.android) : web(seat.screen.web));
  try {
    if (cmd === "tap") await s.tap(...at(2));
    else if (cmd === "hold") await s.hold(...at(2), Math.min(Number(args[2]) || 1000, 10_000));
    else if (cmd === "swipe") await s.swipe(...at(4));
    else if (cmd === "scroll") await (s.scroll ?? (() => fail("swipe on this screen")))(nums(1)[0]);
    else if (cmd === "type") await s.type(args.join(" "));
    else if (cmd === "key") await s.key(args[0]);
    else if (cmd === "back") await s.back();
    else if (cmd === "wait") await sleep(Math.min(nums(1)[0], 30) * 1000);
    else if (cmd !== "look") fail(`no ${cmd} here`);
    if (cmd !== "look" && cmd !== "wait") await sleep(900);
    step.scale = show(await s.picture(), (step.picture = `${pad(no)}.png`));
  } finally {
    s.close();
  }
}
appendFileSync(file, JSON.stringify(step) + "\n");
const pressed = past.filter((s) => PRESSES.has(s.do)).length + (PRESSES.has(cmd) ? 1 : 0);
if (seat.steps && pressed >= seat.steps && cmd !== "end") console.log(`You have pressed ${pressed} times. A real person would stop about now: say how it stands, then end.`);
