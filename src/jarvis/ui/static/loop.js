"use strict";

// Per-second turn and travelling wave speeds, ripple depth, twist, opening,
// light, attention tint, and waveform motion at rest. Audio adds to these.
const poses = {
  idle: [0.065, 1.2, 0.45, 0, 0, 0.91, 0, 0.04],
  listening: [0.24, 7, 1.3, 0.1, 7, 0.98, 0, 0.18],
  followup: [0.16, 5, 1.0, 0.1, 5, 0.96, 0, 0.13],
  thinking: [1.08, 4, 1.1, 1, -3, 0.96, 0, 0.36],
  speaking: [0.38, 9, 1.7, 0.3, 1, 0.97, 0, 0.24],
  confirm: [0.009, 1, 0.2, 0, 3, 0.99, 1, 0.08],
  working: [0.68, 3, 0.7, 0.4, 0, 0.98, 0, 0.22],
  muted: [0.005, 0.1, 0, 0, 0, 0.36, 0, 0],
  offline: [0.022, 0.4, 0.1, 0, 0, 0.46, 0, 0.02],
};

function createLoop(canvas) {
  const ctx = canvas.getContext("2d");
  const meter = document.getElementById("wave")?.getContext("2d");
  const { sin, cos, PI } = Math;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)");
  const current = poses.idle.slice();
  const bars = [0.32, 0.62, 0.94, 0.48, 0.78, 0.54, 0.24, 0.43, 0.72];
  const basis = new Float32Array(144 * 6);
  const strands = new Float32Array(116 * 3);
  let size,
    small,
    enabled = false,
    visible = false,
    shown = true,
    frame = 0,
    last = 0,
    due = 0;
  let name = "idle",
    target = poses.idle,
    turn = 0,
    wave = 0,
    time = 0;
  let mic = 0,
    voice = 0,
    level = 0,
    silence = 0,
    detail = 0;

  // The gradients stay fixed in screen space as the silk turns through the light.
  // A downsampled copy diffuses the light between the strands, especially
  // in the lower-density idle pose. No full-resolution blur or readback.
  const bloom = new OffscreenCanvas(104, 104).getContext("2d");
  bloom.globalCompositeOperation = "copy";
  const silk = [];
  const colors = ["#fff6cc", "#ffaf78", "#ff90b6", "#c8a6ff", "#9288ff"];
  const amber = ["#fff9d8", "#ffdf8e", "#ffbe77", "#ff996b", "#ffb87c"];
  for (let i = 0; i <= 20; i++) {
    const g = ctx.createLinearGradient(-120, -187, 142, 163);
    [0, 0.25, 0.52, 0.82, 1].forEach((stop, j) => {
      const rgb = [1, 3, 5].map((k) => {
        const a = parseInt(colors[j].slice(k, k + 2), 16);
        const b = parseInt(amber[j].slice(k, k + 2), 16);
        return Math.round(a + ((b - a) * i) / 20);
      });
      g.addColorStop(stop, "rgb(" + rgb.join(",") + ")");
    });
    silk.push(g);
  }
  const glow = ctx.createRadialGradient(0, 0, 58, 0, 0, 225);
  glow.addColorStop(0, "#ff9c9500");
  glow.addColorStop(0.48, "#ff93ad21");
  glow.addColorStop(1, "#b69aff00");

  function draw() {
    const points = small ? 56 : 144,
      count = small ? 24 : 116;
    const ripple = current[2] + 6 * level;
    const breathing = current[6] * sin(time * 2);
    const radius = 137 + current[4] + level * 6 + breathing * 3;
    const light = current[5] + breathing * 0.06 + level * 0.08;
    ctx.clearRect(-228, -228, 456, 456);
    ctx.globalAlpha = Math.min(1, light);
    ctx.fillStyle = glow;
    ctx.fillRect(-228, -228, 456, 456);

    // Expand sin(f+p) and cos(f+p) once per angle. Every strand then needs
    // just two multiply-adds per coordinate, with no per-point trig or garbage.
    for (let j = 0, k = 0; j < points; j++) {
      const a = (j * 2 * PI) / points,
        t = a - turn;
      const x = cos(a),
        y = sin(a);
      const f = 2 * t + (0.6 + current[3] * 0.67) * sin(3 * t + 0.45 * sin(turn * 1.6)) + turn * 0.74;
      const r = radius + 18 * cos(3 * t - 0.8) + 9 * sin(2 * t + turn * 0.85);
      const w = ripple * sin(11 * t - wave);
      const u = 20 * sin(t + 0.4),
        v = 24 * cos(t + 0.4);
      const dx = u * cos(turn) - v * sin(turn),
        dy = u * sin(turn) + v * cos(turn);
      const c = cos(f),
        s = sin(f);
      basis[k++] = x * (r + w * 0.56);
      basis[k++] = y * (r + w * 0.56);
      basis[k++] = x * (42 * c + 0.44 * w) + dx * s;
      basis[k++] = y * (42 * c + 0.44 * w) + dy * s;
      basis[k++] = -42 * x * s + dx * c;
      basis[k++] = -42 * y * s + dy * c;
    }

    ctx.strokeStyle = silk[Math.round(current[6] * 20)];
    // A device-pixel hairline avoids expanding 16,704 segments into polygons.
    ctx.lineWidth = small ? 7 : 455 / size;
    ctx.lineJoin = "round";
    // Fade alternate strands away while settling, retaining their light.
    const density = small ? 2.68 : Math.min(1.8, 1 + size / 1450) * (1.1 + 0.6 * detail);
    const alpha = light * density / (1 + detail);
    for (let i = 0; i < count; i += detail ? 1 : 2) {
      const c = strands[i * 3],
        s = strands[i * 3 + 1];
      ctx.globalAlpha = Math.min(1, alpha * strands[i * 3 + 2] * (i % 2 ? detail : 1));
      ctx.beginPath();
      for (let k = 0; k < points * 6; k += 6) {
        ctx.lineTo(
          basis[k] + basis[k + 2] * c + basis[k + 4] * s,
          basis[k + 1] + basis[k + 3] * c + basis[k + 5] * s,
        );
      }
      ctx.closePath();
      ctx.stroke();
    }

    if (!small) {
      bloom.drawImage(canvas, 0, 0, 104, 104);
      ctx.globalAlpha = 0.78 - 0.53 * detail;
      ctx.drawImage(bloom.canvas, -228, -228, 456, 456);
    }
    ctx.lineCap = "round";
    ctx.lineWidth = small ? 13 : 5;
    ctx.strokeStyle = current[6] > 0.5 ? "#fff0c4" : "#ffe3d9";
    ctx.globalAlpha = Math.min(1, light + 0.1);
    ctx.beginPath();
    for (let i = 0; i < (small ? 5 : 9); i++) {
      const x = small ? (i - 2) * 20 : (i - 4) * 9;
      const pulse = sin(wave * 1.3 + i * 1.75) + 0.45 * sin(wave * 0.77 - i);
      const h = bars[i] * 25 * (1 + current[7] * pulse + level * (0.8 + 0.55 * pulse));
      const y = Math.max(0.5, h - ctx.lineWidth / 2);
      ctx.moveTo(x, -y);
      ctx.lineTo(x, y);
    }
    ctx.stroke();
    if (small && meter) {
      meter.clearRect(0, 0, 228, 48);
      meter.strokeStyle = "#ffbc94";
      meter.lineWidth = 6;
      meter.lineCap = "round";
      meter.beginPath();
      for (let i = 0; i < 19; i++) {
        const h = Math.min(21, bars[i % 9] * (16 + level * 9) * (1 + current[7] * sin(wave * 1.4 + i)));
        meter.moveTo(6 + i * 12, 24 - h);
        meter.lineTo(6 + i * 12, 24 + h);
      }
      meter.stroke();
    }
  }

  function animate(now) {
    if (now < due - 1) {
      frame = requestAnimationFrame(animate);
      return;
    }
    const dt = last ? Math.min(0.08, (now - last) / 1000) : 0;
    last = now;
    const active = target[0] > 0.1 || target === poses.confirm;
    const interval = 1000 / (active || detail > 0 ? 60 : target === poses.idle ? 24 : 15);
    due = due + interval > now ? due + interval : now + interval;

    const blend = 1 - Math.exp(-dt * 9);
    for (let i = 0; i < current.length; i++) current[i] += (target[i] - current[i]) * blend;
    detail += (Number(active) - detail) * blend;
    if (detail < 0.005) detail = 0;
    time += dt;
    let signal = 0;
    if (name === "listening" || name === "followup") signal = mic;
    if (name === "speaking") {
      silence = voice ? 0 : silence + dt;
      signal = silence > 0.35 ? 0.23 + 0.09 * sin(time * 7) + 0.07 * sin(time * 13) : voice;
    }
    level += (signal - level) * (1 - Math.exp(-dt * (signal > level ? 30 : 6)));
    turn += dt * current[0];
    wave += dt * (current[1] + level * 7);
    draw();
    // Leave the tray pill and resting dashboard still once their transition settles.
    if (active || detail || level > 0.005 || Math.abs(current[5] - target[5]) > 0.005)
      frame = requestAnimationFrame(animate);
  }

  function sync() {
    cancelAnimationFrame(frame);
    last = due = 0;
    if (!enabled || !visible || !shown || !size || document.hidden) return;
    if (reduce.matches) {
      detail = 1;
      current[5] = target[5];
      current[6] = target[6];
      draw();
    } else frame = requestAnimationFrame(animate);
  }
  function resize(width) {
    size = Math.round(width * devicePixelRatio);
    small = width < 120;
    canvas.width = canvas.height = size;
    ctx.setTransform(size / 456, 0, 0, size / 456, size / 2, size / 2);
    const count = small ? 24 : 116;
    for (let i = 0; i < count; i++) {
      const p = (i * 2 * PI) / count;
      strands.set([cos(p), sin(p), 0.28 + 0.24 * cos(p + 0.6)], 3 * i);
    }
    sync();
  }
  new ResizeObserver(([entry]) => resize(entry.contentRect.width)).observe(canvas, {
    box: "device-pixel-content-box",
  });
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  }).observe(canvas);
  document.addEventListener("visibilitychange", sync);
  // WebView2 still reports a hidden window as visible, so desktop.py says when ours is hidden.
  window.jarvisShown = (on) => {
    shown = on;
    if (!on) document.querySelector("dialog[open]")?.close();
    sync();
  };
  reduce.addEventListener("change", sync);
  return {
    start() {
      enabled = true;
      sync();
    },
    stop() {
      enabled = false;
      sync();
    },
    setState(state) {
      if (name === state) return;
      name = state;
      target = poses[state] || poses.offline;
      silence = due = 0;
      sync();
    },
    setLevels(input, output) {
      mic = Math.sqrt(Math.min(1, Math.max(0, input || 0)));
      voice = Math.sqrt(Math.min(1, Math.max(0, output || 0)));
    },
  };
}
