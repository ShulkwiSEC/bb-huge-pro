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
  let reconnects = 0;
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
  function cleanText(value) {
    return String(value == null ? "" : value).replace(/[\u001B\u009B][[\]()#;?]*(?:(?:(?:;[-a-zA-Z\d\/#&.:=?%@~_]+)*|[a-zA-Z\d]+(?:;[-a-zA-Z\d\/#&.:=?%@~_]*)*)?\u0007|(?:(?:\d{1,4}(?:;\d{0,4})*)?[\dA-PR-TZcf-nq-uy=><~]))/g, "");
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
    if (ev.type === "result") return `${p.cost == null ? "Not billed" : `cost $${Number(p.cost).toFixed(4)}`} · ${p.turns ?? 0} turns · ${Math.round((p.duration_ms || 0) / 1000)}s`;
    if (ev.type === "tool_result") return p.text || ev.subtype || "tool completed";
    if (ev.type === "task_activity") return `${p.agent_id || ev.subtype || "agent"} · ${p.status || "updated"}`;
    if (ev.type === "question" || ev.type === "question_answered") return p.subject || p.inbox_id || ev.type;
    if (ev.type === "artifact") return `${p.name || "artifact"}${p.size != null ? ` · ${p.size} bytes` : ""}`;
    if (ev.type === "error") return p.text || "error";
    if (ev.type === "backend_fallback") return `${p.from || "provider"} → ${p.to || "provider"} · ${p.reason || "fallback"}`;
    if (ev.type === "validation") return p.completion_ready ? "Completion ready" : (p.passed || []).join(", ");
    return cleanText(p.text || ev.subtype || (Object.keys(p).length ? JSON.stringify(p) : ""));
  }

  function summarizeInput(inp) {
    if (!inp || typeof inp !== "object") return "";
    if (typeof inp.description === "string" && inp.description) return inp.description;
    for (const k of ["command", "file_path", "pattern", "url", "prompt", "query"]) {
      if (typeof inp[k] === "string" && inp[k]) {
        const first = inp[k].split("\n")[0];
        return first.length > 100 ? first.slice(0, 100) + "…" : first;
      }
    }
    const keys = Object.keys(inp);
    return keys.length ? JSON.stringify(inp).slice(0, 100) : "";
  }

  // Collapsed-by-default tool card: header (tool name + one-line summary) toggles the full body.
  function appendCollapsible(cls, label, summary, body) {
    clearEmpty();
    const stick = atBottom();
    const wrap = document.createElement("div");
    wrap.className = "cx-tool " + cls;
    const head = document.createElement("button");
    head.type = "button"; head.className = "cx-tool-head";
    const chev = document.createElement("span"); chev.className = "cx-tool-chevron"; chev.textContent = "▸";
    const lbl = document.createElement("span"); lbl.className = "cx-tool-label"; lbl.textContent = label;
    const sum = document.createElement("span"); sum.className = "cx-tool-summary"; sum.textContent = summary || "Open details";
    head.append(chev, lbl, sum);
    const pre = document.createElement("pre"); pre.className = "cx-tool-body"; pre.textContent = body;
    head.addEventListener("click", () => wrap.classList.toggle("open"));
    wrap.append(head, pre);
    log.appendChild(wrap);
    if (stick) scroll();
    return wrap;
  }

  let ctxTokens = 0;
  function setMetric(id, v) { const el = document.getElementById(id); if (el && v != null) el.textContent = v; }

  function render(ev) {
    if (ev.seq && seen.has(ev.seq)) return;
    if (ev.seq) seen.add(ev.seq);
    // Meter-only events: update the rail, never a transcript line (no spam).
    if (ev.type === "thinking") {
      ctxTokens += Number((ev.payload || {}).tokens || 0);
      const percent = Math.min(100, ctxTokens / 200000 * 100);
      setMetric("rail-tokens", `${ctxTokens.toLocaleString()} / 200k (${Math.round(percent)}%)`);
      const bar = document.getElementById("rail-context-bar");
      if (bar) { bar.style.width = percent + "%"; bar.className = percent >= 80 ? "danger" : percent >= 64 ? "near" : ""; }
      return;
    }
    if (ev.type === "rate_limit") {
      const p = ev.payload || {};
      const percent = p.utilization == null ? null : Math.round(Number(p.utilization) * (Number(p.utilization) <= 1 ? 100 : 1));
      setMetric("rail-rate", percent != null ? percent + "% " + (p.window || "") : (p.status || "—"));
      const bar = document.getElementById("rail-rate-bar");
      if (bar && percent != null) { bar.style.width = Math.min(100, percent) + "%"; bar.className = percent >= 80 ? "danger" : ""; }
      return;
    }
    // Drop empty/noisy system lines that carry no useful text.
    if (ev.type === "system" && !bodyFor(ev) && !ev.subtype) return;
    // Tool calls and their output collapse by default so the transcript stays readable.
    if (ev.type === "tool_call") {
      const inp = (ev.payload || {}).input || {};
      appendCollapsible("call", ev.subtype || "tool", summarizeInput(inp) || "tool call", cleanText(JSON.stringify(inp, null, 2)));
      setStatus("running");
      return;
    }
    if (ev.type === "tool_result") {
      const p = ev.payload || {};
      let out = p.text != null && p.text !== "" ? String(p.text)
        : (p.command != null ? `$ ${p.command}` + (p.exit_code != null ? `\n→ exit ${p.exit_code}` : "") : "");
      out = cleanText(out);
      const isErr = ev.subtype === "error" || p.is_error;
      const first = out.split("\n").find(Boolean) || (isErr ? "error" : "completed");
      appendCollapsible(isErr ? "result error" : "result", isErr ? "error" : "output",
        first.length > 120 ? first.slice(0, 120) + "…" : first, out || "(no output)");
      setStatus("running");
      return;
    }
    clearEmpty();
    const stick = atBottom();
    const div = document.createElement("div");
    div.className = "cx-entry " + (ev.type || "system");
    if (ev.type === "assistant" && (ev.payload || {}).agent_id) {
      const key = String(ev.payload.agent_id);
      div.style.borderLeftColor = `hsl(${[...key].reduce((n, c) => n + c.charCodeAt(0), 0) % 360} 72% 58%)`;
    }
    if (ev.type === "task_activity") {
      const key = String((ev.payload || {}).agent_id || ev.subtype || "agent");
      div.style.setProperty("--agent-color", `hsl(${[...key].reduce((n, c) => n + c.charCodeAt(0), 0) % 360} 72% 58%)`);
      setMetric("rail-mode", "Team");
    }
    const head = document.createElement("div");
    const lbl = document.createElement("span");
    lbl.className = "lbl"; lbl.textContent = labelFor(ev);
    head.appendChild(lbl);
    div.appendChild(head);
    const body = bodyFor(ev);
    if (body) {
      const pre = document.createElement("pre");
      pre.textContent = cleanText(body.length > 4000 ? body.slice(0, 4000) + "…" : body);
      div.appendChild(pre);
    }
    log.appendChild(div);
    if (["assistant", "task_activity"].includes(ev.type)) setStatus("running");
    if (ev.type === "result") {
      setMetric("rail-duration", Math.round(((ev.payload || {}).duration_ms || 0) / 1000) + "s");
      if ((ev.payload || {}).cost == null) setMetric("rail-cost", "Not billed");
    }
    if (ev.type === "session_end") { setStatus("idle"); input.placeholder = "Send a message to resume…"; }
    if (ev.type === "system" && ev.subtype === "compact_boundary") setStatus("compacting");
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
      if (reconnects) { render({ type: "system", payload: { text: "Reconnected; replaying missed activity." } }); reconnects = 0; }
      const ev = JSON.parse(e.data);
      cursor = Math.max(cursor, ev.seq || 0);
      render(ev);
    });
    es.addEventListener("session", (e) => applySession(JSON.parse(e.data)));
    es.onerror = () => {
      es.close(); setStatus("reconnecting"); reconnects += 1;
      const delay = Math.min(30000, 750 * (2 ** Math.min(reconnects, 5)));
      render({ type: "system", payload: { text: `Connection lost; reconnecting in ${Math.round(delay / 1000)}s…` } });
      setTimeout(connect, delay);
    };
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

  document.getElementById("cx-start").addEventListener("click", async () => {
    const button = document.getElementById("cx-start");
    button.disabled = true;
    try {
      // Provider + cost cap come from program settings, not the console.
      const res = await control("start", {});
      render({ type: "system", payload: { text: res.outcome === "started" ? `Hunt started (pid ${res.pid}).` : (res.outcome || "already running") } });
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
  document.getElementById("cx-reset").addEventListener("click", async () => {
    if (!window.confirm("Reset this SDK session? Hunt history and recorded evidence are kept.")) return;
    try {
      await control("reset", {});
      setStatus("idle");
      notify("success", "Session reset");
    } catch (error) { notify("error", error.message); }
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
  document.getElementById("cx-program-switch").addEventListener("change", (e) => { window.location.href = `/programs/${e.target.value}/console`; });
  document.querySelectorAll("[data-copy]").forEach((button) => button.addEventListener("click", async () => {
    await navigator.clipboard.writeText(button.dataset.copy); notify("success", "Verified result copied");
  }));
  input.addEventListener("input", resizeInput);
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form.requestSubmit(); }
  });
  (function () {
    const layout = document.querySelector(".console-layout");
    const toggle = document.getElementById("cx-intel-toggle");
    const expand = document.getElementById("cx-intel-expand");
    if (!layout || !toggle) return;
    const KEY = "bb.console.intel-collapsed";
    function set(collapsed) {
      layout.classList.toggle("intel-collapsed", collapsed);
      toggle.setAttribute("aria-expanded", String(!collapsed));
      try { localStorage.setItem(KEY, collapsed ? "1" : "0"); } catch (e) {}
    }
    toggle.addEventListener("click", () => set(true));
    if (expand) expand.addEventListener("click", () => set(false));
    let saved = false;
    try { saved = localStorage.getItem(KEY) === "1"; } catch (e) {}
    set(saved);
  })();
})();
