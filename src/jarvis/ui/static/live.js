"use strict";

const $ = (id) => document.getElementById(id);
const labels = {
  idle: ["Ready", "Say “Hey Jarvis” or type below."],
  listening: ["Listening", "Go ahead, I’m listening."],
  followup: ["Listening", "Go ahead, no wake word needed."],
  thinking: ["Thinking", "I’m working on your question."],
  speaking: ["Speaking", "Say “Hey Jarvis” to interrupt."],
  muted: ["Muted", "Wake word off. You can still type."],
  confirm: ["Waiting for you", "Answer out loud."],
  working: ["Working", "Using your screen."],
  disconnected: ["Not connected", "Connect an AI to Jarvis."],
  connecting: ["Connecting", "Checking your connection…"],
  offline: ["Lost connection", "Trying to reconnect…"],
};
const loop = createLoop($("loop"));
const session = { state: "starting", messages: [], online: false, offset: 0 };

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
  if (s.state !== "idle" && s.state !== "muted") return s.state;
  if (s.connections && !s.connections.in_use) {
    return s.connections.items.some((i) => ["connecting", "checking"].includes(i.status))
      ? "connecting"
      : "disconnected";
  }
  return s.muted ? "muted" : s.state;
}

function listen(render) {
  for (const button of document.querySelectorAll("[data-window]")) {
    button.onmousedown = (event) => event.stopPropagation(); // Keep the draggable pill still.
    button.onclick = async () => {
      try {
        const response = await fetch("/api/action", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Jarvis-Key": window.jarvisKey },
          body: JSON.stringify({ action: button.dataset.window }),
        });
        if (response.ok && (await response.json()).ok) return;
      } catch {
        // A successful Quit can close the connection before the response arrives.
      }
      $("hint").textContent = "Use the Jarvis tray menu.";
    };
  }
  function update(event) {
    const state = stateName();
    if (session.display !== state) {
      session.display = state;
      document.body.dataset.state = state;
      loop.setState(state);
      const [title, hint] = labels[state] || labels.connecting;
      $("state").textContent = title;
      $("hint").textContent = hint;
    }
    render(event);
  }

  function receive(e) {
    const s = session;
    switch (e.kind) {
      case "mic_level":
        loop.setLevels(e.level, e.voice);
        return;
      case "state":
        s.state = e.state;
        if (e.state === "idle" || e.state === "muted") {
          s.muted = e.state === "muted";
          s.activity = s.confirm = null;
        }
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
        if (e.text) s.messages.push({ who: e.typed ? "typed" : "voice", text: e.text, ts: e.ts });
        break;
      case "reply_delta":
        s.pending += e.text;
        break;
      case "reply_done":
        s.activity = s.confirm = null;
        if (e.text || s.pending || e.interrupted) {
          s.messages.push({ who: "jarvis", text: e.text || s.pending, ts: e.ts, stopped: e.interrupted });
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

  // Subscribe first, then restore history. Events during the fetch are replayed
  // only if newer than the snapshot. Partial replies aren't stored by the server.
  function connect() {
    const ws = new WebSocket("ws://" + location.host + "/ws", ["jarvis", window.jarvisKey]);
    let queue = [];
    ws.onmessage = (m) => {
      const e = JSON.parse(m.data);
      if (queue) queue.push(e);
      else receive(e);
    };
    ws.onopen = async () => {
      let snapshot;
      try {
        const response = await fetch("/api/snapshot?live", {
          cache: "no-store",
          headers: { "X-Jarvis-Key": window.jarvisKey },
          signal: AbortSignal.timeout(8000),
        });
        if (!response.ok) throw new Error();
        snapshot = await response.json();
      } catch {
        ws.close();
        return;
      }
      if (ws.readyState !== WebSocket.OPEN) return;
      const s = session;
      Object.assign(s, snapshot, { online: true, pending: "", offset: snapshot.clock_offset_minutes ?? 0 });
      s.messages = snapshot.messages ?? [];
      if (!snapshot.messages) {
        if (snapshot.transcript) s.messages.push({ who: "voice", text: snapshot.transcript });
        if (snapshot.reply) s.messages.push({ who: "jarvis", text: snapshot.reply });
      }
      if (s.state === "idle" || s.state === "muted") s.activity = null;
      loop.setLevels(s.mic_level, s.voice_level);
      update({ kind: "snapshot" });
      for (const e of queue) {
        if (!(e.ts <= snapshot.ts) || (e.kind === "reply_delta" && ["thinking", "speaking"].includes(s.state)))
          receive(e);
      }
      queue = null;
    };
    ws.onclose = () => {
      session.online = false;
      session.state = "offline";
      update({ kind: "offline" });
      setTimeout(connect, 2000);
    };
  }
  update({ kind: "starting" });
  connect();
  loop.start();
}
