(() => {
  const banner = document.querySelector(".banner");
  if (sessionStorage.getItem("fj-billiard-break") !== "1") return;
  sessionStorage.removeItem("fj-billiard-break");
  if (!banner || matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  const canvas = document.createElement("canvas");
  canvas.className = "banner-break-canvas";
  banner.appendChild(canvas);

  const W = banner.clientWidth, H = banner.clientHeight, d = devicePixelRatio || 1;
  canvas.width = W * d;
  canvas.height = H * d;
  const g = canvas.getContext("2d");
  if (!g) {
    canvas.remove();
    return;
  }
  g.scale(d, d);

  const R = Math.max(12, Math.min(W, H) * 0.045);
  const colors = ["#f2b705", "#1f4fbf", "#d7262b", "#5b2a86", "#f26b1d", "#11804a", "#7d1f2a", "#111"];
  const balls = [];
  let number = 1;
  for (let column = 0; column < 5; column++) {
    for (let row = 0; row <= column; row++) {
      balls.push({
        x: W * 0.62 + column * R * 1.75,
        y: H / 2 + (row - column / 2) * R * 2.02,
        vx: 0,
        vy: 0,
        number,
        color: colors[(number++ - 1) % colors.length]
      });
    }
  }
  const cueBall = { x: -R, y: H / 2, vx: W * 1.9, vy: 0, color: "#f4f1e8" };
  balls.push(cueBall);

  let broken = false, breakTime = 0;
  const startedAt = performance.now();
  let previousFrame = startedAt;

  function drawBall(ball) {
    g.save();
    g.translate(ball.x, ball.y);
    g.shadowColor = "rgba(0,0,0,.5)";
    g.shadowBlur = R * 0.6;
    g.shadowOffsetY = R * 0.3;
    g.beginPath();
    g.arc(0, 0, R, 0, Math.PI * 2);
    g.fillStyle = ball.number > 8 ? "#f4f1e8" : ball.color;
    g.fill();
    g.shadowColor = "transparent";
    g.clip();
    if (ball.number > 8) {
      g.fillStyle = ball.color;
      g.fillRect(-R, -R * 0.58, R * 2, R * 1.16);
    }
    if (ball.number) {
      g.fillStyle = "#fff";
      g.beginPath();
      g.arc(0, 0, R * 0.42, 0, Math.PI * 2);
      g.fill();
      g.fillStyle = "#111";
      g.font = `700 ${R * 0.48}px sans-serif`;
      g.textAlign = "center";
      g.textBaseline = "middle";
      g.fillText(ball.number, 0, 1);
    }
    const highlight = g.createRadialGradient(-R * 0.35, -R * 0.4, 0, 0, 0, R);
    highlight.addColorStop(0, "rgba(255,255,255,.55)");
    highlight.addColorStop(0.35, "rgba(255,255,255,0)");
    highlight.addColorStop(1, "rgba(0,0,0,.45)");
    g.fillStyle = highlight;
    g.fillRect(-R, -R, R * 2, R * 2);
    g.restore();
  }

  function moveBalls(dt) {
    for (const ball of balls) {
      ball.x += ball.vx * dt;
      ball.y += ball.vy * dt;
      if (!broken) continue;
      const friction = Math.pow(0.35, dt);
      ball.vx *= friction;
      ball.vy *= friction;
      if (ball.x < R || ball.x > W - R) {
        ball.x = Math.max(R, Math.min(W - R, ball.x));
        ball.vx *= -0.85;
      }
      if (ball.y < R || ball.y > H - R) {
        ball.y = Math.max(R, Math.min(H - R, ball.y));
        ball.vy *= -0.85;
      }
    }
    if (!broken) return;

    for (let i = 0; i < balls.length; i++) {
      for (let j = i + 1; j < balls.length; j++) {
        const a = balls[i], b = balls[j];
        const dx = b.x - a.x, dy = b.y - a.y, distance = Math.hypot(dx, dy);
        if (!distance || distance >= R * 2) continue;
        const nx = dx / distance, ny = dy / distance;
        const overlap = (R * 2 - distance) / 2;
        a.x -= nx * overlap;
        a.y -= ny * overlap;
        b.x += nx * overlap;
        b.y += ny * overlap;
        const impulse = (a.vx - b.vx) * nx + (a.vy - b.vy) * ny;
        if (impulse > 0) {
          a.vx -= impulse * nx;
          a.vy -= impulse * ny;
          b.vx += impulse * nx;
          b.vy += impulse * ny;
        }
      }
    }
  }

  function frame(time) {
    const dt = Math.min((time - previousFrame) / 1000, 0.033);
    previousFrame = time;
    for (let step = 0; step < 4; step++) moveBalls(dt / 4);

    if (!broken && cueBall.x >= balls[0].x - R * 2) {
      broken = true;
      breakTime = time;
      const origin = { x: balls[0].x - R, y: H / 2 };
      for (const ball of balls) {
        const angle = Math.atan2(ball.y - origin.y, ball.x - origin.x) + (Math.random() - 0.5) * 1.4;
        const speed = Math.max(W, H) * (0.6 + Math.random() * 0.9);
        ball.vx = Math.cos(angle) * speed;
        ball.vy = Math.sin(angle) * speed;
      }
      cueBall.vx = -W * 0.5;
    }

    const elapsed = broken ? (time - breakTime) / 1000 : 0;
    g.clearRect(0, 0, W, H);
    const clothOpacity = broken ? Math.max(0, 1 - elapsed / 0.9) : Math.min(1, (time - startedAt) / 200);
    g.fillStyle = `rgba(10,45,30,${clothOpacity})`;
    g.fillRect(0, 0, W, H);
    g.globalAlpha = Math.max(0, Math.min(1, (1.8 - elapsed) / 0.5));
    balls.forEach(drawBall);
    g.globalAlpha = 1;

    if (elapsed < 1.8) requestAnimationFrame(frame);
    else canvas.remove();
  }

  requestAnimationFrame(frame);
})();
