"""Intranet reverse-proxy injection: how <sf-decision-drawer> reaches legacy portals WITHOUT browser extensions.
The corporate reverse proxy (nginx/F5/Envoy) rewrites responses of *.sf.internal portals, appending the snippet below
before </body>. `inject_drawer` is the same transformation, usable as a proxy filter or an ASGI middleware."""
from __future__ import annotations

import html

SNIPPET = ('<script src="{base}/static/sf-decision-drawer.js" defer></script>'
           '<sf-decision-drawer api="{base}" case-id="{case_id}" portal="{portal}"></sf-decision-drawer>')


def inject_drawer(page_html: str, case_id: str, base: str = "", portal: str = "") -> str:
    snip = SNIPPET.format(base=html.escape(base, quote=True), case_id=html.escape(case_id, quote=True), portal=html.escape(portal, quote=True))
    i = page_html.lower().rfind("</body>")
    return page_html[:i] + snip + page_html[i:] if i >= 0 else page_html + snip


PORTALS = {
    "los": ("Sundaram LOS – Loan Origination", "los.sf.internal", ["sanction_amount", "sanctioned_ltv", "tenure_months", "vehicle_category", "property_type", "conditions", "ai_decision", "escalate_to"]),
    "legal": ("Legal Scrutiny Console", "legal.sf.internal", ["title_opinion", "chain_years", "ec_status", "pending_docs"]),
    "cpc": ("CPC Allocation Desk", "cpc.sf.internal", ["route_queue", "checker_level", "docs_complete_pct", "pending_docs"]),
    "collections": ("Collections Workbench", "collections.sf.internal", ["represent_amount", "debit_date", "channel", "conditions"]),
}


def mock_portal(portal: str) -> str:
    title, host, fields = PORTALS.get(portal, PORTALS["los"])
    rows = "".join(f'<label>{f.replace("_", " ").title()}<input name="{f}" id="{f}"></label>' for f in fields)
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{title}</title><style>
body{{font:13px Tahoma,Arial;margin:0;background:#e9edf2;color:#222}}header{{background:#1b4f72;color:#fff;padding:8px 14px;display:flex;justify-content:space-between}}
nav{{background:#d4dde6;padding:6px 14px;border-bottom:1px solid #aab}}main{{padding:16px;max-width:760px}}fieldset{{background:#fff;border:1px solid #9ab;padding:12px 16px}}
label{{display:block;margin:6px 0;font-weight:600}}input{{display:block;width:320px;padding:4px;border:1px solid #889;margin-top:2px}}.legacy{{color:#667;font-size:11px}}</style></head>
<body><header><b>{title}</b><span>{host} · legacy thick-web screen</span></header><nav>Home › Applications › Underwriting › Decision Entry</nav>
<main><p class="legacy">This page is served by the legacy application and is NOT modified at source. The reverse proxy appends the Decision Co-Pilot drawer.</p>
<form onsubmit="return false"><fieldset><legend>Decision entry</legend>{rows}<button>Save (legacy)</button></fieldset></form></main></body></html>"""
