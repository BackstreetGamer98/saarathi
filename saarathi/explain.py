"""Says in plain words what is happening: for a loan, an account, a project, a dealer or a request.
It only describes. No limit, decision or signature depends on anything here."""
from __future__ import annotations

from saarathi.loans import CHECKS

ABOUT = {  # what each step is for, one plain sentence
    "kyc": "Makes sure the customer is who they say they are.", "title": "Makes sure the owner really owns the property, and nobody else has a claim on it.", "opinion": "A lawyer's view on whether the property is safe to lend against.",
    "rera": "Makes sure the building project is registered with the housing regulator.", "valuation": "Finds out what the property is really worth.", "mortgage": "Records that the property stands behind the loan until it is repaid.",
    "file": "Looks for missing signatures, stamps, empty boxes and pages that can't be read.",
}
AFTER = {  # requests on a running loan
    "close": "The customer pays the whole balance now and the loan ends.", "emi": "Makes the monthly payment smaller by adding months. The customer pays more interest in all.", "rate": "Gives a good customer a lower interest rate.",
    "review": "A yearly look at the business, to see if the loan is still safe.", "increase": "Gives the customer more money on the same loan. The EMI goes up.", "recheck": "Looks at the credit score again while the loan is running.",
    "complaint": "Records what went wrong for the customer, and what we will do about it.", "kyc": "Brings the customer's identity papers up to date.", "debit": "Collects a failed EMI again from the same bank account.",
    "visit": "Meets the customer at home or at work to talk about missed EMIs.", "settle": "The customer pays less than the balance and the loan ends. It stays on their credit record.",
    "notice": "A formal legal letter asking the customer to pay what is overdue.", "possession": "Takes back the property or vehicle, only after a legal notice.",
}
PROJECT = {"title": "Makes sure the builder owns the land.", "opinion": "A lawyer's view on whether the land and the approvals are in order.", "rera": "Makes sure the project is registered with the housing regulator.",
           "loan": "Decides how much to lend to the builder.", "payment": "Pays the builder, only as much as the finished work allows."}
DEALER = {"limit": "Decides the most this dealer may owe at any time.", "advance": "Lends the dealer money against vehicles standing in the yard."}
DO = {"kyc": "Check the customer's identity", "title": "Check who owns the property", "opinion": "Record the legal opinion", "rera": "Check the RERA registration", "valuation": "Value the property", "mortgage": "Confirm the mortgage is registered", "file": "Check the file"}
TOLD = ("close", "emi", "rate", "increase", "debit", "settle", "notice", "possession")  # the customer hears these and answers
PAID = {"close": "Records the payment and closes the loan", "settle": "Records the payment and closes the loan", "increase": "Releases the extra money"}
SENTENCE = {  # figure: (a sentence about this loan, how the limit is said)
    "ltv": ("The loan is {a}% of the price.", "Up to {l}% is allowed."), "foir": ("EMIs would take {a}% of the monthly income.", "Up to {l}% is allowed."), "cibil_score": ("The credit score is {a}.", "At least {l} is needed."),
    "tenure_years": ("The loan runs for {a} years.", "Up to {l} years is allowed."), "asset_age_at_end": ("The vehicle or machine will be {a} years old when the loan ends.", "Up to {l} years is allowed."),
    "age_at_maturity": ("The customer will be {a} years old when the loan ends.", "Up to {l} years is allowed."), "loan_lakh": ("The loan is ₹{a} lakh.", "Up to ₹{l} lakh is allowed."), "turnover_pct": ("The loan is {a}% of one year's sales.", "Up to {l}% is allowed."),
    "cost_pct": ("The loan pays {a}% of the cost of the work.", "Up to {l}% is allowed."), "months_paid": ("{a} months have been repaid so far.", "At least {l} are needed."), "experience_years": ("The business is {a} years old.", "At least {l} years are needed."),
}


def numbers(attrs: dict, caps: dict) -> list[dict]:
    """This loan's own figures beside the limits from the circulars, strictest limit first when there are two."""
    best: dict[str, tuple[str, float]] = {}
    for cap, limit in caps.items():
        if cap not in CHECKS or CHECKS[cap][1] not in SENTENCE or attrs.get(CHECKS[cap][1]) is None:
            continue
        fig, up = CHECKS[cap][1], cap.startswith("max_")
        if fig not in best or (limit < best[fig][1] if up else limit > best[fig][1]):
            best[fig] = (cap, limit)
    out = []
    for fig, (cap, limit) in best.items():
        a, up = attrs[fig], cap.startswith("max_")
        said, rule = SENTENCE[fig]
        out.append({"key": fig, "label": CHECKS[cap][0], "actual": a, "limit": limit, "most": up, "unit": CHECKS[cap][2], "ok": a <= limit if up else a >= limit, "says": said.format(a=f"{a:g}"), "rule": rule.format(l=f"{limit:g}")})
    return out


def end(text: str) -> str:
    """People's own words, closed with a full stop."""
    text = text.strip()
    return text if not text or text[-1] in ".!?" else text + "."


def _names(xs: list[str]) -> str:
    low = [x if x.split()[0].isupper() else x[0].lower() + x[1:] for x in xs]
    return low[0] if len(low) == 1 else ", ".join(low[:-1]) + " and " + low[-1]


def _step(label: str, who: str, state: str) -> dict:
    return {"label": label, "who": who, "state": state}


def case(v: dict, inr) -> dict:
    """The story of one loan: the steps, what is happening now, whose turn it is and what comes next."""
    stage, left, first, checks = v["stage"], v["checks_left"], v.get("first_signature"), v["checks"]
    e = v["session"]["eligibility"]
    broken = list(dict.fromkeys([i["what"] for i in e["issues"]])) + [f"no circular covers {x[0].lower() + x[1:]}" for x in e["not_covered"]]
    papers = v["match"]["outside"]
    broken += [f"the documents ({_names(papers)})"] if papers else []
    turn = [{"role": k["turn"], "do": f"Sign the {k['label'].lower()}" if k["state"] == "first" else "Fix the file" if k["key"] == "file" and k["state"] == "waiting" else DO[k["key"]], "check": k["key"]} for k in checks if k["turn"] and k["open"]]
    unpaid = next((p for p in v["parts"] if not p["paid"]), None)
    if stage == "credit":
        if left:
            now, then = f"The form is complete. Before anyone can approve the loan, {'this must be finished' if len(left) == 1 else 'these must be finished'}: {_names(left)}.", "Then the credit manager decides."
        else:
            now, then = ("Every check is finished. " if checks else "") + ("The loan is outside policy: " + _names(broken) + "." if broken or e["hard"] else "The loan is inside every limit."), "Two people must sign: the credit manager, then the senior credit head." if broken else "After approval, the field officer reads the terms to the customer."
            turn.append({"role": "credit", "do": "Decide on the loan"})
    elif stage == "senior":
        now, then = "The credit manager signed. " + (f"This loan is outside policy ({_names(broken)}), so a second person must agree." if broken else "A second person must agree."), "If the senior credit head agrees, the field officer reads the terms to the customer."
        turn.append({"role": "senior", "do": "Agree, or choose something inside policy"})
    elif stage == "rejected":
        now, then = end(f"This loan was not approved. {v.get('reason') or ''}"), "Nothing more happens on this loan."
        turn = []
    else:
        amount = inr(v["sanction"]["sanctioned_amount"])
        if stage == "terms":
            now, then = f"Approved for {amount}. The customer has not heard the terms yet.", "When the customer has understood the terms, the CPC team checks the papers and releases the money."
            turn.insert(0, {"role": "officer", "do": "Read the terms to the customer"})
        elif stage == "final":
            now, then = "The customer heard the terms. The papers are checked one last time before any money goes out.", "When everything is ticked, the CPC team releases the money."
            if "cpc" not in [t["role"] for t in turn]:
                turn.append({"role": "cpc", "do": "Check the papers and release the money"})
        elif stage == "building":
            paid = sum(1 for p in v["parts"] if p["paid"])
            now, then = f"The money is paid in stages, as the building goes up. {paid} of {len(v['parts'])} payments have been made.", f"The next payment is {inr(unpaid['amount'])}, after {unpaid['work_needed']}% of the work is done."
            if unpaid["ready"]:
                turn.append({"role": "cpc", "do": f"Release {inr(unpaid['amount'])}"})
        else:
            now, then = f"{amount} was approved and the release is recorded. The loan now has an account." + (" The mortgage still has to be registered, now that the earlier lender is paid." if turn else ""), "EMIs, requests and papers still due are under Loan accounts."
        if unpaid and not unpaid["ready"] and not v["project"] and stage in ("final", "building"):
            turn.append({"role": "technical", "do": f"Visit the site and certify the {unpaid['name'].lower()}", "check": "work"})
    order = [("details", "Details taken", "Field officer")] + ([("checks", "Checks", "Legal and technical" if any(k["role"] == "legal" for k in checks) else "Field officer")] if checks else []) + [("credit", "Decision", "Credit manager")]
    if stage == "senior" or first:
        order.append(("senior", "Second signature", "Senior credit head"))
    order += [("terms", "Terms explained", "Field officer"), ("final", "Final check", "CPC team"), ("paid", "Money paid", "CPC team")]
    at = {"credit": "checks" if left else "credit", "building": "paid", "released": "end", "rejected": "senior" if first else "credit"}.get(stage, stage)
    keys = [k for k, _, _ in order] + ["end"]
    steps = [_step(label, who, "done" if i < keys.index(at) else ("stopped" if stage == "rejected" else "now") if k == at else "later") for i, (k, label, who) in enumerate(order)]
    return {"steps": steps, "now": now, "turn": turn, "then": then}


# ---------------------------------------------------------------- steps shared by requests, projects, dealers and new kinds of request
def path(asker: str, role: str, told: bool = False, paid: str = "") -> list[dict]:
    """Who does what, in order. `when` says which state of the request each step belongs to."""
    out = [{"role": asker, "do": "Fills it in", "when": ["", "waiting"]}]
    if role == asker:
        out[0]["when"].append("checked")
        out[0]["do"] = "Fills it in and decides"
    else:
        out.append({"role": role, "do": "Decides", "when": ["checked"]})
    out.append({"role": "senior", "do": "Also signs, but only if it is outside policy", "when": ["first"]})
    if told:
        out.append({"role": asker, "do": "Explains it to the customer and records the answer", "when": ["approved"]})
    if paid:
        out.append({"role": "cpc", "do": paid, "when": ["agreed", "cleared"]})
    return out


def account(v: dict, inr) -> dict:
    a, turn = v["account"], []
    names = {k["key"]: k["label"] for k in v["kinds"]}
    for q in v["requests"]:
        if q["turn"]:
            turn.append({"role": q["turn"], "do": names[q["kind"]] + {"checked": ": decide", "first": ": agree and sign", "waiting": ": answer what was asked", "approved": ": explain it to the customer", "agreed": ": record the payment"}.get(q["state"], ""), "check": q["kind"]})
    for r in v["waiting_for"]:
        if r not in [t["role"] for t in turn]:
            do, check = {"cpc": ("Collect the papers still due", ""), "service": ("Ask for a lower EMI for this customer", "emi") if a["hardship"] else ("Do the yearly review", "review") if a["review_due"] else ("Look at this account", "")}.get(r, ("Look at this account", ""))
            turn.append({"role": r, "do": do} | ({"check": check} if check else {}))
    if a["overdue"] and a["state"] == "open" and not a["hardship"] and "collector" not in [t["role"] for t in turn] and not any(t["role"] == "service" for t in turn):
        turn.append({"role": "collector", "do": "Call the customer about the missed EMIs", "check": "call"})
    if a["state"] != "open":
        now, then = {"closed": "The loan was closed early.", "settled": "The loan was settled for less than the balance.", "finished": "The loan is paid in full."}[a["state"]], "The CPC team gives the original papers back to the customer." if any(not i["done"] for i in v["closing"]) else "All the papers are back with the customer."
    elif a["overdue"]:
        now = f"{a['overdue']} EMI{'s were' if a['overdue'] > 1 else ' was'} missed. {inr(a['due'])} is overdue." + (" The customer asked for help, so legal steps are stopped." if a["hardship"] else "")
        then = "The service officer looks for an EMI the customer can pay." if a["hardship"] else "The collections officer calls the customer first. Legal steps come last, and only after a notice."
    else:
        now, then = f"The loan is being repaid on time. {a['left']} of {a['months']} EMIs are left." + (" No new money can be given, after the last review." if a["frozen"] else ""), "Nothing is needed unless the customer asks for something."
    return {"steps": [], "now": now, "turn": turn, "then": then}


def desk(p: dict, waiting: list[str], now: str, then: str, other: dict[str, str]) -> dict:
    """Projects, dealers and new kinds of request: who has something to do on which step."""
    turn = []
    for k in p["kinds"]:
        s = (p["items"].get(k["key"]) or {}).get("state")
        who, do = {"checked": (k["role"], "decide"), "first": ("senior", "agree and sign"), "waiting": (k["filled_by"], "answer what was asked")}.get(s, (k["filled_by"], "fill it in") if not s and k["open"] else (None, ""))
        if who in waiting and not (not s and who in other):  # nothing started yet: the page says it better
            turn.append({"role": who, "do": f"{k['label']}: {do}", "check": k["key"]})
    for r in waiting:
        if r not in [t["role"] for t in turn]:
            do, _, check = other.get(r, "Look at this").partition("|")  # "what to do|the step it starts on"
            turn.append({"role": r, "do": do} | ({"check": check} if check else {}))
    return {"steps": [], "now": now, "turn": turn, "then": then}


WORDS = {  # hard words that staff meet, in plain English
    "Risk grade": "How safe a loan looks, from A to D, worked out from how far it is from each limit and whether the documents prove it. It only explains. People decide.",
    "KYC": "Know your customer: papers that prove who the customer is.",
    "RERA": "The government body that registers building projects and protects buyers.",
    "CERSAI": "The national register of mortgages. Filing there tells every lender that the property stands behind this loan.",
    "CPC": "The central team that checks papers and releases money.",
    "EMI": "The fixed amount the customer pays every month.",
    "Loan to value": "How much of the price we lend. 75% means the customer pays 25% from their own money.",
    "NOC": "A letter from the earlier lender saying nothing is owed to them any more.",
    "e-NACH": "The customer’s permission for the EMI to leave their bank account by itself every month.",
    "RC": "The vehicle’s registration certificate.",
    "GST": "Tax added to a fee.",
    "circular": "A written rule from head office. Every limit here comes from one.",
    "Mortgage": "The customer keeps the property, but we can claim it if the loan is not repaid.",
    "Outside policy": "At least one number breaks a limit. It can still go ahead, but only if two people sign.",
    "Credit score": "A number from 300 to 900 that shows how well someone repaid loans before. Higher is better.",
    "Balance": "What the customer still has to repay.",
    "Settle": "Ending a loan for less than what is owed.",
}
