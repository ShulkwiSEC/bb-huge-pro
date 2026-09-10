(function () {
  const BB = window.BB || {};
  const log = document.getElementById("cx-log");
  const empty = document.getElementById("cx-empty");
  const pill = document.getElementById("cx-pill");
  const pillText = document.getElementById("cx-pill-text");
  const input = document.getElementById("cx-msg");
  const send = document.getElementById("cx-send");
  let cursor = BB.lastSeq || 0;
  let es = null;
  const seen = new Set();

  function clearEmpty() { if (empty) { empty.remove(); } }

  function atBottom() { return log.scrollHeight - log.scrollTop - log.clientHeight < 60; }
  function scroll() { log.scrollTop = log.scrollHeight; }
  function notify(kind, message) {
    if (typeof window.showToast === "function") window.showToast(kind, message);
  }
  function resizeInput() {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 132) + "px";
  }

  function labelFor(ev) {
    if (ev.type === "tool_call") return ev.subtype || "tool";
    if (ev.type === "you") return "operator";
    if (ev.type === "scope_denied") return "SCOPE DENIED";
    if (ev.type === "result") return ev.subtype || "result";
    return ev.type;
  }

  function bodyFor(ev) {
    const p = ev.payload || {};
    if (ev.type === "assistant" || ev.type === "you") return p.text || "";
    if (ev.type === "tool_call") {
      const inp = p.input || {};
      const key = ["command", "url", "pattern", "file_path", "query", "prompt"].find(k => inp[k]);
      return key ? String(inp[key]) : JSON.stringify(inp);
    }
    if (ev.type === "scope_denied") return `${p.target || ""} — ${p.reason || "out of scope"}`;
    if (ev.type === "result") return `cost $${(p.cost ?? 0).toFixed ? p.cost.toFixed(4) : p.cost} · ${p.turns ?? 0} turns`;
    if (ev.type === "error") return p.text || "error";
    return p.text || ev.subtype || (Object.keys(p).length ? JSON.stringify(p) : "");
  }

  let ctxTokens = 0;
  function setMetric(id, v) { const el = document.getElementById(id); if (el && v != null) el.textContent = v; }

  function render(ev) {
    if (ev.seq && seen.has(ev.seq)) return;
    if (ev.seq) seen.add(ev.seq);
    // Meter-only events: update the rail, never a transcript line (no spam).
    if (ev.type === "thinking") {
      ctxTokens += Number((ev.payload || {}).tokens || 0);
      setMetric("rail-tokens", ctxTokens.toLocaleString());
      return;
    }
    if (ev.type === "rate_limit") {
      const p = ev.payload || {};
      setMetric("rail-rate", p.utilization != null ? Math.round(p.utilization) + "% " + (p.window || "") : (p.status || "—"));
      return;
    }
    // Drop empty/noisy system lines that carry no useful text.
    if (ev.type === "system" && !bodyFor(ev) && !ev.subtype) return;
    clearEmpty();
    const stick = atBottom();
    const div = document.createElement("div");
    div.className = "cx-entry " + (ev.type || "system");
    const head = document.createElement("div");
    const lbl = document.createElement("span");
    lbl.className = "lbl"; lbl.textContent = labelFor(ev);
    head.appendChild(lbl);
    div.appendChild(head);
    const body = bodyFor(ev);
    if (body) {
      const pre = document.createElement("pre");
      pre.textContent = body.length > 4000 ? body.slice(0, 4000) + "…" : body;
      div.appendChild(pre);
    }
    log.appendChild(div);
    if (stick) scroll();
  }

  function setStatus(status) {
    const s = status || "idle";
    pill.className = "cx-pill is-" + s;
    pillText.textContent = s;
    const rs = document.getElementById("rail-status"); if (rs) rs.textContent = s;
  }

  function applySession(data) {
    const s = data.session;
    if (s) {
      setStatus(s.status);
      const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
      set("rail-model", s.model || "—");
      set("rail-cost", "$" + (s.total_cost_usd || 0).toFixed(2));
      set("rail-backend", s.backend || "claude");
    }
    const c = data.counts || {};
    const set = (id, v) => { const el = document.getElementById(id); if (el && v != null) el.textContent = v; };
    set("rail-obs", c.observations); set("rail-hyp", c.hypotheses); set("rail-find", c.findings);
    if (typeof data.last_seq === "number") cursor = Math.max(cursor, data.last_seq);
  }

  function connect() {
    if (es) es.close();
    es = new EventSource(`/programs/${BB.pid}/stream?after=${cursor}`);
    es.addEventListener("activity", (e) => {
      const ev = JSON.parse(e.data);
      cursor = Math.max(cursor, ev.seq || 0);
      render(ev);
    });
    es.addEventListener("session", (e) => applySession(JSON.parse(e.data)));
    es.onerror = () => { es.close(); setStatus("reconnecting"); setTimeout(connect, 1500); };
  }

  async function control(path, body) {
    const r = await fetch(`/programs/${BB.pid}/console/${path}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || `Request failed (${r.status})`);
    return data;
  }

  (BB.history || []).forEach(render);
  if (BB.session) applySession({ session: BB.session });
  scroll();
  connect();

  document.querySelectorAll(".cx-tab").forEach((tab) => tab.addEventListener("click", () => {
    document.querySelectorAll(".cx-tab").forEach((item) => {
      const active = item === tab;
      item.classList.toggle("active", active);
      item.setAttribute("aria-selected", String(active));
    });
    document.querySelectorAll(".cx-view").forEach((view) => view.classList.toggle("active", view.id === tab.getAttribute("aria-controls")));
  }));

  document.getElementById("cx-start").addEventListener("click", async () => {
    const button = document.getElementById("cx-start");
    const budget = document.getElementById("cx-budget").value;
    button.disabled = true;
    try {
      const res = await control("start", { budget_usd: Number(budget) });
      render({ type: "system", payload: { text: res.outcome === "started" ? `Hunt started (pid ${res.pid}, budget $${budget}).` : (res.outcome || "already running") } });
      notify("success", res.outcome === "started" ? "Hunt started" : "Hunt is already running");
    } finally { button.disabled = false; }
  });
  document.getElementById("cx-stop").addEventListener("click", async () => {
    const button = document.getElementById("cx-stop");
    button.disabled = true;
    try {
      const res = await control("stop", {});
      render({ type: "system", payload: { text: `Stop: ${res.outcome}` } });
      notify("info", res.outcome === "stopped" ? "Hunt stopped" : "Hunt is already stopped");
    } catch (error) {
      render({ type: "error", payload: { text: error.message } });
      notify("error", "Could not stop hunt");
    } finally { button.disabled = false; }
  });
  document.getElementById("cx-chat").addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = input.value.trim(); if (!text) return;
    send.disabled = true;
    try {
      const res = await control("message", { text });
      if (res.error) return render({ type: "error", payload: { text: res.error } });
      input.value = ""; resizeInput();
      notify("success", res.resumed ? "Message sent and hunt resumed" : "Message sent");
    } finally { send.disabled = false; input.focus(); }
  });
  document.querySelectorAll("[data-prompt]").forEach((button) => button.addEventListener("click", () => {
    input.value = button.dataset.prompt; resizeInput(); input.focus();
  }));
  document.getElementById("cx-clear").addEventListener("click", () => { log.replaceChildren(); });
  document.getElementById("cx-latest").addEventListener("click", scroll);
  document.getElementById("cx-copy").addEventListener("click", async () => {
    await navigator.clipboard.writeText(log.innerText); notify("success", "Transcript copied");
  });
  input.addEventListener("input", resizeInput);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form.requestSubmit(); }
  });
})();
