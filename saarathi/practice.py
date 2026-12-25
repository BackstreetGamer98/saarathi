"""Made-up customers at every stage, so that each person has something real to do when Saarathi is shown for the first time.
Each one goes through the same steps, checks and signatures as any other loan: nothing is written into the records by hand.
    .venv/bin/python -m saarathi.practice            adds them to a running Saarathi, once"""
from __future__ import annotations

import asyncio
import sys

import httpx

PEOPLE = {"officer": "anitha", "legal": "divya", "technical": "arjun", "cpc": "suresh"}
# name, loan, changes to the practice form, how far it goes, documents (None, True: good, False: with problems)
CASES = [
    ("Sathish Balan", "home", {"loan_amount": 2_800_000, "asset_value": 4_000_000}, "sent", None), ("Farida Begum", "affordable", {}, "sent", True), ("Harish Reddy", "plot", {}, "sent", None),
    ("Vetri Selvan", "cv", {"loan_amount": 1_300_000}, "ready", True), ("Nithya Prakash", "lap", {}, "ready", True), ("Joseph Antony", "tractor", {}, "ready", False), ("Gowri Shankar", "business", {}, "ready", True),
    ("Latha Mahesh", "car", {}, "senior", False), ("Imran Khan", "ce", {}, "senior", False),
    ("Revathi Mohan", "improve", {}, "terms", True), ("Bala Traders", "wc", {}, "terms", None),
    ("Dinesh Kumar", "car", {}, "final", None), ("Uma Maheswari", "extend", {}, "back", True),
    ("Prakash Rao", "car", {}, "paid", True), ("Selvi Arumugam", "tractor", {}, "missed", None), ("Mohan Das", "business", {}, "missed", None), ("Keerthana Iyer", "car", {}, "asked", None),
    ("Raghav Pillai", "car", {}, "complained", None), ("Zeenat Bano", "tractor", {}, "settling", None),
]


class Filler:
    def __init__(self, web: httpx.AsyncClient):
        self.web, self.who = web, ""

    async def do(self, user: str, method: str, path: str, **kw):
        if user != self.who:
            self.web.cookies.clear()
            (await self.web.post("/api/login", json={"user": user})).raise_for_status()
            self.who = user
        r = await self.web.request(method, "/api" + path, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{path}: {r.text[:200]}")
        return r.json()

    async def clear(self, cid: str, before: bool) -> None:
        for k in (await self.do("divya", "GET", f"/cases/{cid}"))["checks"]:
            if k["before_approval"] == before and k["open"] and k["state"] != "cleared":
                who, u = PEOPLE[k["role"]], f"/cases/{cid}/checks/{k['key']}"
                c = await self.do(who, "POST", u, json=await self.do(who, "GET", u + "/practice"))
                now = next(x for x in c["checks"] if x["key"] == k["key"])
                await self.do(who, "POST", u + "/decide", json={"action": k["actions"][0]["name"], "rev": now["rev"]})

    async def one(self, name: str, loan: str, change: dict, stop: str, docs: bool | None) -> str:
        s = await self.do("anitha", "POST", "/sessions", json={"language": ("ta", "te", "hi", "en")[len(name) % 4], "loan": loan})
        u = f"/sessions/{s['id']}"
        await self.do("anitha", "POST", u + "/consent", data={"agreed": "true", "method": "practice"})
        for line in await self.do("anitha", "GET", u + "/practice"):
            s = (await self.do("anitha", "POST", u + "/said", json={"text": line}))["session"]
        for k, v in ({"applicant_name": name} | change).items():
            s = await self.do("anitha", "POST", u + "/field", json={"key": k, "value": v})
        for f in s["fields"]:
            if f["state"] != "green":
                await self.do("anitha", "POST", u + "/field", json={"key": f["key"], "value": f["value"]})
        await self.do("anitha", "POST", u + "/bureau", json={"score": 760 + len(name)})
        if docs is not None:
            await self.do("anitha", "POST", u + f"/practice-set?good={str(docs).lower()}", json={})
        cid = (await self.do("anitha", "POST", u + "/send", json={}))["case_id"]
        if stop == "sent":
            return cid
        await self.clear(cid, True)
        if stop == "ready":
            return cid
        yes = {"action": "APPROVE_AS_APPLIED", "version": (await self.do("karthik", "GET", f"/cases/{cid}"))["version"], "reason": "Long record with us"}
        c = await self.do("karthik", "POST", f"/cases/{cid}/decide", json=yes)
        if stop == "senior" or c["stage"] == "senior" and stop == "ready":
            return cid
        if c["stage"] == "senior":
            await self.do("meera", "POST", f"/cases/{cid}/decide", json=yes)
        if stop == "terms":
            return cid
        await self.do("anitha", "POST", f"/cases/{cid}/heard", json={})
        if stop == "back":
            u = f"/cases/{cid}/checks/file"
            c = await self.do("suresh", "POST", u, json=await self.do("suresh", "GET", u + "/practice?good=false"))
            now = next(x for x in c["checks"] if x["key"] == "file")
            await self.do("suresh", "POST", u + "/decide", json={"action": "RETURN_FOR_REWORK", "rev": now["rev"], "reason": "Two boxes on page 3 are empty"})
        if stop in ("final", "back"):
            return cid
        await self.clear(cid, False)
        await self.do("suresh", "POST", f"/cases/{cid}/papers", json=await self.do("suresh", "POST", f"/cases/{cid}/practice-papers", json={}))
        for i in (await self.do("suresh", "GET", f"/cases/{cid}"))["checklist"]:
            await self.do("suresh", "POST", f"/cases/{cid}/tick", json={"item": i["id"], "done": True})
        await self.do("suresh", "POST", f"/cases/{cid}/release")
        if stop == "missed":
            await self.do("kavya", "POST", f"/accounts/{cid}/months", json={"paid": 5, "missed": 1 + len(name) % 2})
        if stop == "asked":
            await self.do("kavya", "POST", f"/accounts/{cid}/months", json={"paid": 14, "missed": 0})
            await self.do("kavya", "POST", f"/accounts/{cid}/requests/rate", json=await self.do("kavya", "GET", f"/accounts/{cid}/requests/rate/practice"))
        if stop == "complained":
            await self.do("kavya", "POST", f"/accounts/{cid}/months", json={"paid": 8, "missed": 0})
            await self.do("kavya", "POST", f"/accounts/{cid}/requests/complaint", json=await self.do("kavya", "GET", f"/accounts/{cid}/requests/complaint/practice"))
        if stop == "settling":
            await self.do("vikram", "POST", f"/accounts/{cid}/months", json={"paid": 6, "missed": 7})
            await self.do("vikram", "POST", f"/accounts/{cid}/requests/settle", json=await self.do("vikram", "GET", f"/accounts/{cid}/requests/settle/practice"))
        return cid

    async def project(self) -> None:
        """A builder's project whose land is cleared, waiting for its loan to be worked out."""
        if any(p["name"] == "Green Meadows" for p in await self.do("rohan", "GET", "/projects")):
            return
        pid = (await self.do("rohan", "POST", "/projects", json={"name": "Green Meadows", "builder": "Kaveri Homes", "city": "Tiruchirappalli", "flats": 64}))["id"]
        for k in ("title", "opinion", "rera"):
            u = f"/projects/{pid}/items/{k}"
            p = await self.do("divya", "POST", u, json=await self.do("divya", "GET", f"/projects/{pid}/practice/{k}"))
            await self.do("divya", "POST", u + "/decide", json={"action": next(x for x in p["kinds"] if x["key"] == k)["actions"][0]["name"], "rev": p["rev"], "reason": ""})

    async def dealer(self) -> None:
        if not any(d["name"] == "Velan Motors" for d in await self.do("rohan", "GET", "/dealers")):
            await self.do("rohan", "POST", "/dealers", json={"name": "Velan Motors", "city": "Salem", "sells": "Tractors"})


async def fill(web: httpx.AsyncClient, say=lambda text: None) -> int:
    """Adds the customers that are not there yet. Safe to run again."""
    f, added = Filler(web), 0
    have = {c["name"] for c in await f.do("karthik", "GET", "/cases")}
    for case in CASES:
        if case[0] not in have:
            try:
                await f.one(*case)
                added += 1
                say(f"{case[0]}: {case[3]}")
            except RuntimeError as e:  # one that can't go further stays where it is
                say(f"{case[0]} stopped early. {e}")
    for more in (f.project, f.dealer):
        try:
            await more()
        except RuntimeError as e:
            say(str(e))
    return added


async def _main() -> None:
    async with httpx.AsyncClient(base_url=sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8600", timeout=60) as web:
        print(f"{await fill(web, print)} made-up customers added.")


if __name__ == "__main__":
    asyncio.run(_main())
