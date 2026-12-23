"use strict";

// History and Details are only filled and refreshed while they are open. Replacing live readings must not
// collapse an open conversation or steal the focus.
const percent = (n) => Math.round(n) + "%";
const amount = (n) =>
  n >= 1e12
    ? (n / 1e12).toFixed(2) + " TB"
    : n >= 1e9
      ? (n / 1e9).toFixed(1) + " GB"
      : Math.round(n / 1e6) + " MB";
const rate = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1) + " MB/s" : Math.round((n || 0) / 1e3) + " KB/s");
function pair(label, value) {
  const row = node("div", "", "pair");
  row.append(node("span", label), node("b", value));
  return row;
}
function meter(value, limit = true) {
  const bar = node("div", "", "meter");
  const fill = node("i", "", !limit ? "" : value >= 95 ? "critical" : value >= 80 ? "high" : "");
  fill.style.width = Math.max(0, Math.min(100, value)) + "%";
  bar.append(fill);
  return bar;
}
function usage() {
  say("usage-title", inUse ? inUse.name + " usage" : "Usage");
  const u = session.usage || {};
  $("usage").replaceChildren(
    ...[
      ["5 hours", u.five_hour],
      ["Weekly", u.seven_day],
    ].map(([name, w]) => {
      const section = node("div");
      if (w?.used_pct == null) return pair(name, "No data yet");
      const n = w.used_pct;
      section.append(pair(w.label || name, percent(n) + " used"), meter(n));
      if (w.resets_at) {
        const min = Math.max(0, Math.ceil((w.resets_at - Date.now() / 1000) / 60));
        const h = Math.floor(min / 60);
        const left = h >= 24 ? Math.floor(h / 24) + "d " + (h % 24) + "h" : h + "h " + (min % 60) + "m";
        section.append(node("small", "Resets in " + left + " · " + localTime(w.resets_at, true)));
      }
      if (w.source) section.append(node("small", w.source));
      return section;
    }),
  );
}

let recentStamp;
function memory() {
  if (!session.memory) return $("memory").replaceChildren(node("p", "Reading…", "dim"));
  const m = session.memory,
    n = session.nightly || {},
    files = m.rag || {};
  const box = $("memory");
  box.replaceChildren(pair("Indexed items", files.items || 0));
  for (const [type, count] of Object.entries(files.by_kind || {})) box.append(pair(type, count));
  box.append(pair("Nightly indexing", n.state || "Not run yet"));
  if (n.total)
    box.append(
      pair("Progress", n.done + " of " + n.total + " · " + (n.skipped || 0) + " skipped"),
      meter((100 * (n.done + (n.skipped || 0))) / n.total, false),
    );
  const recent = $("recent");
  const conversations = m.conversations || [];
  const stamp = JSON.stringify(conversations);
  if (recentStamp === stamp) return;
  recentStamp = stamp;
  recent.replaceChildren(
    ...conversations.map((c) => {
      const row = node("details"),
        title = node("summary"),
        label = node("span", c.title);
      label.append(node("small", localTime(c.started_at ?? c.ts, true)));
      title.append(icon("down"), label);
      row.append(
        title,
        node("p", c.summary || "No summary."),
        node("p", "To go on, say “Hey Ivaren, continue our conversation about " + c.title + "”.", "dim"),
      );
      return row;
    }),
  );
  if (!conversations.length)
    recent.append(node("p", "Nothing here yet. Ivaren adds a short summary when a conversation is over.", "dim"));
}

function weather() {
  const box = $("weather"),
    w = session.weather;
  box.hidden = !w;
  box.replaceChildren();
  if (!w) return;
  box.append(
    node("h3", w.label || "Weather"),
    pair(w.condition, Math.round(w.temp_c) + "°C"),
    pair("Wind", Math.round(w.wind_kmh) + " km/h"),
    pair("Humidity", percent(w.humidity)),
  );
  if (w.updated_at) box.append(node("small", "Updated " + localTime(w.updated_at)));
  box.append(
    node(
      "p",
      (w.hourly || [])
        .filter((_, i) => !(i % 2))
        .slice(0, 6)
        .map((p) => p.hour + " " + Math.round(p.temp) + "°")
        .join(" · "),
    ),
  );
}

function clock() {
  const date = new Date(Date.now() + session.offset * 60000);
  const h = date.getUTCHours();
  const greeting = h < 5 ? "Working late" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  say("greeting", greeting + ".");
  say("clock", localTime(undefined, true) + date.toISOString().slice(16, 19));
}

const cpuHistory = [];
function trend(values, labels, max) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 360 48");
  svg.setAttribute("class", "trend");
  svg.setAttribute("aria-hidden", "true");
  const line = document.createElementNS(svg.namespaceURI, "polyline");
  svg.setAttribute("preserveAspectRatio", "none");
  const points = values.map((v, i) => [(i * 360) / Math.max(1, values.length - 1), 45 - (42 * v) / max]);
  line.setAttribute("points", points.map((p) => p.join(",")).join(" "));
  line.setAttribute("stroke", "currentColor");
  line.setAttribute("stroke-width", "2");
  line.setAttribute("fill", "none");
  svg.append(line);
  const readout = node("small", labels.at(-1));
  svg.onpointermove = (event) => {
    const r = svg.getBoundingClientRect();
    const idx = Math.round(((event.clientX - r.left) / r.width) * (values.length - 1));
    readout.textContent = labels[idx] || labels.at(-1);
  };
  svg.onpointerleave = () => {
    readout.textContent = labels.at(-1);
  };
  const div = node("div");
  div.append(svg, readout);
  return div;
}

function vitals() {
  const box = $("vitals"),
    v = session.vitals;
  if (!v) {
    box.textContent = "Reading…";
    return;
  }
  $("cpu").replaceChildren(
    pair("CPU", percent(v.cpu)),
    cpuHistory.length > 1
      ? trend(
          cpuHistory.map((p) => p.value),
          cpuHistory.map((p) => p.time + " · " + percent(p.value)),
          100,
        )
      : meter(v.cpu),
  );
  box.replaceChildren(
    pair("Memory", amount(v.ram_used) + " of " + amount(v.ram_total)),
    meter((100 * v.ram_used) / v.ram_total),
    pair(
      "Disk",
      percent((100 * v.disk_used) / v.disk_total) + " · " + amount(v.disk_total - v.disk_used) + " free",
    ),
    meter((100 * v.disk_used) / v.disk_total),
    pair("Battery", v.battery == null ? "Plugged in" : percent(v.battery) + (v.plugged ? ", plugged in" : "")),
    pair("Network", "↑ " + rate(v.net_up_bps) + "  ↓ " + rate(v.net_down_bps)),
  );
  if (v.top?.length) box.append(node("small", "Busiest apps · CPU and memory"));
  for (const p of v.top || []) box.append(pair(p.name, p.cpu + "% · " + p.mem_mb + " MB"));
}

function stats() {
  const box = $("stats");
  if (!session.tier_mix) return box.replaceChildren(node("p", "Reading…", "dim"));
  box.replaceChildren();
  const mix = Object.entries(session.tier_mix || {});
  const total = mix.reduce((sum, [, count]) => sum + count, 0);
  if (total) box.append(pair("Total requests", total));
  for (const [name, n] of mix)
    box.append(pair(name, n + " · " + percent((100 * n) / total)), meter((100 * n) / total, false));
  const last = session.recent?.[0];
  if (last) box.append(pair("Last model", last.model));
  const points = session.latency || [];
  if (!points.length) return box.append(node("small", "No response times yet."));
  const seconds = (ms) => (ms / 1000).toFixed(2) + " s";
  const times = points.map((p) => p.ms);
  box.append(
    node("p", "Time to first audio"),
    pair("Last", seconds(times.at(-1))),
    pair("Fastest", seconds(Math.min(...times))),
    pair("Slowest", seconds(Math.max(...times))),
  );
  if (times.length > 1)
    box.append(
      trend(
        times,
        points.map((p) => String(p.ts).slice(11, 16) + " · " + p.tier + " · " + seconds(p.ms)),
        Math.max(1, ...times),
      ),
    );
  for (const p of points.slice().reverse())
    box.append(pair(String(p.ts).slice(11, 16) + " · " + p.tier, seconds(p.ms)));
}

function logEntry(e) {
  const row = node("div", "", "event"),
    description = node("div");
  const titles = {
    transcript: "You",
    reply_done: "Ivaren replied",
    state: "Status",
    computer: "On screen",
    confirm: "Spoken approval",
    request: "Request",
    memory: "Saved",
    error: "Problem",
    tool: "Action",
  };
  description.append(node("b", titles[e.kind] || e.kind), node("small", e.text));
  row.append(description, node("time", localTime(e.ts)));
  return row;
}

function renderNotes() {
  const notes = session.notes;
  $("notes").hidden = !notes;
  if (notes) say("notes", notes.obsidian ? "Open in Obsidian" : "Open the folder");
  say("notes-path", notes?.path || "");
}
function renderDetails() {
  renderNotes();
  say("notes-error", "");
  clock();
  usage();
  memory();
  weather();
  vitals();
  stats();
  $("log").replaceChildren(...(session.log || []).slice(-60).reverse().map(logEntry));
}
let timers = [];
function openDetails() {
  renderDetails();
  refreshDetails();
  if (panel.dataset.view === "history") return;
  poll("vitals");
  poll("weather");
  timers = [
    setInterval(clock, 1000),
    setInterval(() => poll("vitals"), 2000),
    setInterval(() => poll("weather"), 60000),
    setInterval(refreshDetails, 15000),
  ];
}
function closeDetails() {
  timers.forEach(clearInterval);
  timers = [];
}

// Listing processes and asking for the weather costs something: only while Details is open.
const polling = new Set();
async function poll(kind) {
  if (!panel.open || document.hidden || !session.online || polling.has(kind)) return;
  polling.add(kind);
  try {
    const headers = { "X-Ivaren-Key": window.ivarenKey };
    const response = await fetch("/api/" + kind, { cache: "no-store", headers });
    if (response.ok) updateDetails({ kind, [kind]: await response.json() });
  } catch {
    // Keep the last reading until the next refresh.
  } finally {
    polling.delete(kind);
  }
}

// Snapshot-only data, deliberately kept separate from the live turn.
async function refreshDetails() {
  if (!panel.open || document.hidden || !session.online) return;
  try {
    const headers = { "X-Ivaren-Key": window.ivarenKey };
    const s = await (await fetch("/api/snapshot", { cache: "no-store", headers })).json();
    if (!panel.open) return;
    for (const key of ["memory", "nightly", "recent", "tier_mix", "latency", "notes", "usage"]) session[key] = s[key];
    renderNotes();
    memory();
    stats();
    usage();
  } catch {
    /* The socket handles connection status and recovery. */
  }
}
function updateDetails(e) {
  if (e.kind === "vitals" && e.vitals) {
    const date = new Date((e.ts || Date.now() / 1000) * 1000 + session.offset * 60000);
    cpuHistory.push({ value: e.vitals.cpu, time: date.toISOString().slice(11, 19) });
    if (cpuHistory.length > 90) cpuHistory.shift();
  }
  if (["weather", "vitals", "usage"].includes(e.kind)) {
    session[e.kind] = e.kind === "usage" ? e.windows : e[e.kind];
    if (panel.open) ({ weather, vitals, usage })[e.kind]();
    return;
  }
  if (e.kind === "connections" && panel.open) usage();
  if (["request", "memory", "conversation_end"].includes(e.kind)) refreshDetails();
  let text;
  switch (e.kind) {
    case "transcript":
    case "reply_done":
      text = e.text;
      break;
    case "state":
      text = e.state;
      break;
    case "computer":
      text = e.action;
      break;
    case "tool":
      text = [e.tool, e.action, e.reason].filter(Boolean).join(" · ");
      break;
    case "confirm":
      text = e.question + ("answer" in e ? (e.answer ? " → yes" : " → no") : "");
      break;
    case "request":
      text = [e.tier, e.model, e.first_audio_ms && e.first_audio_ms + " ms"].filter(Boolean).join(" · ");
      break;
    case "memory":
      text = e.title;
      break;
    case "error":
      text = e.message;
      break;
    default:
      return;
  }
  const entry = { kind: e.kind, ts: e.ts, text };
  session.log ??= [];
  session.log.push(entry);
  if (session.log.length > 80) session.log.shift();
  if (panel.open) {
    $("log").prepend(logEntry(entry));
    if ($("log").childElementCount > 60) $("log").lastChild.remove();
  }
}
