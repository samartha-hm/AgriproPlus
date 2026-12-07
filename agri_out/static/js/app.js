(() => {
  let currentState = null;
  let confirmCallback = null;
  let autoScanTimer = null;

  const $ = (id) => document.getElementById(id);

  function showToast(message, type = "info", durationMs = 2400) {
    const stack = $("toast-stack");
    if (!stack) return;
    while (stack.children.length >= 2) {
      stack.removeChild(stack.firstElementChild);
    }
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.innerHTML = `<span>${message}</span><button class="btn btn-sm btn-ghost" style="min-height:24px;padding:2px 7px;" aria-label="Dismiss notification">×</button>`;
    const close = () => {
      if (el.parentNode) el.parentNode.removeChild(el);
    };
    el.querySelector("button").onclick = close;
    stack.appendChild(el);
    setTimeout(close, durationMs);
  }

  async function api(path, opts = {}) {
    const res = await fetch(path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.detail || `Request failed (${res.status})`);
    }
    return data;
  }

  function showConfirm(title, msg, onOk) {
    $("confirm-title").textContent = title;
    $("confirm-msg").textContent = msg;
    confirmCallback = onOk;
    $("confirm-modal").classList.remove("hidden");
    $("confirm-ok").focus();
  }

  function closeConfirm() {
    confirmCallback = null;
    $("confirm-modal").classList.add("hidden");
  }

  $("confirm-cancel").onclick = closeConfirm;
  $("confirm-ok").onclick = async () => {
    const cb = confirmCallback;
    closeConfirm();
    if (cb) await cb();
  };
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("confirm-modal").classList.contains("hidden")) {
      closeConfirm();
    }
  });

  function switchTab(tabName) {
    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabName}`));
    const area = document.querySelector(".content-area");
    if (area) area.scrollTop = 0;
    if (tabName === "vision") { loadVisionHistory(); refreshCamPreview(); }
    if (tabName === "voice") loadGsmStatus();
    if (tabName === "control") loadActuatorLog();
    if (tabName === "sim") loadMarket();
    if (tabName === "overview") window.AgriCharts.drawMoistureChart($("moisture-chart"));
  }

  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  const SENSOR_LABELS = {
    soil_moisture: "Moisture",
    water_level: "Water Lvl",
    ph: "Soil pH",
    nitrogen: "Nitrogen",
    phosphorus: "Phosphorus",
    potassium: "Potassium",
    air_temp: "Air Temp",
    humidity: "Humidity",
  };

  function moistureColor(sid, val) {
    if (val == null) return "#64748b";
    if (sid === "sub1") return val < 55 ? "#fbbf24" : val > 90 ? "#38bdf8" : "#34d399";
    return val < 40 ? "#fbbf24" : val > 85 ? "#38bdf8" : sid === "sub2" ? "#fbbf24" : "#fb7185";
  }

  function renderState(state) {
    currentState = state;
    if (!state) return;

    // System health line
    const sys = state.system || {};
    const mem = sys.mem_used_pct != null ? ` · RAM ${sys.mem_used_pct}%` : "";
    const temp = sys.cpu_temp_c != null ? ` · CPU ${sys.cpu_temp_c}°C` : "";
    $("sys-health-line").textContent = `${sys.host_board || "Main Station"} · HAL: ${state.hal?.backend || "sim"}${mem}${temp}`;

    // Mode & E-STOP
    const isAuto = state.operating_mode === "auto";
    $("mode-label").textContent = state.operating_mode.toUpperCase();
    $("btn-mode-toggle").classList.toggle("auto", isAuto);

    const estopBtn = $("btn-estop");
    estopBtn.classList.toggle("active", !!state.emergency_stop);
    estopBtn.querySelector("span").textContent = state.emergency_stop ? "RESET E-STOP" : "E-STOP";

    const banner = $("safety-banner");
    if (state.emergency_stop) {
      banner.classList.remove("hidden");
      banner.textContent = "EMERGENCY STOP ACTIVE — All pumps stopped and automatic control locked.";
    } else if (state.safe_state?.active) {
      banner.classList.remove("hidden");
      banner.textContent = `SAFE STATE: ${state.safe_state.reason} — Auto irrigation disabled until nodes reconnect.`;
    } else {
      banner.classList.add("hidden");
    }

    // Node pills (compact badge text keeps 1024px topbar single-row)
    const stations = state.stations || {};
    for (const sid of ["sub1", "sub2", "sub3"]) {
      const n = stations[sid];
      const pill = $(`pill-${sid}`);
      if (!n || !pill) continue;
      pill.className = `pill ${n.link_status || "offline"}`;
      pill.title = `${n.name} (${n.crop}): ${n.link_status || "offline"}`;
      pill.innerHTML = `<span class="status-dot"></span>${sid.toUpperCase()} · ${n.crop}`;
    }

    // Environment strip & LAN Beacon footer
    const s2 = stations.sub2?.sensors || {};
    const env = state.environment || {};
    const net = state.network || {};
    const lanStr = net.lan_ip ? `${net.lan_ip}:${net.http_port || 8000}` : "127.0.0.1:8000";
    $("env-temp").textContent = `${s2.air_temp?.value ?? "--"} °C`;
    $("env-hum").textContent = `${s2.humidity?.value ?? "--"} %`;
    $("env-flow").textContent = `${env.common_canal_flow_lpm ?? 0} L/m`;
    $("env-recycled").textContent = `${env.total_recycled_liters ?? 0} L`;
    $("env-rain").textContent = env.rain_detected ? `Rain (${env.rain_intensity}%)` : "Clear";
    const solarV = env.solar_voltage != null ? Number(env.solar_voltage).toFixed(1) : "13.4";
    const battPct = env.battery_pct != null ? Math.round(env.battery_pct) : 86;
    $("env-solar").textContent = `${solarV}V · ${battPct}%`;
    $("env-lan").textContent = lanStr;
    if ($("rail-lan-url")) $("rail-lan-url").textContent = lanStr;

    // Bento Station Cards
    const grid = $("station-grid");
    grid.innerHTML = ["sub1", "sub2", "sub3"].map((sid) => {
      const n = stations[sid];
      if (!n) return "";
      const sm = n.sensors?.soil_moisture;
      const smVal = typeof sm?.value === "number" ? sm.value : null;
      const smPct = smVal != null ? Math.max(0, Math.min(100, smVal)) : 0;
      const barColor = moistureColor(sid, smVal);

      const tiles = Object.entries(n.sensors || {})
        .filter(([k]) => k !== "soil_moisture")
        .map(([k, s]) => {
          const badge = s.simulated
            ? `<span class="badge sim">SIM</span>`
            : `<span class="badge live">LIVE</span>`;
          return `
            <div class="sensor-tile">
              <div class="sensor-top">
                <span>${SENSOR_LABELS[k] || k.replace("_", " ")}</span>
                ${badge}
              </div>
              <div class="sensor-val mono">${s.value} <small style="color:var(--muted);font-weight:500;">${s.unit || ""}</small></div>
            </div>`;
        }).join("");

      const linkBadge = n.link_status === "online" ? "live" : n.link_status === "stale" ? "warn" : "crit";
      return `
        <article class="card station-card ${sid}">
          <div class="card-head">
            <div>
              <h3>${n.name} · ${n.crop}</h3>
              <div class="muted">${n.controller} · ${n.ip || "Waiting LAN IP"}</div>
            </div>
            <span class="badge ${linkBadge}">${n.link_status}</span>
          </div>
          <div class="hero-metric">
            <div>
              <span class="muted" style="text-transform:uppercase;letter-spacing:.05em;font-weight:700;">Soil Moisture</span>
              <div class="hero-val mono" style="color:${barColor};">${smVal != null ? smVal.toFixed(1) : "--"}<small style="font-size:14px;color:var(--muted);">%</small></div>
            </div>
            <span class="badge ${sm?.simulated ? "sim" : "live"}">${sm?.simulated ? "SIM" : "PROBE LIVE"}</span>
          </div>
          <div class="hero-track"><div class="hero-fill" style="width:${smPct}%;background:${barColor};"></div></div>
          <div class="sensor-list">${tiles}</div>
        </article>`;
    }).join("");

    // Streaming Area Chart
    window.AgriCharts.pushPoint(stations);
    window.AgriCharts.drawMoistureChart($("moisture-chart"));

    // Alerts
    const alerts = state.alerts || [];
    $("alert-list").innerHTML = alerts.length
      ? alerts.map((a) => `
        <div class="alert-item ${a.severity} ${a.acknowledged ? "ack" : ""}">
          <div>
            <strong>[${a.code}]</strong> ${a.message}
          </div>
          ${a.acknowledged ? "" : `<button class="btn btn-sm btn-ghost" onclick="window.__ackAlert(${a.id})">Ack</button>`}
        </div>`).join("")
      : `<div class="empty-state">All clear — no active farm warnings or communication timeouts.</div>`;

    // 9 Tanks Matrix + Summary
    const tanks = state.tanks || [];
    const faultCount = tanks.filter((t) => t.state === "fault" || t.state === "empty").length;
    if ($("tanks-summary")) {
      $("tanks-summary").innerHTML = `
        <span class="badge ${faultCount ? "crit" : "live"}">${faultCount ? `${faultCount} Attention` : "All Nominal"}</span>
        <span class="badge sim">Simulated Array</span>`;
    }
    $("tanks-row").innerHTML = tanks.map((t) => {
      const stateCls = t.state === "normal" ? "live" : t.state === "low" ? "warn" : "crit";
      const cardAlert = (t.state === "empty" || t.state === "fault") ? "crit" : "";
      return `
        <div class="tank-card ${cardAlert}">
          <div class="tank-name">T${t.id} · ${t.name.replace(" Tank", "")}</div>
          <div class="tank-gauge">
            <div class="tank-fill" style="height:${t.level_pct}%; background:${t.color};"></div>
          </div>
          <div class="tank-pct mono">${t.level_pct}%</div>
          <span class="badge ${stateCls}">${t.state}</span>
          ${t.safety_sim ? `<span class="badge sim">LED SIM</span>` : `<span class="muted">${t.category}</span>`}
        </div>`;
    }).join("");

    // SVG Schematic & Controls
    const s1 = stations.sub1?.sensors || {};
    const s3 = stations.sub3?.sensors || {};
    $("svg-s1-moist").textContent = `${s1.soil_moisture?.value ?? "--"}%`;
    $("svg-s1-wl").textContent = `Water: ${s1.water_level?.value ?? "--"} cm`;
    $("svg-s1-ph").textContent = `pH: ${s1.ph?.value ?? "--"} (${stations.sub1?.ph_classification || "neutral"})`;
    $("svg-s2-moist").textContent = `${s2.soil_moisture?.value ?? "--"}%`;
    $("svg-s2-dht").textContent = `${s2.air_temp?.value ?? "--"} °C · ${s2.humidity?.value ?? "--"}% RH`;
    $("svg-s3-moist").textContent = `${s3.soil_moisture?.value ?? "--"}%`;
    $("svg-s3-cam").textContent = stations.sub3?.camera_ready ? "CAM: Streaming" : "CAM: Standby/Demo";

    const sv1 = state.servos?.servo_1 || { state: "closed", angle: 0 };
    const sv2 = state.servos?.servo_2 || { state: "closed", angle: 0 };
    $("svg-s1-gate-txt").textContent = `S1: ${sv1.state.toUpperCase()}`;
    $("svg-s1-gate-box").setAttribute("fill", sv1.state === "open" ? "#10b981" : "#ea580c");
    $("svg-s2-gate-txt").textContent = `S2: ${sv2.state.toUpperCase()}`;
    $("svg-s2-gate-box").setAttribute("fill", sv2.state === "open" ? "#10b981" : "#ea580c");
    $("svg-common-canal").textContent = `COMMON DRAINAGE CANAL · Flow: ${env.common_canal_flow_lpm ?? 0} L/min → Recycle Pump: ${state.pumps?.recycle_pump ? "ON" : "OFF"}`;

    $("ctrl-s1-status").textContent = `State: ${sv1.state.toUpperCase()} (${sv1.angle}°)`;
    $("ctrl-s2-status").textContent = `State: ${sv2.state.toUpperCase()} (${sv2.angle}°)`;

    const irrOn = !!state.pumps?.irrigation_pump;
    const recOn = !!state.pumps?.recycle_pump;
    $("ctrl-irr-status").textContent = irrOn ? "RUNNING · Pumping Tank 1" : "OFF · Dry-run protected";
    $("btn-irr-pump").textContent = irrOn ? "Turn OFF" : "Turn ON";
    $("btn-irr-pump").classList.toggle("on", irrOn);

    $("ctrl-rec-status").textContent = recOn ? "RUNNING · Filling Tank 2" : "OFF";
    $("btn-rec-pump").textContent = recOn ? "Turn OFF" : "Turn ON";
    $("btn-rec-pump").classList.toggle("on", recOn);

    // LED Water-Flow Simulator visualization
    const flowDemo = !!state.flow_demo_active;
    const fc = state.flow_leds || state.hal?.flow_leds?.channels || {};
    const step = state.hal?.flow_leds?.active_step ?? 0;
    $("svg-flow-c1").classList.toggle("active", !!fc.canal_1);
    $("svg-flow-c2").classList.toggle("active", !!fc.canal_2);
    $("svg-flow-common").classList.toggle("active", !!fc.common_canal);
    for (let i = 0; i < 3; i++) {
      $(`svg-led-c1-${i}`).classList.toggle("lit", !!fc.canal_1 && (step % 3) === i);
      $(`svg-led-c2-${i}`).classList.toggle("lit", !!fc.canal_2 && (step % 3) === i);
      $(`svg-led-cm-${i}`).classList.toggle("lit", !!fc.common_canal && (step % 3) === i);
    }
    const activeLabels = Object.entries(fc).filter(([, v]) => v).map(([k]) => k.replace("_", " ").toUpperCase());
    $("ctrl-flow-led-status").textContent = activeLabels.length
      ? `Chasing LEDs: ${activeLabels.join(", ")}${flowDemo ? " (Dry Demo)" : ""}`
      : "Idle · Runs chasers & WS2812B strips with zero water";
    $("btn-flow-demo").textContent = flowDemo ? "Stop Dry Demo" : "Start Dry Demo";
    $("btn-flow-demo").classList.toggle("on", flowDemo);

    // Virtual WS2812B / Extended Strip Pixel Visualizer
    const stripInfo = state.hal?.flow_leds || {};
    const pixels = stripInfo.pixels || [];
    const totalLeds = stripInfo.total_leds || pixels.length || 60;
    const ledSelect = $("led-count-select");
    if (ledSelect && document.activeElement !== ledSelect && ["30", "60", "120", "150"].includes(String(totalLeds))) {
      ledSelect.value = String(totalLeds);
    }
    const stripMeta = $("led-strip-meta");
    if (stripMeta) {
      const drvText = stripInfo.ws2812_enabled ? "WS2812B SPI Active" : "SPI Standby / Browser Sim";
      stripMeta.textContent = `${totalLeds} LEDs configured · ${drvText} · Chaser GPIO active`;
    }
    const dotsEl = $("led-strip-dots");
    if (dotsEl && pixels.length) {
      const displayCount = Math.min(pixels.length, 60);
      const stride = pixels.length / displayCount;
      let html = "";
      for (let i = 0; i < displayCount; i++) {
        const col = pixels[Math.floor(i * stride)] || "#0f172a";
        const lit = col !== "#000000" && col !== "#000c20" && col !== "#00101c" && col !== "#00120c";
        const glow = lit ? `box-shadow:0 0 7px ${col};` : "";
        html += `<span class="led-pixel" style="background:${col};${glow}"></span>`;
      }
      dotsEl.innerHTML = html;
    }
  }

  window.__ackAlert = async (id) => {
    await api("/api/alerts/ack", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ alert_id: id }),
    });
    showToast("Alert acknowledged.");
    await refreshState();
  };

  $("btn-ack-all").onclick = async () => {
    await api("/api/alerts/ack", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ alert_id: null }),
    });
    showToast("All alerts acknowledged.");
    await refreshState();
  };

  if ($("btn-chart-pause")) {
    $("btn-chart-pause").onclick = () => {
      const next = !window.AgriCharts.isPaused();
      window.AgriCharts.setPaused(next);
      $("btn-chart-pause").textContent = next ? "Resume Stream" : "Pause Stream";
      showToast(next ? "Chart stream paused." : "Chart stream resumed.");
    };
  }

  $("btn-mode-toggle").onclick = async () => {
    const next = currentState?.operating_mode === "auto" ? "manual" : "auto";
    await api("/api/control/mode", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: next }),
    });
    showToast(`Operating mode switched to ${next.toUpperCase()}.`);
    await refreshState();
  };

  $("btn-estop").onclick = async () => {
    const next = !currentState?.emergency_stop;
    await api("/api/control/estop", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ active: next }),
    });
    showToast(next ? "Emergency Stop engaged!" : "Emergency Stop cleared.", next ? "error" : "info");
    await refreshState();
  };

  // Servo controls (buttons + clickable/keyboard SVG gates)
  async function setServo(servoId, action) {
    try {
      await api("/api/control/servo", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ servo_id: servoId, action }),
      });
      showToast(`${servoId.toUpperCase()} set to ${action.toUpperCase()}.`);
      await refreshState();
      await loadActuatorLog();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  document.querySelectorAll("[data-servo]").forEach((btn) => {
    btn.onclick = () => setServo(btn.dataset.servo, btn.dataset.action);
  });
  function bindSvgGate(elId, servoId) {
    const el = $(elId);
    if (!el) return;
    const toggle = () => {
      const next = currentState?.servos?.[servoId]?.state === "open" ? "close" : "open";
      setServo(servoId, next);
    };
    el.onclick = toggle;
    el.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggle();
      }
    };
  }
  bindSvgGate("svg-gate-1", "servo_1");
  bindSvgGate("svg-gate-2", "servo_2");

  // Pump controls with safety confirmation
  async function togglePump(pumpId, label) {
    const currentlyOn = !!currentState?.pumps?.[pumpId];
    const targetOn = !currentlyOn;
    const run = async () => {
      try {
        await api("/api/control/pump", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pump_id: pumpId, on: targetOn }),
        });
        showToast(`${label} turned ${targetOn ? "ON" : "OFF"}.`);
        await refreshState();
        await loadActuatorLog();
      } catch (err) {
        showToast(err.message, "error");
      }
    };
    if (targetOn) {
      showConfirm(`Start ${label}?`, `Confirm turning ON ${label} on the physical field model.`, run);
    } else {
      await run();
    }
  }
  $("btn-irr-pump").onclick = () => togglePump("irrigation_pump", "Main Irrigation Pump");
  $("btn-rec-pump").onclick = () => togglePump("recycle_pump", "Recycle Pump");

  $("btn-flow-demo").onclick = async () => {
    try {
      const next = !currentState?.flow_demo_active;
      await api("/api/control/flow_demo", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ active: next }),
      });
      showToast(next ? "Dry LED Flow Demo started." : "Dry LED Flow Demo stopped.");
      await refreshState();
      await loadActuatorLog();
    } catch (err) {
      showToast(err.message, "error");
    }
  };

  if ($("led-count-select")) {
    $("led-count-select").onchange = async (e) => {
      const count = parseInt(e.target.value, 10) || 60;
      await api("/api/control/flow_leds/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ total_leds: count }),
      });
      showToast(`Flow strip resized to ${count} LEDs.`);
      await refreshState();
    };
  }

  async function loadActuatorLog() {
    const data = await api("/api/actuators/log?limit=15");
    $("actuator-log").innerHTML = (data.records || []).map((r) => `
      <div class="alert-item info">
        <span><strong>${r.target}</strong> → ${r.action} <span class="muted">(${r.actor})</span></span>
        <span class="muted mono">${r.detail || ""}</span>
      </div>`).join("") || `<div class="empty-state">No actuator actions recorded yet.</div>`;
  }

  // AI Vision
  function renderVisionResult(obs) {
    const confPct = Math.round((obs.confidence || 0) * 100);
    const score = obs.health_score ?? obs.details?.health_score;
    const scoreCls = score >= 80 ? "live" : score >= 55 ? "warn" : "crit";
    const scoreBadge = score != null ? `<span class="badge ${scoreCls}">Health ${score}/100</span>` : "";
    const advisory = obs.advisory || obs.details?.advisory || "";
    const d = obs.details || {};
    $("vision-result").innerHTML = `
      <img src="${obs.annotated_url || obs.annotated_path}" alt="Annotated Crop Analysis" />
      <div class="btn-group" style="margin-bottom:6px;">
        <span class="badge ${obs.severity === "normal" ? "live" : "warn"}">${obs.category} (${confPct}%)</span>
        ${scoreBadge}
        <span class="badge sim">${d.engine || "opencv_botanical_v2"}</span>
      </div>
      <p style="margin:6px 0;font-weight:700;">${obs.observation}</p>
      <div class="vision-metrics-grid">
        <div class="sensor-tile"><div class="sensor-top"><span>Green</span></div><div class="sensor-val mono" style="color:var(--green);">${d.green_pct ?? "--"}%</div></div>
        <div class="sensor-tile"><div class="sensor-top"><span>Yellow</span></div><div class="sensor-val mono" style="color:var(--amber);">${d.yellow_pct ?? "--"}%</div></div>
        <div class="sensor-tile"><div class="sensor-top"><span>Brown</span></div><div class="sensor-val mono" style="color:var(--orange);">${d.brown_pct ?? "--"}%</div></div>
        <div class="sensor-tile"><div class="sensor-top"><span>Mildew</span></div><div class="sensor-val mono" style="color:var(--cyan);">${d.mildew_pct ?? "--"}%</div></div>
      </div>
      ${advisory ? `<div class="advisory-box"><strong>Advisory:</strong> ${advisory}</div>` : ""}
      <p class="muted" style="margin-top:8px;">${d.disclaimer || ""}</p>`;
    loadVisionHistory();
  }

  function refreshCamPreview() {
    const img = $("cam-live-img");
    if (img) img.src = `/captures/latest_sub3.jpg?t=${Date.now()}`;
  }
  if ($("btn-cam-refresh")) {
    $("btn-cam-refresh").onclick = () => {
      refreshCamPreview();
      showToast("Requested latest Sub 3 frame.");
    };
  }
  if ($("vision-auto-chk")) {
    $("vision-auto-chk").onchange = (e) => {
      if (autoScanTimer) {
        clearInterval(autoScanTimer);
        autoScanTimer = null;
      }
      if (e.target.checked) {
        autoScanTimer = setInterval(() => {
          refreshCamPreview();
          const fd = new FormData();
          fd.append("station_id", "sub3");
          fd.append("crop", "Tomato");
          runVisionAnalyze(fd);
        }, 10000);
        showToast("Auto-Scan (10s) enabled.");
      } else {
        showToast("Auto-Scan disabled.");
      }
    };
  }

  async function runVisionAnalyze(formData) {
    try {
      const res = await fetch("/api/vision/analyze", { method: "POST", body: formData });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Analysis failed");
      renderVisionResult(data);
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  $("btn-capture-analyze").onclick = () => {
    const fd = new FormData();
    fd.append("station_id", "sub3");
    fd.append("crop", "Tomato");
    runVisionAnalyze(fd);
  };
  $("vision-file-input").onchange = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("station_id", "sub3");
    fd.append("crop", "Tomato");
    fd.append("file", file);
    runVisionAnalyze(fd);
  };
  document.querySelectorAll("[data-demo]").forEach((btn) => {
    btn.onclick = () => {
      const fd = new FormData();
      fd.append("station_id", "sub3");
      fd.append("crop", "Tomato");
      fd.append("demo_scenario", btn.dataset.demo);
      runVisionAnalyze(fd);
    };
  });

  async function loadVisionHistory() {
    const data = await api("/api/vision/observations?limit=8");
    $("vision-gallery").innerHTML = (data.observations || []).map((o) => `
      <div class="vision-thumb">
        <img src="${o.annotated_path}" alt="${o.category}" loading="lazy" />
        <div style="margin-top:4px;"><strong>${o.category}</strong> (${Math.round(o.confidence * 100)}%)</div>
        <div class="muted">${o.crop}</div>
      </div>`).join("") || `<div class="empty-state">No captured images yet.</div>`;
  }

  // Voice & ISD1820
  async function askVoice(query) {
    if (!query.trim()) return;
    const lang = $("voice-lang").value;
    const data = await api("/api/voice/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, lang, speak: true }),
    });
    $("voice-reply").textContent = data.reply;
    if ("speechSynthesis" in window && !data.spoken_locally) {
      const utter = new SpeechSynthesisUtterance(data.reply);
      utter.lang = lang === "hi" ? "hi-IN" : lang === "kn" ? "kn-IN" : "en-IN";
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(utter);
    }
  }

  $("btn-voice-ask").onclick = () => askVoice($("voice-query-input").value);
  $("voice-query-input").onkeydown = (e) => {
    if (e.key === "Enter") askVoice($("voice-query-input").value);
  };
  document.querySelectorAll(".voice-chip").forEach((btn) => {
    btn.onclick = () => {
      $("voice-query-input").value = btn.textContent;
      askVoice(btn.textContent);
    };
  });

  $("btn-voice-mic").onclick = () => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) {
      showToast("Speech recognition unavailable in this browser — type or tap a quick command.", "warn");
      return;
    }
    const rec = new SR();
    const lang = $("voice-lang").value;
    rec.lang = lang === "hi" ? "hi-IN" : lang === "kn" ? "kn-IN" : "en-IN";
    rec.onresult = (ev) => {
      const transcript = ev.results[0][0].transcript;
      $("voice-query-input").value = transcript;
      askVoice(transcript);
    };
    rec.start();
  };

  $("btn-isd-play").onclick = async () => {
    await api("/api/voice/isd1820/play", { method: "POST" });
    $("isd-status").textContent = "Triggered ISD1820 PLAYE pulse on GPIO 17.";
    showToast("Triggered ISD1820 alert playback.");
  };
  $("btn-isd-rec").onclick = async () => {
    await api("/api/voice/isd1820/record", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ duration_sec: 5 }),
    });
    $("isd-status").textContent = "Recording 5s clip onto ISD1820 (GPIO 22)...";
    showToast("Recording 5s clip on ISD1820...");
  };

  // GSM
  async function loadGsmStatus() {
    const g = await api("/api/gsm/status");
    $("gsm-phone-input").value = g.recipient_number || "";
    $("gsm-enable-chk").checked = !!g.enabled;
    $("gsm-status-line").textContent = g.enabled
      ? `Hardware Modem (${g.port}) · ${g.connected ? `Connected CSQ=${g.signal_csq}` : g.last_error || "Not probed"}`
      : "Simulation Mode (logs SMS alerts safely without GSM SIM hardware)";
    $("sms-log").innerHTML = (g.history || []).map((s) => `
      <div class="alert-item info">
        <div><strong>${s.alert_code}</strong> → ${s.recipient}: ${s.message}</div>
        <span class="badge ${s.status === "sent" ? "live" : "sim"}">${s.status}</span>
      </div>`).join("") || `<div class="empty-state">No SMS notifications sent yet.</div>`;
  }

  $("btn-gsm-probe").onclick = async () => {
    await api("/api/gsm/probe", { method: "POST" });
    await loadGsmStatus();
    showToast("GSM modem probe complete.");
  };
  $("btn-gsm-save").onclick = async () => {
    try {
      await api("/api/gsm/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          recipient_number: $("gsm-phone-input").value,
          enabled: $("gsm-enable-chk").checked,
        }),
      });
      showToast("GSM alert configuration saved.");
      await loadGsmStatus();
    } catch (err) {
      showToast(err.message, "error");
    }
  };
  $("btn-gsm-test").onclick = async () => {
    await api("/api/gsm/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ recipient: $("gsm-phone-input").value }),
    });
    showToast("Test SMS dispatched.");
    await loadGsmStatus();
  };

  // Simulator & Market
  document.querySelectorAll("[data-preset]").forEach((btn) => {
    btn.onclick = async () => {
      await api("/api/sim/preset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ preset: btn.dataset.preset }),
      });
      showToast(`Applied simulator preset: ${btn.textContent.trim()}`);
      await refreshState();
    };
  });

  function bindSimSlider(inputId, labelId, payloadFn) {
    const el = $(inputId);
    el.oninput = () => { $(labelId).textContent = el.value; };
    el.onchange = async () => {
      await api("/api/sim/override", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payloadFn(parseFloat(el.value))),
      });
      await refreshState();
    };
  }
  bindSimSlider("sim-wl", "sim-wl-val", (v) => ({ station_id: "sub1", sensor: "water_level", value: v }));
  bindSimSlider("sim-ph", "sim-ph-val", (v) => ({ station_id: "sub1", sensor: "ph", value: v }));
  bindSimSlider("sim-n", "sim-n-val", (v) => ({ station_id: "sub1", sensor: "nitrogen", value: v }));
  bindSimSlider("sim-t1", "sim-t1-val", (v) => ({ tank_id: 1, tank_level_pct: v }));

  $("sim-rain-chk").onchange = async (e) => {
    await api("/api/sim/override", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rain_detected: e.target.checked }),
    });
    showToast(e.target.checked ? "Rain simulation active." : "Rain cleared.");
    await refreshState();
  };

  async function loadMarket() {
    const crop = $("market-crop").value;
    const qty = $("market-qty").value;
    $("market-qty-val").textContent = qty;
    const data = await api(`/api/market/compare?crop=${encodeURIComponent(crop)}&quantity=${qty}`);
    const rows = (data.markets || []).map((m, idx) => `
      <tr class="${idx === 0 ? "market-best" : ""}">
        <td>
          <strong>${m.market}</strong> ${idx === 0 ? `<span class="badge live">Best Net</span>` : ""}
          <br/><span class="muted">${m.source} (${m.date})</span>
        </td>
        <td class="mono">₹${m.gross_price_per_q}</td>
        <td class="mono" style="color:var(--muted);">-₹${m.transport_per_q + m.market_fee_per_q}</td>
        <td class="mono" style="color:var(--green);font-weight:700;">₹${m.net_price_per_q}/q<br/><small>₹${m.estimated_net_total}</small></td>
      </tr>`).join("");
    $("market-table-wrap").innerHTML = `
      <table class="market-table">
        <thead><tr><th>Market</th><th>Price/q</th><th>Costs</th><th>Net Est.</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      <p class="muted" style="margin-top:8px;">${data.disclaimer}</p>`;
  }
  $("market-crop").onchange = loadMarket;
  $("market-qty").oninput = loadMarket;

  window.addEventListener("resize", () => {
    if ($("tab-overview")?.classList.contains("active")) {
      window.AgriCharts.drawMoistureChart($("moisture-chart"));
    }
  });

  let lastWsUpdateMs = Date.now();
  let wsInstance = null;

  async function refreshState() {
    try {
      const state = await api("/api/state");
      lastWsUpdateMs = Date.now();
      renderState(state);
    } catch {}
  }

  function connectWebSocket() {
    if (wsInstance && (wsInstance.readyState === WebSocket.OPEN || wsInstance.readyState === WebSocket.CONNECTING)) {
      return;
    }
    const proto = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${location.host}/ws/telemetry`);
    wsInstance = ws;
    ws.onmessage = (ev) => {
      try {
        lastWsUpdateMs = Date.now();
        renderState(JSON.parse(ev.data));
      } catch {}
    };
    ws.onerror = () => {
      try { ws.close(); } catch {}
    };
    ws.onclose = () => {
      if (wsInstance === ws) wsInstance = null;
      setTimeout(connectWebSocket, 2500);
    };
  }

  // Auto-heal watchdog: fallback HTTP poll + reconnect if socket drops or goes silent
  setInterval(() => {
    if (Date.now() - lastWsUpdateMs > 8000) {
      refreshState();
      connectWebSocket();
    }
  }, 5000);

  refreshState().finally(connectWebSocket);
})();
