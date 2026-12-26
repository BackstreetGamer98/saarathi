"""Any file into Saarathi: PDF, Word, Excel, CSV, JSON, text, photos and scans. It works out what a file is (a list of customers, the staff, interest
rates or a circular), shows what it read, and saves only what a person has looked at and agreed to. What is saved goes into the company folder as plain
CSV and text, so there is one place for everything. The file itself is not kept. Everything happens on this computer; no AI model is used.
A paper of one customer, such as a salary slip, belongs in that customer's loan and is not taken here."""
from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter

from config.db import get_db
from policy_brain.classifier import _split_sentences, extract_hard_caps
from saarathi import company, documents
from saarathi.documents import Line, Unreadable
from saarathi.languages import LANGS
from saarathi.loans import CHECKS, LOANS

KINDS = documents.KINDS + (".md",)
MOST = 500  # rows shown and saved at a time
KIND = {"customers": "A list of customers", "people": "A list of your staff", "rates": "Interest rates", "circular": "A circular"}

# ---------------------------------------------------------------- what a column is called on other people's lists. The first that fits wins
_C = [("customer_number", r"(customer|cust|client|cif|member|account|a/c|lead|application|appl)\s*(no|num|number|id|code|#)\b|^(cif|ucic)$"), ("joint_income", r"(co.?app\w*|joint|spouse).*(income|salary)"),
      ("officer", r"(field|sales|loan|relationship|assigned)?\s*(officer|executive|\brm\b|\bso\b)|assigned to|handled by"), ("language", r"language|mother tongue"),
      ("applicant_name", r"^((customer|applicant|borrower|client|party|full)('?s)?\s*)?(full )?name( of (the )?(customer|applicant|borrower|client))?$|^(customer|applicant|borrower|client)$"),
      ("loan_amount", r"(loan|finance)\s*(amount|amt|needed|required|requested)|amount (needed|required|requested|applied)|(required|requested|applied) (amount|loan)|top.?up needed"),
      ("old_balance", r"outstanding|(loan )?balance( now)?$"), ("months_paid", r"months (re)?paid"), ("tenure_months", r"tenure|tenor|repay|(loan )?(period|term)\b|no\.? of (months|emis)"),
      ("existing_emi", r"\bemis?\b|obligation"), ("yearly_sales", r"turnover|(yearly|annual) sales"), ("monthly_income", r"(monthly|net|gross|take.?home)?\s*(income|salary|profit|\bpay\b)"),
      ("work_cost", r"(cost|estimate).*(work|building|construction)|construction cost"), ("asset_value", r"(property|house|flat|plot|vehicle|car|machine|asset|market|on.?road)\s*(value|price|cost)|^(price|value)$"),
      ("loan", r"^(type of loan|loan( type| product| kind)?|product|scheme)$"), ("condition", r"new (or|/) used|condition"), ("vehicle_year", r"(model|make|mfg|manufacturing)\s*(year|yr)"), ("vehicle", r"^(vehicle|car|machine)( type)?$"),
      ("property_kind", r"^(type of property|property( type)?)$"), ("home_use", r"what the loan is for"), ("purpose", r"purpose"), ("work", r"occupation|employment|type of work|profession"), ("business_kind", r"(kind|type|nature) of business|business type"),
      ("experience_years", r"years in business|experience|vintage"), ("land_acres", r"acre|land"), ("owns_home", r"owns another"), ("age_years", r"^(customer'?s? |applicant'?s? )?age\b")]
_P = [("id", r"^(id|user ?(id|name)|login|staff (id|code)|emp(loyee)? ?(id|code|no))$"), ("name", r"^((staff|employee|officer|user|full) )?name$|name of (the )?(employee|staff)"), ("role", r"role|designation|position|department|post$"), ("title", r"^(job )?title$")]
_R = [("score_from", r"score|cibil"), ("rate", r"rate|interest|roi|% ?p\.?a")]
_NEVER = re.compile(r"\bpan\b|aadha+r|\buid\b|mobile|phone|contact|e-?mail|address|\bdob\b|birth|password|account number|\bifsc\b", re.I)
HEADS = {"customers": _C, "people": _P, "rates": _R}
LABEL = {"customer_number": "Customer number", "officer": "Field officer", "loan": "Loan", "language": "Language", "id": "Id", "name": "Name", "role": "Role", "title": "Title", "score_from": "Credit score from", "rate": "Rate, % a year"}
for _l in LOANS.values():
    for _k in _l.fields:
        LABEL.setdefault(_k, _l.label_of(_k))
LABEL |= {"asset_value": "Value or price", "vehicle": "Vehicle or machine", "monthly_income": "Monthly income"}

ROLE = [("collhead", r"collections?.*(head|manager)|(head|manager).*collections?|recovery head"), ("senior", r"senior credit|credit head|head.*credit|chief credit|zonal credit"), ("credit", r"credit|underwrit|sanction"), ("cpc", r"\bcpc\b|operations|disburs|processing"),
        ("collector", r"collect|recovery"), ("legal", r"legal|advocate|lawyer"), ("technical", r"technical|valu|engineer"), ("projects", r"project|dealer|builder"), ("expert", r"policy|compliance|product"), ("service", r"service|support|care"), ("officer", r"officer|executive|sales|field|relationship")]
LOAN_WORDS = [("affordable", r"affordable|pmay"), ("topup", r"top.?up"), ("takeover", r"balance transfer|take.?over|\bbt\b"), ("improve", r"improve|renovat|repair"), ("extend", r"exten"), ("lap", r"against property|\blap\b|mortgage"), ("plot", r"plot|land"), ("home", r"home|hous|\bhl\b"),
              ("tractor", r"tractor|farm"), ("ce", r"construction|equipment|excavat|\bce\b"), ("cv", r"commercial vehicle|truck|bus\b|lorry|tipper|\bcv\b"), ("car", r"\bcar\b|auto|\bcl\b"), ("wc", r"working capital|\bwc\b"), ("business", r"business|msme|sme")]


def _head(text: str, kind: str) -> str:
    t = re.sub(r"\((?:rs\.?|inr|₹|in rupees|rupees)\)|₹|[_:*]+", " ", str(text)).strip().lower()
    t = " ".join(t.split()).rstrip(".")
    if not t or len(t) > 60 or _NEVER.search(t):
        return ""
    if t.replace(" ", "_") in LABEL and any(k == t.replace(" ", "_") for k, _ in HEADS[kind]):
        return t.replace(" ", "_")
    return next((k for k, rx in HEADS[kind] if re.search(rx, t)), "")


# ---------------------------------------------------------------- rows out of any file
def _text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeError:
            continue
    raise Unreadable("This text could not be read. Save it again as UTF-8.")


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v).split())[:200]


def _grids(name: str, data: bytes) -> list[list[list[str]]]:
    """Real tables in the file, as rows of cells."""
    low = name.lower()
    try:
        if low.endswith(".xlsx"):
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            return [[[_cell(c) for c in r] for r in ws.iter_rows(max_row=5000, max_col=60, values_only=True)] for ws in wb.worksheets]
        if low.endswith(".csv"):
            text = _text(data)
            first = next((x for x in text.splitlines() if x.strip()), "")
            return [[[_cell(c) for c in r] for r in csv.reader(io.StringIO(text), delimiter=max(",;\t|", key=first.count))][:5000]]
        if low.endswith(".json"):
            d = json.loads(_text(data))
            lists = [d] if isinstance(d, list) else [v for v in d.values() if isinstance(v, list)] or [[d]] if isinstance(d, dict) else []
            out = []
            for rows in lists:
                rows = [r for r in rows if isinstance(r, dict)][:5000]
                heads = list(dict.fromkeys(k for r in rows for k in r))
                if heads:
                    out.append([heads] + [[_cell(r.get(h)) for h in heads] for r in rows])
            return out
        if low.endswith(".docx"):
            import docx
            return [[[_cell(c.text) for c in r.cells] for r in t.rows] for t in docx.Document(io.BytesIO(data)).tables]
    except Unreadable:
        raise
    except Exception as e:  # noqa: BLE001  a damaged file can fail in any way inside these libraries
        raise Unreadable("This file could not be opened. Save it again, or send it in another form.") from e
    return []


_GAP = re.compile(r"\s{2,}|\t+|\s*\|\s*")


def _spans(text: str) -> list[tuple[int, int, str]]:
    """The columns of one printed line, with where each begins and ends."""
    out, at = [], 0
    for m in [*_GAP.finditer(text), None]:
        end = m.start() if m else len(text)
        if text[at:end].strip():
            lead = len(text[at:end]) - len(text[at:end].lstrip())
            out.append((at + lead, end, " ".join(text[at:end].split())))
        at = m.end() if m else end
    return out


def _printed(lines: list[Line], kind: str) -> tuple[list[list[str]], list[str]]:
    """A table that is only printed (PDF, photo, text): its headings, then every line under them. A line that does not fit is reported, never guessed."""
    for i, x in enumerate(lines[:60]):
        head = _spans(x.text)
        keys = [_head(t, kind) for _, _, t in head]
        if len({k for k in keys if k}) < 2 or len(head) < 2:
            continue
        rows, odd = [[t for _, _, t in head]], []
        for y in lines[i + 1:]:
            cells = _spans(y.text)
            if [c[2] for c in cells] == rows[0] or re.fullmatch(r"[\s\-_=.|]*", y.text) or re.match(r"\s*(page \d+|total\b)", y.text, re.I):
                continue  # the headings again on the next page, a ruled line, a total
            if len(cells) == len(head):
                rows.append([c[2] for c in cells])
            elif len(cells) >= 2 and y.sure == 1.0 and len(cells) < len(head):  # an empty cell: go by where each column stands
                row, ok = [""] * len(head), True
                for a, b, t in cells:
                    best = max(range(len(head)), key=lambda j: min(b, head[j][1]) - max(a, head[j][0]))
                    if min(b, head[best][1]) - max(a, head[best][0]) <= 0 or row[best]:
                        ok = False
                        break
                    row[best] = t
                if ok:
                    rows.append(row)
                else:
                    odd.append(f"Page {y.page}, line {y.no}: its columns do not line up, so it was left out.")
            elif len(cells) >= 2:
                odd.append(f"Page {y.page}, line {y.no}: it has {len(cells)} columns instead of {len(head)}, so it was left out.")
        if len(rows) > 1:
            return rows, odd
    return [], []


_PAIR = re.compile(r"(?:^|\s{2,}|\|)\s*([A-Za-z][A-Za-z .'/()%-]{1,45}?)\s*(?::|\s{3,}|\|)\s*(\S(?:.*?\S)?)(?=\s{2,}[A-Za-z][A-Za-z .'/()%-]{1,45}?\s*:|\s*$|\s*\|)")


def _form(pairs: list[tuple[str, str]], kind: str) -> list[list[str]]:
    """One filled-in form, or several one after another, as rows."""
    people: list[dict[str, str]] = []
    first = "applicant_name" if kind == "customers" else "name"
    for label, value in pairs:
        k = _head(label, kind)
        if k and value:
            if not people or k in people[-1] and k == first:
                people.append({})
            people[-1].setdefault(k, value)
    keys = list(dict.fromkeys(k for p in people for k in p))
    return [keys] + [[p.get(k, "") for k in keys] for p in people] if keys and first in keys else []


def _best(grid: list[list[str]], kind: str) -> tuple[int, list[str]]:
    """The heading row of a table and what each column is."""
    top = (0, [])
    for i, row in enumerate(grid[:15]):
        keys = [_head(c, kind) for c in row]
        if len({k for k in keys if k}) > len({k for k in top[1] if k}):
            top = (i, keys)
    return top


# ---------------------------------------------------------------- one value, tidied
def _role(text: str) -> str:
    t = text.strip().lower()
    return t if t in company.ROLES else next((r for r, (title, _, _) in company.ROLES.items() if title.lower() == t), "") or next((r for r, rx in ROLE if re.search(rx, t)), "")


def _tidy(key: str, text: str, kind: str, users: dict) -> str:
    t = text.strip()
    if not t or t.lower() in ("-", "--", "na", "n/a") or t.lower() in ("nil", "none") and key not in ("existing_emi", "joint_income"):  # not known stays empty; only "nil" is a real zero
        return ""
    if kind == "people":
        return _role(t) if key == "role" else re.sub(r"[^a-z0-9_]", "", t.lower())[:30] if key == "id" else t
    if kind == "rates" or key == "customer_number":
        return re.sub(r"[^\d.].*$", "", t) if kind == "rates" else re.sub(r"[^A-Za-z0-9_.-]", "", t)[:40]
    if key == "loan":
        low = t.lower()
        return low if low in LOANS else next((k for k, x in LOANS.items() if x.label.lower() == low), "") or next((k for k, rx in LOAN_WORDS if re.search(rx, low)), "")
    if key == "language":
        return next((k for k, v in LANGS.items() if t.lower() in (k, v.lower())), "")
    if key == "officer":
        same = [u["id"] for u in users.values() if u["role"] == "officer" and t.lower() in (u["id"], u["name"].lower(), u["name"].lower().split()[0])]
        return same[0] if len(same) == 1 else ""
    kinds = {x.spec(key)[1] for x in LOANS.values() if key in x.fields}
    if kinds & {"text"}:
        return " ".join(t.split())
    if kinds & {"choice"}:
        opts = list(dict.fromkeys(o for x in LOANS.values() if key in x.fields for o in x.options(key)))
        hit = [o for o in opts if o.lower() == t.lower()] or [o for o in opts if t.lower() in o.lower() or o.lower() in t.lower()]
        return hit[0] if len(hit) == 1 else {"yes": "Yes", "no": "No", "y": "Yes", "n": "No"}.get(t.lower(), "Self-employed" if key == "work" and re.search(r"self|business|own", t, re.I) else "Salaried" if key == "work" and re.search(r"salar|service|employ", t, re.I) else t)
    if t.lower() in ("nil", "none", "no"):
        return "0"
    m = re.match(r"(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(lakhs?|lacs?|l\b|crores?|cr\b|k\b|thousand)?\s*(years?|yrs?)?", t, re.I)
    if not m or not m.group(1).strip(","):
        return t
    n = float(m.group(1).replace(",", "")) * {"l": 1e5, "c": 1e7, "k": 1e3, "t": 1e3}.get((m.group(2) or " ")[0].lower(), 1)
    if key in ("tenure_months", "months_paid") and m.group(3):
        n *= 12
    return str(int(n)) if n == int(n) else str(round(n, 2))


# ---------------------------------------------------------------- looking
def _table(grids: list, lines: list[Line], kind: str) -> tuple[list[list[str]], list[str], list[str]]:
    """The best table of this kind in the file: heading and rows, the key of each column, and the lines that did not fit."""
    top: tuple = ([], [], [])
    for g in grids:
        i, keys = _best(g, kind)
        if len({k for k in keys if k}) >= 2 and len({k for k in keys if k}) > len({k for k in top[1] if k}):
            top = ([r for r in g[i:] if any(r)], keys, [])
    if not top[0] and lines:
        rows, odd = _printed(lines, kind)
        if rows:
            top = (rows, [_head(c, kind) for c in rows[0]], odd)
    return top


def _enough(keys: list[str], kind: str) -> bool:
    k = set(keys)
    return {"customers": "applicant_name" in k and len(k - {""}) >= 2 and bool(k & {"loan_amount", "loan", "monthly_income", "customer_number", "asset_value"}), "people": {"name", "role"} <= k, "rates": {"score_from", "rate"} <= k}[kind]


def look(name: str, data: bytes, users: dict, force: str = "") -> dict:
    """What this file is and what was read from it. Nothing is saved."""
    low = name.lower()
    if not low.endswith(KINDS):
        raise Unreadable("Saarathi can read PDF, Word (.docx), Excel (.xlsx), CSV, JSON and text files, and photos in PNG, JPG or TIFF. Save this one as one of those.")
    grids = _grids(name, data)
    lines = [] if low.endswith((".xlsx", ".csv", ".json")) else documents.lines_of(name.removesuffix(".md") + ".txt" if low.endswith(".md") else name, data)
    if not grids and not lines:
        raise Unreadable("Nothing could be read in this file.")
    photo = any(x.sure < 1 for x in lines)
    text = "\n".join(x.text for x in lines) or "\n".join("  ".join(filter(None, r)) for g in grids for r in g)
    found = {k: _table(grids, lines, k) for k in ("people", "rates", "customers")}
    limits = _limits(text)
    kind = force if force in KIND else ""
    if not kind:
        kind = next((k for k in ("people", "rates", "customers") if _enough(found[k][1], k) and (len(found[k][0]) > 2 or k != "customers")), "")
    if not kind and (limits and (len(limits) > 1 or re.search(r"circular|policy|guideline", text, re.I))):
        kind = "circular"
    if not kind:
        paper = documents.kind_of(text, name)
        if paper != "other" and not re.search(r"loan application|application form", text[:600], re.I):
            return {"kind": "paper", "photo": photo, "say": f"This looks like one customer's paper ({documents.TYPES[paper][0].lower()}). Open that customer's loan and add it under Customer's documents, where it is checked against the form."}
    if kind == "circular":
        return _circular(name, lines, text, limits, photo)
    if not kind and _enough(found["customers"][1], "customers"):
        kind = "customers"
    rows, keys, odd = found.get(kind) or ([], [], [])
    if kind in ("", "customers") and not _enough(keys, "customers"):  # a filled-in form instead of a list
        pairs = [(m.group(1), m.group(2)) for x in lines for m in _PAIR.finditer(x.text)] + [(r[0], r[1]) for g in grids for r in g if len([c for c in r if c]) == 2 and len(r) >= 2]
        form = _form(pairs, "customers")
        if form and _enough(form[0], "customers"):
            kind, rows, keys, odd = "customers", form, form[0], []
    if not kind or not rows:
        if kind:
            raise Unreadable(f"No table was found that looks like {KIND[kind].lower()}. The first line should name the columns.")
        return {"kind": "", "photo": photo, "say": "Saarathi could not tell what this is. If you know, choose it here."}
    return _rows(kind, rows, keys, odd, users, photo)


def _rows(kind: str, rows: list[list[str]], keys: list[str], odd: list[str], users: dict, photo: bool) -> dict:
    used, cols, left = set(), [], []
    for i, k in enumerate(keys):
        head = rows[0][i] if i < len(rows[0]) else ""
        if k and k not in used:
            used.add(k)
            cols.append((i, k))
        elif head:
            left.append(LABEL.get(head, head))
    body = [{k: _tidy(k, r[i] if i < len(r) else "", kind, users) for i, k in cols} for r in rows[1:]]
    main = {"customers": "applicant_name", "people": "name", "rates": "score_from"}[kind]
    body = [r for r in body if r.get(main) or sum(bool(v) for v in r.values()) > 1]
    for r in [r for r in body if kind != "rates" and sum(ch.isdigit() for ch in r.get(main) or "") > 2]:
        body.remove(r)
        odd = [*odd, f"“{r[main][:60]}” does not look like a name, so that line was left out."]
    if len(body) > MOST:
        odd = [*odd, f"Only the first {MOST} of {len(body)} lines are shown. Send the rest in another file."]
    out = {"kind": kind, "photo": photo, "columns": [{"key": k, "label": LABEL[k]} for _, k in cols], "rows": body[:MOST], "left_out": left, "problems": odd, "say": ""}
    if kind == "customers":  # what every line needs, chosen once for all of them when the file does not say
        for k in ("officer", "loan", "language"):
            if k not in used:
                out["columns"].append({"key": k, "label": LABEL[k]})
                for r in out["rows"]:
                    r[k] = "en" if k == "language" else ""
        staff = [u for u in users.values() if u["role"] == "officer"]
        for r in out["rows"]:
            r["officer"] = r["officer"] or (staff[0]["id"] if len(staff) == 1 else "")
            r["language"] = r["language"] or "en"
    if kind == "people" and "id" not in used:
        seen: Counter = Counter(users)
        out["columns"].insert(0, {"key": "id", "label": LABEL["id"]})
        for r in out["rows"]:
            base = re.sub(r"[^a-z0-9]", "", (r.get("name") or "person").lower().split()[0])[:20] or "person"
            base, n = base if len(base) > 1 and base[0].isalpha() else "p" + base, 1
            while (uid := base if n == 1 else f"{base}{n}") in seen:
                n += 1
            seen[uid] += 1
            r["id"] = uid
    return out | {"choices": _choices(users)}


def _choices(users: dict) -> dict:
    return {"officer": [[u["id"], u["name"]] for u in users.values() if u["role"] == "officer"], "loan": [[k, x.label] for k, x in LOANS.items()], "language": [[k, v] for k, v in LANGS.items()], "role": [[k, v[0]] for k, v in company.ROLES.items()]}


# ---------------------------------------------------------------- circulars
def _paragraphs(lines: list[Line]) -> str:
    """Printed lines joined back into sentences, so that a rule broken over two lines is still one rule."""
    out = ""
    for x in lines:
        t = " ".join(x.text.split())
        if not t or re.fullmatch(r"(page )?\d+( of \d+)?", t, re.I):
            continue
        new = not out or out.rstrip()[-1:] in ".:;!?" or re.match(r"(\d+[.)]|[-*•]|\(?[a-z]\))\s", t) or len(out.rstrip().rsplit("\n", 1)[-1]) < 45
        out += ("\n" if new and out else " " if out else "") + t
    return out


def _limits(text: str) -> list[dict]:
    out = []
    for s in _split_sentences(re.sub(r"[ \t]+", " ", text)):
        for cap, value in extract_hard_caps(s).items():
            if cap in CHECKS:
                out.append({"what": CHECKS[cap][0], "value": f"{'at least' if cap.startswith('min_') else 'at most'} {value}{CHECKS[cap][2]}", "sentence": s})
    return out


_AREA_WORDS = [("Home Loans, all", r"home loan|housing loan"), ("Affordable Home Loans", r"affordable"), ("Plot Loans", r"plot"), ("Home Improvement Loans", r"improvement"), ("Home Extension Loans", r"home extension"), ("Top-up Loans", r"top.?up"), ("Balance Transfer Loans", r"balance transfer"),
               ("Loans Against Property, all", r"against property|\blap\b"), ("Tractors, new and used", r"tractor"), ("Construction Equipment, new and used", r"construction equipment"), ("Commercial Vehicles, new and used", r"commercial vehicle|\btruck"), ("Cars, new and used", r"\bcars?\b"),
               ("Working Capital", r"working capital"), ("Small Business Loans", r"small business|msme"), ("KYC/AML", r"\bkyc\b|money laundering"), ("Collections", r"collection"), ("Calls and Visits", r"calls? (and|or) visits?|calling hours"), ("Settlements", r"settlement"),
               ("Legal Notice and Possession", r"sarfaesi|possession"), ("Property Valuation", r"valuation|valuer"), ("Property Title and Legal Opinion", r"legal opinion|encumbrance"), ("RERA", r"\brera\b"), ("Mortgage and CERSAI", r"cersai"), ("e-NACH Mandates", r"e-?nach|mandate"),
               ("Closing a Loan Early", r"foreclos|pre-?clos|closing .* early"), ("Customer Complaints", r"complaint|grievance"), ("Dealers", r"dealer"), ("Builder Projects", r"builder"), ("Credit Appraisal", r"credit apprais|retail loan")]


def _area(text: str) -> str:
    """The best guess, from the title and how often the words come. Only a guess: a person always confirms it."""
    head, low = text[:300].lower(), text.lower()
    score = Counter({a: len(re.findall(rx, low)) + 4 * len(re.findall(rx, head)) for a, rx in _AREA_WORDS})
    (best, n), (_, second) = score.most_common(2)
    if not n or n == second:
        return ""
    for old, fine in (("Cars, new and used", "Cars"), ("Commercial Vehicles, new and used", "Commercial Vehicles"), ("Tractors, new and used", "Tractors"), ("Construction Equipment, new and used", "Construction Equipment")):
        if best == old:
            new, used = len(re.findall(r"\bnew\b", low)), len(re.findall(r"\bused\b|second.?hand", low))
            return f"{fine}, new" if new and not used else f"{fine}, used" if used and not new else best
    return best


def _circular(name: str, lines: list[Line], text: str, limits: list[dict], photo: bool) -> dict:
    from saarathi.intelligence import AREAS
    body = _paragraphs(lines) if lines else text
    m = re.search(r"(?:circular|policy|reference|ref)\s*(?:number|no|ref)?\s*\.?\s*[:#-]?\s*((?=[A-Z0-9/.-]*\d)[A-Z][A-Z0-9]*(?:[/.-][A-Z0-9]+)+)", text, re.I)
    limits = _limits(body) or limits
    say = "" if limits else "No limit was found in it. People can still search it and ask about it, but it will not check any loan."
    return {"kind": "circular", "photo": photo, "say": say, "number": (m.group(1).rstrip(".-") if m else "")[:64], "area": _area(text), "areas": AREAS, "limits": limits[:40], "text": body[:200_000], "title": re.sub(r"\.\w+$", "", name)[:80], "problems": []}


# ---------------------------------------------------------------- saving, after a person agreed
def _write(name: str, rows: list[dict], first: tuple[str, ...]) -> None:
    keys = list(dict.fromkeys([*first, *(k for r in rows for k in r)]))
    path = company.FOLDER / name
    fresh = path.with_suffix(".new")
    with fresh.open("w", encoding="utf-8-sig", newline="") as f:  # the mark lets Excel open Tamil and Hindi names
        w = csv.DictWriter(f, keys, restval="")
        w.writeheader()
        w.writerows(rows)
    fresh.replace(path)


def _now(name: str, must: tuple[str, ...]) -> list[dict]:
    return [r for _, r in company.table(name, must)]


def _example(name: str, rows: list[dict], key: str) -> bool:
    """Only the example lines are in the file, so they make way for the real ones."""
    path = company.FOLDER / "examples" / name
    if not path.exists() or not rows:
        return False
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {r[key] for r in rows} <= {r[key] for r in csv.DictReader(f)}


def _clean(rows: list, keys) -> list[dict]:
    out = []
    for r in rows[:MOST]:
        if isinstance(r, dict):
            one = {k: " ".join(str(r.get(k) or "").split())[:200] for k in keys}
            if any(one.values()):
                out.append({k: ("'" + v if v and v[0] in "=+@" else v) for k, v in one.items()})  # Excel must never run a cell as a formula
    return out


def save_people(rows: list, users: dict) -> str:
    new = _clean(rows, ("id", "name", "role", "title"))
    old = _now("people.csv", ("id", "name", "role"))
    if _example("people.csv", old, "id"):
        old = []
    old = [r for r in old if not r["name"].startswith("(nobody yet)")]
    have = {r["id"]: r for r in old}
    for r in new:
        r["id"] = r["id"].lower()
        have[r["id"]] = r
    if len({r["id"] for r in new}) != len(new):
        raise ValueError("Two people have the same id. Change one of them.")
    for r in have.values():
        if r["role"] not in company.ROLES:
            raise ValueError(f"Choose a role for {r['name'] or r['id']}.")
        if not r["name"] or not re.fullmatch(r"[a-z][a-z0-9_]{1,30}", r["id"]):
            raise ValueError(f"{r['name'] or r['id'] or 'One line'} needs a name and an id of small letters and numbers.")
    empty = [k for k in company.ROLES if k not in {r["role"] for r in have.values()}]
    all_ = [*have.values(), *({"id": f"{k}_nobody", "name": f"(nobody yet) {company.ROLES[k][0]}", "role": k, "title": ""} for k in empty)]
    before = (company.FOLDER / "people.csv").read_bytes() if (company.FOLDER / "people.csv").exists() else None
    _write("people.csv", all_, ("id", "name", "role", "title"))
    try:
        mine = company.people()
    except company.FileProblem:
        (company.FOLDER / "people.csv").write_bytes(before) if before else (company.FOLDER / "people.csv").unlink()
        raise
    users.clear()
    users.update(mine)
    moved, to = 0, next(u for u in mine.values() if u["role"] == "officer")
    for r in get_db().execute("SELECT id, body FROM saarathi_sessions WHERE case_id IS NULL"):
        s = json.loads(r["body"])
        if s.get("brought") and s["status"] == "new" and s["officer"] not in mine:  # nobody would ever see this customer again
            get_db().execute("UPDATE saarathi_sessions SET officer=?, body=? WHERE id=?", (to["id"], json.dumps(s | {"officer": to["id"]}, ensure_ascii=False), r["id"]))
            moved += 1
    return f"{len(new)} people saved." + (f" {moved} customers of an officer who is no longer on the list now go to {to['name']}." if moved else "") + (f" Nobody is named yet for: {', '.join(company.ROLES[k][0].lower() for k in empty)}." if empty else "")


def save_rates(rows: list) -> str:
    from workflow import downstream
    new = _clean(rows, ("score_from", "rate"))
    path = company.FOLDER / "rates.csv"
    before = path.read_bytes() if path.exists() else None
    if not new:
        raise ValueError("There is no rate to save.")
    _write("rates.csv", new, ("score_from", "rate"))
    try:
        downstream.RATES[:] = company.rates()
    except company.FileProblem:
        path.write_bytes(before) if before else path.unlink()
        raise
    return f"{len(new)} interest rates saved. They replace the ones before, for loans decided from now on."


def save_customers(rows: list, users: dict) -> dict:
    fields = ("customer_number", "officer", "loan", "language", *dict.fromkeys(k for x in LOANS.values() for k in x.fields))
    new = _clean(rows, fields)
    good, wrong = [], []
    for i, r in enumerate(new):
        _, bad = company.customer(r, users)
        (wrong.append({"row": i, "say": bad}) if bad else good.append(r))
    if wrong:
        return {"wrong": wrong[:MOST]}
    path = company.FOLDER / "customers.csv"
    old = _now("customers.csv", ("officer", "loan", "applicant_name")) if path.exists() else []
    if _example("customers.csv", old, "customer_number"):
        old = []
    same = lambda r: (r.get("customer_number"), r.get("loan")) if r.get("customer_number") else tuple(sorted((k, v) for k, v in r.items() if v))
    seen = {same(r) for r in old}
    add = [r for r in good if same(r) not in seen]
    used = [k for k in fields if any(r.get(k) for r in [*old, *add])]
    _write("customers.csv", [{k: r.get(k, "") for k in used} for r in [*old, *add]], ("officer", "loan", "applicant_name"))
    n, problems = company.load_customers(users)
    twice = len(good) - len(add)
    return {"say": f"{n} customers given to their officers." + (f" {twice} were already there." if twice else ""), "problems": problems}


async def save_circular(b: dict, users: dict) -> dict:
    from saarathi.intelligence import AREAS
    number, area, text = " ".join(str(b.get("number") or "").split()), b.get("area"), str(b.get("text") or "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9/._-]{2,63}", number):
        raise ValueError("Type the circular's number, such as HO/CREDIT/2026/14.")
    if area not in AREAS:
        raise ValueError("Choose what the circular is about.")
    if len(text.strip()) < 40:
        raise ValueError("There is too little text in this circular.")
    rows = _now("circulars.csv", ("file", "number", "area")) if (company.FOLDER / "circulars.csv").exists() else []
    if any(r["number"] == number and r["area"] == area for r in rows) and b.get("replaces") != number:
        raise ValueError(f"Circular {number} is already here. If this is a newer one, give it its own number and say which it replaces.")
    folder = company.FOLDER / "circulars"
    folder.mkdir(exist_ok=True)
    base = re.sub(r"[^A-Za-z0-9]+", "-", number).strip("-").lower()
    name = next(n for i in range(1, 1000) if not (folder / (n := f"{base}{'' if i == 1 else f'-{i}'}.txt")).exists())
    (folder / name).write_text(text, encoding="utf-8")
    line = {"file": name, "number": number, "area": area, "managers_only": "yes" if b.get("managers_only") else "no", "replaces": " ".join(str(b.get("replaces") or "").split())[:64]}
    _write("circulars.csv", [*rows, line], ("file", "number", "area", "managers_only", "replaces"))
    n, problems = await company.load_circulars(users)
    mine = [p for p in problems if name in p or f"line {len(rows) + 2}:" in p]
    if mine:  # it did not go in, so it must not look as if it had
        _write("circulars.csv", rows, ("file", "number", "area", "managers_only", "replaces"))
        (folder / name).unlink(missing_ok=True)
        raise ValueError(re.sub(r"^circulars\.csv, line \d+: ", "", mine[0]))
    return {"say": f"Circular {number} is in use now." if n else "This circular was already in use."}
