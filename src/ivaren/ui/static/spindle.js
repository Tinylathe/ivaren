"use strict";

// Ivaren's sign: a piece of work on a small lathe, seen from the side. Its outline shows what Ivaren is doing.
// It moves only while something happens. At rest nothing is drawn at all, so an open window costs no CPU.
const { sin, cos, abs, exp, max, min, PI } = Math;
const bump = (u, at, width) => exp(-(((abs(u) - at) / width) ** 2));
const turned = (u) => 0.14 + 0.62 * bump(u, 0, 0.17) + 0.4 * bump(u, 0.44, 0.09) + 0.24 * bump(u, 0.72, 0.06) + 0.1 * bump(u, 0.95, 0.08);
const cut = (u, t) => max(0, cos(PI * (u - t))) ** 6; // where the tool is: it travels along the work
const shapes = {
  idle: (u) => 0.72 * turned(u),
  listening: (u, t, v) => turned(u) * (0.5 + 1.1 * v) + 0.09 + 0.2 * v * sin(u * 23 + t * 9),
  heard: (u, t) => 0.12 + 0.3 * cut(u, t * 1.1),
  thinking: (u, t) => 0.13 + 0.72 * cut(u, t * 0.7) * turned(u * 0.55),
  speaking: (u, t, v) => turned(u) * (0.42 + 0.9 * v) + 0.06 + 0.3 * v * abs(sin(u * 11 - t * 5)),
  working: (u, t) => 0.34 * turned(u) + 0.5 * cut(u, t * 0.45),
  connecting: (u, t) => 0.07 + 0.2 * cut(u, t * 0.5),
  confirm: (u) => 0.95 * turned(u),
  muted: () => 0.05,
};
shapes.followup = shapes.listening;
shapes.offline = shapes.disconnected = shapes.nomic = shapes.muted;
const still = new Set(["idle", "confirm", "muted", "offline", "disconnected", "nomic"]);
const FRAME = 33; // 30 pictures a second look smooth here and cost half of 60

function createSpindle(canvas) {
  const ctx = canvas.getContext("2d");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  let heights = new Float32Array(0),
    state = "connecting",
    enabled = false,
    visible = false,
    timer = 0,
    frame = 0,
    last = 0,
    time = 0,
    mic = 0,
    voice = 0,
    level = 0,
    color = "#fff";

  function draw() {
    const { width, height } = canvas,
      n = heights.length,
      pitch = width / n,
      disc = max(1, Math.round(pitch * 0.72));
    ctx.clearRect(0, 0, width, height);
    ctx.fillStyle = color;
    for (let i = 0; i < n; i++) {
      const h = max(pitch * 0.35, min(1, heights[i]) * height);
      ctx.fillRect(Math.round(i * pitch), (height - h) / 2, disc, h);
    }
  }
  // Moves every disc towards the shape. Returns how far the furthest one still has to go.
  function step(blend) {
    const n = heights.length,
      shape = shapes[state] || shapes.muted;
    let rest = 0;
    for (let i = 0; i < n; i++) {
      const gap = shape(((i + 0.5) / n) * 2 - 1, time, level) - heights[i];
      heights[i] += gap * blend;
      rest = max(rest, abs(gap));
    }
    return rest;
  }
  function animate(now) {
    const dt = last ? min(0.1, (now - last) / 1000) : 0.016;
    last = now;
    time += dt;
    const signal = state === "speaking" ? voice : state === "listening" || state === "followup" ? mic : 0;
    level += (signal - level) * (1 - exp(-dt * (signal > level ? 28 : 8)));
    const rest = step(1 - exp(-dt * 14));
    draw();
    if (!still.has(state) || rest > 0.004) timer = setTimeout(() => (frame = requestAnimationFrame(animate)), FRAME - 12);
  }
  function sync() {
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    last = 0;
    if (!enabled || !visible || !heights.length || document.hidden) return;
    color = getComputedStyle(canvas).color;
    if (reduce.matches) {
      time = 0.3;
      level = 0.35;
      step(1);
      draw();
    } else frame = requestAnimationFrame(animate);
  }
  new ResizeObserver(([entry]) => {
    const { width, height } = entry.contentRect;
    if (!width) return;
    canvas.width = Math.round(width * devicePixelRatio);
    canvas.height = Math.round(height * devicePixelRatio);
    const n = max(9, Math.round(width / max(5, height / 9)) | 1);
    if (n !== heights.length) {
      heights = new Float32Array(n);
      step(1);
    }
    if (enabled && visible) draw(); // no empty picture while the window changes size
    sync();
  }).observe(canvas);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  }).observe(canvas);
  document.addEventListener("visibilitychange", sync);
  reduce.addEventListener("change", sync);
  return {
    run(on) {
      enabled = on;
      sync();
    },
    setState(next) {
      if (state === next) return;
      state = next;
      sync();
    },
    setLevels(input, output) {
      mic = Math.sqrt(min(1, max(0, input || 0)));
      voice = Math.sqrt(min(1, max(0, output || 0)));
    },
  };
}
