"use strict";

// The display while Ivaren answers (a bar or the whole screen) and the small pill after signing in to Windows.
const pill = document.body.dataset.mode === "pill";
const corner = "To stop, push the mouse into the top-left corner.";
const quiet = new Set(["vitals", "memory", "usage", "tool", "weather", "request", "first_audio"]);
function say(id, text) {
  if ($(id).textContent !== text) $(id).textContent = text;
}
let painting = 0;
function render(e) {
  if (quiet.has(e.kind)) return;
  // Many pieces of a reply can arrive between two frames.
  if (e.kind === "reply_delta") painting ||= requestAnimationFrame(paint);
  else paint();
}
function paint() {
  cancelAnimationFrame(painting);
  painting = 0;
  const s = session,
    state = s.display,
    mode = document.body.dataset.mode,
    last = s.messages.at(-1),
    reply = s.pending || (last?.who === "ivaren" ? last.text : ""),
    acting = state === "working" || state === "confirm";
  if (mode === "hidden") return;
  if (acting && mode !== "full") say("hint", pill ? s.confirm || s.activity : "To stop: mouse to the top-left corner.");
  else if (pill && state === "speaking" && reply) say("hint", reply);
  else say("hint", state === "idle" ? "Say “Hey Ivaren”." : labels[state][1]);
  if (mode !== "full") return;
  say("notice", state === "confirm" ? s.confirm + " Say “yes” or “no” out loud." : acting ? s.activity + ". " + corner : "");
  const fresh = state === "listening" && last?.who === "ivaren", // a new question: clear the old answer
    you = s.messages.findLast((m) => m.who !== "ivaren"),
    box = $("captions"),
    follow = box.scrollHeight - box.scrollTop - box.clientHeight < 60;
  say("you", (!fresh && you?.text) || "");
  say("reply", fresh || (!s.pending && last?.who !== "ivaren") ? "" : reply);
  if (follow) box.scrollTop = box.scrollHeight;
  say("clock", localTime());
}

const live = listen(render);
if (!pill) {
  let clock = 0;
  // The state comes along, so the display is right in its first picture.
  window.ivarenMode = (mode, state) => {
    document.body.dataset.mode = mode;
    clearInterval(clock);
    if (mode === "full") clock = setInterval(() => say("clock", localTime()), 1000);
    live.run(mode !== "hidden");
    if (mode !== "hidden") live.show(state);
  };
  const dismiss = () => {
    if (document.body.dataset.mode !== "full") return;
    if (window.pywebview?.api?.dismiss) window.pywebview.api.dismiss();
    else window.ivarenMode("hidden");
  };
  document.addEventListener("keydown", (e) => e.key === "Escape" && dismiss());
  document.addEventListener("click", dismiss);
  window.ivarenMode(new URLSearchParams(location.search).get("mode") || "hidden");
}
