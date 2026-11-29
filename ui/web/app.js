/* JARVIS — interfaz (Fase 7).
 * Escucha los eventos del bucle de voz por SSE (/api/events) y mueve el orbe con el audio REAL:
 *   - escuchando: el volumen de tu micrófono (evento "mic")
 *   - hablando:   la envolvente de cada trozo de voz de Kokoro, justo cuando va a sonar (evento "speak")
 *   - pensando:   arcos que giran mientras el LLM trabaja
 * Abre index.html?demo=1 para verla sin JARVIS (simula una conversación).
 */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const DEMO = new URLSearchParams(location.search).has("demo");
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;

  const LABELS = {
    idle: "En espera", listening: "Escuchando", armed: "Esperando «Jarvis»", thinking: "Pensando",
    speaking: "Hablando", saving: "Guardando la memoria", loading: "Cargando modelos", offline: "Desconectado",
  };
  const COLORS = {
    idle: [86, 216, 230], speaking: [86, 216, 230], listening: [124, 240, 200], armed: [106, 168, 187],
    thinking: [143, 180, 255], saving: [143, 180, 255], loading: [143, 180, 255], offline: [90, 110, 125],
  };

  // ------------------------------------------------------------------ estado
  const ui = {
    state: "idle",
    micOn: true,
    micLevel: 0, micPeak: 0.03, micAt: 0,
    speech: [],          // [{start, frameMs, env}] envolventes en cola, en el reloj de performance.now()
    speechEnd: 0,
    replyLi: null, replyText: "",
    turns: 0,
    audioDelay: 0,       // ms: retraso del orbe respecto al sonido (Ajustes)
  };

  // ------------------------------------------------------------------ orbe
  const canvas = $("orb");
  const ctx = canvas.getContext("2d");
  let W = 0, DPR = 1;
  function resize() {
    DPR = Math.min(window.devicePixelRatio || 1, 2);
    const r = canvas.getBoundingClientRect();
    W = Math.max(1, Math.round(r.width * DPR));
    canvas.width = W; canvas.height = W;
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  const particles = Array.from({ length: 42 }, (_, i) => ({
    a: Math.random() * Math.PI * 2,
    r: 0.56 + Math.random() * 0.38,
    s: (0.04 + Math.random() * 0.12) * (i % 2 ? 1 : -1),
    z: 0.4 + Math.random() * 0.8,
    p: Math.random() * Math.PI * 2,
  }));

  const vis = { level: 0, think: 0, listen: 0, speak: 0, rot: 0, col: COLORS.idle.slice() };

  function speechLevel(now) {
    while (ui.speech.length) {
      const s = ui.speech[0];
      const end = s.start + s.env.length * s.frameMs;
      if (now < end) {
        if (now < s.start) return 0;
        const v = s.env[Math.min(s.env.length - 1, Math.floor((now - s.start) / s.frameMs))] || 0;
        return Math.min(1, Math.pow(v / 0.085, 0.8));
      }
      ui.speech.shift();
    }
    return 0;
  }

  function micLevel(now) {
    if (now - ui.micAt > 400) return 0;      // sin datos recientes: el micro está cerrado
    const ref = Math.max(0.02, ui.micPeak);
    return Math.min(1, Math.pow(ui.micLevel / ref, 0.85));
  }

  const lerp = (a, b, k) => a + (b - a) * k;
  const rgba = (c, a) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;

  let last = performance.now();
  function frame(now) {
    const dt = Math.min(0.05, (now - last) / 1000);
    last = now;
    const t = now / 1000;
    const st = ui.state;
    const speaking = now < ui.speechEnd || st === "speaking";

    // nivel objetivo según lo que pasa ahora mismo
    let target;
    if (now < ui.speechEnd) target = speechLevel(now);
    else if (st === "listening") target = micLevel(now);
    else if (st === "armed") target = 0.04 + micLevel(now) * 0.4;      // dormido: el orbe respira, el micro apenas lo mueve
    else if (st === "thinking" || st === "saving" || st === "loading") target = 0.12 + 0.05 * Math.sin(t * 3.1);
    else if (st === "offline") target = 0.02;
    else target = 0.05 + 0.035 * Math.sin(t * 1.15);
    const k = target > vis.level ? 0.55 : 0.16;               // sube rápido, baja suave
    vis.level = lerp(vis.level, target, reduceMotion ? 1 : k);
    vis.think = lerp(vis.think, st === "thinking" || st === "saving" || st === "loading" ? 1 : 0, 0.08);
    vis.listen = lerp(vis.listen, st === "listening" ? 1 : st === "armed" ? 0.3 : 0, 0.1);
    vis.speak = lerp(vis.speak, speaking ? 1 : 0, 0.12);
    const tc = COLORS[speaking ? "speaking" : st] || COLORS.idle;
    for (let i = 0; i < 3; i++) vis.col[i] = lerp(vis.col[i], tc[i], 0.06);
    vis.rot += dt * (0.05 + vis.think * 1.4 + vis.level * 0.3);

    draw(t, vis.level);
    requestAnimationFrame(frame);
  }

  function ring(cx, cy, r, L, t, f1, f2, ph, amp) {
    ctx.beginPath();
    const n = 160;
    for (let i = 0; i <= n; i++) {
      const a = (i / n) * Math.PI * 2;
      const w = Math.sin(a * f1 + t * 0.9 + ph) * 0.6 + Math.sin(a * f2 - t * 1.6 + ph * 2) * 0.4;
      const rr = r * (1 + w * amp * L);
      const x = cx + Math.cos(a) * rr, y = cy + Math.sin(a) * rr;
      i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
    }
    ctx.closePath();
  }

  function draw(t, L) {
    const c = vis.col, cx = W / 2, cy = W / 2, R = W / 2;
    ctx.clearRect(0, 0, W, W);
    ctx.lineCap = "round";

    // halo
    let g = ctx.createRadialGradient(cx, cy, R * 0.2, cx, cy, R);
    g.addColorStop(0, rgba(c, 0.10 + L * 0.22));
    g.addColorStop(0.55, rgba(c, 0.035 + L * 0.06));
    g.addColorStop(1, rgba(c, 0));
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, W, W);

    // marcas exteriores que giran (rápido al pensar)
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(vis.rot * 0.35);
    const ticks = 96;
    for (let i = 0; i < ticks; i++) {
      const a = (i / ticks) * Math.PI * 2;
      const long = i % 8 === 0;
      const r1 = R * 0.905, r2 = R * (long ? 0.94 : 0.92);
      ctx.strokeStyle = rgba(c, (long ? 0.22 : 0.09) + L * 0.12);
      ctx.lineWidth = DPR * (long ? 1.2 : 0.8);
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * r1, Math.sin(a) * r1);
      ctx.lineTo(Math.cos(a) * r2, Math.sin(a) * r2);
      ctx.stroke();
    }
    ctx.restore();

    // partículas
    for (const p of particles) {
      p.a += p.s * (0.25 + vis.think * 2.2 + L * 1.4) * 0.016;
      const rr = R * p.r * (1 + L * 0.08 * p.z);
      const x = cx + Math.cos(p.a) * rr, y = cy + Math.sin(p.a) * rr;
      const tw = 0.5 + 0.5 * Math.sin(t * 2 + p.p);
      ctx.fillStyle = rgba(c, (0.08 + tw * 0.18) * p.z + L * 0.15);
      ctx.beginPath();
      ctx.arc(x, y, DPR * (0.6 + p.z * 0.9), 0, Math.PI * 2);
      ctx.fill();
    }

    // anillos que ondulan con la voz
    ctx.lineWidth = DPR * 1;
    ring(cx, cy, R * 0.80, L, t, 3, 7, 0.0, 0.045);
    ctx.strokeStyle = rgba(c, 0.22 + L * 0.3);
    ctx.stroke();
    ring(cx, cy, R * 0.735, L * 0.8, t * 1.2, 5, 2, 1.7, 0.035);
    ctx.strokeStyle = rgba(c, 0.12 + L * 0.2);
    ctx.stroke();

    // arcos de "pensando"
    if (vis.think > 0.02) {
      ctx.save();
      ctx.translate(cx, cy);
      ctx.lineWidth = DPR * 2;
      for (let i = 0; i < 3; i++) {
        const a0 = vis.rot * (i % 2 ? -1.6 : 1.1) + (i * Math.PI * 2) / 3;
        ctx.strokeStyle = rgba(c, 0.65 * vis.think);
        ctx.shadowColor = rgba(c, 0.8 * vis.think);
        ctx.shadowBlur = 10 * DPR;
        ctx.beginPath();
        ctx.arc(0, 0, R * (0.865 - i * 0.012), a0, a0 + 0.55 + 0.25 * Math.sin(vis.rot + i));
        ctx.stroke();
      }
      ctx.restore();
    }

    // anillo principal con brillo
    ctx.save();
    ctx.shadowColor = rgba(c, 0.9);
    ctx.shadowBlur = (10 + L * 26) * DPR;
    ctx.lineWidth = DPR * (1.2 + L * 1.2);
    ring(cx, cy, R * 0.645, L, t * 1.4, 4, 9, 3.1, 0.06);
    ctx.strokeStyle = rgba(c, 0.55 + L * 0.4);
    ctx.stroke();
    ctx.restore();

    // núcleo
    const rc = R * (0.47 + L * 0.05);
    g = ctx.createRadialGradient(cx, cy, 0, cx, cy, rc);
    g.addColorStop(0, rgba(c, 0.20 + L * 0.35));
    g.addColorStop(0.7, rgba(c, 0.06 + L * 0.12));
    g.addColorStop(1, rgba(c, 0.02));
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(cx, cy, rc, 0, Math.PI * 2);
    ctx.fill();
    ctx.lineWidth = DPR;
    ctx.strokeStyle = rgba(c, 0.35 + L * 0.3);
    ctx.stroke();

    // barras centrales (como en el diseño): crecen con la voz o con tu micrófono
    const bars = 11, bw = R * 0.016, gap = R * 0.03;
    const x0 = cx - ((bars - 1) * gap) / 2;
    ctx.fillStyle = rgba(c, 0.75 + L * 0.25);
    for (let i = 0; i < bars; i++) {
      const shape = 1 - Math.abs(i - (bars - 1) / 2) / ((bars - 1) / 2) * 0.55;
      const jit = 0.55 + 0.45 * Math.abs(Math.sin(t * (6 + i * 1.7) + i * 2.3));
      const h = R * 0.018 + R * 0.2 * L * shape * jit * (0.4 + 0.6 * Math.max(vis.speak, vis.listen));
      const x = x0 + i * gap - bw / 2;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x, cy - h / 2, bw, h, bw / 2);
      else ctx.rect(x, cy - h / 2, bw, h);
      ctx.fill();
    }
  }
  requestAnimationFrame(frame);

  // ------------------------------------------------------------------ texto
  const logList = $("log-list");
  function addLog(cls, text, meta) {
    const li = document.createElement("li");
    li.className = cls;
    li.textContent = text;
    if (meta) {
      const s = document.createElement("small");
      s.textContent = meta;
      li.appendChild(s);
    }
    logList.appendChild(li);
    while (logList.children.length > 200) logList.firstChild.remove();
    logList.scrollTop = logList.scrollHeight;
    $("log-count").textContent = ui.turns ? `· ${ui.turns}` : "";
    return li;
  }

  function setState(s) {
    ui.state = s;
    document.body.dataset.state = s === "speaking" ? "idle" : s;
    $("state-label").textContent = LABELS[s] || s;
  }

  function onHeard(text) {
    const h = $("heard");
    h.textContent = text;
    h.classList.add("user");
    $("reply").textContent = "";
    ui.replyText = "";
    ui.replyLi = null;
    addLog("you", text);
  }

  function onToken(text) {
    ui.replyText += text;
    $("reply").textContent = ui.replyText.trim();
    if (!ui.replyLi) ui.replyLi = addLog("jarvis", "");
    ui.replyLi.textContent = ui.replyText.trim();
    logList.scrollTop = logList.scrollHeight;
  }

  function onTurn(ev) {
    const k = ev.kind;
    if (k === "silence" || k === "noise" || k === "echo" || k === "asleep") return;
    if (k === "reset") { addLog("sys", "Conversación reiniciada"); $("reply").textContent = "Conversación reiniciada."; return; }
    if (k === "error") { addLog("sys", "Error: " + (ev.error || "desconocido")); return; }
    if (k === "exit") return;
    ui.turns++;
    if (!ui.replyLi && ev.reply) { onToken(ev.reply); }
    const meta = [];
    if (ev.tool) meta.push(ev.tool);
    if (ev.perceived_s) meta.push(`percibido ${ev.perceived_s.toFixed(2)} s`);
    if (ui.replyLi && meta.length) {
      const s = document.createElement("small");
      s.textContent = meta.join(" · ");
      ui.replyLi.appendChild(s);
    }
    ui.replyLi = null;
    $("log-count").textContent = `· ${ui.turns}`;
  }

  function setStatus(s) {
    const set = (id, on, txt) => {
      const el = $(id);
      el.classList.toggle("off", !on);
      el.querySelector("b").textContent = txt;
    };
    set("st-model", true, `${s.model || "LLM"} · Local`);
    set("st-voice", !!s.voice, s.voice ? "Lista" : "Apagada");
    set("st-memory", !!s.memory, s.memory ? "Activa" : "Apagada");
    $("st-tools").textContent = `${s.tools || 0} herramientas`;
    const v = $("st-vram");
    if (s.vram_free_mb != null) { v.hidden = false; v.textContent = `VRAM libre ${s.vram_free_mb} MB`; }
    if (typeof s.mic === "boolean") setMic(s.mic);
  }

  function setMic(on) {
    ui.micOn = on;
    $("btn-mic").setAttribute("aria-pressed", String(on));
    $("btn-mic").title = on ? "Silenciar el micrófono" : "Activar el micrófono";
    $("btn-mic2").classList.toggle("on", on);
  }

  function queueSpeech(env, frameMs) {
    if (!env || !env.length) return;
    const now = performance.now();
    const start = Math.max(now + ui.audioDelay, ui.speechEnd);
    ui.speech.push({ start, frameMs, env });
    ui.speechEnd = start + env.length * frameMs;
  }

  function stopSpeech() {
    ui.speech = [];
    ui.speechEnd = 0;
  }

  // ------------------------------------------------------------------ eventos
  function handle(ev) {
    switch (ev.type) {
      case "state": setState(ev.state); if (ev.state !== "speaking") { /* la cola de voz decide */ } break;
      case "mic":
        ui.micLevel = ev.level; ui.micAt = performance.now();
        ui.micPeak = Math.max(ui.micPeak * 0.985, ev.level);
        break;
      case "speak": queueSpeech(ev.env, ev.frame_ms || 20); break;
      case "silence": stopSpeech(); break;
      case "heard": pauseMedia(); onHeard(ev.text); break;
      case "token": onToken(ev.text); break;
      case "turn": onTurn(ev); break;
      case "status": setStatus(ev); break;
      case "mic_on": setMic(!!ev.on); break;
      case "settings": onSettings(ev.values); break;
      case "media": ev.action === "play" ? playMedia(ev) : stopMedia(); break;
      case "bye":
        setState("offline");
        addLog("sys", "JARVIS se apagó. Hasta luego, Dario.");
        $("foot-conn").textContent = "JARVIS apagado";
        if (source) source.close();
        break;
    }
  }

  let source = null;
  function connect() {
    source = new EventSource("/api/events");
    source.onopen = () => { $("foot-conn").textContent = "Conectado"; $("foot-conn").classList.remove("bad"); };
    source.onmessage = (m) => { try { handle(JSON.parse(m.data)); } catch (e) { console.warn(e); } };
    source.onerror = () => {
      if (ui.state !== "offline") { $("foot-conn").textContent = "Reconectando…"; $("foot-conn").classList.add("bad"); }
    };
  }

  async function post(path, body) {
    if (DEMO) return demo.post(path, body);
    try {
      const r = await fetch(path, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
        body: JSON.stringify(body || {}),
      });
      if (!r.ok) addLog("sys", `No se pudo enviar (${r.status})`);
    } catch {
      addLog("sys", "JARVIS no responde. ¿Está abierto jarvis_ui.py?");
    }
  }

  // ------------------------------------------------------------------ controles
  $("composer").addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = $("input");
    const text = inp.value.trim();
    if (!text) return;
    inp.value = "";
    post("/api/say", { text });
  });
  const toggleMic = () => { setMic(!ui.micOn); post("/api/mic", { on: ui.micOn }); };
  $("btn-mic").addEventListener("click", toggleMic);
  $("btn-mic2").addEventListener("click", toggleMic);
  $("btn-stop").addEventListener("click", () => { stopSpeech(); post("/api/stop", {}); });
  $("toggle-log").addEventListener("click", () => {
    const app = document.querySelector(".app");
    const open = !app.classList.contains("log-open");
    app.classList.toggle("log-open", open);
    $("log").hidden = !open;
    $("toggle-log").setAttribute("aria-expanded", String(open));
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !panel.hidden) toggleSettings(false);
    else if (e.key === "Escape") { stopSpeech(); post("/api/stop", {}); }
    else if (e.key === "/" && document.activeElement !== $("input")) { e.preventDefault(); $("input").focus(); }
  });

  // ------------------------------------------------------------------ música / video (rutina "iniciamos")
  const mel = $("media-el"), mbox = $("media");
  let mediaBlocked = false;
  function playMedia(ev) {
    mel.src = ev.url;
    mel.hidden = !ev.video;
    $("media-title").textContent = ev.name || "Reproduciendo";
    mbox.hidden = false;
    mediaBlocked = false; $("media-hint").hidden = true;
    const p = mel.play();
    if (p && p.catch) p.catch(() => { mediaBlocked = true; $("media-hint").hidden = false; });   // el navegador pide un clic antes de dar sonido
  }
  function stopMedia() {
    mel.pause(); mel.removeAttribute("src"); mel.load();
    mbox.hidden = true; mediaBlocked = false;
  }
  const unlockMedia = () => { if (mediaBlocked) { mediaBlocked = false; $("media-hint").hidden = true; mel.play().catch(() => {}); } };
  document.addEventListener("pointerdown", unlockMedia);
  document.addEventListener("keydown", unlockMedia);
  mel.addEventListener("ended", stopMedia);
  // Interrumpir: en cuanto JARVIS te entiende (por voz o escrito) o empiezas a escribir, la música/video se pausa.
  // Se reanuda con el botón del reproductor.
  function pauseMedia() { if (!mbox.hidden && !mel.paused) mel.pause(); }
  $("input").addEventListener("input", pauseMedia);
  $("media-close").addEventListener("click", stopMedia);
  $("media-toggle").addEventListener("click", () => { mel.paused ? mel.play().catch(() => {}) : mel.pause(); });

  // ------------------------------------------------------------------ ajustes (Fase 8)
  const sets = { specs: [], values: {}, defaults: {}, timers: {}, els: {} };
  const panel = $("settings"), body = $("settings-body"), note = $("settings-note");

  function fmt(sp, v) {
    if (sp.kind === "bool") return v ? "Sí" : "No";
    const dec = sp.step < 1 ? (String(sp.step).split(".")[1] || "").length : 0;
    return Number(v).toFixed(dec) + (sp.unit ? (sp.unit === "×" ? "×" : " " + sp.unit) : "");
  }
  function say(msg, bad) { note.textContent = msg; note.classList.toggle("bad", !!bad); }

  function renderSettings() {
    body.textContent = "";
    sets.els = {};
    let sec = null;
    for (const sp of sets.specs) {
      if (sp.section !== sec) {
        sec = sp.section;
        const h = document.createElement("div");
        h.className = "set-sec"; h.textContent = sec;
        body.appendChild(h);
      }
      const row = document.createElement("div"); row.className = "set-row";
      const top = document.createElement("div"); top.className = "set-top";
      const lab = document.createElement("span"); lab.className = "set-label"; lab.textContent = sp.label;
      const val = document.createElement("span"); val.className = "set-val";
      let ctl;
      if (sp.kind === "bool") {
        ctl = document.createElement("button");
        ctl.type = "button"; ctl.className = "switch"; ctl.setAttribute("role", "switch");
        ctl.setAttribute("aria-label", sp.label);
        ctl.addEventListener("click", () => {
          const on = ctl.getAttribute("aria-checked") !== "true";
          ctl.setAttribute("aria-checked", String(on)); val.textContent = fmt(sp, on);
          sendSetting(sp.key, on);
        });
        top.append(lab, ctl);
      } else {
        ctl = document.createElement("input");
        ctl.type = "range"; ctl.min = sp.min; ctl.max = sp.max; ctl.step = sp.step;
        ctl.setAttribute("aria-label", sp.label);
        ctl.addEventListener("input", () => {
          const v = Number(ctl.value); val.textContent = fmt(sp, v);
          clearTimeout(sets.timers[sp.key]);
          sets.timers[sp.key] = setTimeout(() => sendSetting(sp.key, v), 250);
        });
        top.append(lab, val);
      }
      row.appendChild(top);
      if (sp.kind !== "bool") row.appendChild(ctl);
      else top.insertBefore(val, ctl);
      if (sp.hint) { const h = document.createElement("small"); h.className = "set-hint"; h.textContent = sp.hint; row.appendChild(h); }
      body.appendChild(row);
      sets.els[sp.key] = { sp, ctl, val };
    }
    refreshSettings();
  }

  function refreshSettings() {
    for (const { sp, ctl, val } of Object.values(sets.els)) {
      const v = sets.values[sp.key];
      if (v === undefined) continue;
      if (sp.kind === "bool") ctl.setAttribute("aria-checked", String(!!v));
      else if (document.activeElement !== ctl) ctl.value = v;
      val.textContent = fmt(sp, v);
    }
  }

  function onSettings(values) {
    if (!values) return;
    Object.assign(sets.values, values);
    ui.audioDelay = Number(values["ui.audio_delay_ms"]) || ui.audioDelay;
    refreshSettings();
  }

  async function loadSettings() {
    if (DEMO) { body.textContent = "Los ajustes están disponibles cuando JARVIS está en marcha (python jarvis_ui.py)."; return; }
    try {
      const d = await (await fetch("/api/settings")).json();
      if (!d.specs) throw new Error("sin datos");
      sets.specs = d.specs; sets.values = d.values; sets.defaults = d.defaults;
      ui.audioDelay = Number(d.values["ui.audio_delay_ms"]) || 0;
      renderSettings(); say("Los cambios se aplican al instante y se guardan.");
    } catch {
      body.textContent = "No pude leer los ajustes. ¿Está abierto jarvis_ui.py?";
    }
  }

  async function sendSetting(key, value) {
    try {
      const r = await fetch("/api/settings", {
        method: "POST", headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
        body: JSON.stringify({ changes: { [key]: value } }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || r.status);
      onSettings(d.values); say("Guardado.");
    } catch (e) { say("No se pudo guardar: " + e.message, true); }
  }

  async function resetSettings() {
    try {
      const r = await fetch("/api/settings", {
        method: "POST", headers: { "Content-Type": "application/json", "X-Jarvis": "1" },
        body: JSON.stringify({ reset: true }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || r.status);
      onSettings(d.values); say("Valores de fábrica restablecidos.");
    } catch (e) { say("No se pudo restablecer: " + e.message, true); }
  }

  function toggleSettings(open) {
    open = open === undefined ? panel.hidden : open;
    panel.hidden = !open;
    $("btn-settings").setAttribute("aria-expanded", String(open));
    if (open) loadSettings();
  }
  $("btn-settings").addEventListener("click", () => toggleSettings());
  $("settings-close").addEventListener("click", () => toggleSettings(false));
  $("settings-reset").addEventListener("click", resetSettings);

  // ------------------------------------------------------------------ reloj
  function tick() {
    const d = new Date();
    const day = d.toLocaleDateString("es-PE", { weekday: "long", day: "numeric", month: "long" });
    const time = d.toLocaleTimeString("es-PE", { hour: "numeric", minute: "2-digit" });
    $("clock").textContent = `${day}  ·  ${time}`;
  }
  tick();
  setInterval(tick, 10000);

  // ------------------------------------------------------------------ demo
  const demo = {
    timer: null,
    lines: [
      ["Jarvis, ¿qué tengo hoy?", "Hoy tienes Estructura de Datos II a las nueve de la mañana y una tarea de Gestión Financiera para el viernes, señor.", "consultar_agenda"],
      ["¿Cuánto necesito en el final de redes?", "Para aprobar Redes necesitas un once punto dos en el examen final. Es alcanzable.", "nota_necesaria"],
      ["Cuéntame algo motivador.", "Cada línea de código que escribes hoy es una ventaja que nadie te puede quitar mañana. A por ello.", ""],
    ],
    i: 0,
    post(path, body) {
      if (path === "/api/say") this.run(body.text, "Entendido, señor. Esto es una demostración: la respuesta real la da JARVIS en tu PC.", "");
      if (path === "/api/mic") handle({ type: "mic_on", on: body.on });
      if (path === "/api/stop") { clearTimeout(this.timer); setState("idle"); }
    },
    env(text) {
      const n = Math.round(text.length * 3.4);
      return Array.from({ length: n }, (_, i) => {
        const syl = Math.abs(Math.sin(i * 0.42)) * (0.6 + 0.4 * Math.sin(i * 0.071));
        const pause = (i % 46) > 40 ? 0.1 : 1;
        return +(0.02 + 0.1 * syl * pause * (0.75 + Math.random() * 0.25)).toFixed(4);
      });
    },
    run(heard, reply, tool) {
      clearTimeout(this.timer);
      handle({ type: "heard", text: heard });
      setState("thinking");
      const words = reply.split(/(?<= )/);
      const steps = [];
      steps.push([900, () => { setState("speaking"); handle({ type: "speak", frame_ms: 20, env: this.env(reply) }); }]);
      words.forEach((w) => steps.push([70, () => handle({ type: "token", text: w })]));
      const talk = reply.length * 3.4 * 20 - words.length * 70;
      steps.push([Math.max(300, talk), () => { handle({ type: "turn", kind: tool ? "tool" : "reply", tool, perceived_s: 2.4 + Math.random() }); setState("idle"); }]);
      steps.push([2200, () => this.listen()]);
      const go = () => { const s = steps.shift(); if (s) this.timer = setTimeout(() => { s[1](); go(); }, s[0]); };
      go();
    },
    listen() {
      if (!ui.micOn) { this.timer = setTimeout(() => this.listen(), 1500); return; }
      setState("listening");
      const line = this.lines[this.i++ % this.lines.length];
      let n = 0;
      const total = 95;
      const step = () => {
        const talking = n > 15 && n < 80;
        const lvl = talking ? 0.012 + 0.03 * Math.abs(Math.sin(n * 0.5)) * Math.random() : 0.003 * Math.random();
        handle({ type: "mic", level: lvl });
        if (++n < total) this.timer = setTimeout(step, 60);
        else this.run(line[0], line[1], line[2]);
      };
      step();
    },
    start() {
      $("foot-conn").textContent = "Modo demostración";
      setStatus({ model: "qwen3:8b", voice: true, memory: true, tools: 18, mic: true, vram_free_mb: 535 });
      this.timer = setTimeout(() => this.listen(), 1800);
    },
  };

  setState("idle");
  if (DEMO) demo.start();
  else connect();
})();
