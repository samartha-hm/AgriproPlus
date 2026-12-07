/* Responsive Canvas Streaming Area Chart for Raspberry Pi 3B+ & Desktop */
window.AgriCharts = (() => {
  const series = { sub1: [], sub2: [], sub3: [] };
  const MAX_POINTS = 36;
  let paused = false;

  function setPaused(next) {
    paused = !!next;
    return paused;
  }

  function isPaused() {
    return paused;
  }

  function pushPoint(stations) {
    if (paused) return;
    for (const sid of ["sub1", "sub2", "sub3"]) {
      const val = stations?.[sid]?.sensors?.soil_moisture?.value;
      if (typeof val === "number") {
        series[sid].push(val);
        if (series[sid].length > MAX_POINTS) series[sid].shift();
      }
    }
  }

  function drawMoistureChart(canvas) {
    if (!canvas) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const width = canvas.clientWidth || 360;
    const height = parseInt(canvas.getAttribute("height") || "170", 10);
    if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
      canvas.style.height = `${height}px`;
    }

    const ctx = canvas.getContext("2d");
    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.clearRect(0, 0, width, height);

    const padLeft = 34;
    const padRight = 12;
    const padTop = 26;
    const padBottom = 14;
    const plotW = Math.max(60, width - padLeft - padRight);
    const plotH = Math.max(40, height - padTop - padBottom);

    // Grid lines + Y-axis labels
    ctx.font = '10px "JetBrains Mono", ui-monospace, monospace';
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (const pct of [0, 25, 50, 75, 100]) {
      const y = padTop + plotH - (pct / 100) * plotH;
      ctx.strokeStyle = pct === 50 ? "rgba(255,255,255,0.09)" : "rgba(255,255,255,0.05)";
      ctx.lineWidth = 1;
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(padLeft, y);
      ctx.lineTo(width - padRight, y);
      ctx.stroke();

      ctx.fillStyle = "#64748b";
      ctx.fillText(`${pct}%`, padLeft - 6, y);
    }

    const cfg = [
      { sid: "sub1", label: "Paddy", color: "#34d399", rgba: "rgba(52, 211, 153, 0.16)", dash: [] },
      { sid: "sub2", label: "Maize", color: "#fbbf24", rgba: "rgba(251, 191, 36, 0.12)", dash: [6, 3] },
      { sid: "sub3", label: "Tomato", color: "#fb7185", rgba: "rgba(251, 113, 133, 0.12)", dash: [10, 3, 2, 3] },
    ];

    // Top pill legend
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.font = '600 11px "Plus Jakarta Sans", system-ui, sans-serif';
    let lx = padLeft;
    for (const c of cfg) {
      const latest = series[c.sid].at(-1);
      const text = `${c.label} ${latest != null ? `${latest.toFixed(0)}%` : "--"}`;
      ctx.fillStyle = c.color;
      ctx.fillRect(lx, 8, 9, 3);
      ctx.fillStyle = "#cbd5e1";
      ctx.fillText(text, lx + 13, 10);
      lx += Math.min(115, ctx.measureText(text).width + 26);
    }

    // Series curves + gradient fills
    for (const c of cfg) {
      const pts = series[c.sid];
      if (pts.length < 2) continue;

      const coords = pts.map((v, i) => ({
        x: padLeft + (i / Math.max(1, MAX_POINTS - 1)) * plotW,
        y: padTop + plotH - (Math.max(0, Math.min(100, v)) / 100) * plotH,
      }));

      // Soft gradient area under curve
      const grad = ctx.createLinearGradient(0, padTop, 0, padTop + plotH);
      grad.addColorStop(0, c.rgba);
      grad.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(coords[0].x, padTop + plotH);
      coords.forEach((p, idx) => {
        if (idx === 0) ctx.lineTo(p.x, p.y);
        else {
          const prev = coords[idx - 1];
          const midX = (prev.x + p.x) / 2;
          ctx.quadraticCurveTo(prev.x, prev.y, midX, (prev.y + p.y) / 2);
          if (idx === coords.length - 1) ctx.lineTo(p.x, p.y);
        }
      });
      ctx.lineTo(coords.at(-1).x, padTop + plotH);
      ctx.closePath();
      ctx.fill();

      // Curve stroke with series-specific dash pattern
      ctx.strokeStyle = c.color;
      ctx.lineWidth = 2.2;
      ctx.setLineDash(c.dash);
      ctx.beginPath();
      coords.forEach((p, idx) => {
        if (idx === 0) ctx.moveTo(p.x, p.y);
        else {
          const prev = coords[idx - 1];
          const midX = (prev.x + p.x) / 2;
          ctx.quadraticCurveTo(prev.x, prev.y, midX, (prev.y + p.y) / 2);
          if (idx === coords.length - 1) ctx.lineTo(p.x, p.y);
        }
      });
      ctx.stroke();

      // Latest sample point marker
      const last = coords.at(-1);
      ctx.setLineDash([]);
      ctx.fillStyle = "#070b0f";
      ctx.strokeStyle = c.color;
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(last.x, last.y, 3.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    ctx.restore();
  }

  return { pushPoint, drawMoistureChart, setPaused, isPaused };
})();
