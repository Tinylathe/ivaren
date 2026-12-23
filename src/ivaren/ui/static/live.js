"use strict";

const $ = (id) => document.getElementById(id);
const labels = {
  idle: ["Ready", "Say “Hey Ivaren” or type."],
  listening: ["Listening", "Go ahead, I’m listening."],
  heard: ["Got it", "Working out what you said…"],
  followup: ["Still listening", "Go on without “Hey Ivaren”."],
  thinking: ["Thinking", "Working on your request…"],
  speaking: ["Speaking", "Say “Hey Ivaren” to interrupt."],
  muted: ["Microphone off", "Ivaren can’t hear you. You can still type."],
  nomic: ["No microphone", "You can still type."],
  confirm: ["Yes or no?", "Answer out loud."],
  working: ["Using your screen", "You can stop it at any time."],
  disconnected: ["Not connected", "Connect an AI to begin."],
  connecting: ["Starting", "Getting ready to listen…"],
  offline: ["Connection lost", "Trying again…"],
};
const spindles = [...document.querySelectorAll("canvas.spindle")].map(createSpindle);
const session = { state: "starting", messages: [], pending: "", online: false, offset: 0 };

function localTime(ts = Date.now() / 1000, date = false) {
  const d = new Date(ts * 1000 + session.offset * 60000);
  const hhmm = [d.getUTCHours(), d.getUTCMinutes()].map((n) => String(n).padStart(2, "0")).join(":");
  return date
    ? d.toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }) + " · " + hhmm
    : hhmm;
}

function stateName() {
  const s = session;
  if (!s.online) return s.state === "starting" ? "connecting" : "offline";
  if (s.confirm) return "confirm";
  if (s.activity) return "working";
  if (s.state === "starting") return "connecting";
  if (s.heard && (s.state === "listening" || s.state === "followup")) return "heard";
  if (s.state !== "idle" && s.state !== "muted") return s.state;
  if (s.connections && !s.connections.in_use) {
    return s.connections.items.some((i) => ["connecting", "checking"].includes(i.status))
      ? "connecting"
      : "disconnected";
  }
  if (s.muted) return "muted";
  return s.mic && !s.mic.ok ? "nomic" : s.state;
}

async function post(action, value) {
  const response = await fetch("/api/action", {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Ivaren-Key": window.ivarenKey },
    body: JSON.stringify({ action, value }),
  });
  return response.ok && (await response.json()).ok;
}

function listen(render) {
  let shown = true,
    running = true,
    ws = null,
    timer = 0,
    wait = 250;

  for (const button of document.querySelectorAll("[data-window]")) {
    button.onmousedown = (event) => event.stopPropagation(); // Keep the draggable pill still.
    button.onclick = async () => {
      try {
        if (await post(button.dataset.window)) return;
      } catch {
        // A successful Quit can close the connection before the response arrives.
      }
      $("hint").textContent = "Use the Ivaren icon near the clock.";
    };
  }
  function update(event) {
    const state = stateName();
    if (session.display !== state) {
      session.display = state;
      document.body.dataset.state = state;
      const [title, hint] = labels[state] || labels.connecting;
      $("state").textContent = title;
      $("hint").textContent = hint;
      for (const s of spindles) s.setState(state);
    }
    render(event);
  }

  function receive(e) {
    const s = session;
    switch (e.kind) {
      case "mic_level":
        for (const spindle of spindles) spindle.setLevels(e.level, e.voice);
        return;
      case "state":
        s.state = e.state;
        s.heard = false;
        if (e.state === "idle" || e.state === "muted") {
          s.muted = e.state === "muted";
          s.activity = s.confirm = null;
        }
        break;
      case "heard":
        s.heard = true;
        break;
      case "mic":
        s.mic = e.mic;
        break;
      case "confirm":
        s.confirm = "answer" in e ? null : e.question;
        break;
      case "computer":
        s.activity = e.action;
        break;
      case "connections":
        s.connections = e.connections;
        break;
      case "transcript":
        s.heard = false;
        if (e.text) s.messages.push({ who: e.typed ? "typed" : "voice", text: e.text, ts: e.ts });
        break;
      case "reply_delta":
        s.pending += e.text;
        break;
      case "reply_done":
        s.activity = s.confirm = null;
        if (e.text || s.pending || e.interrupted) {
          s.messages.push({ who: "ivaren", text: e.text || s.pending, ts: e.ts, stopped: e.interrupted });
        }
        s.pending = "";
        break;
      case "ui":
        if (e.action === "mute" || e.action === "unmute") s.muted = e.action === "mute";
        if (e.action !== "new_chat") break;
      // fall through
      case "chat_switched":
        s.messages = [];
        s.pending = "";
        break;
      case "error":
        s.pending = "";
        break;
    }
    if (s.messages.length > 200) s.messages.shift();
    update(e);
  }

  // Subscribe first, then restore. Events during the fetch are replayed only if they are newer than the snapshot.
  function connect() {
    const socket = (ws = new WebSocket("ws://" + location.host + "/ws", ["ivaren", window.ivarenKey]));
    let queue = [];
    socket.onmessage = (m) => {
      if (socket !== ws) return;
      const e = JSON.parse(m.data);
      if (queue) queue.push(e);
      else receive(e);
    };
    socket.onopen = async () => {
      let snapshot;
      try {
        const response = await fetch("/api/snapshot?live", {
          cache: "no-store",
          headers: { "X-Ivaren-Key": window.ivarenKey },
          signal: AbortSignal.timeout(8000),
        });
        if (!response.ok) throw new Error();
        snapshot = await response.json();
      } catch {
        socket.close();
        return;
      }
      if (socket !== ws || socket.readyState !== WebSocket.OPEN) return;
      wait = 250;
      const s = session;
      Object.assign(s, { heard: false, pending: "" }, snapshot, {
        online: true,
        offset: snapshot.clock_offset_minutes ?? 0,
        messages: snapshot.messages ?? [],
      });
      if (s.state === "idle" || s.state === "muted") s.activity = null;
      for (const spindle of spindles) spindle.setLevels(s.mic_level, s.voice_level);
      update({ kind: "snapshot" });
      for (const e of queue) if (!(e.ts <= snapshot.ts)) receive(e);
      queue = null;
    };
    socket.onclose = () => {
      if (socket !== ws) return; // closed by us: nobody is looking
      ws = null;
      session.online = false;
      if (session.state !== "starting") session.state = "offline";
      update({ kind: "offline" });
      if (awake()) timer = setTimeout(connect, wait);
      wait = Math.min(4000, wait * 2);
    };
  }

  // Nobody can see the page: no connection, no drawing. It catches up when it is shown again.
  const awake = () => running && shown && !document.hidden;
  function sync() {
    const on = awake();
    for (const s of spindles) s.run(on);
    clearTimeout(timer);
    if (on && !ws) connect();
    if (!on && ws) {
      const old = ws;
      ws = null;
      old.close();
    }
  }
  document.addEventListener("visibilitychange", sync);
  // desktop.py says when the window is hidden, for a WebView2 that doesn't tell the page.
  window.ivarenShown = (on) => {
    shown = on;
    if (!on) document.querySelector("dialog[open]")?.close();
    sync();
  };
  update({ kind: "starting" });
  sync();
  return {
    run(on) {
      running = on;
      sync();
    },
    show(state) {
      if (state) Object.assign(session, { online: true, state, heard: false, confirm: null, activity: null });
      update({ kind: "mode" });
    },
  };
}
