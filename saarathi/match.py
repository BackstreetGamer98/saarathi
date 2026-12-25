"""Do this customer's documents agree with the form and with the circulars? The loan is worked out again from what the documents say, and
every line names its proof: the document, page and line on one side, the circular and its exact sentence on the other.
It decides nothing and changes no figure on the form. `outside` is why a second person must sign; service.py enforces it. A rule with no circular is never a pass."""
from __future__ import annotations

import re
from datetime import date

import engine.policy_bridge as bridge
from saarathi import service as sv
from saarathi.documents import FACTS, TYPES
from saarathi.loans import CHECKS, PROPERTY
from saarathi import intelligence
from registry.app_manifest_engine import AppManifest, get_app

PROOF = {  # a figure on the form: the documents that can prove it
    "monthly_income": ("salary_slip", "bank_statement", "tax_return", "accounts"), "existing_emi": ("bank_statement", "credit_report"), "cibil_score": ("credit_report",), "asset_value": ("valuation", "sale_agreement", "invoice"),
    "age_years": ("identity",), "yearly_sales": ("gst_return", "accounts"), "work_cost": ("estimate",), "old_balance": ("loan_statement",), "months_paid": ("loan_statement",), "vehicle_year": ("rc",), "experience_years": ("accounts", "gst_return"), "joint_income": ("salary_slip", "bank_statement"),
}
FIGURE = {  # a limit's figure: what on the form it is worked out from
    "ltv": ("asset_value",), "foir": ("monthly_income", "joint_income", "existing_emi"), "cibil_score": ("cibil_score",), "age_at_maturity": ("age_years",), "asset_age_at_end": ("vehicle_year",), "turnover_pct": ("yearly_sales",),
    "cost_pct": ("work_cost",), "months_paid": ("months_paid",), "experience_years": ("experience_years",),
}
LOWEST = {"monthly_income", "joint_income", "asset_value", "work_cost", "yearly_sales", "cibil_score", "months_paid", "experience_years", "vehicle_year"}  # of two documents, the careful figure is used
CO = "co-applicant"


def same_person(a: str, b: str) -> bool:
    """Ramesh Naidu, RAMESH K NAIDU and R Naidu are taken as one person. Ramesh Naidu and Suresh Naidu are not."""
    x, y = ([w for w in re.sub(r"[^a-z ]", " ", n.lower()).split() if w not in ("mr", "mrs", "ms", "shri", "smt", "sri", "dr")] for n in (a, b))
    if not x or not y:
        return False
    if len(x) > len(y):
        x, y = y, x
    left = list(y)
    for w in x:
        hit = next((v for v in left if v == w), None) or next((v for v in left if len(v) == 1 and w.startswith(v) or len(w) == 1 and v.startswith(w)), None)
        if not hit:
            return False
        left.remove(hit)
    return any(len(w) > 2 and w in y for w in x)


def _years(iso: str) -> int:
    d, t = date.fromisoformat(iso), date.today()
    return t.year - d.year - ((t.month, t.day) < (d.month, d.day))


def _whose(doc: dict, s: dict) -> str:
    """customer, co-applicant, or other when the name is somebody else's."""
    name, form = next((f["value"] for f in doc["found"] if f["key"] == "applicant_name"), None), sv.values(s).get("applicant_name")
    if not name or not form or same_person(name, form):
        return "customer"
    return CO if sv.values(s).get("joint_income") else "other"


def figures(s: dict) -> dict[str, list[dict]]:
    """Each figure on the form, with every document that states it."""
    out: dict[str, list[dict]] = {}
    for d in s.get("papers_read", []):
        who = _whose(d, s) if d.get("found") else "customer"
        if who == "other":
            continue
        for f in d.get("found", []):
            key, v = f["key"], f["value"]
            if key == "birth":
                key, v = "age_years", _years(v)
            elif key == "business_since":
                key, v = "experience_years", _years(v)
            if who == CO:
                if key != "monthly_income":
                    continue
                key = "joint_income"
            if key in PROOF:
                out.setdefault(key, []).append({"value": v, **_where(d, f)})
    return out


def _where(d: dict, f: dict) -> dict:
    return {"file": d["name"], "label": d.get("label", "Paper"), "page": f.get("page"), "line": f.get("line"), "where": f.get("where", ""), "words": f["words"], "note": f.get("note", ""), "photo": f.get("sure", 1) < 1, "unsure": f.get("sure", 1) < 0.7}


def _careful(key: str, xs: list[dict]) -> dict:
    return (min if key in LOWEST else max)(xs, key=lambda x: x["value"])


def _label(s: dict, key: str) -> str:
    return "Credit score" if key == "cibil_score" else sv.loan_of(s).label_of(key)


def _show(s: dict, key: str, v) -> str:
    return "" if v is None else str(v) if key == "cibil_score" else sv.show(sv.loan_of(s), key, v)


def _ask(keys) -> str:
    names = list(dict.fromkeys(TYPES[t][0].lower() if not TYPES[t][0].startswith("GST") else TYPES[t][0] for k in keys for t in PROOF.get(k, ())))
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1] if names else ""


_same = lambda t: re.sub(r"\W+", " ", t.lower()).strip()


async def _rules(domains) -> list[dict] | None:
    """The circulars' own sentences, or None when they can't be read now."""
    try:
        return [r for d in dict.fromkeys(domains) for r in await intelligence.rules(d)]
    except (intelligence.Refused, KeyError, ValueError):
        return None


def cite(policy: dict, cap: str, limit, book: list[dict] | None) -> dict | None:
    """The circular that sets this limit, and its sentence. Shown only if the sentence states the number and is really in that circular."""
    for p in policy["policies_against"]:
        rule, cid = p.get("rule", ""), str(p.get("circular_id", ""))
        if p.get("superseded") or p.get("hard_caps", {}).get(cap) != limit or cid.startswith(("DEFAULT/", "FALLBACK/")) or not re.search(rf"(?<![\d.]){re.escape(f'{limit:g}')}(?![\d]|\.\d)", rule.replace(",", "")):
            continue
        there = next((r for r in book or [] if r["circular"] == cid and _same(rule) in _same(r["rule"])), None)
        if there or book is None:
            return {"circular": cid, "title": p.get("title", ""), "rule": rule, "clause": (there or {}).get("clause", ""), "sentence": (there or {}).get("sentence"), "checked": bool(there)}
    return None


def _rule(book: list[dict] | None, rx: str) -> tuple[dict, re.Match] | None:
    for r in book or []:
        if m := re.search(rx, r["rule"], re.I):
            return r | {"checked": True}, m
    return None


def _text(cap: str, limit: float) -> str:
    return f"{'at most' if cap.startswith('max_') else 'at least'} {limit:g}{CHECKS[cap][2]}"


async def _policy(app: str, label: str, domain: str, a: dict) -> dict:
    return await bridge.get_bridge().evaluate(AppManifest(app_code=app, app_name=label, cluster="Servicing", sf_intel_domain=domain, query_credit_domain=False, candidate_actions=["APPROVE"]), label, a, "employee")


async def match(s: dict) -> dict:
    v = sv.variant_of(s)
    docs = [d for d in s.get("papers_read", []) if d.get("found") is not None]
    if not v:
        return {"status": "early" if docs else "none", "rows": [], "bad": 0, "ask": 0, "ok": 0, "others": [], "outside": _removed(s), "source": "circulars"}
    loan, form, a = sv.loan_of(s), sv.values(s), sv.attributes(s)
    policy = await bridge.get_bridge().evaluate(get_app(v.app), loan.label, a, "employee")  # the same call as the policy check, so both read the same circulars
    caps, seen, backup = policy["hard_caps"], figures(s), policy.get("source") == "fallback"
    used = {k: _careful(k, xs) for k, xs in seen.items()}
    asset = used.get("asset_value")
    # the loan once more, from the documents where they say something and from the form where they don't
    s2 = {**s, "fields": {**s["fields"], **{k: {"value": x["value"]} for k, x in used.items() if k in loan.fields}}, "bureau": {"score": used["cibil_score"]["value"]} if "cibil_score" in used else s["bureau"]}
    if asset and s.get("valued"):
        s2["valued"] = min(s["valued"], asset["value"])
    b, rows = sv.attributes(s2), []
    book = None if backup else await _rules([v.domain, "credit"])

    for cap in dict.fromkeys([*v.needs, *(c for c in caps if c in CHECKS and CHECKS[c][1] in FIGURE and a.get(CHECKS[c][1]) is not None)]):
        what, fig, unit = CHECKS[cap]
        if fig == "-":
            continue
        limit, inputs = caps.get(cap), [k for k in FIGURE.get(fig, ()) if k == "cibil_score" or k in loan.fields and not (k == "joint_income" and not form.get("joint_income"))]
        proved, said = [k for k in inputs if k in used], lambda x: "" if x is None else f"{x:g}{unit}"
        c = cite(policy, cap, limit, book) if limit is not None and not backup else None
        row = {"key": cap, "what": what, "limit": _text(cap, limit) if limit is not None else "", "form": said(a.get(fig)), "paper": said(b.get(fig)) if proved else "", "cite": c, "proof": [{"what": _label(s, k), "value": _show(s, k, used[k]["value"]), "form": _show(s, k, s["bureau"]["score"] if k == "cibil_score" and s["bureau"] else form.get(k)), **{x: used[k][x] for x in ("file", "label", "page", "line", "where", "words", "note", "photo", "unsure")}} for k in proved]}
        rest = [k for k in inputs if k not in used]
        breaks = lambda x: x is not None and limit is not None and (x > limit if cap.startswith("max_") else x < limit)
        if c is None:
            state, says = "nocover", "No circular could be shown for this limit. That is not a pass." if not backup else "The policy service is not answering, so a backup limit is in use. That is not a pass."
        elif proved and breaks(b.get(fig)):
            state, says = "bad", f"The documents give {said(b.get(fig))}. The circular allows {_text(cap, limit)}." + (f" The form says {said(a.get(fig))}." if a.get(fig) is not None and a.get(fig) != b.get(fig) else "")
        elif breaks(a.get(fig)):
            state, says = "bad", f"The form gives {said(a.get(fig))}. The circular allows {_text(cap, limit)}."
        elif a.get(fig) is None and not proved:
            state, says = "ask", "The form is not filled in far enough to check this."
        elif not inputs:
            state, says = "ok", f"{said(a.get(fig))}, from the loan that was asked for. The circular allows {_text(cap, limit)}."
        elif rest:
            state, says = "ask", f"{said(b.get(fig))} would be inside the limit, but {_list([_label(s, k).lower() if k != 'cibil_score' else 'the credit score' for k in rest])} {'has' if len(rest) == 1 else 'have'} no document yet. Add a {_ask(rest)}."
        else:
            state, says = "ok", f"The documents give {said(b.get(fig))}. The circular allows {_text(cap, limit)}."
        rows.append(row | {"state": state, "says": says})

    rows += await _papers(s, docs, book, seen, loan)
    # figures that differ from the form without breaking a limit
    for key, x in used.items():
        now = s["bureau"]["score"] if key == "cibil_score" and s["bureau"] else form.get(key)
        if now is not None and key in {*loan.fields, "cibil_score"} and _far(key, x["value"], now):
            rows.append({"key": "form_" + key, "what": f"{_label(s, key)}: the document and the form differ", "limit": "", "form": _show(s, key, now), "paper": _show(s, key, x["value"]), "cite": None, "state": "bad",
                         "says": f"{x['label']}: {_show(s, key, x['value'])}. Form: {_show(s, key, now)}.", "proof": [{"what": _label(s, key), "value": _show(s, key, x["value"]), "form": _show(s, key, now), **{k: x[k] for k in ("file", "label", "page", "line", "where", "words", "note", "photo", "unsure")}}]})
    others = [{"file": d["name"], "name": next(f["value"] for f in d["found"] if f["key"] == "applicant_name")} for d in docs if _whose(d, s) == "other"]
    rows.sort(key=lambda r: ("bad", "nocover", "ask", "ok").index(r["state"]))
    n = {k: sum(r["state"] == k for r in rows) for k in ("bad", "nocover", "ask", "ok")}
    return {"status": "none" if not docs else "bad" if n["bad"] or others else "nocover" if n["nocover"] else "ask" if n["ask"] else "ok", "rows": rows, "bad": n["bad"] + len(others), "ask": n["ask"] + n["nocover"], "ok": n["ok"], "others": others, "source": "backup" if backup else "circulars",
            "outside": list(dict.fromkeys([_low(r["what"]) for r in rows if docs and (r["state"] == "bad" and r["cite"] and r["proof"] or r["state"] == "nocover")])) + _removed(s)}


def _removed(s: dict) -> list[str]:
    """Taking away a document that was against policy does not take away the second signature."""
    return [f"{_low(p['label'])} that was removed" for p in s.get("papers_removed", []) if p["against"]]


def _low(label: str) -> str:
    return label if label.split()[0].isupper() else label[0].lower() + label[1:]


def _list(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _far(key: str, paper: float, form: float) -> bool:
    if key in ("cibil_score",):
        return abs(paper - form) > 20
    if key in ("age_years", "vehicle_year", "experience_years", "months_paid"):
        return abs(paper - form) > 1
    return abs(paper - form) > 0.1 * max(abs(form), 1)  # a tenth either way is normal for money


async def _papers(s: dict, docs: list[dict], book: list[dict] | None, seen: dict, loan) -> list[dict]:
    """The papers the circulars themselves ask for."""
    rows, kinds, form = [], {}, sv.values(s)
    for d in docs:
        if _whose(d, s) != "other":
            kinds.setdefault(d.get("kind"), []).append(d)
    proof = lambda d, f, value: {"what": FACTS[f["key"]][0], "value": value, "form": "", **_where(d, f)}

    def row(key, what, limit, c, state, says, proofs=(), paper=""):
        rows.append({"key": key, "what": what, "limit": limit, "form": "", "paper": paper, "cite": c, "state": state, "says": says, "proof": list(proofs)})

    if book is None:
        row("circulars", "Papers the circulars ask for", "", None, "nocover", "The circulars can't be read right now, so this could not be checked. That is not a pass.")
        return rows
    home = loan.group == PROPERTY
    legal, lawbook = (await _policy("LEGAL_TITLE", "Property title", "legal_title", {}), await _rules(["legal_title"])) if home else ({"policies_against": [], "hard_caps": {}}, [])
    for key, what, kind, rx in (("ec", "Encumbrance certificate", "encumbrance", r"encumbrance certificate covering at least (\d+) years"), ("search", "Legal search report", "title_report", r"(?:legal|title) search report covering at least (\d+) years")):
        got, years = _rule(book, rx) or _rule(lawbook, rx), legal["hard_caps"].get("min_title_years")
        if got:
            c, need = got[0], int(got[1].group(1))
        elif key == "search" and years is not None and legal.get("source") != "fallback" and (c := cite(legal, "min_title_years", years, lawbook)):
            need = int(years)
        else:
            continue
        all_ = [(d, f) for d in kinds.get(kind, []) for f in d["found"] if f["key"] == "covers_years"]
        if all_:
            d, f = max(all_, key=lambda x: x[1]["value"])
            ok = f["value"] >= need
            row(key, what, f"at least {need} years", c, "ok" if ok else "bad", f"It covers {f['value']} full years. The circular asks for at least {need}.", [proof(d, f, f"{f['value']} years")], f"{f['value']} years")
        else:
            row(key, what, f"at least {need} years", c, "ask", f"The {what.lower()} was added, but the years it covers could not be read. Look at it yourself." if kinds.get(kind) else f"No {what.lower()} was added. The circular asks for one covering at least {need} years.")
    if got := _rule(book, r"\bapproved plan\b.*\bmandatory\b"):
        have = kinds.get("plan")
        row("plan", "Approved plan", "", got[0], "ok" if have else "ask", "The approved plan was added. Its details are checked by the technical officer." if have else "No approved plan was added. The circular asks for one.")
    kyc = await _policy("LEAD_ONBOARDING_KYC", "Identity", "kyc_aml", {})
    limit = kyc["hard_caps"].get("max_address_proof_days")
    c = cite(kyc, "max_address_proof_days", limit, await _rules(["kyc_aml"])) if limit is not None and kyc.get("source") != "fallback" else None
    bills = [(d, f) for d in kinds.get("address_proof", []) for f in d["found"] if f["key"] == "bill_date"]
    if c and bills:
        d, f = max(bills, key=lambda x: x[1]["value"])
        age = (date.today() - date.fromisoformat(f["value"])).days
        row("address", "Age of the address proof", f"at most {limit:g} days", c, "ok" if age <= limit else "bad", f"It is {age} days old. The circular allows at most {limit:g} days.", [proof(d, f, f["value"])], f"{age} days")
    elif c:
        row("address", "Address proof", f"at most {limit:g} days old", c, "ask", f"No address proof with a date was added. The circular asks for one not more than {limit:g} days old.")
    # income on the slip against the bank statement
    pay = {t: [(d, f) for d in kinds.get(t, []) if _whose(d, s) == "customer" for f in d["found"] if f["key"] == "monthly_income"] for t in ("salary_slip", "bank_statement")}
    got = _rule(book, r"income documents are checked against bank statements")
    if got and pay["salary_slip"]:
        d, f = min(pay["salary_slip"], key=lambda x: x[1]["value"])
        if pay["bank_statement"]:
            d2, f2 = min(pay["bank_statement"], key=lambda x: x[1]["value"])
            ok = not _far("monthly_income", f2["value"], f["value"])
            row("income", "Salary slip against the bank statement", "", got[0], "ok" if ok else "bad", f"The slip says {sv.inr(f['value'])}. The bank statement shows {sv.inr(f2['value'])}.", [proof(d, f, sv.inr(f["value"])), proof(d2, f2, sv.inr(f2["value"]))], sv.inr(f2["value"]))
        else:
            row("income", "Salary slip against the bank statement", "", got[0], "ask", "There is a salary slip but no bank statement with the salary in it. The circular asks for both to be compared.")
    if form.get("joint_income") and (got := _rule(book, r"joins the loan.*own income papers")):
        have = seen.get("joint_income")
        row("joint", "Co-applicant's income papers", "", got[0], "ok" if have else "ask", f"The co-applicant's {_low(have[0]['label'])} was added." if have else "No income paper in the co-applicant's name was added. The circular asks for one.",
            [{"what": "Co-applicant's monthly income", "form": sv.inr(form["joint_income"]), **min(have, key=lambda x: x["value"]), "value": sv.inr(min(x["value"] for x in have))}] if have else ())
    return rows
