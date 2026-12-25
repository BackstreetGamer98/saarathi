"""Checks on a loan case: the customer's identity and the file (every loan), and the property (home finance). From Decision Command's
onboarding, document audit and Legal & Tech apps. Also the stages a building loan is paid in.
What is checked is here. Who does it, and what happens next, is in property_desk.py. The limits come from circulars."""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date

from saarathi.loans import PROPERTY, Loan

YN = ("Yes", "No")


@dataclass(frozen=True)
class Check:
    key: str
    label: str
    role: str  # who does it
    app: str  # the Decision Command app it comes from
    domain: str
    fields: tuple  # (key, label, kind, choices)
    needs: tuple  # limits that must come from a real circular
    basics: tuple  # (label, figure): must be true, whatever a circular says
    look: tuple  # (label, figure): shown to the person deciding
    actions: tuple  # (name, label, kind)
    before_approval: bool = True


HOLD = "hold"
PEOPLE = {"officer": "field officer", "legal": "legal officer", "technical": "technical officer", "cpc": "CPC team"}
CHECKS = {c.key: c for c in [
    Check("kyc", "Customer's identity", "officer", "LEAD_ONBOARDING_KYC", "kyc_aml",
          (("pan", "The PAN was checked and is in the customer's name", "choice", YN), ("paper", "Identity paper seen", "choice", ("Aadhaar", "Passport", "Voter ID", "Driving licence")), ("valid", "The paper is valid and the photo matches", "choice", YN),
           ("address", "Date on the address proof", "date", ()), ("joint", "The co-applicant's papers were checked too", "choice", ("Yes", "No", "No co-applicant")), ("office", "The customer or close family holds a high public office", "choice", YN),
           ("listed", "The name is on a sanctions list", "choice", YN), ("risk", "Risk group", "choice", ("Low", "Medium", "High"))),
          ("max_address_proof_days",), (("The PAN is in the customer's name", "pan_verified"), ("The identity paper is valid", "ovd_valid"), ("The co-applicant's papers were checked", "joint_ok"), ("The name is not on a sanctions list", "not_listed")), (),
          (("APPROVE_AS_APPLIED", "The identity is confirmed", "approve"), ("REQUEST_DOCUMENTS", "Ask for another paper", HOLD), ("REJECT", "The identity can't be confirmed", "reject"))),
    Check("title", "Property title", "legal", "LEGAL_TITLE", "legal_title",
          (("years", "Years of ownership traced", "number", ()), ("charges", "Open charges on the property", "number", ()), ("cases", "Court cases pending", "number", ()),
           ("seller", "Every past seller had the right to sell", "choice", YN), ("tax", "Land and tax records are in the owner's name", "choice", YN), ("poa", "An unregistered power of attorney was used", "choice", YN)),
          ("min_title_years", "max_open_charges", "max_court_cases"), (("Every past seller had the right to sell", "seller_ok"),),
          (("Land and tax records in the owner's name", "mutation_done"), ("No unregistered power of attorney", "poa_ok")),
          (("CLEAR_TITLE", "The title is clear", "approve"), ("CLEAR_WITH_CONDITIONS", "Clear, with conditions to meet before release", "conditions"), ("REQUEST_ADDITIONAL_DOCS", "Ask for more papers", HOLD), ("REJECT_TITLE", "The title is not acceptable", "reject"))),
    Check("opinion", "Legal opinion", "legal", "LEGAL_OPINION_REVIEW", "legal_title",
          (("panel", "The advocate is on our panel", "choice", YN), ("dated", "Date of the opinion", "date", ()), ("open", "Conditions still open in the opinion", "number", ())),
          ("max_opinion_days", "max_open_conditions"), (("The advocate is on our panel", "advocate_empanelled"),), (),
          (("ACCEPT_OPINION", "Accept the opinion", "approve"), ("SEEK_CLARIFICATION", "Ask the advocate to explain", HOLD), ("REJECT_OPINION", "Reject the opinion", "reject"))),
    Check("rera", "RERA registration", "legal", "RERA_COMPLIANCE_CHECK", "rera",
          (("state", "RERA registration", "choice", ("Registered", "Not registered", "Not needed for this property")), ("number", "RERA number", "text", ()), ("progress", "The builder's quarterly reports are filed", "choice", YN), ("complaints", "Open RERA complaints", "number", ())),
          ("max_open_complaints",), (("The project is registered with RERA", "rera_valid"),), (("Quarterly reports filed", "qpr_filed"),),
          (("CONFIRM_COMPLIANT", "RERA is in order", "approve"), ("REQUEST_UPDATE", "Ask the builder for an update", HOLD), ("BLOCK_PROJECT", "Do not lend on this project", "reject"))),
    Check("valuation", "Valuation", "technical", "TECH_VALUATION", "valuation",
          (("first", "First valuer's figure", "money", ()), ("second", "Second valuer's figure", "money", ()), ("distress", "Value in a quick sale", "money", ()), ("visited", "Date of the site visit", "date", ()), ("matches", "The building matches the approved plan", "choice", YN)),
          ("max_valuer_gap_pct", "max_site_visit_days", "min_distress_pct"), (), (("Building matches the approved plan", "plan_ok"),),
          (("ACCEPT_VALUATION", "Accept the lower of the two figures", "approve"), ("ACCEPT_WITH_HAIRCUT", "Accept a lower value", "value"), ("REQUEST_REVALUATION", "Ask for a new valuation", HOLD), ("REJECT_VALUATION", "The property is not acceptable", "reject"))),
    Check("mortgage", "Mortgage and CERSAI", "legal", "MORTGAGE_CREATION_CERSAI", "mortgage",
          (("deed", "The mortgage deed is registered", "choice", YN), ("stamp", "Stamp duty is paid", "choice", YN), ("made", "Date of the mortgage", "date", ()), ("filed", "Date filed with CERSAI", "date", ()), ("number", "CERSAI number", "text", ())),
          ("max_cersai_days",), (("The mortgage deed is registered", "deed_registered"), ("Stamp duty is paid", "stamp_paid")), (),
          (("CONFIRM_CHARGE_CREATED", "The mortgage is in place", "approve"), ("REQUEST_DOCS", "Ask for more papers", HOLD)), before_approval=False),
    Check("file", "File check", "cpc", "DOC_QC_AUDIT", "file_audit",
          (("signature", "Every signature matches", "choice", YN), ("stamp", "The stamp duty on the agreement is right", "choice", YN), ("altered", "Something was written over or altered", "choice", YN), ("missing", "Boxes left empty", "number", ()), ("unclear", "Pages that can't be read", "number", ())),
          ("max_missing_fields", "max_unclear_pages", "max_returned_files", "max_file_lakh"), (("Every signature matches", "signature_match"), ("The stamp duty is right", "stamping_ok"), ("Nothing was altered", "no_overwriting")), (),
          (("PASS_QC", "The file is in order", "approve"), ("PASS_WITH_OBSERVATION", "In order, with something to fix before release", "conditions"), ("RETURN_FOR_REWORK", "Send it back to the field officer", HOLD)), before_approval=False),
]}
LAST_AT_LENDER = ("takeover",)  # the other lender gives up the deeds only after being paid, so this mortgage comes after the release
RERA_MUST = ("home",)  # a new home from a builder. Elsewhere the officer may record that RERA is not needed, with a reason

STAGES = (("Foundation", 25), ("Walls", 25), ("Roof", 30), ("Finishing", 20))  # share of the loan paid for each


def values(s: dict) -> dict:
    return {k: f["value"] for k, f in s["fields"].items()}


def needed(loan: Loan, s: dict) -> list[Check]:
    if loan.group != PROPERTY:
        return [CHECKS["kyc"], CHECKS["file"]]
    rera = loan.key in ("affordable", "plot") or loan.key == "home" and values(s).get("home_use") == "Buy a new home"
    return [c for c in CHECKS.values() if c.key != "rera" or rera]


def in_stages(loan: Loan, s: dict) -> bool:
    return loan.key == "extend" or loan.key == "home" and values(s).get("home_use") == "Build a home"


def label(check: Check, key: str, text: str, loan: Loan) -> str:
    if check.key == "title" and key == "charges" and loan.key in ("topup", "takeover"):
        return "Open charges, not counting the present home loan"
    return text


def choices(check: Check, key: str, given: tuple, loan: Loan) -> list[str]:
    return [o for o in given if not (check.key == "rera" and loan.key in RERA_MUST and o.startswith("Not needed"))]


LIMITS = {"number": (0, 200), "count": (0, 100_000), "decimal": (0, 100), "money": (1000, 1_000_000_000), "money0": (0, 1_000_000_000)}


def read_fields(fields: list | tuple, data: dict, skip: set | frozenset = frozenset()) -> dict:
    out: dict = {}
    for key, text, kind, given in fields:
        v = " ".join(str(data.get(key) if data.get(key) is not None else "").split())[:300 if kind == "note" else 60]
        if key in skip:
            out[key] = ""
        elif not v:
            raise ValueError(f"Fill in: {text}.")
        elif kind == "choice":
            if v not in given:
                raise ValueError(f"{text}: choose one from the list.")
            out[key] = v
        elif kind == "date":
            try:
                day = date.fromisoformat(v)
            except ValueError:
                raise ValueError(f"{text}: enter a date.") from None
            if day > date.today():
                raise ValueError(f"{text} can't be in the future.")
            out[key] = day.isoformat()
        elif kind in ("text", "note"):
            out[key] = v
        else:
            try:
                n = float(v.replace(",", "").replace("₹", ""))
            except ValueError:
                raise ValueError(f"{text} must be a number.") from None
            low, high = LIMITS[kind]
            if not low <= n <= high or kind != "decimal" and not n.is_integer():
                raise ValueError(f"{text}: that number does not look right.")
            out[key] = round(n, 2) if kind == "decimal" else int(n)
    return out


def tidy(check: Check, data: dict, loan: Loan, s: dict | None = None) -> dict:
    """Checks what was typed. Raises ValueError with a sentence to show."""
    skip = {"number", "progress", "complaints"} if check.key == "rera" and data.get("state") != "Registered" else set()
    out = read_fields([(k, label(check, k, text, loan), kind, choices(check, k, given, loan)) for k, text, kind, given in check.fields], data, skip)
    if check.key == "kyc" and out["joint"] == "No co-applicant" and s and (values(s).get("joint_income") or 0) > 0:
        raise ValueError("The form counts a co-applicant's income, so their papers must be checked too.")
    if check.key == "valuation" and out["distress"] > min(out["first"], out["second"]):
        raise ValueError("The quick-sale value can't be more than the valuations.")
    if check.key == "mortgage" and out["filed"] < out["made"]:
        raise ValueError("CERSAI can't be filed before the mortgage is made.")
    return out


def _days(day: str) -> int:
    return (date.today() - date.fromisoformat(day)).days


def figures(check: Check, d: dict) -> dict:
    """The numbers the rules look at. Names follow Decision Command where it has the same figure."""
    yes = lambda k: d[k] == "Yes"
    if check.key == "kyc":
        return {"address_proof_days": _days(d["address"]), "pan_verified": yes("pan"), "ovd_valid": yes("valid"), "joint_ok": d["joint"] != "No", "not_listed": not yes("listed")}
    if check.key == "file":
        return {"missing_fields": d["missing"], "illegible_pages": d["unclear"], "returned_files": d.get("returned", 0), "file_lakh": d.get("lakh", 0), "signature_match": yes("signature"), "stamping_ok": yes("stamp"), "no_overwriting": not yes("altered")}
    if check.key == "title":
        return {"chain_of_title_years": d["years"], "open_charges": d["charges"], "litigation_count": d["cases"], "seller_ok": yes("seller"), "mutation_done": yes("tax"), "poa_ok": not yes("poa")}
    if check.key == "opinion":
        return {"opinion_age_days": _days(d["dated"]), "open_conditions": d["open"], "advocate_empanelled": yes("panel")}
    if check.key == "rera":
        on = d["state"] == "Registered"
        return {"open_complaints": d["complaints"] if on else 0, "rera_valid": d["state"] != "Not registered", "qpr_filed": yes("progress") if on else True}
    if check.key == "valuation":
        low, high = sorted((d["first"], d["second"]))
        return {"valuer_variance_pct": round(100 * (high - low) / high, 1), "site_visit_age_days": _days(d["visited"]), "distress_pct": round(100 * d["distress"] / low, 1), "plan_ok": yes("matches")}
    return {"cersai_age_days": (date.fromisoformat(d["filed"]) - date.fromisoformat(d["made"])).days, "deed_registered": yes("deed"), "stamp_paid": yes("stamp")}


def always_two(check: Check, d: dict) -> str:
    """Why the senior head must sign even when every limit is met."""
    if check.key == "kyc" and d["office"] == "Yes":
        return "The customer or close family holds a high public office"
    if check.key == "kyc" and d["risk"] == "High":
        return "The customer is in the high-risk group"
    return ""


def practice(check: Check, s: dict, good: bool) -> dict:
    """Made-up details to practise with: all in order, or with one thing wrong."""
    ago = lambda n: date.fromtimestamp(time.time() - n * 86400).isoformat()
    worth = int(values(s).get("asset_value") or 0)
    return {"kyc": {"pan": "Yes", "paper": "Aadhaar", "valid": "Yes", "address": ago(20 if good else 200), "joint": "Yes" if (values(s).get("joint_income") or 0) > 0 else "No co-applicant", "office": "No", "listed": "No", "risk": "Low"},
            "file": {"signature": "Yes", "stamp": "Yes", "altered": "No", "missing": 0 if good else 3, "unclear": 0},
            "title": {"years": 34, "charges": 0, "cases": 0 if good else 1, "seller": "Yes", "tax": "Yes", "poa": "No"},
            "opinion": {"panel": "Yes", "dated": ago(12 if good else 95), "open": 1},
            "rera": {"state": "Registered", "number": "TN/01/BUILDING/0142/2025", "progress": "Yes", "complaints": 0 if good else 2},
            "valuation": {"first": worth, "second": worth + worth // 50 if good else worth * 3 // 4, "distress": worth * 4 // 5 if good else worth * 5 // 8, "visited": ago(4), "matches": "Yes"},
            "mortgage": {"deed": "Yes", "stamp": "Yes", "made": ago(6 if good else 50), "filed": ago(2), "number": "400012345678"}}[check.key]
