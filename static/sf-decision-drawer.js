/* <sf-decision-drawer> – Shadow-DOM co-pilot drawer. Injected by the intranet reverse proxy; no browser extension, no external requests.
   Attributes: api (base URL, default same-origin), case-id, portal. Reads GET /api/v1/drawer/{case}, can auto-fill the host form by
   input[name|id] == form field key, and signs off through the same HITL endpoints (version-checked). */
class SFDecisionDrawer extends HTMLElement {
  constructor() { super(); this.root = this.attachShadow({ mode: "open" }); this.open = true; this.data = null; this.msg = ""; }
  connectedCallback() { this.load(); }
  get api() { return this.getAttribute("api") || ""; }
  async load() {
    const id = this.getAttribute("case-id");
    if (!id) { this.render(); return; }
    try {
      const r = await fetch(`${this.api}/api/v1/drawer/${encodeURIComponent(id)}`); const j = await r.json();
      if (!r.ok) { this.data = null; this.msg = `Case ${id}: ${j.detail || r.status}`; } else this.data = j;
    } catch (e) { this.data = null; this.msg = "Co-pilot unreachable: " + e.message; }
    this.render();
  }
  esc(s) { return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
  fill() {
    const f = (this.data && this.data.form_draft) || {}; let n = 0;
    for (const [k, v] of Object.entries(f)) {
      if (v === null || v === undefined || v === "") continue;
      const el = document.querySelector(`[name="${CSS.escape(k)}"],#${CSS.escape(k)}`);
      if (el) { el.value = v; el.dispatchEvent(new Event("input", { bubbles: true })); el.style.outline = "2px solid #1b6ca8"; n++; }
    }
    this.msg = `Draft entered into ${n} field(s) on this page — review, then sign off. Nothing has been saved or committed.`; this.render();
  }
  async sign(kind) {
    const d = this.data; if (!d) return;
    const r = await fetch(`${this.api}/api/v1/cases/${d.case_id}/${kind}`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_version: d.version, reviewer: "drawer.user" }) });
    const j = await r.json();
    this.msg = r.ok ? `Signed off (${kind}). RLHF reward ${j.rlhf?.reward}` : `${r.status}: ${j.detail}`;
    await this.load();
  }
  render() {
    const d = this.data;
    const body = !d ? `<p>${this.esc(this.msg || "No case bound.")}</p>` : `
      <div class="hd"><b>${this.esc(d.app_code)}</b><span class="pill ${d.state}">${this.esc(d.state)}</span></div>
      <div class="rec">Recommended<br><b>${this.esc(d.recommended?.name)}</b> <small>${Math.round((d.confidence || 0) * 100)}% conf · v${d.version}</small></div>
      ${(d.violations || []).map(v => `<div class="warn">Hard cap: ${this.esc(v.cap)} ${(+v.actual).toFixed(1)} vs ${(+v.limit).toFixed(1)}</div>`).join("")}
      <p class="rat">${this.esc(d.rationale)}</p>
      <table>${Object.entries(d.form_draft || {}).filter(([k]) => k !== "ai_rationale").map(([k, v]) => `<tr><td>${this.esc(k)}</td><td>${this.esc(v ?? "—")}</td></tr>`).join("")}</table>
      <div class="btns"><button id="fill">Enter draft into this form</button>
      ${d.state === "WAITING_FOR_HUMAN" ? `<button id="ap" class="ok">Approve (+1.0)</button>` : ""}</div>
      <p class="msg">${this.esc(this.msg)}</p>`;
    this.root.innerHTML = `<style>
      :host{all:initial}.wrap{position:fixed;top:0;right:0;height:100vh;width:${this.open ? "340px" : "0"};background:#0f2a3f;color:#e8f0f6;font:12px system-ui,Segoe UI,Arial;box-shadow:-4px 0 18px #0006;z-index:2147483000;transition:width .2s;overflow:hidden}
      .tab{position:fixed;top:40%;right:${this.open ? "340px" : "0"};background:#c8102e;color:#fff;padding:10px 6px;writing-mode:vertical-rl;cursor:pointer;z-index:2147483001;border-radius:6px 0 0 6px;font:600 12px system-ui}
      .in{padding:14px;width:340px;box-sizing:border-box;overflow:auto;height:100%}h4{margin:0 0 8px;font-size:13px;letter-spacing:.04em}.hd{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}
      .pill{background:#24506f;padding:2px 8px;border-radius:10px;font-size:10px}.pill.COMMITTED{background:#1d7a46}.pill.WAITING_FOR_HUMAN{background:#a86a00}
      .rec{background:#173f5c;padding:8px;border-radius:6px;margin:6px 0}.warn{background:#5b1d26;border-left:3px solid #ff5a6e;padding:5px 8px;margin:4px 0;border-radius:3px}.rat{color:#b7c9d6;line-height:1.4}
      table{width:100%;border-collapse:collapse}td{padding:3px 4px;border-bottom:1px solid #214b69;vertical-align:top}td:first-child{color:#8fb0c6;width:42%}
      button{background:#24506f;color:#fff;border:0;padding:7px 10px;border-radius:5px;cursor:pointer;margin:8px 6px 0 0}button.ok{background:#1d7a46}.msg{color:#9fe0b4}</style>
      <div class="tab" id="tg">SF Co-Pilot</div><div class="wrap"><div class="in"><h4>SUNDARAM FINANCE · DECISION CO-PILOT</h4>${body}</div></div>`;
    this.root.getElementById("tg").onclick = () => { this.open = !this.open; this.render(); };
    const f = this.root.getElementById("fill"); if (f) f.onclick = () => this.fill();
    const a = this.root.getElementById("ap"); if (a) a.onclick = () => this.sign("approve");
  }
}
if (!customElements.get("sf-decision-drawer")) customElements.define("sf-decision-drawer", SFDecisionDrawer);
