"""The company's own data and backend. Everything the company changes is in the company/ folder; this file reads it.
SAARATHI_MODE in .env decides what Saarathi starts with:
  practice  the eleven made-up people, made-up customers and circulars, and the practice buttons (default)
  company   an empty Saarathi with the company's own people, customers and circulars, kept in its own database. Nothing made up
Both use the same rules and the same checks. People still sign in without a password, so Saarathi answers on this computer only.
    python run.py load     brings in new customers and circulars from the folder"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import os
import re
import sys
from pathlib import Path

from config.db import get_db
from config.settings import ROOT
from saarathi.backend import BackendError, backend
from workflow import ledger

FOLDER = ROOT / "company"
ROLES = {  # role: title, level, what they do. One or more people for each
    "officer": ("Field officer", 1, "Meets the customer and fills in the loan form"),
    "service": ("Customer service officer", 1, "Helps customers whose loan is already running"),
    "collector": ("Collections officer", 1, "Calls and visits customers who missed an EMI"),
    "legal": ("Legal officer", 2, "Checks who owns the property"),
    "technical": ("Technical officer", 2, "Values the property and visits building sites"),
    "projects": ("Project and dealer finance officer", 2, "Looks after builders and vehicle dealers"),
    "expert": ("Policy expert", 3, "Adds circulars and answers policy questions"),
    "cpc": ("CPC head", 3, "Checks the papers and releases the money"),
    "collhead": ("Collections head", 3, "Decides on settlements and legal notices"),
    "credit": ("Credit manager", 3, "Approves or turns down loans"),
    "senior": ("Senior credit head", 4, "Signs second on anything outside policy"),
}


def own() -> bool:
    return os.environ.get("SAARATHI_MODE", "practice").strip().lower() == "company"


class FileProblem(ValueError):
    """What is wrong in one of the company's files, with the line, so that it can be put right."""


def table(name: str, must: tuple[str, ...]) -> list[tuple[int, dict]]:
    """The lines of a CSV in the company folder with their line numbers. An Excel CSV with any common encoding will do."""
    path = FOLDER / name
    if not path.exists():
        return []
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeError:
            continue
    first = text.split("\n", 1)[0]
    rd = csv.DictReader(io.StringIO(text, newline=""), delimiter=";" if first.count(";") > first.count(",") else ",")
    heads = [re.sub(r"\W+", "_", (h or "").strip().lower()).strip("_") for h in rd.fieldnames or []]
    missing = [m for m in must if m not in heads]
    if missing:
        raise FileProblem(f"{name}: the first line must have {', '.join(missing)}.")
    rd.fieldnames = heads
    rows = [(rd.line_num, {k: (v or "").strip() for k, v in r.items() if k and not isinstance(v, list)}) for r in rd]
    return [(n, r) for n, r in rows if any(r.values())]


# ---------------------------------------------------------------- people
def people() -> dict[str, dict]:
    """The staff in people.csv, in the same form as the practice people."""
    out: dict[str, dict] = {}
    for n, r in table("people.csv", ("id", "name", "role")):
        uid, role = r["id"].lower(), r["role"].lower()
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", uid):
            raise FileProblem(f"people.csv, line {n}: the id must be small letters and numbers, such as ravi2.")
        if uid in out or uid == "saarathi":
            raise FileProblem(f"people.csv, line {n}: the id {uid} is used twice.")
        if role not in ROLES:
            raise FileProblem(f"people.csv, line {n}: {r['role'] or 'an empty role'} is not a role. Use one of: {', '.join(ROLES)}.")
        if not r["name"]:
            raise FileProblem(f"people.csv, line {n}: the name is empty.")
        title, level, does = ROLES[role]
        out[uid] = {"id": uid, "name": r["name"], "role": role, "title": r.get("title") or title, "level": level, "does": does}
    lacking = [ROLES[r][0].lower() for r in ROLES if r not in {u["role"] for u in out.values()}]
    if out and lacking:
        raise FileProblem(f"people.csv: nobody is the {', '.join(lacking)}. Each role needs at least one person, or loans will get stuck.")
    return out


# ---------------------------------------------------------------- interest rates
def rates() -> list[tuple[float, float]]:
    out = []
    for n, r in table("rates.csv", ("score_from", "rate")):
        try:
            low, rate = float(r["score_from"]), float(r["rate"])
        except ValueError:
            raise FileProblem(f"rates.csv, line {n}: both must be numbers.") from None
        if not 0 <= low <= 900 or not 0 < rate <= 60:
            raise FileProblem(f"rates.csv, line {n}: the score must be 0 to 900 and the rate more than 0 and at most 60.")
        out.append((low, rate))
    return sorted(out)


# ---------------------------------------------------------------- what was already brought in
def _seen(kind: str, key: str) -> bool:
    get_db().execute("CREATE TABLE IF NOT EXISTS saarathi_brought(kind TEXT NOT NULL, key TEXT NOT NULL, PRIMARY KEY(kind, key))")
    return bool(get_db().execute("SELECT 1 FROM saarathi_brought WHERE kind=? AND key=?", (kind, key)).fetchone())


def _note(kind: str, key: str) -> None:
    get_db().execute("INSERT OR IGNORE INTO saarathi_brought(kind, key) VALUES(?,?)", (kind, key))


# ---------------------------------------------------------------- customers
def customer(r: dict, users: dict[str, dict]) -> tuple[dict, str]:
    """The values of one line, or one sentence about what is wrong with it."""
    from saarathi.extract import clean
    from saarathi.languages import LANGS
    from saarathi.loans import LOANS
    loan, officer = LOANS.get((r.get("loan") or "").lower()), users.get((r.get("officer") or "").lower())
    if not loan:
        return {}, "Choose the loan." if not r.get("loan") else f"{r['loan']} is not a loan. Use one of: {', '.join(LOANS)}."
    if not officer or officer["role"] != "officer":
        return {}, "Choose the field officer." if not r.get("officer") else f"{r['officer']} is not a field officer in people.csv."
    if (r.get("language") or "en").lower() not in LANGS:
        return {}, f"The language must be one of: {', '.join(LANGS)}."
    given, bad = {}, []
    for k in loan.fields:
        if r.get(k):
            try:
                given[k] = clean(k, r[k], loan)
            except ValueError as e:
                bad.append(str(e))
    return given, " ".join(bad) or ("" if "applicant_name" in given else "The applicant_name is empty.")


def load_customers(users: dict[str, dict]) -> tuple[int, list[str]]:
    """New lines of customers.csv become forms waiting for their officer. Consent is asked first, as always, and the officer confirms every value."""
    from saarathi import service as sv
    from saarathi import store
    from saarathi.loans import LOANS
    added, wrong = 0, []
    try:
        rows = table("customers.csv", ("officer", "loan", "applicant_name"))
    except FileProblem as e:
        return 0, [str(e)]
    for n, r in rows:
        at = f"customers.csv, line {n}: "
        given, bad = customer(r, users)
        if bad:
            wrong.append(at + bad)
        else:
            loan, officer, lang = LOANS[r["loan"].lower()], users[r["officer"].lower()], (r.get("language") or "en").lower()
            key = r.get("customer_number") or hashlib.sha256(repr(sorted((k, v) for k, v in r.items() if v)).encode()).hexdigest()[:24]
            key = f"{key}/{loan.key}"
            if _seen("customer", key):
                continue
            s = sv.start(officer, lang, loan.key)
            s |= {"brought": given, "customer_number": r.get("customer_number", "")}
            store.save(s)
            _note("customer", key)
            added += 1
    return added, wrong


# ---------------------------------------------------------------- circulars
async def load_circulars(users: dict[str, dict]) -> tuple[int, list[str]]:
    from saarathi import intelligence as brain
    added, wrong = 0, []
    try:
        rows = table("circulars.csv", ("file", "number", "area"))
    except FileProblem as e:
        return 0, [str(e)]
    folder, listed = FOLDER / "circulars", set()
    for n, r in rows:
        at, name = f"circulars.csv, line {n}: ", r["file"]
        path = folder / name
        listed.add(name)
        if not name or Path(name).name != name or not path.is_file():
            wrong.append(f"{at}there is no file {name or '(empty)'} in company/circulars.")
        elif r["area"] not in brain.AREAS:
            wrong.append(f"{at}{r['area'] or 'an empty area'} is not an area. The areas are listed in docs/BUILD_ON_IT.md.")
        elif not r["number"]:
            wrong.append(f"{at}the number is empty.")
        elif path.stat().st_size > 15 * 1024 * 1024:
            wrong.append(f"{at}{name} is bigger than 15 MB.")
        else:
            data = path.read_bytes()
            key = hashlib.sha256(data + repr(sorted(r.items())).encode()).hexdigest()
            if _seen("circular", key):
                continue
            expert = next((u for u in users.values() if u["role"] == "expert"), {"id": "saarathi", "role": "expert"})
            try:
                out = (await brain.call(expert, "POST", "/ingest", files={"files": (name, data)}, data={"circular_number": r["number"], "department": r["area"],
                       "access_tier": "manager" if r.get("managers_only", "").lower() in ("yes", "y", "true", "1") else "general", "supersedes_circular": r.get("replaces", "")})).json()["files"][0]
            except (brain.Refused, KeyError, IndexError, ValueError) as e:
                wrong.append(f"{at}{e}")
                continue
            if out.get("status") in ("FAILED", "QUARANTINED", "REJECTED"):
                wrong.append(f"{at}{name} could not be read ({out.get('error') or out['status'].lower()}).")
                continue
            _note("circular", key)
            if out.get("status") != "SKIPPED_DUPLICATE":
                added += 1
                brain.changed(expert, "POLICY_CIRCULAR_UPLOADED", {"circular": r["number"], "area": r["area"], "file": name, "replaces": r.get("replaces", "")})
    if folder.is_dir():
        wrong += [f"company/circulars/{p.name}: add a line for it in circulars.csv." for p in sorted(folder.iterdir()) if p.is_file() and not p.name.startswith(".") and p.name not in listed]
    return added, wrong


# ---------------------------------------------------------------- the backend
_connect = None


def connect():
    """company/connect.py, loaded once. A mistake in it is said plainly instead of stopping Saarathi."""
    global _connect
    if _connect is None:
        spec = importlib.util.spec_from_file_location("company_connect", FOLDER / "connect.py")
        mod = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(mod)
        except Exception as e:  # the company's own code: anything can happen in it
            raise BackendError(f"company/connect.py has a mistake: {type(e).__name__}: {e}") from None
        sys.modules["company_connect"], _connect = mod, mod
    return _connect


def ready() -> list[str]:
    try:
        return [n for n in getattr(connect(), "READY", []) if callable(getattr(connect(), n, None))]
    except BackendError:
        return []


def ask(name: str, given):
    """One call to the company's backend. Whatever goes wrong becomes one plain sentence."""
    if name not in ready():
        raise BackendError("This connection is not set up yet. See company/connect.py")
    try:
        return getattr(connect(), name)(given)
    except BackendError:
        raise
    except Exception as e:
        raise BackendError(f"{name} in company/connect.py stopped with a mistake: {type(e).__name__}: {str(e)[:160]}") from None


# ---------------------------------------------------------------- the Set up page and `python run.py check`
async def status(brain_label: str = "", speech: bool = False) -> list[dict]:
    """What is ready and what is left, each with the next thing to do. ok: True ready, None optional, False must be put right."""
    from saarathi import intelligence as brain
    rows: list[dict] = []

    def add(what: str, ok, says: str, how: str = "") -> None:
        rows.append({"what": what, "ok": ok, "says": says, "how": how})
    if own():
        add("Data", True, "Your company's own. Nothing made up", "")
    else:
        add("Data", None, "Practice: made-up people, customers and circulars", "Press Use my own data, or type python run.py company")
    try:
        mine = people()
        if own():
            example = FOLDER / "examples" / "people.csv"
            made_up = example.exists() and {u["name"] for u in mine.values()} <= {r.split(",")[1] for r in example.read_text(encoding="utf-8").splitlines() if "," in r}
            nobody = sum(u["name"].startswith("(nobody yet)") for u in mine.values())
            add("People", bool(mine) and not made_up and not nobody, "Example names" if made_up and mine else f"{len(mine) - nobody} people" + (f", and nobody yet for {nobody} role{'s' if nobody > 1 else ''}" if nobody else "") if mine else "Nobody yet", "" if mine and not made_up and not nobody else "Drop in a list with each person's name and role")
        else:
            add("People", None, "The 11 practice people", "")
    except FileProblem as e:
        add("People", False, str(e), "Put it right in company/people.csv, then restart")
    try:
        r = rates()
        example = FOLDER / "examples" / "rates.csv"
        same = bool(r) and example.exists() and (FOLDER / "rates.csv").read_text(encoding="utf-8-sig").split() == example.read_text(encoding="utf-8").split()
        add("Interest rates", bool(r) and not same if own() else None if not r else True, "Example rates" if same else f"{len(r)} bands of credit score" if r else "Made up", "" if r and not same else "Drop in your rates: the credit score each one starts from, and the rate")
    except FileProblem as e:
        add("Interest rates", False, str(e), "Put it right in company/rates.csv, then restart")
    up = await brain.running()
    n = None
    if up:
        try:
            n = sum(c["status"] == "ACTIVE" for c in (await brain.call({"id": "saarathi", "role": "expert"}, "GET", "/circulars")).json()["circulars"])
        except (brain.Refused, KeyError, ValueError):
            n = None
    if up:
        add("Circulars", bool(n), f"{n or 0} in use", "" if n else "Drop in your circulars, one file each")
    else:
        add("Circulars", None if brain.mode() == "practice" else False, "Practice circulars, without search" if brain.mode() == "practice" else "The policy service is not running, so no loan can pass", "Install Docker Desktop, open it, and start Saarathi again")
    add("AI model", True if brain_label not in ("", "No AI model") else None, brain_label or "Chosen on the AI model page", "Optional. Choose Gemini, a local model or none on the AI model page")
    try:
        have = ready() if connect() else []
        if have and backend.on:
            backend.get("/")  # any answer will do: it only shows that something is there
        add("Your backend", True if have else None, f"Connected: {', '.join(x.replace('_', ' ') for x in have)}" if have else "Not connected. People type the details themselves", "" if have else "Try the example first: python run.py backend. Then put its address in .env as SAARATHI_BACKEND_URL")
    except BackendError as e:
        t = str(e)
        fine = t.startswith("Your backend answered with error") or "expected form" in t
        add("Your backend", fine, f"Connected: {', '.join(x.replace('_', ' ') for x in ready())}" if fine else t + ".", "" if fine else "Start your backend, or look at company/connect.py")
    add("Loan suggestions", None, "Learned from made-up past loans, so judge every loan yourself. They never approve anything", "docs/BUILD_ON_IT.md shows how to teach them with your own past loans" if own() else "")
    add("Listening to speech", True if speech else None, "On this computer" if speech else "Not installed", "" if speech else "Optional. Run once: python run.py --voice")
    add("Passwords", False if own() else None, "There are none yet: anyone at this computer can act as anyone", "Add sign-in before other people or real customers use Saarathi. docs/BUILD_ON_IT.md shows how")
    return rows


async def load(users: dict[str, dict]) -> dict:
    n, wrong = load_customers(users)
    m, wrong2 = await load_circulars(users)
    if n:
        ledger.append(None, "CUSTOMERS_BROUGHT_IN", {"count": n}, actor="saarathi")
    return {"customers": n, "circulars": m, "problems": wrong + wrong2}


def _users() -> dict[str, dict]:
    from saarathi.app import USERS
    return people() or USERS if own() else USERS


async def _command(word: str) -> int:
    from saarathi import store
    from saarathi import intelligence as brain
    if brain.mode() == "built_in":
        brain.use()
    if word == "load":
        if not own():
            print("This is for your company's own data. First: python run.py company")
            return 1
        store.init()
        ledger._init()
        r = await load(_users())
        print(f"{r['customers']} new customers and {r['circulars']} new circulars.")
        for p in r["problems"]:
            print("  ! " + p)
        return 1 if r["problems"] else 0
    rows = await status()
    for x in rows:
        print(f" {'OK ' if x['ok'] else ' ! ' if x['ok'] is False else ' - '} {x['what']}: {x['says']}" + (f"\n       {x['how']}" if x["how"] else ""))
    return 0


if __name__ == "__main__":
    import asyncio
    try:
        sys.exit(asyncio.run(_command(sys.argv[1] if len(sys.argv) > 1 else "check")))
    except FileProblem as e:
        sys.exit(str(e))
