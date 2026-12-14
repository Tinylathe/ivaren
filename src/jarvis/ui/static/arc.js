"use strict";

const pill = document.body.dataset.mode === "pill";
const corner = "Move mouse to top-left corner to stop.";
function render(e) {
  if (["vitals", "memory", "usage", "tool", "weather", "request", "first_audio"].includes(e.kind)) return;
  const s = session,
    state = s.display;
  const last = s.messages.at(-1);
  const reply = s.pending || (last?.who === "jarvis" ? last.text : "");
  const hint = labels[state]?.[1] || "";
  if (pill) {
    $("hint").textContent =
      state === "idle"
        ? "Say “Hey Jarvis”."
        : state === "confirm"
          ? s.confirm
          : state === "working"
            ? s.activity
            : state === "speaking" && reply
              ? reply
              : hint;
    return;
  }
  const strip = document.body.dataset.mode === "strip";
  $("hint").textContent =
    strip && (state === "working" || state === "confirm")
      ? corner
      : strip && ["listening", "followup"].includes(state)
        ? "Go ahead."
        : state === "idle"
          ? "Say “Hey Jarvis”."
          : hint;
  const notice =
    state === "confirm"
      ? s.confirm + " Say “yes” or “no” out loud."
      : state === "working"
        ? s.activity + " " + corner
        : "";
  if ($("notice").textContent !== notice) $("notice").textContent = notice;
  if (strip || document.body.dataset.mode === "hidden") return;
  const fresh = state === "listening" && last?.who === "jarvis";
  const you = s.messages.findLast((m) => m.who !== "jarvis");
  const prompt = fresh ? "" : you?.text || "";
  if ($("you").textContent !== prompt) $("you").textContent = prompt;
  const box = $("captions");
  const follow = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
  if (fresh || $("reply").textContent !== reply) {
    $("reply").textContent = fresh ? "" : reply;
    if (follow || e.kind === "snapshot") box.scrollTop = box.scrollHeight;
  }
  $("clock").textContent = localTime();
}

if (!pill) {
  window.jarvisMode = (mode) => {
    document.body.dataset.mode = mode;
    if (mode === "hidden") loop.stop();
    else {
      loop.start();
      render({ kind: "mode" });
    }
  };
  function dismiss() {
    if (document.body.dataset.mode !== "full") return;
    if (window.pywebview?.api?.dismiss) window.pywebview.api.dismiss();
    else window.jarvisMode("hidden");
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") dismiss();
  });
  document.addEventListener("click", dismiss);
  setInterval(() => {
    if (!document.hidden && document.body.dataset.mode === "full") $("clock").textContent = localTime();
  }, 1000);
}
listen(render);
if (!pill) window.jarvisMode(new URLSearchParams(location.search).get("mode") || "hidden");
