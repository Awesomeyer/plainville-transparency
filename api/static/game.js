(() => {
  const canvas = document.getElementById("game");
  const ctx = canvas.getContext("2d");

  const turnPill = document.getElementById("turn-pill");
  const messagePill = document.getElementById("message-pill");
  const scorePill = document.getElementById("score-pill");
  const bestPill = document.getElementById("best-pill");
  const hitsValue = document.getElementById("hits-value");
  const shotsValue = document.getElementById("shots-value");
  const copyButton = document.getElementById("copy-link");
  const resetButton = document.getElementById("reset-game");

  const STORAGE_KEY = "conference-cup-toss-best";
  const TOTAL_SHOTS = 12;
  const DIE_SIZE = 34;
  const CUP_RADIUS = 27;
  const TABLE_RADIUS = 32;

  const state = {
    dpr: 1,
    width: 0,
    height: 0,
    table: null,
    cups: [],
    die: null,
    turn: 0,
    score: 0,
    best: Number(localStorage.getItem(STORAGE_KEY) || 0),
    shotsLeft: TOTAL_SHOTS,
    dragging: false,
    shotInMotion: false,
    dragStart: null,
    dragPoint: null,
    aimPoint: null,
    message: "Drag the die, aim, and release.",
    finishMessage: "",
    particles: [],
    scoreFlash: 0,
    lastScoreTurn: -1,
  };

  function clamp(value, min, max) {
    return Math.max(min, Math.min(max, value));
  }

  function rand(min, max) {
    return min + Math.random() * (max - min);
  }

  function setupCanvas() {
    const rect = canvas.getBoundingClientRect();
    state.dpr = Math.max(1, window.devicePixelRatio || 1);
    state.width = rect.width;
    state.height = rect.height;
    canvas.width = Math.round(state.width * state.dpr);
    canvas.height = Math.round(state.height * state.dpr);
    ctx.setTransform(state.dpr, 0, 0, state.dpr, 0, 0);
    buildLayout();
    updateHud();
  }

  function buildLayout() {
    const w = state.width;
    const h = state.height;
    const tableW = clamp(w * 0.84, 620, w - 48);
    const tableH = clamp(h * 0.62, 360, h - 44);
    const tableX = (w - tableW) / 2;
    const tableY = (h - tableH) / 2;

    state.table = {
      x: tableX,
      y: tableY,
      w: tableW,
      h: tableH,
      left: tableX,
      right: tableX + tableW,
      top: tableY,
      bottom: tableY + tableH,
      cx: tableX + tableW / 2,
      cy: tableY + tableH / 2,
    };

    state.cups = [
      {
        id: "left",
        x: tableX + 58,
        y: state.table.cy,
        r: CUP_RADIUS,
        points: 1,
      },
      {
        id: "right",
        x: tableX + tableW - 58,
        y: state.table.cy,
        r: CUP_RADIUS,
        points: 1,
      },
    ];

    if (!state.die) {
      resetTurn(false);
    } else if (!state.shotInMotion && !state.dragging) {
      resetDiePosition();
    }
  }

  function resetDiePosition() {
    const launchFromLeft = state.turn % 2 === 0;
    state.die = {
      x: launchFromLeft ? state.table.x + 94 : state.table.x + state.table.w - 94,
      y: state.table.cy,
      vx: 0,
      vy: 0,
      angle: rand(-0.35, 0.35),
      spin: rand(-5, 5),
      launchFromLeft,
      locked: false,
      captured: false,
    };
    state.dragStart = { x: state.die.x, y: state.die.y };
    state.dragPoint = null;
    state.aimPoint = null;
  }

  function resetTurn(keepScore = true) {
    if (!keepScore) {
      state.turn = 0;
      state.score = 0;
      state.shotsLeft = TOTAL_SHOTS;
      state.finishMessage = "";
      state.particles = [];
      state.scoreFlash = 0;
      state.lastScoreTurn = -1;
    }
    state.dragging = false;
    state.shotInMotion = false;
    state.message = "Drag the die, aim, and release.";
    resetDiePosition();
    updateHud();
  }

  function updateHud() {
    turnPill.textContent = `Turn ${Math.min(state.turn + 1, TOTAL_SHOTS)} of ${TOTAL_SHOTS}`;
    messagePill.textContent = state.finishMessage || state.message;
    scorePill.textContent = `Score: ${state.score}`;
    bestPill.textContent = `Best: ${state.best}`;
    hitsValue.textContent = state.score;
    shotsValue.textContent = state.shotsLeft;
  }

  function gameOver() {
    state.shotInMotion = false;
    state.dragging = false;
    const total = state.score;
    state.finishMessage = total === TOTAL_SHOTS
      ? "Perfect run. That table has seen things."
      : total >= 8
        ? "Strong showing. The room is impressed."
        : total >= 4
          ? "Not bad. A few more practice throws and you own the room."
          : "The conference table won this round. Reset for a rematch.";
    state.message = state.finishMessage;
    if (total > state.best) {
      state.best = total;
      localStorage.setItem(STORAGE_KEY, String(total));
    }
    updateHud();
  }

  function launchShot() {
    if (state.shotInMotion || state.shotsLeft <= 0 || !state.dragPoint) return;

    const dx = state.dragStart.x - state.dragPoint.x;
    const dy = state.dragStart.y - state.dragPoint.y;
    const power = clamp(Math.hypot(dx, dy), 0, 220);
    if (power < 12) {
      state.message = "Pull a little farther before releasing.";
      updateHud();
      return;
    }

    const velocityScale = 0.045;
    state.die.vx = dx * velocityScale;
    state.die.vy = dy * velocityScale;
    state.die.spin = rand(-10, 10) + state.die.vx * 0.2;
    state.shotInMotion = true;
    state.dragging = false;
    state.message = `Shot away from the ${state.die.launchFromLeft ? "left" : "right"} end.`;
    state.turn += 1;
    state.shotsLeft = TOTAL_SHOTS - state.turn;
    state.aimPoint = null;
    updateHud();
  }

  function pointerPos(event) {
    const rect = canvas.getBoundingClientRect();
    return {
      x: ((event.clientX - rect.left) / rect.width) * state.width,
      y: ((event.clientY - rect.top) / rect.height) * state.height,
    };
  }

  function nearDie(point) {
    const dx = point.x - state.die.x;
    const dy = point.y - state.die.y;
    return Math.hypot(dx, dy) <= DIE_SIZE * 1.2;
  }

  function onPointerDown(event) {
    if (state.shotsLeft <= 0 || state.shotInMotion) return;
    const point = pointerPos(event);
    if (!nearDie(point)) return;
    canvas.setPointerCapture?.(event.pointerId);
    state.dragging = true;
    state.dragStart = { x: state.die.x, y: state.die.y };
    state.dragPoint = point;
    state.aimPoint = point;
    state.message = "Pull back and release to toss.";
    updateHud();
  }

  function onPointerMove(event) {
    if (!state.dragging) return;
    const point = pointerPos(event);
    state.dragPoint = point;
    state.aimPoint = point;
  }

  function onPointerUp() {
    if (!state.dragging) return;
    state.dragging = false;
    launchShot();
  }

  function burst(x, y, color) {
    for (let i = 0; i < 16; i += 1) {
      state.particles.push({
        x,
        y,
        vx: rand(-2.2, 2.2),
        vy: rand(-2.4, 2.4),
        life: rand(0.5, 1.0),
        color,
      });
    }
  }

  function captureScore(cup) {
    state.score += cup.points;
    state.scoreFlash = 0.35;
    state.lastScoreTurn = state.turn;
    state.message = cup.id === "left"
      ? "Sink! Left cup lights up."
      : "Sink! Right cup lights up.";
    if (state.score > state.best) {
      state.best = state.score;
      localStorage.setItem(STORAGE_KEY, String(state.score));
    }
    burst(cup.x, cup.y, cup.id === "left" ? "#fb7185" : "#fca5a5");
    updateHud();
  }

  function endTurnCleanup() {
    state.shotInMotion = false;
    if (state.shotsLeft <= 0) {
      gameOver();
      return;
    }

    if (!state.finishMessage) {
      state.message = "Next toss is ready.";
    }
    resetDiePosition();
    updateHud();
  }

  function updatePhysics(dt) {
    if (state.scoreFlash > 0) {
      state.scoreFlash = Math.max(0, state.scoreFlash - dt);
    }

    for (const particle of state.particles) {
      particle.x += particle.vx * dt * 60;
      particle.y += particle.vy * dt * 60;
      particle.vy += 0.08 * dt * 60;
      particle.life -= dt;
    }
    state.particles = state.particles.filter((particle) => particle.life > 0);

    if (!state.shotInMotion) return;

    const die = state.die;
    die.x += die.vx * dt * 60;
    die.y += die.vy * dt * 60;
    die.angle += die.spin * dt;

    const drag = Math.pow(0.985, dt * 60);
    die.vx *= drag;
    die.vy *= drag;
    die.spin *= Math.pow(0.96, dt * 60);

    const left = state.table.left + DIE_SIZE / 2;
    const right = state.table.right - DIE_SIZE / 2;
    const top = state.table.top + DIE_SIZE / 2;
    const bottom = state.table.bottom - DIE_SIZE / 2;

    if (die.x < left) {
      die.x = left;
      die.vx *= -0.76;
      die.spin *= 0.9;
    }
    if (die.x > right) {
      die.x = right;
      die.vx *= -0.76;
      die.spin *= 0.9;
    }
    if (die.y < top) {
      die.y = top;
      die.vy *= -0.76;
      die.spin *= 0.9;
    }
    if (die.y > bottom) {
      die.y = bottom;
      die.vy *= -0.76;
      die.spin *= 0.9;
    }

    for (const cup of state.cups) {
      const dx = die.x - cup.x;
      const dy = die.y - cup.y;
      const distance = Math.hypot(dx, dy);
      const speed = Math.hypot(die.vx, die.vy);
      const insideCup = distance < cup.r - 8;

      if (!die.captured && insideCup) {
        die.captured = true;
        die.vx = 0;
        die.vy = 0;
        die.spin = 0;
        die.x = cup.x;
        die.y = cup.y;
        captureScore(cup);
        endTurnCleanup();
        return;
      }
    }

    const idle = Math.hypot(die.vx, die.vy);
    if (idle < 0.16 && Math.abs(die.spin) < 0.18) {
      die.vx = 0;
      die.vy = 0;
      die.spin = 0;
      endTurnCleanup();
    }
  }

  function drawTable() {
    const { x, y, w, h } = state.table;

    // Outer shadow
    roundRect(x - 16, y - 14, w + 32, h + 28, TABLE_RADIUS + 10);
    ctx.fillStyle = "rgba(0, 0, 0, 0.28)";
    ctx.fill();

    // Wood body
    const wood = ctx.createLinearGradient(x, y, x + w, y + h);
    wood.addColorStop(0, "#6c4329");
    wood.addColorStop(0.42, "#9a623c");
    wood.addColorStop(1, "#7a4d2e");
    roundRect(x, y, w, h, TABLE_RADIUS);
    ctx.fillStyle = wood;
    ctx.fill();

    // Wood grain
    ctx.save();
    ctx.clip();
    ctx.globalAlpha = 0.2;
    for (let i = 0; i < 14; i += 1) {
      const gy = y + 24 + i * (h - 48) / 13;
      ctx.beginPath();
      ctx.moveTo(x + 18, gy + Math.sin(i) * 2);
      ctx.bezierCurveTo(
        x + w * 0.25, gy - 8,
        x + w * 0.6, gy + 10,
        x + w - 18, gy - 2,
      );
      ctx.strokeStyle = i % 2 === 0 ? "#3f2518" : "#f6c28a";
      ctx.lineWidth = i % 2 === 0 ? 3 : 1.2;
      ctx.stroke();
    }
    ctx.restore();

    // Highlight strip
    const highlight = ctx.createLinearGradient(x, y, x, y + h);
    highlight.addColorStop(0, "rgba(255,255,255,0.14)");
    highlight.addColorStop(0.18, "rgba(255,255,255,0.03)");
    highlight.addColorStop(1, "rgba(0,0,0,0.12)");
    roundRect(x, y, w, h, TABLE_RADIUS);
    ctx.strokeStyle = highlight;
    ctx.lineWidth = 3;
    ctx.stroke();

    // Center seam and end caps
    ctx.beginPath();
    ctx.moveTo(state.table.cx, y + 12);
    ctx.lineTo(state.table.cx, y + h - 12);
    ctx.strokeStyle = "rgba(22, 35, 26, 0.26)";
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.fillStyle = "rgba(14, 22, 17, 0.18)";
    roundRect(x + 10, y + 10, 24, h - 20, 16);
    ctx.fill();
    roundRect(x + w - 34, y + 10, 24, h - 20, 16);
    ctx.fill();
  }

  function drawCup(cup) {
    ctx.save();
    ctx.shadowColor = "rgba(0, 0, 0, 0.35)";
    ctx.shadowBlur = 12;
    ctx.shadowOffsetY = 6;

    ctx.beginPath();
    ctx.arc(cup.x, cup.y, cup.r + 8, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(0, 0, 0, 0.12)";
    ctx.fill();

    ctx.shadowBlur = 0;
    ctx.shadowOffsetY = 0;
    ctx.beginPath();
    ctx.arc(cup.x, cup.y, cup.r, 0, Math.PI * 2);
    ctx.fillStyle = getCupFill(cup.x, cup.y, cup.id);
    ctx.fill();

    ctx.beginPath();
    ctx.arc(cup.x, cup.y, cup.r - 8, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(255,255,255,0.1)";
    ctx.fill();

    ctx.beginPath();
    ctx.arc(cup.x - 7, cup.y - 7, cup.r - 16, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(255,255,255,0.12)";
    ctx.fill();

    ctx.beginPath();
    ctx.arc(cup.x, cup.y, cup.r - 10, 0, Math.PI * 2);
    ctx.strokeStyle = "rgba(255,255,255,0.35)";
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.restore();
  }

  function getCupFill(x, y, id) {
    const base = ctx.createRadialGradient(x - 6, y - 8, 4, x, y, CUP_RADIUS + 12);
    base.addColorStop(0, "#ff7b7b");
    base.addColorStop(0.45, "#dc3f3f");
    base.addColorStop(1, "#8f2020");
    return base;
  }

  function drawDie() {
    const die = state.die;
    const x = die.x;
    const y = die.y;
    const size = DIE_SIZE;

    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(die.angle);

    ctx.shadowColor = "rgba(0, 0, 0, 0.33)";
    ctx.shadowBlur = 18;
    ctx.shadowOffsetY = 8;
    ctx.fillStyle = "rgba(0,0,0,0.18)";
    roundRect(-size / 2 + 3, -size / 2 + 5, size, size, 10);
    ctx.fill();

    ctx.shadowBlur = 0;
    ctx.shadowOffsetY = 0;
    const body = ctx.createLinearGradient(-size / 2, -size / 2, size / 2, size / 2);
    body.addColorStop(0, "#ffffff");
    body.addColorStop(1, "#e8e8dd");
    roundRect(-size / 2, -size / 2, size, size, 8);
    ctx.fillStyle = body;
    ctx.fill();

    ctx.strokeStyle = "rgba(88, 96, 110, 0.18)";
    ctx.lineWidth = 1.4;
    ctx.stroke();

    const pip = (px, py) => {
      ctx.beginPath();
      ctx.arc(px, py, 2.8, 0, Math.PI * 2);
      ctx.fillStyle = "#354155";
      ctx.fill();
    };

    pip(-8, -8);
    pip(8, 8);
    pip(-8, 8);
    pip(8, -8);
    pip(0, 0);

    ctx.restore();
  }

  function drawAimingGuide() {
    if (!state.dragging || !state.dragStart || !state.dragPoint) return;

    const dx = state.dragPoint.x - state.dragStart.x;
    const dy = state.dragPoint.y - state.dragStart.y;
    const start = state.dragStart;
    const guide = {
      x: clamp(start.x - dx * 0.65, state.table.left + 24, state.table.right - 24),
      y: clamp(start.y - dy * 0.65, state.table.top + 24, state.table.bottom - 24),
    };

    ctx.save();
    ctx.lineCap = "round";
    ctx.setLineDash([8, 10]);
    ctx.strokeStyle = "rgba(125, 211, 252, 0.85)";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(start.x, start.y);
    ctx.lineTo(guide.x, guide.y);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = "rgba(125, 211, 252, 0.14)";
    ctx.beginPath();
    ctx.arc(guide.x, guide.y, 10, 0, Math.PI * 2);
    ctx.fill();

    ctx.strokeStyle = "rgba(255,255,255,0.32)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(start.x, start.y);
    ctx.lineTo(state.dragPoint.x, state.dragPoint.y);
    ctx.stroke();

    ctx.restore();
  }

  function drawParticles() {
    for (const particle of state.particles) {
      ctx.save();
      ctx.globalAlpha = clamp(particle.life, 0, 1);
      ctx.fillStyle = particle.color;
      ctx.beginPath();
      ctx.arc(particle.x, particle.y, 2.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
  }

  function render() {
    ctx.clearRect(0, 0, state.width, state.height);

    const bg = ctx.createLinearGradient(0, 0, 0, state.height);
    bg.addColorStop(0, "#162238");
    bg.addColorStop(1, "#0b1220");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, state.width, state.height);

    // floor glow
    ctx.save();
    ctx.globalAlpha = 0.42 + state.scoreFlash;
    const glow = ctx.createRadialGradient(
      state.width / 2, state.height / 2, 20,
      state.width / 2, state.height / 2, state.width * 0.52,
    );
    glow.addColorStop(0, "rgba(125, 211, 252, 0.16)");
    glow.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = glow;
    ctx.fillRect(0, 0, state.width, state.height);
    ctx.restore();

    drawTable();

    for (const cup of state.cups) {
      drawCup(cup);
    }

    drawParticles();
    drawDie();
    drawAimingGuide();

    if (state.shotsLeft <= 0) {
      ctx.save();
      ctx.fillStyle = "rgba(9, 14, 24, 0.44)";
      ctx.fillRect(0, 0, state.width, state.height);
      ctx.fillStyle = "#f8fbff";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.font = "800 34px Inter, system-ui, sans-serif";
      ctx.fillText("Game over", state.width / 2, state.height / 2 - 18);
      ctx.font = "500 16px Inter, system-ui, sans-serif";
      ctx.fillStyle = "rgba(229, 238, 251, 0.88)";
      ctx.fillText(state.finishMessage || "Reset for another run.", state.width / 2, state.height / 2 + 18);
      ctx.restore();
    }
  }

  function roundRect(x, y, w, h, r) {
    const radius = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + radius, y);
    ctx.arcTo(x + w, y, x + w, y + h, radius);
    ctx.arcTo(x + w, y + h, x, y + h, radius);
    ctx.arcTo(x, y + h, x, y, radius);
    ctx.arcTo(x, y, x + w, y, radius);
    ctx.closePath();
  }

  function animate(now) {
    if (!animate.last) animate.last = now;
    const dt = Math.min(0.032, (now - animate.last) / 1000);
    animate.last = now;
    updatePhysics(dt);
    render();
    requestAnimationFrame(animate);
  }

  function copyLink() {
    const url = window.location.href.split("#")[0];
    navigator.clipboard?.writeText(url).then(
      () => {
        const original = copyButton.textContent;
        copyButton.textContent = "Link copied";
        setTimeout(() => {
          copyButton.textContent = original;
        }, 1200);
      },
      () => {
        copyButton.textContent = "Copy failed";
        setTimeout(() => {
          copyButton.textContent = "Copy share link";
        }, 1200);
      },
    );
  }

  function resetGame() {
    resetTurn(false);
    updateHud();
    render();
  }

  canvas.addEventListener("pointerdown", onPointerDown);
  canvas.addEventListener("pointermove", onPointerMove);
  canvas.addEventListener("pointerup", onPointerUp);
  canvas.addEventListener("pointercancel", onPointerUp);
  canvas.addEventListener("pointerleave", onPointerUp);
  resetButton.addEventListener("click", resetGame);
  copyButton.addEventListener("click", copyLink);
  window.addEventListener("resize", setupCanvas);

  setupCanvas();
  animate();
})();
