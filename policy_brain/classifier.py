"""Rule classifier copied from SF Intelligence, and kept the same as it (core/policy_bridge.py, core/rag_engine.py): the parts that need no database."""
import re
from typing import Any, Dict, List, Optional, Tuple

MAX_RULES_PER_LIST = 8
MAX_VARIANTS = 3


_CONF_STOP = set(
    "the is at which on and a an for to of in with as by this that are was be or from what how when where who can i we our "
    "policy do does did should would could may it its their there any if than then them they you your about under over per "
    "must show tell give please".split()
)


def _stems(text: str) -> set:
    """Content-word stems (first 6 chars) so charge/charges/charged and refresh/refreshed match."""
    return {t[:6] for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2 and t not in _CONF_STOP}


def _clean_chunk_text(raw: str) -> str:
    return re.sub(r"^\.\.\.[^\n]*\n", "", raw).strip()


_RESTRICTIVE = re.compile(
    r"\b(?:must not|shall not|may not|cannot|can not|not permitted|not be permitted|not allowed|prohibited|not exceed|"
    r"no more than|not more than|at most|maximum|minimum|at least|more than \d+ days?|must be referred|referred to|"
    r"requires? (?:written )?approval|approval from|senior management approval|escalated to|deviation|"
    r"(?:permitted|allowed) only|only after|only if|only when|mandatory|must be (?:reported|filed))\b", re.IGNORECASE)
_SUPPORTIVE = re.compile(
    r"\b(?:permitted|allowed|permissible|eligible|eligibility|may be|may also|waived|waiver|concession|surrogate|"
    r"attracts no|no pre-?payment|no (?:fees?|charges?)|exempt\w*|relaxation|can be considered)\b", re.IGNORECASE)

_AUTHORITIES = [
    (re.compile(r"\b(RCM|ZCM|CCM|BM|HO)\b"), None),  # explicit role codes, case-sensitive
    (re.compile(r"credit committee", re.IGNORECASE), "Credit Committee"),
    (re.compile(r"designated deviation authority", re.IGNORECASE), "Designated Deviation Authority"),
    (re.compile(r"sanctioning authority", re.IGNORECASE), "Sanctioning Authority"),
    (re.compile(r"senior management", re.IGNORECASE), "Senior Management"),
    (re.compile(r"legal recovery team", re.IGNORECASE), "Legal Recovery Team"),
]

_N = r"(\d+(?:\.\d+)?)"
_CAPS: List[Tuple[str, "re.Pattern"]] = [(k, re.compile(rx, re.IGNORECASE)) for k, rx in [
    ("max_ltv", rf"(?:ltv|loan-to-value)[^%]{{0,110}}?\b(?:is|of|exceed)\s+{_N}\s?%"),
    ("max_foir", rf"foir[^.]{{0,90}}?exceed\s+{_N}\s?%"),
    ("max_tenure_years", rf"tenure[^.]{{0,40}}?exceed\s+{_N}\s+years"),
    ("max_age_at_maturity", rf"age at maturity[^.]{{0,30}}?exceed\s+{_N}\s+years"),
    ("min_credit_score", r"credit bureau score[^.]{0,60}?\bis\s+(\d{3})"),
    ("min_dscr", rf"(?:dscr|debt service coverage ratio)[^.]{{0,60}}?at least\s+{_N}"),
    ("max_days_past_due", rf"more than\s+{_N}\s+days past due"),
    ("max_bounce_charges_per_quarter", rf"more than\s+{_N}\s+bounce charges"),
    ("max_debit_pct_of_emi", rf"debit limit[^.]{{0,60}}?exceed\s+{_N}\s?%"),
    ("min_months_before_topup", rf"top-up[^.]{{0,60}}?only after\s+{_N}\s+months"),
    ("min_repossession_notice_days", rf"after a\s+{_N}\s+day notice"),
    ("legal_escalation_dpd_days", rf"overdue by more than\s+{_N}\s+days"),
    ("min_independent_references", rf"at least\s+{_N}\s+independent contacts"),
    ("min_business_continuity_years", rf"at least\s+{_N}\s+years of business continuity"),
    ("max_str_filing_days", rf"fiu-ind within\s+{_N}\s+days"),
    ("max_cash_txn_lakh", rf"cash[^.]{{0,40}}?above rs\.?\s?{_N}\s+lakh"),
    # Added for Saarathi
    ("max_asset_age_at_end", rf"age of the (?:vehicle|car|tractor|machine)[^.]{{0,60}}?exceed\s+{_N}\s+years"),
    ("max_cost_pct", rf"exceed\s+{_N}\s?% of the cost of the work"),
    ("min_months_repaid", rf"at least\s+{_N}\s+months of regular repayment"),
    ("min_title_years", rf"chain of title[^.]{{0,40}}?at least\s+{_N}\s+years"),
    ("max_open_charges", rf"at most\s+{_N}\s+open charges?"),
    ("max_court_cases", rf"at most\s+{_N}\s+pending court cases?"),
    ("max_opinion_days", rf"legal opinion[^.]{{0,40}}?more than\s+{_N}\s+days old"),
    ("max_open_conditions", rf"at most\s+{_N}\s+open conditions?"),
    ("max_open_complaints", rf"at most\s+{_N}\s+open complaints?"),
    ("max_valuer_gap_pct", rf"valuations[^.]{{0,40}}?more than\s+{_N}\s?%"),
    ("max_site_visit_days", rf"site visit[^.]{{0,40}}?more than\s+{_N}\s+days old"),
    ("min_distress_pct", rf"distress value[^.]{{0,40}}?at least\s+{_N}\s?%"),
    ("max_cersai_days", rf"cersai[^.]{{0,60}}?more than\s+{_N}\s+days"),
    ("max_close_charge_floating_pct", rf"floating-rate loan[^.]{{0,60}}?charge of at most\s+{_N}\s?%"),
    ("max_close_charge_fixed_pct", rf"fixed-rate loan[^.]{{0,60}}?charge of at most\s+{_N}\s?%"),
    ("min_close_months", rf"closed early only after at least\s+{_N}\s+months"),
    ("max_overdue_emis", rf"at most\s+{_N}\s+overdue emis?"),
    ("max_waiver_pct", rf"waiver[^.]{{0,40}}?exceed\s+{_N}\s?% of the closing charge"),
    ("max_return_papers_days", rf"returned not more than\s+{_N}\s+days after the loan is closed"),
    ("max_prior_reschedules", rf"at most\s+{_N}\s+earlier emi changes?"),
    ("min_clean_months", rf"at least\s+{_N}\s+months of payments on time"),
    ("max_rate_cut", rf"rate cut[^.]{{0,40}}?exceed\s+{_N}\s+percentage points?"),
    ("max_complaint_days", rf"complaint[^.]{{0,40}}?more than\s+{_N}\s+days"),
    ("max_goodwill_rupees", rf"goodwill payment[^.]{{0,40}}?exceed rs\.?\s?{_N}"),
    ("max_kyc_years_low", rf"every\s+{_N}\s+years for low-risk"),
    ("max_kyc_years_medium", rf"every\s+{_N}\s+years for medium-risk"),
    ("max_kyc_years_high", rf"every\s+{_N}\s+years for high-risk"),
    ("max_kyc_overdue_days", rf"kyc[^.]{{0,40}}?more than\s+{_N}\s+days overdue"),
    ("min_contact_hour", rf"from hour\s+{_N} to hour"),
    ("max_contact_hour", rf"from hour \d+ to hour\s+{_N}"),
    ("max_contacts_week", rf"contacted at most\s+{_N}\s+times a week"),
    ("max_standard_visit_dpd", rf"standard agent[^.]{{0,60}}?more than\s+{_N}\s+days past due"),
    ("min_settlement_pct", rf"settlement[^.]{{0,40}}?at least\s+{_N}\s?% of the balance"),
    ("min_settlement_dpd", rf"settlement[^.]{{0,60}}?at least\s+{_N}\s+days past due"),
    ("max_prior_settlements", rf"at most\s+{_N}\s+earlier settlements?"),
    ("min_recovery_dpd", rf"(?:legal notice|possession)[^.]{{0,60}}?at least\s+{_N}\s+days past due"),
    ("min_notice_balance_lakh", rf"legal notice[^.]{{0,40}}?at least\s+{_N}\s+lakh"),
    ("max_bounces_6m", rf"at most\s+{_N}\s+failed emis? in six months"),
    ("max_broken_promises", rf"at most\s+{_N}\s+broken promises?"),
    ("max_project_ltv", rf"project loan[^.]{{0,40}}?exceed\s+{_N}\s?% of the value of the project"),
    ("min_builder_projects", rf"finished at least\s+{_N}\s+projects?"),
    ("min_presales_pct", rf"at least\s+{_N}\s?% of the flats"),
    ("min_escrow_cover", rf"at least\s+{_N}\s+times the project loan"),
    ("max_rera_check_days", rf"rera[^.]{{0,60}}?not more than\s+{_N}\s+days before each payment"),
    ("max_address_proof_days", rf"address proof[^.]{{0,40}}?more than\s+{_N}\s+days old"),
    ("max_missing_fields", rf"at most\s+{_N}\s+empty box(?:es)?"),
    ("max_unclear_pages", rf"at most\s+{_N}\s+unreadable pages?"),
    ("max_returned_files", rf"more than\s+{_N}\s+files were sent back"),
    ("max_rc_days", rf"\brc\b[^.]{{0,40}}?not more than\s+{_N}\s+days after the money"),
    ("max_after_papers_days", rf"other papers[^.]{{0,40}}?not more than\s+{_N}\s+days after the money"),
    ("max_review_months", rf"reviewed not more than\s+{_N}\s+months after"),
    ("max_debt_times", rf"business owes[^.]{{0,40}}?more than\s+{_N}\s+times"),
    ("min_current_ratio", rf"short-term assets[^.]{{0,40}}?at least\s+{_N}\s+times"),
    ("max_score_drop", rf"dropped by more than\s+{_N}\s+points"),
    ("max_new_enquiries", rf"more than\s+{_N}\s+new enquiries"),
    ("max_external_overdue", rf"at most\s+{_N}\s+loans overdue with other lenders"),
    ("max_dealer_limit_pct", rf"dealer limit[^.]{{0,40}}?exceed\s+{_N}\s?% of the dealer's sales"),
    ("max_limit_used_pct", rf"use more than\s+{_N}\s?% of the limit"),
    ("max_old_stock_pct", rf"old stock[^.]{{0,40}}?more than\s+{_N}\s?% of the dealer's stock"),
    ("max_stock_advance_pct", rf"advances to a dealer[^.]{{0,40}}?exceed\s+{_N}\s?% of the value of the stock"),
    ("max_advance_days", rf"advance must be paid back not more than\s+{_N}\s+days"),
    ("max_processing_fee_pct", rf"processing fee[^.]{{0,80}}?is\s+{_N}\s?% of the sanctioned amount"),
    ("max_file_lakh", rf"loan file of more than\s+{_N}\s+lakh"),
    ("max_loan_lakh", rf"loan amount[^.]{{0,40}}?exceed\s+rs\.?\s?{_N}\s+lakh"),
    ("max_turnover_pct", rf"exceed\s+{_N}\s?% of (?:the )?(?:yearly sales|annual turnover|turnover)"),
]]
_LAP_SPLIT = [("max_ltv_residential", re.compile(rf"residential[^.]{{0,40}}?\bis\s+{_N}\s?%", re.IGNORECASE)),
              ("max_ltv_commercial", re.compile(rf"commercial[^.]{{0,40}}?\bis\s+{_N}\s?%", re.IGNORECASE))]


def _num(text: str) -> Any:
    f = float(text)
    return int(f) if f.is_integer() else f


def extract_hard_caps(sentence: str) -> Dict[str, Any]:
    caps: Dict[str, Any] = {}
    for key, rx in _CAPS:
        m = rx.search(sentence)
        if m:
            caps[key] = _num(m.group(1))
    split = {k: _num(m.group(1)) for k, rx in _LAP_SPLIT if (m := rx.search(sentence))}
    if split:  # loan-against-property rules state a different LTV per property type
        caps.update(split)
        caps["max_ltv"] = min(split.values())
    return caps


def detect_authority(sentence: str) -> str:
    for rx, label in _AUTHORITIES:
        m = rx.search(sentence)
        if m:
            return label or ", ".join(dict.fromkeys(m2 for m2 in rx.findall(sentence)))
    return ""


def classify_sentence(sentence: str) -> Optional[str]:
    """'against' for blocking rules, caps and sign-offs; 'for' for permissions and concessions; None to ignore."""
    if _RESTRICTIVE.search(sentence) or re.search(r"processing fee[^.]{0,80}?is\s+\d", sentence, re.IGNORECASE):
        return "against"
    if _SUPPORTIVE.search(sentence):
        return "for"
    return None


def _split_sentences(text: str) -> List[str]:
    parts = re.split(r"(?<!Rs\.)(?<!rs\.)(?<!No\.)(?<!no\.)(?<=[.!?])\s+|\n+", text)
    out = []
    for p in parts:
        s = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", p).strip()
        if len(s) >= 25 and not s.lower().startswith("question:") and (s[-1] in ".!?:;" or len(s) >= 90):
            out.append(s[:400])
    return out


def _heading_and_body(text: str) -> Tuple[str, str]:
    text = _clean_chunk_text(text)
    first, _, rest = text.partition("\n")
    if rest and len(first) <= 90 and not first.rstrip().endswith((".", "!", "?")) and not first.startswith("Question:"):
        return first.strip(), rest.strip()
    return "", text.strip()


def _title_and_clause(payload: Dict[str, Any]) -> Tuple[str, str]:
    text = payload.get("text", "")
    if payload.get("source") == "sme_verified":
        m = re.match(r"Question:\s*(.+)", text)
        return ("SME ruling: " + (m.group(1)[:70] if m else payload.get("circular_number", ""))), ""
    head, _ = _heading_and_body(text)
    clause = ""
    m = re.search(r",?\s*(clause\s+[\d.]+)\s*$", head, re.IGNORECASE)
    if m:
        clause = m.group(1)
    title = re.sub(r",?\s*clause\s+[\d.]+\s*$", "", head, flags=re.IGNORECASE).strip()
    return title or payload.get("circular_number", ""), clause


def classify_hits(hits: List[Dict], focus: set) -> Tuple[List[Dict], List[Dict]]:
    """Turn retrieved chunks into policies_for / policies_against. Order follows retrieval rank."""
    candidates = []  # (rank, relevance, kind, payload, sentence)
    for rank, h in enumerate(hits):
        text = h.get("text", "")
        if h.get("source") == "sme_verified" and "Official SME Policy Ruling:" in text:
            text = text.split("Official SME Policy Ruling:", 1)[1]
        _, body = _heading_and_body(text)
        for sent in _split_sentences(body):
            kind = classify_sentence(sent)
            if kind:
                rel = len(focus & _stems(sent)) if focus else 0
                candidates.append((rank, rel, kind, h, sent))
    # When the caller supplied attributes, prefer rules that talk about them; keep everything otherwise.
    # Added for Saarathi: a rule that states a limit is always kept, and comes first, so no limit is lost to wording or to the length of the list.
    has_limit = [bool(extract_hard_caps(c[4])) for c in candidates]
    if focus and any(c[1] > 0 for c in candidates):
        candidates, has_limit = [c for c, x in zip(candidates, has_limit) if x or c[1] > 0], [x for c, x in zip(candidates, has_limit) if x or c[1] > 0]
    candidates = [c for _, c in sorted(zip(has_limit, candidates), key=lambda y: (not y[0], -y[1][1], y[1][0]))]

    pol_for: List[Dict] = []
    pol_against: List[Dict] = []
    # Identical rule text from several circulars is reported once. Variants of the same rule template (same wording,
    # different numbers, e.g. FOIR 50% vs 60%) are kept, at most MAX_VARIANTS each, and picked round-robin across
    # templates so one noisy rule cannot crowd out the others.
    seen_text = set()
    unique = []
    for cand in candidates:
        norm = re.sub(r"\W+", " ", cand[4].lower()).strip()
        if (cand[2], norm) not in seen_text:
            seen_text.add((cand[2], norm))
            unique.append((re.sub(r"\d+(?:\.\d+)?", "#", norm), cand))
    taken_per_template: Dict[Tuple[str, str], int] = {}
    chosen = set()
    for round_no in range(MAX_VARIANTS):
        for idx, (template, cand) in enumerate(unique):
            kind = cand[2]
            if idx in chosen or taken_per_template.get((kind, template), 0) != round_no:
                continue
            target = pol_for if kind == "for" else pol_against
            if len(target) >= MAX_RULES_PER_LIST:
                continue
            _rank, _rel, _kind, h, sent = cand
            circ = h.get("circular_number", "GENERAL")
            title, clause = _title_and_clause(h)
            if kind == "for":
                target.append({"circular_id": circ, "title": title, "rule": sent,
                               "citation": f"[{circ}]" + (f" {clause}" if clause else "")})
            else:
                target.append({"circular_id": circ, "title": title, "rule": sent,
                               "deviation_authority": detect_authority(sent), "hard_caps": extract_hard_caps(sent)})
            chosen.add(idx)
            taken_per_template[(kind, template)] = round_no + 1
    return pol_for, pol_against


