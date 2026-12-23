"use strict";

const input = $("chat-input"),
  panel = $("panel"),
  thread = $("thread"),
  menu = $("menu");
const stops = [...document.querySelectorAll(".stop")];
const RUNNING = new Set(["listening", "heard", "followup", "thinking", "speaking", "working"]);
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"),
    use = document.createElementNS(svg.namespaceURI, "use");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  use.setAttribute("href", "#i-" + name);
  svg.append(use);
  return svg;
}
function node(tag, text = "", cls = "") {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text) el.textContent = text;
  return el;
}
function say(id, text) {
  if ($(id).textContent !== text) $(id).textContent = text;
}

// Problems stay until they are closed, solved or replaced by the next request.
let problem = null;
function trouble(kind, title = "", text = "", retry = null) {
  problem = kind && { kind, retry };
  $("problem").hidden = !kind;
  say("problem-title", title);
  say("error", text);
  $("retry").hidden = !retry;
}
$("dismiss").onclick = () => {
  if (problem?.kind === "mic") micClosed = session.mic.problem;
  trouble(null);
  input.focus();
};
$("retry").onclick = () => {
  const text = problem?.retry;
  trouble(null);
  if (text) send(text);
};

async function act(action, value) {
  let text = "Ivaren isn’t answering right now.";
  try {
    if (await post(action, value)) return true;
    text = session.state === "starting" ? "Ivaren is still starting. Try again in a moment." : "Please try again.";
  } catch {
    // It is reported below.
  }
  if (action === "open_notes") say("notes-error", "Couldn’t open your notes. " + text);
  else trouble("action", "That didn’t work.", text);
  return false;
}

// Choosing an AI uses the whole page. Setup opens by itself only once we know that none is connected.
let managing = false,
  inUse,
  focusAccount;
function accounts() {
  const c = session.connections;
  const used = c?.items.find((i) => i.id === c.in_use);
  if (used && used.id !== inUse?.id) managing = false;
  inUse = used;
  $("provider").hidden = !c || (!used && session.state === "starting");
  $("provider").firstElementChild.textContent = used?.name || "Connect an AI";
  $("provider").setAttribute("aria-label", used ? used.name + " in use. Change the AI" : "Connect an AI");
  const busy = RUNNING.has(session.display) || session.display === "confirm";
  const show = !!(session.online && c && (managing || (!used && session.state !== "starting")) && !busy);
  const changed = $("app").hidden !== show;
  $("account").hidden = !show;
  $("app").hidden = show;
  if (!show) {
    if (changed) {
      (used ? input : $("provider")).focus();
      toEnd();
    }
    return;
  }
  if (panel.open) panel.close();
  if (menu.matches(":popover-open")) menu.hidePopover();
  say("account-title", used ? "Your AI" : "Connect an AI to start");
  say(
    "explain",
    used
      ? "You can connect both and switch. The other AI starts with an empty chat."
      : "Ivaren listens and works on your PC. An AI plan you already have does the thinking. Pick one, you can add the other later.",
  );
  $("back").hidden = !used;
  $("check").disabled = c.busy;
  const focused = document.activeElement.dataset.account || focusAccount;
  $("choices").replaceChildren(...c.items.map((i) => choice(i, used, c.busy)));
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
function choice(i, used, busy) {
  const key = i.id === "anthropic-key",
    chatgpt = i.id === "chatgpt-account",
    active = used?.id === i.id,
    status = i.status;
  const row = node("section", "", active ? "used" : ""),
    copy = node("div"),
    title = node("h2", i.name);
  if (active || status === "connected") title.append(node("small", active ? "In use" : "Connected"));
  const waiting = chatgpt
    ? "Sign in on the page that opened in your browser. Then come back here."
    : "Sign in in the Claude Code window that opened. Then come back here.";
  const plan = key ? "Pay per use, with your own key" : chatgpt ? "With a Free, Go, Plus or Pro plan" : "With a Pro or Max plan";
  const detail = status === "checking" ? "Checking your account…" : status === "connecting" ? waiting : i.detail || plan;
  const failed = i.detail && !["checking", "connecting", "connected"].includes(status);
  copy.append(title, node("p", detail, failed ? "failure" : ""));
  row.append(copy);
  function button(label, action, primary = false) {
    const b = node("button", label, primary ? "primary" : "");
    b.disabled = busy && action !== "cancel_connect";
    b.dataset.account = i.id;
    b.onclick = () => {
      focusAccount = i.id;
      if (action !== "cancel_connect") b.disabled = true; // at once, before the answer
      act(action, i.id).then((ok) => ok || accounts());
    };
    row.append(b);
  }
  if (status === "connecting") button("Cancel", "cancel_connect");
  else if (status === "connected") {
    if (chatgpt) button("Sign out", "disconnect");
    if (!active) button("Use " + i.name, "use_ai", true);
  } else if (status === "disconnected" && !key) button("Connect " + i.name, "connect", true);
  return row;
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

// Chat. Messages are only ever added; the running reply grows in place, so nothing jumps or loses its selection.
let drawn = [], // [message, element] in session.messages order
  draft = null,
  outbox = [], // typed, but not taken up by Ivaren yet
  note = "";
let pinned = true; // the newest message stays in view until the user scrolls up
const atEnd = () => thread.scrollHeight - thread.clientHeight - thread.scrollTop < 60;
function toEnd() {
  pinned = true;
  thread.scrollTop = document.body.hasAttribute("data-empty") ? 0 : thread.scrollHeight;
  $("latest").hidden = true;
}
function follow(change) {
  change();
  if (pinned) toEnd();
  else $("latest").hidden = atEnd();
}
$("latest").onclick = () => {
  toEnd();
  input.focus();
};
thread.addEventListener("scroll", () => (pinned = atEnd()) && ($("latest").hidden = true), { passive: true });
new ResizeObserver(() => pinned && toEnd()).observe(thread); // a notice opened below it, or another window size

// Text between ``` marks is kept exactly as it is. While text streams in, only its last part changes.
function write(box, text) {
  text.split("```").forEach((part, i) => {
    part = i % 2 ? part.replace(/^[\w+#-]*\n/, "").trimEnd() : i ? part.trimStart() : part;
    let el = box.children[i];
    if (!el) box.append((el = node(i % 2 ? "pre" : "p")));
    if (!el.firstChild) el.append("");
    const now = el.firstChild.data;
    if (part !== now) part.startsWith(now) ? el.firstChild.appendData(part.slice(now.length)) : (el.firstChild.data = part);
    el.hidden = !part.trim();
  });
}
function row(m) {
  const bot = m.who === "ivaren",
    el = node("article", "", bot ? "msg" : "msg you"),
    meta = node("div", "", "meta");
  meta.append(node("b", bot ? "Ivaren" : "You"));
  if (m.who === "voice") meta.append(node("span", "by voice"));
  if (m.waiting) {
    el.classList.add("waiting");
    meta.append(node("span", "waiting for Ivaren"));
  } else if (m.ts) meta.append(node("time", localTime(m.ts)));
  if (m.stopped) meta.append(node("span", "stopped"));
  el.append(meta, node("div", "", "text"));
  write(el.lastChild, m.text);
  el.lastChild.hidden = !m.text;
  return el;
}
let waitingRows = [];
function chat() {
  const list = $("messages"),
    all = session.messages;
  for (const el of waitingRows) el.remove();
  // Drop what is gone (a new chat, or the oldest ones), keep the rest untouched.
  const known = new Set(all);
  drawn = drawn.filter(([m, el]) => known.has(m) || el.remove());
  for (const m of all.slice(drawn.length)) {
    let el = row(m);
    if (draft && m.who === "ivaren") {
      write(draft.lastChild, m.text); // the reply on the screen becomes the final one
      draft.lastChild.hidden = !m.text;
      draft.firstChild.replaceWith(el.firstChild);
      el = draft;
      draft = null;
    } else list.insertBefore(el, draft);
    drawn.push([m, el]);
  }
  if (session.pending) {
    if (!draft) list.append((draft = row({ who: "ivaren", text: "" })));
    draft.lastChild.hidden = false;
    write(draft.lastChild, session.pending);
  } else if (draft) {
    draft.remove();
    draft = null;
  }
  waitingRows = outbox.map((text) => row({ who: "typed", text, waiting: true }));
  list.append(...waitingRows);
  document.body.toggleAttribute("data-empty", !(all.length || draft || outbox.length));
}
let painting = 0;
function stream() {
  // Many small pieces can arrive between two frames: write them together.
  painting ||= requestAnimationFrame(() => {
    painting = 0;
    if (session.pending) follow(chat);
  });
}

let micClosed = null; // the microphone problem that was read and closed
function status() {
  const s = session,
    confirm = s.display === "confirm",
    working = s.display === "working",
    running = RUNNING.has(s.display);
  if (confirm || working) {
    if (panel.open) panel.close();
    say("question", confirm ? s.confirm : s.activity);
    say(
      "advice",
      confirm
        ? (s.muted ? "Unmute the microphone first. " : "") + "Say “yes” or “no” out loud. Typing doesn’t count."
        : "To stop at once, push the mouse into the top-left corner of the screen.",
    );
  }
  if ((confirm || running) && $("app").hidden) {
    managing = false;
    accounts();
  }
  $("alert").hidden = !confirm && !working;
  const lost = s.mic && !s.mic.ok && !s.muted;
  if (lost && s.mic.problem !== micClosed && (!problem || problem.kind === "mic"))
    trouble(
      "mic",
      "Ivaren can’t hear you",
      s.mic.problem?.startsWith("Windows")
        ? s.mic.problem
        : "Connect a microphone, and check in Windows Settings, Privacy & security, Microphone, that desktop apps may use it.",
    );
  else if (!lost) {
    micClosed = null;
    if (problem?.kind === "mic") trouble(null);
  }
  $("decline").hidden = !confirm;
  $("decline").disabled = false;
  for (const b of stops) {
    b.hidden = !running;
    b.disabled = false;
    say2(b, "Stop");
  }
  muteButton(!!s.muted);
  $("mute-btn").disabled = !s.online;
  $("new-chat").disabled = !s.online || s.state === "starting";
  $("provider").disabled = !s.online || confirm || running;
  const quiet = s.muted || s.display === "nomic";
  say("welcome", s.display === "connecting" ? "Ivaren is starting" : quiet ? "Type to Ivaren" : note || "Say “Hey Ivaren”");
  say(
    "welcome-hint",
    s.display === "connecting"
      ? "It takes a few seconds."
      : (quiet ? "Ask anything below. " : "Then ask, or type below. ") + "Ivaren can use your PC for you.",
  );
}
function say2(button, text) {
  if (button.lastElementChild.textContent !== text) button.lastElementChild.textContent = text;
}
function muteButton(muted) {
  $("mute-btn").setAttribute("aria-pressed", muted);
  $("mute-btn").setAttribute("aria-label", muted ? "Unmute the microphone" : "Mute the microphone");
  say2($("mute-btn"), muted ? "Unmute" : "Mute");
}

// Buttons answer at once; the state that follows confirms or corrects them.
async function mute() {
  const muted = !session.muted;
  muteButton(muted);
  if (!(await act(muted ? "mute" : "unmute"))) muteButton(!!session.muted);
}
async function stop() {
  for (const b of stops) {
    b.disabled = true;
    say2(b, "Stopping…");
  }
  $("decline").disabled = true;
  if (!(await act("interrupt"))) status();
}
$("mute-btn").onclick = mute;
$("decline").onclick = stop;
for (const b of stops) b.onclick = stop;
$("new-chat").onclick = async () => {
  if (await act("new_chat")) input.focus();
};
input.oninput = () => {
  input.style.height = "";
  if (input.scrollHeight > input.clientHeight) input.style.height = input.scrollHeight + "px";
};
input.onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    input.form.requestSubmit();
  }
};
async function send(text) {
  outbox.push(text);
  chat();
  toEnd();
  if (await act("chat", text)) return true;
  const i = outbox.indexOf(text);
  if (i >= 0) outbox.splice(i, 1);
  chat();
  return false;
}
input.form.onsubmit = async (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text) return input.focus();
  if (session.confirm) {
    input.select();
    trouble("typed", "Please answer out loud.", "A typed yes or no doesn’t count, so nobody can answer for you.");
    return;
  }
  if (problem?.kind !== "mic") trouble(null);
  input.value = "";
  input.oninput();
  input.focus();
  if (!(await send(text)) && !input.value) {
    input.value = text;
    input.oninput();
  }
};
$("ideas").onclick = (e) => {
  if (e.target === e.currentTarget) return;
  input.value = e.target.textContent;
  input.oninput();
  input.focus();
};

document.addEventListener("keydown", (e) => {
  if (e.ctrlKey && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "m" && !$("mute-btn").disabled) {
    e.preventDefault();
    mute();
  }
  if (e.key !== "Escape" || panel.open || menu.matches(":popover-open")) return;
  if (!$("account").hidden) {
    const pending = session.connections.items.find((i) => i.status === "connecting");
    if (pending) act("cancel_connect", pending.id);
    else if (inUse) $("back").click();
  } else if (RUNNING.has(session.display) || session.display === "confirm") stop();
});

for (const b of document.querySelectorAll("[data-open]"))
  b.onclick = () => {
    if (menu.matches(":popover-open")) menu.hidePopover();
    panel.dataset.view = b.dataset.open;
    say("panel-title", b.dataset.open === "history" ? "History" : "Details");
    panel.showModal();
    openDetails();
    panel.querySelector(".scroll").scrollTop = 0;
  };
$("close").onclick = () => panel.close();
panel.onclose = closeDetails;
panel.onclick = (e) => {
  if (e.target === panel && e.x < panel.getBoundingClientRect().left) panel.close();
};
$("notes").onclick = () => act("open_notes");

function render(e) {
  switch (e.kind) {
    case "reply_delta":
      stream();
      break;
    case "snapshot": {
      // What was typed just before the window was hidden may have been answered since.
      const typed = session.messages.filter((m) => m.who === "typed").map((m) => m.text);
      outbox = outbox.filter((text) => !typed.includes(text));
      draft?.remove(); // half a reply from before: it must not turn into one of the restored messages
      draft = null;
      accounts();
      follow(chat);
      if (panel.open) renderDetails();
      break;
    }
    case "connections":
    case "offline":
      accounts();
      break;
    case "chat_switched":
    case "ui":
      if (e.kind === "chat_switched" || e.action === "new_chat") {
        note = e.kind === "chat_switched" && inUse ? inUse.name + " is ready" : "";
        say("announce", note || "New chat");
        trouble(null);
        follow(chat);
      }
      break;
    case "transcript":
      if (e.typed) {
        const i = outbox.indexOf(e.text);
        if (i >= 0) outbox.splice(i, 1);
      }
      chat();
      toEnd();
      if (!e.typed) say("announce", "You said " + e.text);
      break;
    case "reply_done":
      if (problem?.kind === "typed") trouble(null);
      follow(chat);
      say("announce", e.interrupted ? "Stopped" : "Ivaren replied. " + e.text);
      break;
    case "error": {
      // Try again only for a request that has no answer: an answered one must not run twice.
      const last = session.messages.at(-1);
      trouble("error", "Something went wrong.", e.message, last?.who === "ivaren" ? null : last?.text);
      follow(chat);
      break;
    }
    case "confirm":
      if (problem?.kind === "typed") trouble(null);
      break;
  }
  if (e.kind !== "reply_delta") status();
  updateDetails(e);
}
listen(render);
document.fonts.ready.then(toEnd);
