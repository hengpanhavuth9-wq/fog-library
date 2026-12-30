/** Interactive Christmas & New Year theme engine (snow, sparkle bursts, fairy bulbs, greeting). */

let canvas = null;
let ctx = null;
let enabled = true;
let rafId = 0;
let width = 0;
let height = 0;
let windTarget = 0;
let wind = 0;
let flakes = [];
let bursts = [];
let initialized = false;
let prefersReduced = false;

const FLAKE_COUNT = 42;
const BURST_COLORS = ["#f6c453", "#e5484d", "#2fb370", "#fff4d2", "#a5b4fc"];

function resizeCanvas() {
  if (!canvas) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  width = window.innerWidth;
  height = window.innerHeight;
  canvas.width = Math.round(width * dpr);
  canvas.height = Math.round(height * dpr);
  canvas.style.width = `${width}px`;
  canvas.style.height = `${height}px`;
  if (ctx) ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}

function makeFlake(randomY = false) {
  const isGold = Math.random() < 0.24;
  return {
    x: Math.random() * Math.max(width, 1),
    y: randomY ? Math.random() * Math.max(height, 1) : -10 - Math.random() * 60,
    r: isGold ? 1.1 + Math.random() * 1.4 : 1.5 + Math.random() * 2.6,
    vy: 0.35 + Math.random() * 0.72,
    swayAmp: 0.25 + Math.random() * 0.65,
    swaySpeed: 0.008 + Math.random() * 0.015,
    phase: Math.random() * Math.PI * 2,
    alpha: isGold ? 0.38 + Math.random() * 0.36 : 0.35 + Math.random() * 0.42,
    isGold,
  };
}

function ensureFlakes() {
  if (flakes.length) return;
  flakes = Array.from({ length: FLAKE_COUNT }, () => makeFlake(true));
}

function drawFourPointStar(x, y, r) {
  ctx.beginPath();
  for (let i = 0; i < 8; i++) {
    const angle = (i * Math.PI) / 4;
    const rad = i % 2 === 0 ? r : r * 0.36;
    const px = x + Math.cos(angle) * rad;
    const py = y + Math.sin(angle) * rad;
    if (i === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  }
  ctx.closePath();
  ctx.fill();
}

function loop() {
  if (!enabled || !ctx || document.hidden) {
    rafId = 0;
    return;
  }
  ctx.clearRect(0, 0, width, height);
  const isLight = document.documentElement.getAttribute("data-theme") === "light";

  wind += (windTarget - wind) * 0.04;

  // Ambient drifting snow & subtle champagne-gold motes
  if (!prefersReduced) {
    for (const f of flakes) {
      f.phase += f.swaySpeed;
      f.x += Math.sin(f.phase) * f.swayAmp + wind;
      f.y += f.vy;
      if (f.y > height + 12) {
        f.y = -10;
        f.x = Math.random() * width;
      }
      if (f.x < -12) f.x = width + 10;
      if (f.x > width + 12) f.x = -10;

      ctx.globalAlpha = f.alpha;
      if (f.isGold) {
        ctx.fillStyle = isLight ? "#c9922b" : "#f6c453";
      } else {
        ctx.fillStyle = isLight ? "#9aa7bf" : "#e8eefc";
      }
      ctx.beginPath();
      ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  // Click-triggered sparkle / firework bursts
  const alive = [];
  for (const p of bursts) {
    p.x += p.vx;
    p.y += p.vy;
    p.vy += 0.085; // soft gravity
    p.vx *= 0.985;
    p.life -= p.decay;
    if (p.life <= 0) continue;
    alive.push(p);

    ctx.globalAlpha = Math.max(0, Math.min(1, p.life));
    ctx.fillStyle = p.color;
    if (p.star) {
      drawFourPointStar(p.x, p.y, p.size * (0.65 + p.life * 0.45));
    } else {
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
      ctx.fill();
    }
  }
  bursts = alive;
  ctx.globalAlpha = 1;

  if (!prefersReduced || bursts.length > 0) {
    rafId = requestAnimationFrame(loop);
  } else {
    rafId = 0;
  }
}

function startLoop() {
  if (!enabled || !ctx || rafId) return;
  rafId = requestAnimationFrame(loop);
}

export function triggerSparkleBurst(x, y, count = 24) {
  if (!enabled || !ctx) return;
  for (let i = 0; i < count; i++) {
    const angle = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.32;
    const speed = 1.4 + Math.random() * 3.8;
    bursts.push({
      x,
      y,
      vx: Math.cos(angle) * speed,
      vy: Math.sin(angle) * speed - 1.2,
      size: 2.2 + Math.random() * 3.4,
      color: BURST_COLORS[Math.floor(Math.random() * BURST_COLORS.length)],
      life: 0.95 + Math.random() * 0.3,
      decay: 0.017 + Math.random() * 0.016,
      star: Math.random() < 0.48,
    });
  }
  startLoop();
}

function rippleAllBulbs() {
  const bulbs = [...document.querySelectorAll("#festiveTopper .fairy-bulb")];
  bulbs.forEach((b, idx) => {
    b.classList.remove("is-off");
    setTimeout(() => {
      b.classList.add("is-ripple");
      setTimeout(() => b.classList.remove("is-ripple"), 320);
    }, idx * 55);
  });
}

export function triggerNewYearCelebration() {
  if (!enabled) return;
  rippleAllBulbs();
  const composer = document.getElementById("composerForm");
  const rect = composer
    ? composer.getBoundingClientRect()
    : { left: window.innerWidth * 0.25, right: window.innerWidth * 0.75, top: window.innerHeight * 0.32, width: window.innerWidth * 0.5 };
  const pts = [
    [rect.left + rect.width * 0.22, Math.max(70, rect.top - 36)],
    [rect.left + rect.width * 0.5, Math.max(60, rect.top - 74)],
    [rect.left + rect.width * 0.78, Math.max(70, rect.top - 36)],
  ];
  pts.forEach(([px, py], i) => {
    setTimeout(() => triggerSparkleBurst(px, py, 30), i * 160);
  });
}

export function updateHolidayGreeting() {
  const label = document.getElementById("holidayPillText");
  if (!label) return;
  const now = new Date();
  const month = now.getMonth(); // 0-11
  const date = now.getDate();
  const year = now.getFullYear();
  if (month === 11 && (date === 24 || date === 25)) {
    label.textContent = "Merry Christmas · Cozy Winter Reading";
  } else if (month === 11 && date === 31) {
    label.textContent = `Happy New Year’s Eve · Almost ${year + 1}!`;
  } else if (month === 11 && date >= 26) {
    const days = 32 - date;
    label.textContent = `Happy Holidays · ${days} day${days === 1 ? "" : "s"} to ${year + 1}`;
  } else if (month === 0 && date <= 7) {
    label.textContent = `Happy New Year ${year} · Fresh Reading Goals`;
  } else {
    label.textContent = "Holiday Edition · Cozy Reading Season";
  }
}

function bindBulbs() {
  const bulbs = [...document.querySelectorAll("#festiveTopper .fairy-bulb")];
  bulbs.forEach((bulb, idx) => {
    bulb.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      bulb.classList.toggle("is-off");
      const r = bulb.getBoundingClientRect();
      triggerSparkleBurst(r.left + r.width / 2, r.top + r.height / 2, 16);
      [bulbs[idx - 1], bulbs[idx + 1]].forEach((nb) => {
        if (!nb) return;
        nb.classList.add("is-ripple");
        setTimeout(() => nb.classList.remove("is-ripple"), 280);
      });
    });
    bulb.addEventListener("dblclick", (e) => {
      e.preventDefault();
      e.stopPropagation();
      triggerNewYearCelebration();
    });
  });
}

export function setFestiveEnabled(nextEnabled) {
  enabled = Boolean(nextEnabled);
  document.documentElement.setAttribute("data-festive", enabled ? "on" : "off");
  if (!enabled) {
    bursts = [];
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
    if (ctx) ctx.clearRect(0, 0, width, height);
  } else {
    ensureFlakes();
    updateHolidayGreeting();
    startLoop();
  }
}

export function initFestiveEngine(initialEnabled = true) {
  canvas = document.getElementById("festiveCanvas");
  if (!canvas) return;
  ctx = canvas.getContext("2d");
  prefersReduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches || false;
  if (!initialized) {
    initialized = true;
    resizeCanvas();
    window.addEventListener("resize", resizeCanvas);
    window.addEventListener("pointermove", (e) => {
      if (!width) return;
      windTarget = ((e.clientX / width) - 0.5) * 0.9;
    }, { passive: true });
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && enabled) startLoop();
    });
    bindBulbs();
  }
  setFestiveEnabled(initialEnabled);
}
