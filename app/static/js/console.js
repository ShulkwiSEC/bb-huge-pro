(function () {
  const BB = window.BB || {};
  const log = document.getElementById("cx-log");
  const empty = document.getElementById("cx-empty");
  const pill = document.getElementById("cx-pill");
  const pillText = document.getElementById("cx-pill-text");
  let cursor = BB.lastSeq || 0;
  let es = null;

  function clearEmpty() { if (empty) { empty.remove(); } }

  function atBottom() { return log.scrollHeight - log.scrollTop - log.clientHeight < 60; }
  function scroll() { log.scrollTop = log.scrollHeight; }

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
    return "";
  }

  function render(ev) {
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
    es.onerror = () => { /* our stream ends every 5 min; reopen from the cursor */ es.close(); setTimeout(connect, 1000); };
  }

  async function control(path, body) {
    const r = await fetch(`/programs/${BB.pid}/console/${path}`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}),
    });
    return r.json().catch(() => ({}));
  }

  (BB.history || []).forEach(render);
  if (BB.session) applySession({ session: BB.session });
  scroll();
  connect();

  document.getElementById("cx-start").addEventListener("click", async () => {
    const budget = document.getElementById("cx-budget").value;
    const res = await control("start", { budget_usd: Number(budget) });
    render({ type: "system", payload: { text: res.outcome === "started" ? `Hunt started (pid ${res.pid}, budget $${budget}).` : (res.outcome || "already running") } });
  });
  document.getElementById("cx-stop").addEventListener("click", async () => {
    const res = await control("stop", {});
    render({ type: "system", payload: { text: `Stop: ${res.outcome}` } });
  });
  document.getElementById("cx-chat").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = document.getElementById("cx-msg");
    const text = input.value.trim(); if (!text) return;
    input.value = "";
    await control("message", { text });
  });
})();
