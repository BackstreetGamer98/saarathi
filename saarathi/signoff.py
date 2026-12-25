"""The signing steps shared by builder projects and dealers: fill in, check against circulars, decide, and a second signature
when a limit is broken or no circular covers it. Each record is saved only if nobody else changed it since it was read."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from typing import Callable

from config.db import get_db
from saarathi import service as sv
from saarathi.property import HOLD, Check
from workflow import ledger

WHO = {"projects": "project and dealer finance officer", "legal": "legal officer", "credit": "credit manager", "senior": "senior credit head", "technical": "technical officer", "cpc": "CPC team", "officer": "field officer", "service": "customer service officer", "collhead": "collections head"}


def same(a: dict, b: dict) -> bool:
    return all(a[k] == b[k] for k in ("issues", "hard", "not_covered"))


@dataclass
class Desk:
    table: str
    word: str  # project or dealer, for messages and the history
    kinds: dict[str, Check]
    filled_by: Callable
    is_open: Callable
    tidy: Callable
    figures: Callable
    cleared: Callable  # (record, key, item): what a yes changes
    rejected: Callable  # (record, key, item, user): what a no changes

    def init(self) -> None:
        get_db().execute(f"CREATE TABLE IF NOT EXISTS {self.table}(id TEXT PRIMARY KEY, rev INTEGER NOT NULL, body TEXT NOT NULL)")

    def add(self, p: dict) -> None:
        get_db().execute(f"INSERT INTO {self.table}(id, rev, body) VALUES(?,1,?)", (p["id"], json.dumps(p, ensure_ascii=False)))

    def ids(self) -> list[str]:
        return [r["id"] for r in get_db().execute(f"SELECT id FROM {self.table} ORDER BY rowid DESC LIMIT 200")]

    def load(self, pid: str) -> dict:
        r = get_db().execute(f"SELECT rev, body FROM {self.table} WHERE id=?", (pid,)).fetchone()
        if not r:
            raise sv.Problem(f"That {self.word} was not found.", 404)
        return json.loads(r["body"]) | {"rev": r["rev"]}

    def save(self, p: dict) -> None:
        if not get_db().execute(f"UPDATE {self.table} SET rev=rev+1, body=? WHERE id=? AND rev=?", (json.dumps(p, ensure_ascii=False), p["id"], p["rev"])).rowcount:
            raise sv.Problem(f"This {self.word} changed while you were looking at it. Reload and look again.")

    def log(self, p: dict, what: str, note: dict, user: dict) -> None:
        ledger.append(p["id"], f"{self.word.upper()}_{what}", note, actor=user["id"])

    def kind(self, key: str) -> Check:
        if key not in self.kinds:
            raise sv.Problem("That check does not exist.", 404)
        return self.kinds[key]

    async def judge(self, kind: Check, data: dict, p: dict) -> dict:
        return await sv.judge(kind.app, kind.label, kind.domain, kind.needs, self.figures(kind, data, p), kind.basics, kind.look)

    async def fill(self, user: dict, pid: str, key: str, data: dict) -> None:
        kind, p = self.kind(key), self.load(pid)
        if user["role"] != self.filled_by(kind):
            raise sv.Problem(f"The {WHO[self.filled_by(kind)]} fills this in.", 403)
        if not self.is_open(p, key):
            raise sv.Problem("This is closed, or not possible yet.")
        data = self.tidy(kind, data, p)
        result = await self.judge(kind, data, p)
        p["items"][key] = {"state": "checked", "data": data, "result": result, "by": user["id"]}
        self.save(p)
        self.log(p, f"{key.upper()}_CHECKED", {"status": result["status"], "problems": [i["what"] for i in result["issues"]] + result["hard"], "not_covered": result["not_covered"]}, user)

    async def decide(self, user: dict, pid: str, key: str, action: str, rev: int, reason: str, value: int | None) -> None:
        kind, p, reason = self.kind(key), self.load(pid), " ".join(reason.split())[:400]
        it = p["items"].get(key) or {}
        if rev != p["rev"] or it.get("state") not in ("checked", "first"):
            raise sv.Problem(f"This {self.word} changed while you were looking at it. Reload and look again.")
        turn = "senior" if it["state"] == "first" else kind.role
        if user["role"] != turn:
            raise sv.Problem(f"This is waiting for the {WHO[turn]}.", 403)

        if it["state"] == "first":
            if action == "SEND_BACK":
                if not reason:
                    raise sv.Problem("Write a short reason first.", 422)
                p["items"][key] = it | {"state": "waiting", "reason": reason, "decided_by": user["id"]}
                self.save(p)
                self.log(p, f"{key.upper()}_SENT_BACK", {"reason": reason}, user)
                return
            if action != "AGREE":
                raise sv.Problem("Agree, or send it back.", 422)
            result = await self.judge(kind, it["final"], p)
            if not same(result, it["final_result"]):
                p["items"][key] = it | {"state": "checked", "result": await self.judge(kind, it["data"], p)}
                self.save(p)
                raise sv.Problem("The result is different now, because a circular or a date changed. It went back to be decided again.")
            self._clear(user, p, key, it | {"second": user["id"]})
            return

        how = next((k for n, _, k in kind.actions if n == action), None)
        if not how:
            raise sv.Problem("Choose one of the listed answers.", 422)
        again = await self.judge(kind, it["data"], p)
        if not same(again, it["result"]):
            p["items"][key] = it | {"result": again}
            self.save(p)
            raise sv.Problem(f"The result is different now, because the {self.word}, a circular or a date changed. Look at it again.")
        final = it["data"]
        if how == "value":
            if not value or not 1000 <= value < final["amount"]:
                raise sv.Problem(f"Enter an amount below {sv.inr(final['amount'])}.", 422)
            final = final | {"amount": value}
        result = await self.judge(kind, final, p)
        outside = bool(result["issues"] or result["not_covered"])
        if not reason and (how != "approve" or outside or result["look"]):
            raise sv.Problem("Write the conditions first." if how == "conditions" else "Write a short reason first.", 422)
        new = it | {"action": action, "reason": reason, "decided_by": user["id"], "final": final, "final_result": result}
        if how in (HOLD, "reject"):
            p["items"][key] = new | {"state": "waiting" if how == HOLD else "rejected"}
            if how == "reject":
                self.rejected(p, key, p["items"][key], user)
            self.save(p)
            self.log(p, f"{key.upper()}_{'WAITING' if how == HOLD else 'REJECTED'}", {"action": action, "reason": reason}, user)
            return
        if result["hard"]:
            raise sv.Problem("This can't be approved. Not met: " + "; ".join(result["hard"]) + ".")
        if outside:
            p["items"][key] = new | {"state": "first"}
            self.save(p)
            self.log(p, f"{key.upper()}_FIRST_SIGNATURE", {"action": action, "reason": reason}, user)
            return
        self._clear(user, p, key, new)

    def _clear(self, user: dict, p: dict, key: str, it: dict) -> None:
        p["items"][key] = it | {"state": "cleared", "on": date.today().isoformat()}
        self.cleared(p, key, p["items"][key])
        self.save(p)
        self.log(p, f"{key.upper()}_CLEARED", {"action": it["action"], "amount": it["final"].get("amount"), "second": it.get("second")}, user)

    async def before_paying(self, user: dict, p: dict, key: str, rev: int, also: tuple = ()) -> dict:
        """The last look before money goes out: a different person, and nothing changed since it was signed."""
        it = p["items"].get(key) or {}
        if rev != p["rev"] or it.get("state") != "cleared":
            raise sv.Problem("There is no approved payment to release. Reload and look again.")
        if user["id"] in (it["by"], it["decided_by"], it.get("second"), *also):
            raise sv.Problem("Someone who asked for, certified or approved this payment can't also release it.", 403)
        now = await self.judge(self.kinds[key], it["final"], p)
        if now["hard"] or not same(now, it["final_result"]):
            p["items"][key] = it | {"state": "checked", "result": await self.judge(self.kinds[key], it["data"], p)}
            self.save(p)
            raise sv.Problem("Something changed after this was approved, so it went back to the credit manager.")
        return it

    # ------------------------------------------------------------ stopping
    def stop(self, user: dict, pid: str, reason: str) -> None:
        p, reason = self.load(pid), " ".join(reason.split())[:400]
        if p["stopped"]:
            raise sv.Problem(f"This {self.word} is already stopped.")
        if not reason:
            raise sv.Problem("Write a short reason first.", 422)
        p["stopped"] = {"by": user["id"], "reason": reason, "on": date.today().isoformat()}
        self.save(p)
        self.log(p, "STOPPED", {"reason": reason}, user)

    def restart(self, user: dict, pid: str, reason: str, check: Callable = lambda p: None) -> None:
        p, reason = self.load(pid), " ".join(reason.split())[:400]
        if not p["stopped"]:
            raise sv.Problem(f"This {self.word} is not stopped.")
        if p["stopped"]["by"] == user["id"]:
            raise sv.Problem(f"Someone else must agree to restart a {self.word} you stopped.", 403)
        if not reason:
            raise sv.Problem("Write a short reason first.", 422)
        check(p)
        p["stopped"] = None
        self.save(p)
        self.log(p, "RESTARTED", {"reason": reason}, user)
