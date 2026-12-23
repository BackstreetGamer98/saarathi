"""Loan accounts after the money is paid out, and who decides what the customer asks for.
  service officer  takes every request; decides closing amounts, complaints and KYC
  credit manager   decides changes to the EMI or the interest rate
  senior head      must also agree when a limit is broken, no circular covers it, or the request is a serious one
  CPC              records the closing payment and the return of the papers
Nothing that changes what a customer pays takes effect until it was read to them and they agreed."""
from __future__ import annotations

import json
import time
from datetime import date, timedelta

from config.db import get_db
from kural import service as sv
from kural import servicing as se
from kural.languages import SERVICE_TERMS
from kural.loans import PROPERTY
from kural.property import HOLD
from workflow import ledger

OPEN = ("checked", "waiting", "first", "approved", "agreed")


def init() -> None:
    get_db().execute("CREATE TABLE IF NOT EXISTS kural_accounts(case_id TEXT PRIMARY KEY, body TEXT NOT NULL)")
    get_db().execute("CREATE TABLE IF NOT EXISTS kural_requests(id INTEGER PRIMARY KEY, case_id TEXT NOT NULL, kind TEXT NOT NULL, is_open INTEGER NOT NULL, body TEXT NOT NULL)")
    get_db().execute("CREATE UNIQUE INDEX IF NOT EXISTS kural_one_open ON kural_requests(case_id, kind) WHERE is_open=1")


def _account(case_id: str) -> tuple[dict, dict, dict]:
    c, s = sv._case(case_id)
    if sv.stage(c) != "released":
        raise sv.Problem("This loan has not been paid out yet, so it has no account.", 404)
    r = get_db().execute("SELECT body FROM kural_accounts WHERE case_id=?", (case_id,)).fetchone()
    if r:
        return json.loads(r["body"]), c, s
    d = c["committed"]["downstream"]["sanction_letter_summary"]
    acc = se.open_account(case_id, d["sanctioned_amount"], d["rate_pct"], d["tenure_months"], sv.loan_of(s).group == PROPERTY)
    _save(acc)
    return acc, c, s


def _save(acc: dict) -> None:
    get_db().execute("INSERT INTO kural_accounts(case_id, body) VALUES(?,?) ON CONFLICT(case_id) DO UPDATE SET body=excluded.body", (acc["case_id"], json.dumps(acc)))


def _requests(case_id: str) -> list[dict]:
    return [json.loads(r["body"]) | {"id": r["id"]} for r in get_db().execute("SELECT id, body FROM kural_requests WHERE case_id=? ORDER BY id DESC LIMIT 60", (case_id,))]


def _open(case_id: str, kind: str) -> dict | None:
    return next((q for q in _requests(case_id) if q["kind"] == kind and q["state"] in OPEN), None)


def _put(case_id: str, q: dict) -> None:
    body = json.dumps({k: v for k, v in q.items() if k != "id"}, ensure_ascii=False)
    if q.get("id"):
        get_db().execute("UPDATE kural_requests SET is_open=?, body=? WHERE id=?", (int(q["state"] in OPEN), body, q["id"]))
    else:
        get_db().execute("INSERT INTO kural_requests(case_id, kind, is_open, body) VALUES(?,?,1,?)", (case_id, q["kind"], body))


def _kind(key: str) -> se.Check:
    if key not in se.KINDS:
        raise sv.Problem("That request does not exist.", 404)
    return se.KINDS[key]


def _turn(q: dict) -> str:
    """Whose turn it is on an open request."""
    return {"checked": se.KINDS[q["kind"]].role, "waiting": "service", "first": "senior", "approved": "service", "agreed": "cpc"}[q["state"]]


def waiting_for(case_id: str) -> list[str]:
    out = {_turn(q) for q in _requests(case_id) if q["state"] in OPEN}
    r = get_db().execute("SELECT body FROM kural_accounts WHERE case_id=?", (case_id,)).fetchone()
    if r and _papers_left(json.loads(r["body"]), sv._case(case_id)[1]):
        out.add("cpc")
    return sorted(out)


def _papers_left(acc: dict, s: dict) -> bool:
    return acc["state"] != "open" and not all(acc["papers"].get(str(i)) for i in range(len(se.CLOSING[sv.loan_of(s).group])))


# ---------------------------------------------------------------- the rules
async def _judge(kind: se.Check, action: str, data: dict, acc: dict, s: dict) -> dict:
    out = await sv.judge(kind.app, kind.label, kind.domain, kind.needs, se.figures(kind, data, acc), kind.basics, kind.look)
    if kind.key == "emi":  # a longer loan must still fit the loan's own limits on period and age
        v = sv.variant_of(s)
        longer = {**s, "fields": {**s["fields"], "tenure_months": {"value": acc["months"] + data["extra"]}}}
        needs = tuple(n for n in v.needs if n in ("max_tenure_years", "max_age_at_maturity", "max_asset_age_at_end"))
        a = {k: x for k, x in sv.attributes(longer).items() if k in [sv.CHECKS[n][1] for n in needs]}
        more = await sv.judge(kind.app, sv.loan_of(s).label, v.domain, needs, a)
        for k in ("issues", "not_covered"):
            out[k] += more[k]
        if more["policy_source"] == "fallback":
            out["policy_source"] = "fallback"
        out["status"] = "blocked" if out["hard"] else "approval" if out["issues"] else "uncovered" if out["not_covered"] else "pass"
    out["two"] = se.always_two(kind, action, data)
    if out["two"]:
        out["look"].append(out["two"])
    return out


def _same(a: dict, b: dict) -> bool:
    return all(a[k] == b[k] for k in ("issues", "hard", "not_covered", "caps"))


async def ask(user: dict, case_id: str, key: str, data: dict) -> None:
    kind, (acc, _, s) = _kind(key), _account(case_id)
    _may_ask(kind, acc, case_id)
    data = se.tidy(kind, data)
    result = await _judge(kind, "", data, acc, s)
    now, _, _ = _account(case_id)  # it may have changed while the circulars were read
    _may_ask(kind, now, case_id)
    if now["rev"] != acc["rev"]:
        raise sv.Problem("The account changed while this was checked. Try again.")
    old = _open(case_id, key) or {}
    _put(case_id, {"id": old.get("id"), "kind": key, "state": "checked", "rev": old.get("rev", 0) + 1, "at": time.time(), "by": user["id"], "data": data, "result": result, "offer": se.offer(kind, data, acc, result["caps"])})
    ledger.append(case_id, f"{key.upper()}_ASKED", {"status": result["status"], "problems": [i["what"] for i in result["issues"]] + result["hard"], "not_covered": result["not_covered"]}, actor=user["id"])


def _may_ask(kind: se.Check, acc: dict, case_id: str) -> None:
    if acc["state"] != "open" and kind.key != "complaint":
        raise sv.Problem("This loan is closed.")
    old = _open(case_id, kind.key)
    if old and old["state"] not in ("checked", "waiting"):
        raise sv.Problem("This request is already being decided.")
    if kind.key in se.TALKS and any(q["kind"] in se.TALKS and q["kind"] != kind.key and q["state"] in OPEN for q in _requests(case_id)):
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
        raise sv.Problem("This request is waiting for the " + {"senior": "senior credit head", "credit": "credit manager", "service": "service officer"}[_turn(q)] + ".", 403)

    if q["state"] == "first":
        if action not in ("AGREE", "SEND_BACK"):
            raise sv.Problem("Agree, or send it back.", 422)
        if action == "SEND_BACK" and not reason:
            raise sv.Problem("Write a short reason first.", 422)
        final, chosen = q["final"], q["action"]
    else:
        if action not in [n for n, _, _ in kind.actions]:
            raise sv.Problem("Choose one of the listed answers.", 422)
        final, chosen = se.settle_on(kind, action, q["data"], value), action
    how = next(k for n, _, k in kind.actions if n == chosen)

    result = await _judge(kind, chosen, final, acc, s)  # on what is being granted, with the circulars as they are now
    now, _, _ = _account(case_id)
    if _mine(case_id, key, rev, "checked", "first") != q or now["rev"] != acc["rev"]:
        raise sv.Problem("This request changed while you were looking at it. Reload and look again.")
    deal = se.offer(kind, final, acc, result["caps"])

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
        if kind.key == "kyc":
            acc["blocked"] = True
            acc["rev"] += 1
            _save(acc)
    elif kind.key in se.TALKS:
        _put(case_id, q | {"state": "approved", "account_rev": acc["rev"]})
    else:
        _put(case_id, q | {"state": "done"})
        if kind.key == "kyc":
            se.apply(kind, acc, q["final"], None)
            _save(acc)
    ledger.append(case_id, f"{kind.key.upper()}_{'DECLINED' if how == 'reject' else 'APPROVED'}", {"action": q["action"], "second": q.get("second")}, actor=user["id"])


# ---------------------------------------------------------------- the customer's answer, and closing
def answered(user: dict, case_id: str, key: str, rev: int, agreed: bool) -> None:
    kind, (acc, _, s) = _kind(key), _account(case_id)
    q = _mine(case_id, key, rev, "approved")
    if q["account_rev"] != acc["rev"]:
        raise sv.Problem("The account changed after this was approved. Withdraw it and ask again.")
    if not agreed:
        _put(case_id, q | {"state": "refused", "rev": rev + 1})
    elif key == "close":
        _put(case_id, q | {"state": "agreed", "rev": rev + 1})
    else:
        se.apply(kind, acc, q["final"], q["offer"])
        _save(acc)
        _put(case_id, q | {"state": "done", "rev": rev + 1})
    ledger.append(case_id, f"{key.upper()}_READ_TO_CUSTOMER", {"agreed": agreed, "language": s["language"]}, actor=user["id"])


def withdraw(user: dict, case_id: str, key: str, rev: int) -> None:
    _kind(key)
    _put(case_id, _mine(case_id, key, rev, "checked", "waiting", "approved", "agreed") | {"state": "withdrawn", "rev": rev + 1})
    ledger.append(case_id, f"{key.upper()}_WITHDRAWN", {}, actor=user["id"])


async def settle(user: dict, case_id: str, rev: int, amount: int) -> None:
    """The closing payment came in. The existing payment system receives the money; this records it."""
    acc, _, _ = _account(case_id)
    q = _mine(case_id, "close", rev, "agreed")
    if q["account_rev"] != acc["rev"]:
        raise sv.Problem("The account changed after this was approved. Ask for a new closing amount.")
    if date.today().isoformat() > q["offer"]["until"]:
        raise sv.Problem("This closing amount is out of date. Withdraw it and ask for a new one.")
    if amount != q["offer"]["total"]:
        raise sv.Problem(f"The closing amount is {sv.inr(q['offer']['total'])}. The loan can't be closed on a different amount.", 422)
    acc |= {"state": "closed", "balance": 0.0, "overdue": 0, "left": 0, "return_by": _return_by(q["final_result"]["caps"]), "rev": acc["rev"] + 1}
    _save(acc)
    _put(case_id, q | {"state": "done", "rev": rev + 1})
    ledger.append(case_id, "LOAN_CLOSED", {"amount": amount}, actor=user["id"])


def _return_by(caps: dict) -> str:
    days = caps.get("max_return_papers_days")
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
        k = se.KINDS["close"]
        acc["return_by"] = _return_by((await sv.judge(k.app, k.label, k.domain, k.needs, {}))["caps"])
    _save(acc)
    ledger.append(case_id, "PRACTICE_MONTHS", {"paid": paid, "missed": missed}, actor=user["id"])


# ---------------------------------------------------------------- for the screens
def _words(q: dict, name: str, s: dict) -> dict | None:
    if q["state"] != "approved":
        return None
    o = q["offer"]
    v = {k: sv.inr(o[k]) for k in ("total", "charge", "old_emi", "emi", "more", "less") if k in o} | {k: o[k] for k in ("left", "old_rate", "rate") if k in o} | {"name": name}
    if "until" in o:
        v |= {"charge": sv.inr(o["charge"] + o["tax"]), "until": date.fromisoformat(o["until"]).strftime("%d-%m-%Y")}
    return {k: SERVICE_TERMS[q["kind"]][k].format(**v) for k in dict.fromkeys((s["language"], "en"))} | {"language": s["language"]}


def view(case_id: str) -> dict:
    acc, c, s = _account(case_id)
    loan, all_ = sv.loan_of(s), _requests(case_id)
    kinds = [{"key": k.key, "label": k.label, "role": k.role, "fields": [{"key": f, "label": text, "kind": t, "options": list(given)} for f, text, t, given in k.fields],
              "actions": [{"name": n, "label": text, "kind": how} for n, text, how in k.actions], "value_label": se.VALUE_LABEL.get(k.key, "")} for k in se.KINDS.values()]
    reqs = [{k: q.get(k) for k in ("id", "kind", "state", "rev", "data", "result", "offer", "reason", "decided_by", "second", "by", "at")}
            | {"turn": _turn(q) if q["state"] in OPEN else None, "action": next((t for n, t, _ in se.KINDS[q["kind"]].actions if n == q.get("action")), ""), "final": q.get("final"), "why_two": (q.get("final_result") or {}).get("two", ""),
               "outside": (q.get("final_result") or q["result"]) if q["state"] == "first" else q["result"], "words": _words(q, c["applicant_name"], s)} for q in all_]
    return {"case_id": case_id, "name": c["applicant_name"], "loan": loan.label, "language": s["language"], "account": acc | {"balance": round(acc["balance"])}, "kinds": kinds, "requests": reqs, "waiting_for": waiting_for(case_id),
            "closing": [{"item": i, "label": x, "done": bool(acc["papers"].get(str(i)))} for i, x in enumerate(se.CLOSING[loan.group])] if acc["state"] != "open" else []}


def accounts() -> list[dict]:
    out = []
    for x in sv.cases():
        if x["stage"] == "released":
            acc, _, _ = _account(x["case_id"])
            out.append({"case_id": x["case_id"], "name": x["name"], "loan": x["loan"], "balance": round(acc["balance"]), "state": acc["state"], "overdue": acc["overdue"], "waiting_for": waiting_for(x["case_id"])})
    return out
