"use strict";

const input = $("chat-input"),
  panel = $("panel"),
  thread = $("thread");
const stopButton = document.querySelector(".stop");
const controls = document.querySelector(".controls");
const icon = (id) => $(id).content.cloneNode(true);
function node(tag, text = "", cls = "") {
  const el = document.createElement(tag);
  el.className = cls;
  el.textContent = text;
  return el;
}
function say(id, text) {
  if ($(id).textContent !== text) $(id).textContent = text;
}

async function act(action, value) {
  const error = panel.open ? "notes-error" : "error";
  say(error, "");
  try {
    const r = await fetch("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Jarvis-Key": window.jarvisKey },
      body: JSON.stringify({ action, value }),
    });
    if (r.ok && (await r.json()).ok) return true;
    say(error, action === "open_notes" ? "Couldn’t open your notes." : "That didn’t work. Please try again.");
  } catch {
    say(error, "Ivaren isn’t reachable right now.");
  }
  return false;
}

// Connections use the full page. Show setup only once we know there is no AI.
let managing = false,
  inUse,
  focusAccount;
function accounts() {
  const c = session.connections;
  const used = c?.items.find((i) => i.id === c.in_use);
  if (used && used.id !== inUse?.id) managing = false;
  inUse = used;
  $("provider").hidden = !c;
  $("provider").firstElementChild.textContent = used?.name || "Connections";
  $("provider").setAttribute(
    "aria-label",
    used ? used.name + " in use. Manage connections" : "Manage connections",
  );
  const busy = ["thinking", "listening", "speaking", "followup", "working", "confirm"].includes(session.display);
  const show = session.online && c && (managing || !used) && !busy;
  const changed = $("app").hidden !== !!show;
  $("account").hidden = !show;
  $("app").hidden = !!show;
  if (!show) {
    if (changed) {
      (used ? input : $("provider")).focus();
      thread.scrollTop = thread.scrollHeight;
    }
    return;
  }

  if (panel.open) panel.close();
  say("account-title", used ? "Connections" : "Connect an AI to Ivaren");
  say(
    "explain",
    used
      ? "Switching AI starts a new chat. Both accounts can stay connected."
      : "Choose a plan you already use. You can connect both and switch later.",
  );
  document.querySelector(".privacy").hidden = !!used;
  $("back").hidden = !used;
  $("check").disabled = c.busy;
  const focused = document.activeElement.dataset.account || focusAccount;
  $("choices").replaceChildren(
    ...c.items.map((i) => {
      const row = node("section"),
        copy = node("div"),
        title = node("h2", i.name);
      const key = i.id === "anthropic-key",
        chatgpt = i.id === "chatgpt-account";
      const active = used?.id === i.id;
      const status = i.status;
      if (active || status === "connected") title.append(node("small", active ? "✓ In use" : "Connected"));
      const waiting = chatgpt ? "Finish signing in through your browser." : "Continue in the Claude Code window.";
      const plan = key ? "Pay per use" : chatgpt ? "Free, Go, Plus or Pro" : "Pro or Max";
      const detail = status === "checking" ? "Checking…" : status === "connecting" ? waiting : i.detail || plan;
      const failed = i.detail && !["checking", "connecting", "connected"].includes(status);
      copy.append(title, node("p", detail, failed ? "failure" : ""));
      row.append(copy);
      function button(label, action, primary = false) {
        const b = node("button", label, primary ? "primary" : "");
        b.disabled = c.busy && action !== "cancel_connect";
        b.dataset.account = i.id;
        b.onclick = () => {
          focusAccount = i.id;
          act(action, i.id);
        };
        row.append(b);
      }
      if (status === "connecting") button("Cancel", "cancel_connect");
      else if (status === "connected") {
        if (chatgpt) button("Sign out", "disconnect");
        if (!active) button("Use " + i.name, "use_ai", true);
      } else if (status === "disconnected" && !key) button("Connect " + i.name, "connect", true);
      return row;
    }),
  );
  if (changed) $("account-title").focus();
  else if (focused) {
    const enabled = [...$("choices").querySelectorAll("button:enabled")];
    const next = enabled.find((b) => b.dataset.account === focused) || enabled[0];
    if (next) {
      next.focus();
      focusAccount = null;
    }
  }
}

$("check").onclick = () => act("check_connections");
$("provider").onclick = () => {
  managing = true;
  accounts();
};
$("back").onclick = () => {
  managing = false;
  accounts();
  $("provider").focus();
};
document.addEventListener("keydown", (e) => {
  document.body.classList.add("keys");
  if (e.key === "Escape" && !$("account").hidden) {
    const pending = session.connections.items.find((i) => i.status === "connecting");
    if (pending) act("cancel_connect", pending.id);
    else if (inUse) $("back").click();
  }
});
document.addEventListener("pointerdown", () => document.body.classList.remove("keys"));

// Keep earlier turns folded and leave a reader's scroll position alone during a stream.
let pastCount = 0,
  expanded = false,
  note = "",
  draftReply;
function message(m) {
  const bot = m.who === "jarvis";
  const row = node("article", "", bot ? "msg bot" : "msg");
  const meta = node("div", bot ? "Ivaren" : "You", "meta");
  if (!bot) meta.append(icon(m.who === "voice" ? "voice" : "typed"), m.who === "voice" ? "Voice" : "Typed");
  if (m.ts) meta.append(node("time", localTime(m.ts)));
  if (m.stopped) meta.append(node("small", "Stopped"));
  row.append(meta);
  // Preserve fenced code exactly, including markup, as selectable plain text.
  m.text.split("```").forEach((part, i) => {
    if (part) row.append(node(i % 2 ? "pre" : "p", part));
  });
  return row;
}
function toggleEarlier() {
  $("earlier").hidden = !pastCount;
  $("earlier").setAttribute("aria-expanded", expanded);
  $("earlier").lastElementChild.textContent = expanded
    ? "Hide earlier messages"
    : "Earlier messages (" + pastCount + ")";
  $("past").hidden = !expanded;
  $("past").replaceChildren(...(expanded ? session.messages.slice(0, pastCount).map(message) : []));
}
$("earlier").onclick = () => {
  expanded = !expanded;
  toggleEarlier();
  thread.scrollTop = 0;
};
function chat(bottom = true) {
  const rows = session.messages;
  pastCount = Math.max(
    0,
    rows.findLastIndex((m) => m.who !== "jarvis"),
  );
  if (!pastCount) expanded = false;
  toggleEarlier();
  $("empty").hidden = !!(rows.length || session.pending);
  $("empty").firstElementChild.textContent = note || "New chat";
  $("latest").replaceChildren(...rows.slice(pastCount).map(message));
  draftReply = null;
  if (session.pending) stream();
  if (bottom) thread.scrollTop = thread.scrollHeight;
}
const atEnd = () => thread.scrollHeight - thread.clientHeight - thread.scrollTop < 40;
function stream() {
  const follow = atEnd();
  if (!draftReply) {
    $("empty").hidden = true;
    const row = message({ who: "jarvis", text: "", ts: Date.now() / 1000 });
    draftReply = node("p");
    row.append(draftReply);
    $("latest").append(row);
  }
  draftReply.textContent = session.pending;
  if (follow) thread.scrollTop = thread.scrollHeight;
}

function status() {
  const s = session;
  const confirm = s.display === "confirm",
    working = s.display === "working";
  const running = ["listening", "followup", "thinking", "speaking"].includes(s.display);
  if ((confirm || working) && panel.open) panel.close();
  if ((confirm || working || running) && $("app").hidden) {
    managing = false;
    accounts();
  }
  $("alert").hidden = !confirm && !working;
  $("decline").hidden = !confirm;
  stopButton.hidden = !running && !working;
  const parent = working ? $("alert") : panel.open ? panel.querySelector("header") : controls;
  if (parent !== stopButton.parentElement) parent.insertBefore(stopButton, panel.open ? $("close") : null);
  if (confirm || working) {
    say("question", confirm ? s.confirm : s.activity);
    say(
      "advice",
      confirm
        ? (s.muted ? "Unmute the mic first. " : "") + "Say “yes” or “no” out loud. Typing won’t confirm."
        : "Move your mouse to the top-left corner of the screen to stop.",
    );
  }
  $("mute-btn").setAttribute("aria-pressed", !!s.muted);
  $("mute-btn").lastElementChild.textContent = s.muted ? "Unmute" : "Mute mic";
  $("empty").lastElementChild.textContent = s.muted ? "Type a message." : "Say “Hey Jarvis” or type a message.";
  for (const el of [input, $("new-chat"), $("mute-btn"), document.querySelector(".send")]) el.disabled = !s.online;
  $("provider").disabled = !s.online || confirm || working || running;
  $("details").disabled = confirm || working;
}

$("mute-btn").onclick = () => act(session.muted ? "unmute" : "mute");
$("decline").onclick = stopButton.onclick = () => act("interrupt");
$("new-chat").onclick = async () => {
  if (await act("new_chat")) input.focus();
};
input.oninput = () => {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 96) + "px";
};
input.onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    input.form.requestSubmit();
  }
};
input.form.onsubmit = async (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return input.focus();
  if (session.confirm) {
    input.select();
    say("error", "Answer out loud. Typing won’t confirm.");
    return;
  }
  input.value = "";
  input.style.height = "auto";
  input.focus();
  if (!(await act("chat", text)) && !input.value) {
    input.value = text;
    input.oninput();
  }
};

$("details").onclick = () => {
  panel.showModal();
  renderDetails();
  panel.querySelector(".scroll").scrollTop = 0;
  status();
};
$("close").onclick = () => panel.close();
panel.onclose = status;
panel.onclick = (e) => {
  if (e.target !== panel) return;
  const r = panel.getBoundingClientRect();
  if (e.x < r.left || e.x > r.right || e.y < r.top || e.y > r.bottom) panel.close();
};
$("notes").onclick = () => act("open_notes");

function render(e) {
  switch (e.kind) {
    case "reply_delta":
      stream();
      return;
    case "snapshot":
      accounts();
      chat();
      if (panel.open) renderDetails();
      break;
    case "connections":
      accounts();
      break;
    case "offline":
      accounts();
      break;
    case "chat_switched":
    case "ui":
      if (e.kind === "chat_switched" || e.action === "new_chat") {
        note = e.kind === "chat_switched" && inUse ? inUse.name + " is connected." : "";
        say("announce", note || "New chat");
        input.value = "";
        input.style.height = "auto";
        expanded = false;
        chat();
      }
      break;
    case "transcript":
      expanded = false;
      chat();
      say("announce", (e.typed ? "You typed " : "You said ") + e.text);
      break;
    case "reply_done":
      if ($("error").textContent === "Answer out loud. Typing won’t confirm.") say("error", "");
      chat(atEnd());
      say("announce", e.interrupted ? "Stopped" : "Ivaren replied. " + e.text);
      break;
    case "error":
      say("error", e.message);
      chat();
      break;
    case "confirm":
      say("error", "");
      break;
  }
  if (["state", "snapshot", "confirm", "computer", "ui", "reply_done", "offline", "connections"].includes(e.kind))
    status();
  updateDetails(e);
}
listen(render);
document.fonts.ready.then(() => {
  thread.scrollTop = thread.scrollHeight;
});
