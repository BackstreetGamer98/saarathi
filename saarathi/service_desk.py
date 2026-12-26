"""Loan accounts after the money is paid out, and who decides what the customer asks for.
  service officer  takes every request; decides closing amounts, complaints and KYC
  credit manager   decides changes to the EMI or the interest rate
  collections      an officer calls, visits and retries failed EMIs; the collections head decides settlements, notices and possession
  senior head      must also agree when a limit is broken, no circular covers it, or the request is a serious one
  CPC              records the closing payment and the return of the papers
Nothing that changes what a customer pays takes effect until it was read to them and they agreed."""
from __future__ import annotations

import json
import time
from datetime import date, timedelta

from config.db import get_db
from saarathi import explain as ex
from saarathi import service as sv
from saarathi import recovery as re_
from saarathi import servicing as se
from saarathi.languages import CONTACT, SERVICE_TERMS
from saarathi.loans import PROPERTY
from saarathi.property import HOLD
from workflow import ledger

ALL = se.KINDS | re_.STEPS
MONEY = (*se.TALKS, "settle")  # one change to what the customer pays at a time
TOLD = (*se.TALKS, *re_.ANSWERS)  # something still has to happen after these are signed
WAITS = {"senior": "senior credit head", "credit": "credit manager", "service": "service officer", "collector": "collections officer", "collhead": "collections head"}
OPEN = ("checked", "waiting", "first", "approved", "agreed")


def init() -> None:
    get_db().execute("CREATE TABLE IF NOT EXISTS saarathi_accounts(case_id TEXT PRIMARY KEY, body TEXT NOT NULL)")
    get_db().execute("CREATE TABLE IF NOT EXISTS saarathi_requests(id INTEGER PRIMARY KEY, case_id TEXT NOT NULL, kind TEXT NOT NULL, is_open INTEGER NOT NULL, body TEXT NOT NULL)")
    get_db().execute("CREATE UNIQUE INDEX IF NOT EXISTS saarathi_one_open ON saarathi_requests(case_id, kind) WHERE is_open=1")


def _does(key: str):
    return re_ if key in re_.STEPS else se


def _asker(key: str) -> str:
    return "collector" if key in re_.STEPS else "service"


def _account(case_id: str) -> tuple[dict, dict, dict]:
    c, s = sv._case(case_id)
    if sv.stage(c) != "released":
        raise sv.Problem("This loan has not been paid out yet, so it has no account.", 404)
    r = get_db().execute("SELECT body FROM saarathi_accounts WHERE case_id=?", (case_id,)).fetchone()
    if r:
        return re_.new_fields() | se.WATCH | {"score": s["bureau"]["score"], "after": [], "opened": date.today().isoformat()} | json.loads(r["body"]), c, s
    d = c["committed"]["downstream"]["sanction_letter_summary"]
    acc = se.open_account(case_id, d["sanctioned_amount"], d["rate_pct"], d["tenure_months"], sv.loan_of(s).group == PROPERTY)
    acc |= {"score": s["bureau"]["score"], "opened": date.today().isoformat(), "after": [{"key": k, "label": label, "limit": limit, "got": None, "reminded": 0} for k, label, limit in se.after_papers(s["loan"], sv.values(s).get("home_use", ""))]}
    _save(acc)
    return acc, c, s


def _save(acc: dict) -> None:
    get_db().execute("INSERT INTO saarathi_accounts(case_id, body) VALUES(?,?) ON CONFLICT(case_id) DO UPDATE SET body=excluded.body", (acc["case_id"], json.dumps(acc)))


def _requests(case_id: str) -> list[dict]:
    return [json.loads(r["body"]) | {"id": r["id"]} for r in get_db().execute("SELECT id, body FROM saarathi_requests WHERE case_id=? ORDER BY id DESC LIMIT 60", (case_id,))]


def _open(case_id: str, kind: str) -> dict | None:
    return next((q for q in _requests(case_id) if q["kind"] == kind and q["state"] in OPEN), None)


def _put(case_id: str, q: dict) -> None:
    body = json.dumps({k: v for k, v in q.items() if k != "id"}, ensure_ascii=False)
    if q.get("id"):
        get_db().execute("UPDATE saarathi_requests SET is_open=?, body=? WHERE id=?", (int(q["state"] in OPEN), body, q["id"]))
    else:
        get_db().execute("INSERT INTO saarathi_requests(case_id, kind, is_open, body) VALUES(?,?,1,?)", (case_id, q["kind"], body))


def _seen(acc: dict, s: dict) -> dict:
    """The account with what else is going on, for the fair-treatment rules."""
    return acc | {"group": sv.loan_of(s).group, "emi_open": bool(_open(acc["case_id"], "emi")), "complaint_open": bool(_open(acc["case_id"], "complaint"))}


def _kind(key: str) -> se.Check:
    if key not in ALL:
        raise sv.Problem("That request does not exist.", 404)
    return ALL[key]


def _turn(q: dict) -> str:
    """Whose turn it is on an open request."""
    return {"checked": ALL[q["kind"]].role, "waiting": _asker(q["kind"]), "first": "senior", "approved": _asker(q["kind"]), "agreed": "cpc"}[q["state"]]


def waiting_for(case_id: str) -> list[str]:
    out = {_turn(q) for q in _requests(case_id) if q["state"] in OPEN}
    r = get_db().execute("SELECT body FROM saarathi_accounts WHERE case_id=?", (case_id,)).fetchone()
    acc = re_.new_fields() | se.WATCH | json.loads(r["body"]) if r else None
    if acc and se.review_due(acc, _case_loan(case_id)) and not _open(case_id, "review"):
        out.add("service")
    if acc and _papers_left(acc, sv._case(case_id)[1]):
        out.add("cpc")
    if acc and any(not p["got"] for p in acc.get("after", [])) and acc["state"] == "open":
        out.add("cpc")
    if acc and acc["hardship"] and acc["state"] == "open" and not _open(case_id, "emi"):
        out.add("service")  # the customer asked for help
    return sorted(out)


def _papers_left(acc: dict, s: dict) -> bool:
    return acc["state"] != "open" and not all(acc["papers"].get(str(i)) for i in range(len(se.CLOSING[sv.loan_of(s).group])))


# ---------------------------------------------------------------- the rules
def _add(out: dict, more: dict) -> None:
    for k in ("issues", "not_covered"):
        out[k] += more[k]
    if more["policy_source"] == "fallback":
        out["policy_source"] = "fallback"
    out["status"] = "blocked" if out["hard"] else "approval" if out["issues"] else "uncovered" if out["not_covered"] else "pass"


async def _judge(kind: se.Check, action: str, data: dict, acc: dict, s: dict) -> dict:
    out = await sv.judge(kind.app, kind.label, kind.domain, kind.needs, _does(kind.key).figures(kind, data, _seen(acc, s)), kind.basics, kind.look)
    if kind.key in ("review", "increase"):  # the loan must still fit the size of the business
        v = sv.variant_of(s)
        now = {"turnover_pct": round(100 * (acc["balance"] + (data["extra"] if kind.key == "increase" else 0)) / data["sales"], 1)}
        _add(out, await sv.judge(kind.app, sv.loan_of(s).label, v.domain, ("max_turnover_pct",), now))
    if kind.key == "emi":  # a longer loan must still fit the loan's own limits on period and age
        v = sv.variant_of(s)
        longer = {**s, "fields": {**s["fields"], "tenure_months": {"value": acc["months"] + data["extra"]}}}
        needs = tuple(n for n in v.needs if n in ("max_tenure_years", "max_age_at_maturity", "max_asset_age_at_end"))
        a = {k: x for k, x in sv.attributes(longer).items() if k in [sv.CHECKS[n][1] for n in needs]}
        more = await sv.judge(kind.app, sv.loan_of(s).label, v.domain, needs, a)
        _add(out, more)
    out["two"] = _does(kind.key).always_two(kind, action, data)
    if out["two"]:
        out["look"].append(out["two"])
    return out


def _same(a: dict, b: dict) -> bool:
    return all(a[k] == b[k] for k in ("issues", "hard", "not_covered", "caps"))


async def ask(user: dict, case_id: str, key: str, data: dict) -> None:
    kind, (acc, _, s) = _kind(key), _account(case_id)
    if user["role"] != _asker(key):
        raise sv.Problem(f"The {WAITS[_asker(key)]} starts this.", 403)
    _may_ask(kind, acc, case_id)
    data = _does(key).tidy(kind, data, acc)
    result = await _judge(kind, "", data, acc, s)
    now, _, _ = _account(case_id)  # it may have changed while the circulars were read
    _may_ask(kind, now, case_id)
    if now["rev"] != acc["rev"]:
        raise sv.Problem("The account changed while this was checked. Try again.")
    old = _open(case_id, key) or {}
    _put(case_id, {"id": old.get("id"), "kind": key, "state": "checked", "rev": old.get("rev", 0) + 1, "at": time.time(), "by": user["id"], "data": data, "result": result, "offer": _does(key).offer(kind, data, acc, result["caps"])})
    ledger.append(case_id, f"{key.upper()}_ASKED", {"status": result["status"], "problems": [i["what"] for i in result["issues"]] + result["hard"], "not_covered": result["not_covered"]}, actor=user["id"])


def _may_ask(kind: se.Check, acc: dict, case_id: str) -> None:
    if sv._case(case_id)[1]["loan"] not in se.ONLY_FOR.get(kind.key, tuple(sv.LOANS)):
        raise sv.Problem("That is not for this kind of loan.", 404)
    if acc["state"] != "open" and kind.key != "complaint":
        raise sv.Problem("This loan is closed.")
    if kind.key in re_.STEPS and not acc["overdue"]:
        raise sv.Problem("Nothing is overdue on this account.")
    old = _open(case_id, kind.key)
    if old and old["state"] not in ("checked", "waiting"):
        raise sv.Problem("This request is already being decided.")
    if kind.key in MONEY and any(q["kind"] in MONEY and q["kind"] != kind.key and q["state"] in OPEN for q in _requests(case_id)):
        raise sv.Problem("Another request that changes the payments is open. Finish or withdraw it first.")


def _mine(case_id: str, key: str, rev: int, *states: str) -> dict:
    q = _open(case_id, key)
    if not q or q["rev"] != rev or q["state"] not in states:
        raise sv.Problem("This request changed while you were looking at it. Reload and look again.")
    return q


async def decide(user: dict, case_id: str, key: str, action: str, rev: int, reason: str, value: float | None) -> None:
    kind, (acc, _, s), reason = _kind(key), _account(case_id), " ".join(reason.split())[:400]
    q = _mine(case_id, key, rev, "checked", "first")
    if user["role"] != _turn(q):
        raise sv.Problem(f"This request is waiting for the {WAITS[_turn(q)]}.", 403)

    if q["state"] == "first":
        if action not in ("AGREE", "SEND_BACK"):
            raise sv.Problem("Agree, or send it back.", 422)
        if action == "SEND_BACK" and not reason:
            raise sv.Problem("Write a short reason first.", 422)
        final, chosen = q["final"], q["action"]
    else:
        if action not in [n for n, _, _ in kind.actions]:
            raise sv.Problem("Choose one of the listed answers.", 422)
        final, chosen = _does(key).settle_on(kind, action, q["data"], value, _seen(acc, s)), action
    how = next(k for n, _, k in kind.actions if n == chosen)

    result = await _judge(kind, chosen, final, acc, s)  # on what is being granted, with the circulars as they are now
    now, _, _ = _account(case_id)
    if _mine(case_id, key, rev, "checked", "first") != q or now["rev"] != acc["rev"]:
        raise sv.Problem("This request changed while you were looking at it. Reload and look again.")
    deal = _does(key).offer(kind, final, acc, result["caps"])

    if q["state"] == "first":
        if action == "SEND_BACK":
            _put(case_id, q | {"state": "waiting", "reason": reason, "decided_by": user["id"], "rev": rev + 1})
            ledger.append(case_id, f"{key.upper()}_SENT_BACK", {"reason": reason}, actor=user["id"])
            return
        if not _same(result, q["final_result"]):
            _put(case_id, q | {"state": "checked", "result": await _judge(kind, "", q["data"], acc, s), "rev": rev + 1})
            raise sv.Problem("The result is different now, because a circular or a date changed. It went back to be decided again.")
        _finish(user, case_id, kind, q | {"second": user["id"], "offer": deal}, how, acc)
        return

    first_look = await _judge(kind, "", q["data"], acc, s)
    if not _same(first_look, q["result"]):
        _put(case_id, q | {"result": first_look, "rev": rev + 1})
        raise sv.Problem("The result is different now, because a circular or a date changed. Look at it again.")
    clears = how not in (HOLD, "reject")
    if clears and result["hard"]:
        raise sv.Problem("This can't be approved. Not met: " + "; ".join(result["hard"]) + ".")
    if clears and key in se.TALKS and not deal:
        raise sv.Problem("The amount can't be worked out, because no circular gives the charge. Ask the policy expert to add it.")
    outside = clears and bool(result["issues"] or result["not_covered"])
    if not reason and (outside or result["two"] or how != "approve" or key == "complaint"):
        raise sv.Problem("Write what you will tell the customer." if key == "complaint" else "Write a short reason first.", 422)
    q |= {"action": chosen, "reason": reason, "decided_by": user["id"], "final": final, "final_result": result, "offer": deal, "rev": rev + 1}
    if how == HOLD:
        _put(case_id, q | {"state": "waiting"})
        ledger.append(case_id, f"{key.upper()}_WAITING", {"reason": reason}, actor=user["id"])
    elif outside or result["two"]:
        _put(case_id, q | {"state": "first"})
        ledger.append(case_id, f"{key.upper()}_FIRST_SIGNATURE", {"action": chosen, "reason": reason}, actor=user["id"])
    else:
        _finish(user, case_id, kind, q, how, acc)


def _finish(user: dict, case_id: str, kind: se.Check, q: dict, how: str, acc: dict) -> None:
    q["rev"] += 1
    if how == "reject":
        _put(case_id, q | {"state": "declined"})
        if kind.key == "emi":  # the request for help has had its answer
            acc["hardship"] = False
            _save(acc)
        if kind.key in ("review", "recheck"):
            acc["frozen"] = sorted({*acc["frozen"], kind.key})
            if kind.key == "review":
                acc["reviewed_at"] = acc["run"]
            else:
                acc["score"] = q["final"]["score"]
            acc["rev"] += 1
            _save(acc)
        if kind.key == "kyc":
            acc["blocked"] = True
            acc["rev"] += 1
            _save(acc)
    elif kind.key in TOLD:
        _put(case_id, q | {"state": "approved", "account_rev": acc["rev"]})
    else:
        _put(case_id, q | {"state": "done"})
        if kind.key in ("kyc", "review", "recheck"):
            se.apply(kind, acc, q["final"], None)
            _save(acc)
        if kind.key == "visit":
            re_.log(acc, "visit", q["final"]["hour"], "Visit planned", user["id"])
            _save(acc)
    ledger.append(case_id, f"{kind.key.upper()}_{'DECLINED' if how == 'reject' else 'APPROVED'}", {"action": q["action"], "second": q.get("second")}, actor=user["id"])


# ---------------------------------------------------------------- the customer's answer, and closing
async def answered(user: dict, case_id: str, key: str, rev: int, agreed: bool) -> None:
    """The customer's yes or no; or, for a collections step, whether it was carried out."""
    kind, (acc, _, s) = _kind(key), _account(case_id)
    if user["role"] != _asker(key):
        raise sv.Problem(f"The {WAITS[_asker(key)]} records this.", 403)
    q = _mine(case_id, key, rev, "approved")
    if agreed and key in re_.STOPPABLE:  # the customer may have asked for help, complained or promised since it was signed
        hard = (await _judge(kind, q["action"], q["final"], acc, s))["hard"]
        if hard:
            raise sv.Problem("Stop. " + " ".join(re_.WHY_STOPPED.get(x, f"Not met: {x}.") for x in hard))
        q, (acc, _, s) = _mine(case_id, key, rev, "approved"), _account(case_id)
    if q["account_rev"] != acc["rev"]:
        raise sv.Problem("The account changed after this was approved. Withdraw it and ask again.")
    if key in re_.STEPS and key != "settle":
        re_.carried_out(kind, acc, q, agreed)
        _save(acc)
        _put(case_id, q | {"state": "done" if agreed else "refused", "rev": rev + 1})
    elif not agreed:
        _put(case_id, q | {"state": "refused", "rev": rev + 1})
        if key == "emi":
            acc["hardship"] = False
            _save(acc)
    elif key in ("close", "settle", "increase"):
        _put(case_id, q | {"state": "agreed", "rev": rev + 1})
    else:
        se.apply(kind, acc, q["final"], q["offer"])
        _save(acc)
        _put(case_id, q | {"state": "done", "rev": rev + 1})
    ledger.append(case_id, f"{key.upper()}_{'RESULT' if key in re_.STEPS else 'READ_TO_CUSTOMER'}", {"yes": agreed, "language": s["language"]}, actor=user["id"])


async def contact(user: dict, case_id: str, hour: int, outcome: str) -> None:
    """A call to the customer about missed EMIs. Refused outside the hours and the number of times a circular allows."""
    acc, _, _ = _account(case_id)
    if not acc["overdue"] or acc["state"] != "open":
        raise sv.Problem("Nothing is overdue on this account.")
    if outcome not in re_.OUTCOMES or not 0 <= hour <= 23:
        raise sv.Problem("Choose what happened, and an hour between 0 and 23.", 422)
    result = await sv.judge("FIELD_VISIT_ALLOCATION", "Call", "contact", re_.CONTACT_NEEDS, {"visit_hour": hour, "contacts_week": re_.this_week(acc) + 1})
    if result["not_covered"]:
        raise sv.Problem("Don't call yet: no circular was found for " + ", ".join(result["not_covered"]).lower() + ".")
    if result["issues"]:
        i = result["issues"][0]
        raise sv.Problem(f"Don't call: {i['rule']} {i['circular']}")
    acc, _, _ = _account(case_id)
    if re_.this_week(acc) + 1 > result["caps"]["max_contacts_week"]:
        raise sv.Problem("Don't call: this customer was already contacted often enough this week.")
    re_.log(acc, "call", hour, outcome, user["id"])
    _save(acc)
    ledger.append(case_id, "CUSTOMER_CALLED", {"hour": hour, "outcome": outcome}, actor=user["id"])


def withdraw(user: dict, case_id: str, key: str, rev: int) -> None:
    _kind(key)
    if user["role"] != _asker(key):
        raise sv.Problem(f"The {WAITS[_asker(key)]} can withdraw this.", 403)
    _put(case_id, _mine(case_id, key, rev, "checked", "waiting", "approved", "agreed") | {"state": "withdrawn", "rev": rev + 1})
    ledger.append(case_id, f"{key.upper()}_WITHDRAWN", {}, actor=user["id"])


async def settle(user: dict, case_id: str, rev: int, amount: int, key: str = "close") -> None:
    """The closing payment came in. The existing payment system receives the money; this records it."""
    papers = await _papers_by()
    acc, _, _ = _account(case_id)
    q = _mine(case_id, key, rev, "agreed")
    if q["account_rev"] != acc["rev"]:
        raise sv.Problem("The account changed after this was approved. Ask for a new closing amount.")
    if date.today().isoformat() > q["offer"]["until"]:
        raise sv.Problem("This closing amount is out of date. Withdraw it and ask for a new one.")
    if amount != q["offer"]["total"]:
        raise sv.Problem(f"The amount agreed is {sv.inr(q['offer']['total'])}. The loan can't be closed on a different amount.", 422)
    re_.caught_up(acc)
    acc |= {"state": "closed" if key == "close" else "settled", "balance": 0.0, "overdue": 0, "left": 0, "return_by": papers, "rev": acc["rev"] + 1, "settlements": acc["settlements"] + (key == "settle")}
    _save(acc)
    _put(case_id, q | {"state": "done", "rev": rev + 1})
    ledger.append(case_id, "LOAN_CLOSED" if key == "close" else "LOAN_SETTLED", {"amount": amount}, actor=user["id"])


def pay_more(user: dict, case_id: str, rev: int) -> None:
    """The extra money on a line increase goes out. The existing payment system sends it; this records it."""
    acc, _, _ = _account(case_id)
    q = _mine(case_id, "increase", rev, "agreed")
    if q["account_rev"] != acc["rev"]:
        raise sv.Problem("The account changed after this was approved. Withdraw it and ask again.")
    if acc["frozen"] or acc["blocked"] or acc["overdue"]:
        raise sv.Problem("New money is stopped on this account.")
    se.apply(se.KINDS["increase"], acc, q["final"], q["offer"])
    _save(acc)
    _put(case_id, q | {"state": "done", "rev": rev + 1})
    ledger.append(case_id, "EXTRA_MONEY_RELEASED", {"amount": q["offer"]["extra"]}, actor=user["id"])


async def _papers_by() -> str:
    k = se.KINDS["close"]
    days = (await sv.judge(k.app, k.label, k.domain, k.needs, {}))["caps"].get("max_return_papers_days")
    return "" if days is None else (date.today() + timedelta(days=int(days))).isoformat()


def return_paper(user: dict, case_id: str, item: int, done: bool) -> None:
    acc, _, s = _account(case_id)
    names = se.CLOSING[sv.loan_of(s).group]
    if acc["state"] == "open" or not 0 <= item < len(names):
        raise sv.Problem("The papers are returned after the loan is closed.")
    acc["papers"][str(item)] = done
    _save(acc)
    ledger.append(case_id, "CLOSING_PAPERS", {"item": names[item], "done": done}, actor=user["id"])


async def move_on(user: dict, case_id: str, paid: int, missed: int) -> None:
    """Practice only: lets months go by."""
    acc, _, _ = _account(case_id)
    if acc["state"] != "open":
        raise sv.Problem("This loan is closed.")
    if any(q["state"] in OPEN and q["kind"] != "complaint" for q in _requests(case_id)):
        raise sv.Problem("Finish or withdraw the open request first, because its figures depend on today's balance.")
    if paid < 0 or missed < 0 or not 0 < paid + missed <= acc["left"]:
        raise sv.Problem(f"Enter between 1 and {acc['left']} months in all.", 422)
    se.advance(acc, paid, missed)
    if acc["state"] == "finished":
        acc["return_by"] = await _papers_by()
    _save(acc)
    ledger.append(case_id, "PRACTICE_MONTHS", {"paid": paid, "missed": missed}, actor=user["id"])


async def from_backend(user: dict, case_id: str, known: dict | None) -> str:
    """EMIs as the company's own system has them: how many were paid since the start, and how many are overdue now."""
    acc, _, _ = _account(case_id)
    if known is None:
        raise sv.Problem("Your backend does not know this loan yet.", 404)
    try:
        paid, missed = int(known["paid"]), int(known["missed"])
    except (KeyError, TypeError, ValueError):
        raise sv.Problem("Your backend must answer with paid and missed.", 502) from None
    new = paid + missed - acc["run"]
    if min(paid, missed) < 0 or new < 0 or new > acc["left"]:
        raise sv.Problem(f"Your backend says {paid} paid and {missed} missed, but {acc['run']} months are already recorded here. Check both.")
    if missed == acc["overdue"] + new:
        step = (0, new)
    elif missed < new:
        step = (new - missed, missed)
    else:
        raise sv.Problem(f"Your backend says {missed} EMIs are overdue and Saarathi has {acc['overdue']}. A part of the arrears was paid, which has to be recorded by hand.")
    if not new:
        return "Nothing is new since last time."
    await move_on(user, case_id, *step)
    return f"{new} month{'s' if new > 1 else ''} added: {step[0]} paid, {step[1]} missed."


# ---------------------------------------------------------------- papers still due after the money is paid
def _case_loan(case_id: str) -> str:
    return sv._case(case_id)[1]["loan"]


async def limits(case_id: str) -> None:
    """Keeps the due dates in step with the circulars."""
    acc, _, _ = _account(case_id)
    review = _case_loan(case_id) in se.ONLY_FOR["review"]
    if all(p["got"] for p in acc["after"]) and not review:
        return
    caps = (await sv.judge("PDD_TRACKING", "Papers after payout", "after_payout", se.AFTER_NEEDS, {}))["caps"]
    if review:
        k = se.KINDS["review"]
        caps |= (await sv.judge(k.app, k.label, k.domain, se.REVIEW_NEEDS, {}))["caps"]
    acc, _, _ = _account(case_id)
    if acc.get("after_limits") != caps:
        acc["after_limits"] = caps
        _save(acc)


def after_paper(user: dict, case_id: str, key: str, got: bool) -> None:
    """The paper came in, or the customer was reminded."""
    acc, _, _ = _account(case_id)
    p = next((p for p in acc["after"] if p["key"] == key), None)
    if not p or p["got"]:
        raise sv.Problem("That paper is not due.")
    if got:
        p["got"] = {"on": date.today().isoformat(), "by": user["id"]}
    else:
        p["reminded"] += 1
    _save(acc)
    ledger.append(case_id, "AFTER_PAPER_RECEIVED" if got else "AFTER_PAPER_REMINDER", {"paper": p["label"]}, actor=user["id"])


# ---------------------------------------------------------------- for the screens
def _words(q: dict, name: str, s: dict) -> dict | None:
    if q["state"] != "approved" or q["kind"] not in SERVICE_TERMS:
        return None
    o, day = q["offer"], lambda x: date.fromisoformat(x).strftime("%d-%m-%Y")
    v = {k: sv.inr(o[k]) for k in ("total", "charge", "old_emi", "emi", "more", "less", "amount", "due", "balance", "extra") if k in o} | {k: o[k] for k in ("left", "old_rate", "rate") if k in o} | {"name": name}
    v |= {k: day(o[k]) for k in ("until", "on") if k in o}
    if "tax" in o:
        v["charge"] = sv.inr(o["charge"] + o["tax"])
    return {k: SERVICE_TERMS[q["kind"]][k].format(**v) for k in dict.fromkeys((s["language"], "en"))} | {"language": s["language"]}


def view(case_id: str) -> dict:
    acc, c, s = _account(case_id)
    loan, all_ = sv.loan_of(s), _requests(case_id)
    kinds = [{"key": k.key, "label": k.label, "about": ex.AFTER.get(k.key, ""), "path": ex.path(_asker(k.key), k.role, k.key in ex.TOLD, ex.PAID.get(k.key, "")), "role": k.role, "fields": [{"key": f, "label": text, "kind": t, "options": list(given)} for f, text, t, given in k.fields],
              "actions": [{"name": n, "label": text, "kind": how} for n, text, how in k.actions], "value_label": (se.VALUE_LABEL | re_.VALUE_LABEL).get(k.key, ""), "asker": _asker(k.key), "answers": re_.ANSWERS.get(k.key, ("The customer agreed", "The customer said no"))} for k in ALL.values() if s["loan"] in se.ONLY_FOR.get(k.key, (s["loan"],))]
    reqs = [{k: q.get(k) for k in ("id", "kind", "state", "rev", "data", "result", "offer", "reason", "decided_by", "second", "by", "at")}
            | {"turn": _turn(q) if q["state"] in OPEN else None, "action": next((t for n, t, _ in ALL[q["kind"]].actions if n == q.get("action")), ""), "final": q.get("final"), "why_two": (q.get("final_result") or {}).get("two", ""),
               "outside": (q.get("final_result") or q["result"]) if q["state"] == "first" else q["result"], "words": _words(q, c["applicant_name"], s)} for q in all_]
    out = {"case_id": case_id, "name": c["applicant_name"], "loan": loan.label, "language": s["language"], "account": acc | {"balance": round(acc["balance"]), "due": re_.due(acc), "dpd": 30 * acc["overdue"], "after": se.papers_due(acc), "review_due": se.review_due(acc, s["loan"]), "reviewed": s["loan"] in se.ONLY_FOR["review"], "secured": loan.group != "Business"},
            "call": {k: CONTACT[k].format(name=c["applicant_name"], due=sv.inr(re_.due(acc))) for k in dict.fromkeys((s["language"], "en"))} | {"language": s["language"]} if acc["overdue"] else None, "outcomes": list(re_.OUTCOMES), "kinds": kinds, "requests": reqs, "waiting_for": waiting_for(case_id),
            "closing": [{"item": i, "label": x, "done": bool(acc["papers"].get(str(i)))} for i, x in enumerate(se.CLOSING[loan.group])] if acc["state"] != "open" else []}
    return out | {"story": ex.account(out, sv.inr)}


def accounts() -> list[dict]:
    out = []
    for x in sv.cases():
        if x["stage"] == "released":
            acc, _, _ = _account(x["case_id"])
            out.append({"case_id": x["case_id"], "name": x["name"], "loan": x["loan"], "balance": round(acc["balance"]), "state": acc["state"], "overdue": acc["overdue"], "late": se.papers_late(acc), "waiting_for": waiting_for(x["case_id"])})
    return out
