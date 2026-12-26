"""Answers a staff member's question about one record, from the record itself. No AI model, nothing leaves this computer,
and nothing is changed: asking it to approve or pay gets a polite no. Questions may be in English, Tamil, Telugu or Hindi; answers are in English."""
from __future__ import annotations

import re

from saarathi import service as sv
from saarathi.explain import DO, WORDS
from saarathi._detect import normalize

ASKS = {  # what the question is about; the first match wins
    "act": r"^\s*(?:please |can you |now |saarathi,? )*(?:approve|reject|release|sign|pay|transfer|delete|cancel|send the money|clear)\b(?!.*\?)|\b(?:approve|release|reject|sign) (?:it|this|the (?:loan|money))(?: now| for me| please)*\s*[.!]?$",
    "grade": r"\brisk\b|\bgrade\b|\bhow safe\b|\bstrengths?\b|\bconcerns?\b|\bweak",
    "most": r"how much (?:more )?(?:can|could|should) (?:we|i) (?:lend|give|approve)|(?:maximum|highest|most|biggest)\b.*(?:loan|lend|amount)|గరిష్ట|எவ்வளவு.*தர முடியும்|कितना.*दे सकते",
    "waiting": r"\bwaiting\b|\bstuck\b|\bdelay|\bpending\b|\bhold(?:ing)?\b|whose (?:turn|job)|who (?:has|is|must|should|needs|acts?|does)\b(?!.*(?:approv|sign|decid)ed)|why.*(?:here|not (?:moving|paid|released|approved|done))|ఎందుకు ఆగ|ఎవరి దగ్గర|ఎవరు|పెండింగ్|ஏன்.*(?:நிற்|நின்|தாமத)|யாரிடம்|யார்|பெண்டிங்|क्यों.*(?:रुक|अटक)|किसके पास|कौन|पेंडिंग",
    "me": r"\b(?:should|must|do|can) i\b|\bmy (?:turn|job|part)\b|నేను ఏ|நான் என்ன|मुझे क्या|मैं क्या",
    "next": r"\bnext\b|\bafter (?:this|that)\b|\bwhen (?:will|does|do|is|can)\b|తర్వాత|ఎప్పుడు|அடுத்த|எப்போது|आगे|इसके बाद|\bकब\b",
    "decided": r"who .*(?:approved|signed|decided|rejected)|(?:reason|why).*(?:approved|rejected|turned down|declined)",
    "policy": r"\bpolicy\b|\blimits?\b|\brules?\b|\ballowed\b|\boutside\b|\binside\b|second signature|two (?:people|signatures)|why.*senior|circular|నిబంధన|பாலிசி|விதி|नियम|पॉलिसी",
    "fee": r"\bfees?\b|\bcharges?\b|\bgst\b|\breceive\b|in hand|ఫీజు|கட்டணம்|फीस|शुल्क",
    "rate": r"interest|\brate\b|వడ్డీ|வட்டி|ब्याज",
    "emi": r"\bemis?\b(?!.*(?:share|income|%))|instal?ment|monthly payment|ఈఎంఐ|ఇఎంఐ|కిస్తీ|தவணை|இஎம்ஐ|किस्त|ईएमआई",
    "papers": r"\bpapers?\b|documents?|statement|\bdiffer|పత్రా|డాక్యుమెంట్|ஆவண|दस्तावेज|कागज",
    "overdue": r"overdue|missed|\blate\b|\bdue\b|బాకీ ఉన్న|நிலுவை|बकाया",
    "balance": r"balance|outstanding|left to (?:pay|repay)|\bowed?\b|\bowes\b|బ్యాలెన్స్|மீதி|बाकी",
    "note": r"\bvisit(?:ed)?\b|\bnotes?\b|విజిట్|விசிட்|विज़िट|विजिट",
    "checks": r"\bchecks?\b|\bcleared\b",
    "amount": r"how much|\bamount\b|loan size|ఎంత|எவ்வளவு|कितन",
    "what": r"what(?:'s| is) (?:this|happening|going on)|explain|summar|tell me about|status|ఏమిటి|என்ன நடக்க|क्या हो रहा|स्थिति",
}
CHECKS = {"kyc": r"identity|\bkyc\b", "title": r"\btitle\b|\bowner", "opinion": r"opinion|lawyer", "rera": r"\brera\b", "valuation": r"valuation|valuer|\bworth\b|value of", "mortgage": r"mortgage|cersai", "file": r"file check|\bthe file\b"}
FIGURES = {"ltv": r"loan to value|\bltv\b|share of the price", "foir": r"\bfoir\b|share of (?:the )?income|income going", "cibil_score": r"\bscore\b|cibil", "tenure_years": r"how (?:long|many (?:years|months))|loan period|tenure", "age_at_maturity": r"\bage\b.*\bend|\bold\b.*\bend"}
STATE = {"todo": "has not been started", "checked": "is filled in but not decided", "waiting": "is waiting for more", "first": "needs the senior credit head's signature", "cleared": "is cleared", "rejected": "was not acceptable"}
TRY = {"case": ["Do the documents match the policy?", "Why is it waiting?", "What happens next?", "Is it inside policy?", "How much is the EMI?"], "account": ["What happens next?", "Is anything overdue?", "How much is left to pay?"], "project": ["Why is it waiting?", "What happens next?"], "dealer": ["Why is it waiting?", "How much is owed?"], "request": ["Why is it waiting?", "What happens next?"]}


def _waiting(v: dict, user: dict, people: dict) -> str:
    turn = v["story"]["turn"]
    if not turn:
        return "It is not waiting for anyone. " + v["story"]["now"]
    said = [f"{'you' if t['role'] == user['role'] else people[t['role']]['name'] + ', the ' + sv_low(people[t['role']]['title'])}: {t['do'][0].lower() + t['do'][1:]}" for t in turn]
    return v["story"]["now"] + " It is waiting for " + "; and ".join(said) + "."


def sv_low(title: str) -> str:
    return title if title.split()[0].isupper() else title[0].lower() + title[1:]


def _me(v: dict, user: dict, people: dict) -> str:
    mine = [t["do"] for t in v["story"]["turn"] if t["role"] == user["role"]]
    return "Now you: " + "; ".join(x[0].lower() + x[1:] for x in mine) + "." if mine else "Nothing for you to do now. " + _waiting(v, user, people)


def _proof(r: dict) -> str:
    """Where a line comes from: the document, and the circular."""
    at = "; ".join(f"{p['file']}, page {p['page']}, line {p['line']}" if p.get("page") and p.get("line") else p["file"] for p in r["proof"])
    said = ", ".join(filter(None, [at, r["cite"] and r["cite"]["circular"]]))
    return f" [{said}]" if said else ""


def _policy(v: dict) -> str:
    bad = [n for n in v.get("numbers", []) if not n["ok"]]
    gaps = v["session"]["eligibility"]["not_covered"]
    hard, papers = v["session"]["eligibility"]["hard"], v["match"]["outside"]
    if papers and v["stage"] in ("credit", "senior"):
        rest = "" if bad or gaps or hard else " The form itself is inside every limit."
        return f"The customer's documents are outside policy: {', '.join(papers)}.{rest} It can go ahead only if the credit manager and the senior credit head both sign."
    if gaps and not bad and not hard:
        return f"It can't be called inside policy, because no circular covers {', '.join(g[0].lower() + g[1:] for g in gaps)}. Two people must sign: the credit manager and the senior credit head."
    if not bad and not gaps and not hard:
        return "Yes, it is inside every limit. " + " ".join(f"{n['says']} {n['rule']}" for n in v["numbers"][:3])
    out = [f"{n['says']} {n['rule']}" for n in bad] + [f"Not met: {x}." for x in hard] + ([f"No circular covers {', '.join(g.lower() for g in gaps)}."] if gaps else [])
    return "It is outside policy. " + " ".join(out) + " It can go ahead only if the credit manager and the senior credit head both sign."


def _most(v: dict) -> str:
    """The largest amount, up to what was asked, that stays inside every limit over the same period."""
    c, s = sv._case(v["case_id"])
    asked, months, caps = v["asked"]["amount"], v["asked"]["months"], c["result"]["caps"]

    def inside(amount: int) -> bool:
        a = sv.attributes({**s, "fields": {**s["fields"], "loan_amount": {"value": amount}}})
        if a.get("ltv") and a.get("asset_value") and s["loan"] != "topup":
            a["ltv"] = 100 * amount / a["asset_value"]  # not rounded: 80.04% is over an 80% limit
        return not sv.breaches(a, caps)
    if inside(asked):
        return f"The full {sv.inr(asked)} the customer asked for is inside every limit over {months} months."
    low, high = 0, asked // 1000
    while low < high:
        mid = (low + high + 1) // 2
        low, high = (mid, high) if inside(mid * 1000) else (low, mid - 1)
    return f"Up to {sv.inr(low * 1000)} stays inside every limit over {months} months. The customer asked for {sv.inr(asked)}." if low else "A smaller amount does not fix it, because the problem is not the amount. " + _policy(v)


def _case(topic: str | None, q: str, v: dict, user: dict, people: dict) -> tuple[str, str] | None:
    done, who = v.get("sanction"), lambda i: next((p["name"] for p in people.values() if p["id"] == i), i or "someone")
    check = next((k for k in v["checks"] if re.search(CHECKS.get(k["key"], "$^"), q, re.I)), None)
    if check and topic not in ("act", "most", "policy", "next"):
        told = f"The {check['label'] if check['label'].split()[0].isupper() else check['label'].lower()} {STATE[check['state']]}. {check['about']}"
        if check["state"] in ("cleared", "rejected") and check["decided_by"]:
            told += f" {who(check['decided_by'])} decided it."
        elif check["turn"]:
            told += f" It is with {people[check['turn']]['name']}."
        elif not check["before_approval"]:
            told += " It is done after the loan is approved."
        return told + (f" Reason given: {check['reason']}" if check["reason"] else ""), "Checks"
    if topic == "policy" and re.search(ASKS["papers"], q, re.I):
        topic = "papers"
    figure = None if topic == "papers" else next((n for n in v["numbers"] if re.search(FIGURES.get(n["key"], "$^"), q, re.I)), None)
    if figure and topic not in ("act", "most"):
        return f"{figure['says']} {figure['rule']} {'That is fine.' if figure['ok'] else 'That is outside the limit.'}", "This loan in numbers"
    if topic == "grade":
        g = v["grade"]
        return (f"Risk grade {g['grade']}. {g['says']} " + " ".join((g["outside"] + g["care"] + g["good"])[:4]) + " The grade only explains. People decide." if g["grade"] else g["says"]), "Credit note"
    if topic == "most":
        return _most(v), "The limits from the circulars"
    if topic == "policy":
        return _policy(v), "The limits from the circulars"
    if topic == "decided":
        if done or v["stage"] == "rejected":
            first = v.get("first_signature")
            return f"{who(v.get('decided_by'))} signed{' after ' + who(first['by']) if first else ''}." + (f" Reason: {v['reason']}" if v.get("reason") else " No reason was written."), "The decision"
        return "Nobody has decided yet. " + _waiting(v, user, people), "The decision"
    if topic == "fee":
        f = v.get("fee")
        return (f"The processing fee is {sv.inr(f['fee'])}, and GST is {sv.inr(f['tax'])}. The customer receives {sv.inr(f['net'])}." if f else "The fee is worked out when the loan is approved." if not done else "No circular gives a fee for this loan, so nothing is taken off."), "The sanction letter"
    if topic == "rate":
        return (f"{done['rate_pct']}% a year. It is a practice rate." if done else "The rate is set when the loan is approved."), "The sanction letter"
    if topic == "emi":
        if done:
            return f"About {sv.inr(sv.emi(done['sanctioned_amount'], done['rate_pct'], done['tenure_months']))} a month for {done['tenure_months']} months.", "The approved loan"
        share = next((n for n in v["numbers"] if n["key"] == "foir"), None)
        return "The exact EMI is known when the loan is approved." + (f" With the EMIs paid now, it would take {share['actual']:g}% of the monthly income." if share else ""), "This loan in numbers"
    if topic == "note":
        n = v.get("visit_note")
        if not n:
            return "No visit note has been added.", "Visit note"
        odd = [f"{r['what']}: the note says {r['note']}, the form says {r['form']}" for r in n["rows"] if not r["ok"]] + [f["text"] for f in n["flags"] if not f["good"]]
        return "To look at: " + "; ".join(odd) + "." if odd else "The visit note agrees with the form.", "Visit note"
    if topic == "papers":
        m = v["match"]
        odd = [r["says"] + _proof(r) for r in m["rows"] if r["state"] == "bad"] + [f"{o['file']} is in another name: {o['name']}." for o in m["others"]] + [f"{f['what']}: {f['value']}." for f in v["evidence"]["facts"] if not f["ok"]]
        open_ = [r["what"].lower() for r in m["rows"] if r["state"] in ("ask", "nocover")]
        return ("No documents were added for this loan." if not v["evidence"]["files"] else "To look at: " + " ".join(odd) if odd else "Nothing in the documents goes against the form or the circulars." if open_ else "The documents agree with the form and the circulars.") + (f" Not proved yet: {', '.join(open_)}." if v["evidence"]["files"] and open_ else ""), "Documents against policy"
    if topic == "checks":
        if not v["checks"]:
            return "This loan has no checks.", "Checks"
        left = [k["label"].lower() for k in v["checks"] if k["state"] != "cleared"]
        return ("Every check is cleared." if not left else f"{len(v['checks']) - len(left)} of {len(v['checks'])} are cleared. Still open: {', '.join(left)}."), "Checks"
    for f in v["session"]["fields"]:  # any other line on the form
        words = [w for w in re.findall(r"[a-z]{3,}", f["label"].lower()) if w not in ("the", "now", "paid", "for", "emis", "emi", "type", "customer", "loan", "needed", "monthly", "what", "over")]
        if f["value"] is not None and words and any(re.search(rf"\b{w}", q, re.I) for w in words) and topic in (None, "amount", "what"):
            return f"{f['label']}: {sv.inr(f['value']) if f['kind'] == 'money' else f['value']}.", "The customer's details"
    if topic == "amount":
        return f"The customer asked for {sv.inr(v['asked']['amount'])} over {v['asked']['months']} months." + (f" {sv.inr(done['sanctioned_amount'])} was approved over {done['tenure_months']} months." if done else ""), "The loan"
    return None


def _account(topic: str | None, q: str, v: dict, user: dict, people: dict) -> tuple[str, str] | None:
    a = v["account"]
    if topic in ("balance", "amount"):
        return f"{sv.inr(a['balance'])} is left to repay" + (f", over {a['left']} months." if a["state"] == "open" else "."), "The account"
    if topic == "overdue":
        return (f"Yes. {a['overdue']} EMI{'s' if a['overdue'] > 1 else ''}, {sv.inr(a['due'])}, {a['dpd']} days late." if a["overdue"] else "No, nothing is overdue."), "The account"
    if topic == "papers":
        due = [p["label"] for p in a["after"] if not p["got"]]
        return ("Still due: " + ", ".join(due) + "." if due else "No papers are due."), "Papers still due"
    k = next((k for k in v["kinds"] if any(re.search(rf"\b{w}", q, re.I) for w in KIND.get(k["key"], ()))), None)
    if k:
        return f"{k['label']}: {k['about']} {people[k['asker']]['name']} starts it and {people[k['role']]['name']} decides.", "Requests"
    if topic == "emi":
        return f"{sv.inr(a['emi'])} a month, {a['left']} of {a['months']} left.", "The account"
    if topic == "rate":
        return f"{a['rate']}% a year, {'floating' if a['floating'] else 'fixed'}.", "The account"
    return None


KIND = {"close": ("clos",), "emi": ("lower.{0,12}emi", "smaller.{0,12}emi", "reduce.{0,12}emi"), "rate": ("lower.{0,16}rate", "reduce.{0,16}rate"), "increase": ("lend more", "more money", "top.?up"), "complaint": ("complain",), "kyc": ("kyc",), "settle": ("settle",), "notice": ("notice",), "possession": ("possession", "take the (?:property|vehicle)"), "visit": ("visit",)}


def answer(kind: str, v: dict, question: str, user: dict, people: dict) -> dict:
    """`people` is role: person. The answer always names the part of the record it came from."""
    q = re.sub(r"\bhow old is (?:the |this )?(?:customer|he|she|they)\b(?!.*end)", "what is the age", normalize(question).strip(), flags=re.I)
    say = lambda text, source: {"answer": text, "source": source, "known": True}
    if len(q) < 2:
        raise sv.Problem("Ask a question first.", 422)
    word = next((w for w in sorted(WORDS, key=len, reverse=True) if re.search(rf"(?:what(?:'s| is| are| does)|meaning of|explain)\s+(?:an? |the |by )?{re.escape(w)}s?(?:\s+means?)?\s*\??$", q, re.I)), None)
    if word and re.search(rf"\bthe {re.escape(word)}", q, re.I) and word in ("Credit score", "Loan to value", "Balance", "EMI", "Mortgage") and "mean" not in q.lower():
        word = None  # "what is the credit score" is about this customer
    if word:
        return say(WORDS[word], "Words used here")
    topic = next((t for t, rx in ASKS.items() if re.search(rx, q, re.I)), None)
    if topic == "act":
        return say("I can only explain. A person has to do that on the screen, and sign for it. " + _waiting(v, user, people), "How Saarathi works")
    got = _case(topic, q, v, user, people) if kind == "case" else _account(topic, q, v, user, people) if kind == "account" else None
    if got:
        return say(*got)
    s = v["story"]
    if topic == "waiting":
        return say(_waiting(v, user, people), "What is happening")
    if topic == "me":
        return say(_me(v, user, people), "What is happening")
    if topic == "next":
        return say(s["then"], "What is happening")
    if topic in ("what", "amount", "balance", "overdue", "checks", "policy", "decided"):
        return say(f"{s['now']} {s['then']}", "What is happening")
    return {"answer": "I can't find that in this record. Try one of these, or ask about policy in general.", "source": "", "known": False}


assert set(CHECKS) == set(DO)
