"""Simulated Sundaram LOS application screen, auto-filled from an approved SF Decision Command case.
Every approved field is rendered green with an "Auto-Filled from SF Decision Command" tag next to the Audit ID. With no approved case the
legacy (empty) form is shown. The page also listens for window.postMessage({type:"SF_LOS_AUTOFILL", payload}) so the embedded-drawer mode fills live."""
from __future__ import annotations

import html
import json
from typing import Optional

E = html.escape


def _inr(v) -> str:
    try:
        s = str(int(round(float(v))))
    except (TypeError, ValueError):
        return ""
    if len(s) <= 3:
        return "₹" + s
    head, tail, parts = s[:-3], s[-3:], []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join(([head] if head else []) + parts + [tail])


def fields_for(p: dict) -> list[tuple[str, str, str, bool]]:
    """(key, label, value, wide)"""
    pct = lambda v: "" if v is None else f"{v:g}%"
    return [("applicant", "Applicant Name", p["applicant"], False), ("decision", "Credit Decision", p["decision"], False),
            ("sanctioned_amount", "Sanctioned Amount", _inr(p["sanctioned_amount"]) if p["sanctioned_amount"] else "—", False), ("tenure_months", "Tenure (months)", str(p["tenure_months"] or "—"), False),
            ("ltv", "LTV", pct(p["ltv"]) or "—", False), ("foir", "FOIR", pct(p["foir"]) or "—", False), ("cibil", "CIBIL Score", str(p["cibil"]) if p["cibil"] is not None else "—", False),
            ("rate_pct", "Indicative Rate", f"{p['rate_pct']}% p.a." if p["rate_pct"] else "—", False),
            ("conditions", "Conditions", p["conditions"] or "—", True), ("credit_rationale", "Credit Rationale", p["credit_rationale"] or "—", True),
            ("approved_by", "Approved By", p["approved_by"], False), ("approved_at", "Approved At", p["approved_at"].replace("T", " ")[:19], False)]


CSS = """body{font:13px Tahoma,Arial,sans-serif;margin:0;background:#e9edf2;color:#222}header{background:#1b4f72;color:#fff;padding:9px 16px;display:flex;justify-content:space-between;align-items:center}
nav{background:#d4dde6;padding:6px 16px;border-bottom:1px solid #aab}main{padding:18px 16px;max-width:900px}.legacy{color:#667;font-size:11px;margin:0 0 12px}
.ban{display:flex;flex-wrap:wrap;gap:14px;align-items:center;justify-content:space-between;background:#e8f6ee;border:1px solid #1e8e53;border-left:5px solid #1e8e53;padding:12px 16px;margin-bottom:14px}
.ban b{color:#0e5b34}.audit{font-family:Menlo,monospace;background:#fff;border:1px solid #9fd3b6;padding:3px 8px;border-radius:4px;font-weight:700;color:#0e5b34}
fieldset{background:#fff;border:1px solid #9ab;padding:12px 16px}legend{font-weight:700;color:#1b4f72}.grid{display:grid;grid-template-columns:1fr 1fr;gap:6px 18px}.wide{grid-column:1/-1}
.f label{display:block;margin:6px 0 2px;font-weight:600}.f .v{padding:6px 8px;border:1px solid #889;background:#fff;min-height:18px;white-space:pre-wrap}
.f.auto .v{background:#e6f7ec;border-color:#1e8e53;box-shadow:inset 3px 0 0 #1e8e53}.tag{display:inline-block;margin-top:3px;font-size:10.5px;font-weight:700;color:#0e5b34;background:#cdeedc;border-radius:3px;padding:1px 6px}
.actions{margin-top:14px;display:flex;gap:10px;align-items:center}button{font:600 13px Tahoma;padding:8px 18px;border:1px solid #14405f;background:#1b4f72;color:#fff;border-radius:3px;cursor:pointer}button.ghost{background:#fff;color:#1b4f72}
.empty{background:#fff7e0;border:1px solid #d9b13b;padding:12px 16px;margin-bottom:14px}.ok{color:#0e5b34;font-weight:700}"""

JS = """<script>
var AUTOFILL_KEYS=%s;
function paint(p){var b=document.getElementById('autoban');if(!p)return;b.style.display='flex';document.getElementById('aid').textContent=p.audit_id;
 AUTOFILL_KEYS.forEach(function(k){var el=document.getElementById('v_'+k);if(!el||p[k]==null)return;el.textContent=String(p[k]);el.parentNode.className='f auto'+(el.parentNode.dataset.wide?' wide':'');});}
window.addEventListener('message',function(e){if(e.data&&e.data.type==='SF_LOS_AUTOFILL')paint(e.data.payload);});
function submitLos(){var m=document.getElementById('submitmsg');m.textContent='Final LOS submission recorded in this simulation. No external system was called.';this.disabled=true;}
</script>"""


def render_los(p: Optional[dict], case_id: str = "", note: str = "") -> str:
    title = "Sundaram LOS – Loan Origination"
    head = (f'<!doctype html><html><head><meta charset="utf-8"><title>{title}</title><style>{CSS}</style></head><body><header><b>{title}</b><span>los.sf.internal · Application Entry</span></header>'
            f'<nav>Home › Applications › Underwriting › Application {E(p["los_application_no"]) if p else "Entry"}</nav><main>')
    if not p:
        msg = note or "Open this screen from an approved case to see it auto-filled."
        body = (f'<p class="legacy">Legacy LOS screen. The reverse proxy appends the Decision Co-Pilot drawer; embedded mode fills this page on approval.</p><div class="empty"><b>Nothing to auto-fill yet.</b> {E(msg)}</div>'
                '<div id="autoban" class="ban" style="display:none"><span><b>Auto-Filled from SF Decision Command</b> · Audit ID <span class="audit" id="aid"></span></span></div>'
                '<fieldset><legend>Application</legend><div class="grid">' + "".join(
                    f'<div class="f" data-wide="{"1" if k in ("conditions", "credit_rationale") else ""}"><label>{E(lab)}</label><div class="v" id="v_{k}"></div></div>'
                    for k, lab in [("applicant", "Applicant Name"), ("decision", "Credit Decision"), ("sanctioned_amount", "Sanctioned Amount"), ("ltv", "LTV"), ("foir", "FOIR"), ("cibil", "CIBIL Score")]) + "</div></fieldset>")
        return head + body + JS % json.dumps(["applicant", "decision", "ltv", "foir", "cibil"]) + "</main></body></html>"
    fs = fields_for(p)
    cells = "".join(f'<div class="f auto{" wide" if wide else ""}" data-wide="{"1" if wide else ""}"><label>{E(lab)}</label><div class="v" id="v_{k}">{E(val)}</div><span class="tag">✓ Auto-Filled from SF Decision Command</span></div>' for k, lab, val, wide in fs)
    ready = p["sync"].get("status") == "SYNCED"
    ban = (f'<div id="autoban" class="ban"><div><b>Auto-Filled from SF Decision Command</b> · {len(fs)} fields populated from the Branch Manager’s approval<br>'
           f'<span style="color:#456">Case {E(p["case_id"])} · {E(p["los_application_no"])} · {E(p["decision"])} by {E(p["approved_by"])}</span></div>'
           f'<div>Audit ID <span class="audit" id="aid">{E(p["audit_id"])}</span><br><span style="font-size:10px;color:#567;font-family:Menlo,monospace" title="SHA-256 audit hash">{E(p["audit_hash"][:32])}…</span></div></div>')
    foot = (f'<div class="actions"><button id="submitbtn" onclick="submitLos.call(this)">Submit Application to LOS</button><button class="ghost" onclick="window.print()">Print</button>'
            f'<span class="ok">{"● Ready for final LOS submission" if ready else "● Awaiting sync"}</span></div><p id="submitmsg" class="legacy"></p>')
    return (head + '<p class="legacy">All highlighted values were written by SF Decision Command after human sign-off; nothing was re-typed. Review, then submit.</p>' + ban +
            f'<fieldset><legend>Credit Decision Entry</legend><div class="grid">{cells}</div></fieldset>' + foot +
            JS % json.dumps([k for k, *_ in fs] + ["audit_id"]) + "</main></body></html>")
