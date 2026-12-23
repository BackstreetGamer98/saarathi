"""Deterministic seed: Oracle simulation data, episodic precedents (with 7d/90d outcomes), and live demo cases for all 32 apps."""
from __future__ import annotations

import asyncio
import random
import time

from connectors.oracle_connector import get_oracle
from engine import episodic_memory
from registry.app_manifest_engine import AppManifest, get_app as get_app_manifest, list_apps
from rl_core.trajectories import gen_attrs, make_trajectories
from workflow import state_machine as sm

BRANCHES = {"CHN001": "Chennai – Mount Road", "CBE002": "Coimbatore – RS Puram", "MDU003": "Madurai – Anna Nagar", "BLR004": "Bengaluru – Indiranagar",
            "HYD005": "Hyderabad – Banjara Hills", "TRY006": "Tiruchirappalli – Cantonment"}
DEEP = ["CV_UNDERWRITING", "HOME_LOAN_UW", "LAP_UW", "APF_TRANCHE", "CPC_FTR_ROUTING", "LEGAL_TITLE", "DEALER_TA", "ENACH_RECOVERY"]
METRICS = {"disbursement_cr": (1.2, 3.8), "logins": (6, 18), "sanctions": (4, 14), "collection_efficiency_pct": (92, 98)}
PERIOD_MULT = {"daily": 1, "weekly": 5, "monthly": 22}


def seed_oracle(seed: int = 5) -> None:
    ora = get_oracle()
    if ora.has_data():
        return
    rng = random.Random(seed)
    for b in BRANCHES:
        for period, mult in PERIOD_MULT.items():
            for metric, (lo, hi) in METRICS.items():
                base = rng.uniform(lo, hi)
                target = round(base * (mult if metric != "collection_efficiency_pct" else 1), 1)
                ach = round(target * rng.uniform(0.62, 1.12), 1) if metric != "collection_efficiency_pct" else round(min(99.5, target * rng.uniform(0.96, 1.03)), 1)
                ora._sim_insert("branch_mis", {"branch_code": b, "period": period, "metric": metric, "target": target, "achieved": ach})


def _seed_borrower(ora, bid: str, risk: float, rng: random.Random, product: str):
    n = rng.randint(1, 3)
    for i in range(n):
        lid = f"{bid}-L{i + 1}"
        latest = i == 0
        ora._sim_insert("borrower_loans", {"borrower_id": bid, "loan_id": lid, "product": product if latest else rng.choice(["CV", "Car", "HL", "Tractor"]), "sanction_amount": rng.randint(8, 40) * 100000,
                                           "status": "ACTIVE" if latest else "CLOSED", "opened_on": f"20{24 - i * 2}-0{rng.randint(1, 9)}-1{rng.randint(0, 9)}", "closed_on": None if latest else f"20{25 - i * 2}-0{rng.randint(1, 9)}-2{rng.randint(0, 8)}",
                                           "max_dpd": 0})
    mx = 0
    for mth in range(1, 37):
        d = 0
        if rng.random() < risk * 0.35:
            d = rng.choice([15, 30, 30, 60, 90]) if risk > 0.5 else rng.choice([5, 15, 30])
        mx = max(mx, d)
        ora._sim_insert("emi_dpd", {"loan_id": f"{bid}-L1", "month_idx": mth, "dpd": d})
    ora._sim_insert("borrower_loans", {"borrower_id": bid, "loan_id": f"{bid}-L1", "product": product, "sanction_amount": 2_400_000, "status": "ACTIVE", "opened_on": "2024-03-11", "closed_on": None, "max_dpd": mx})


def seed_episodic(manifests: list[AppManifest], seed: int = 7) -> int:
    if episodic_memory.count() > 0:
        return 0
    deep = set(DEEP)
    traj = make_trajectories(manifests, {m.app_code: (70 if m.app_code in deep else 14) for m in manifests}, seed=seed)
    rng = random.Random(seed + 1)
    now = time.time()
    for i, t in enumerate(traj):
        oc = t["outcome"]
        episodic_memory.add(f"HIST-{t['app_code'][:8]}-{i:04d}", t["app_code"], t["attrs"], t["action"]["name"], t["action"]["kind"], t["reward"], "seed", propensity=t["propensity"],
                            ftr_7d=oc["ftr_7d"], dpd_90d=oc["dpd_90d"], ts=now - rng.uniform(95, 420) * 86400)
    return len(traj)


SCRIPTED = {  # hand-tuned showcase cases (first case of each deep app)
    "CV_UNDERWRITING": {"applicant_name": "Rajan Transports", "cibil_score": 742, "foir": 48, "ltv": 92, "vehicle_age_years": 6.5, "tenure_years": 5, "loan_amount": 2_500_000, "asset_value": 2_720_000,
                        "dpd_24m_max": 0, "experience_years": 8, "vehicle_category": "ICV", "clean_track_months": 24},
    "HOME_LOAN_UW": {"applicant_name": "S. Lakshmi", "cibil_score": 781, "foir": 44, "ltv": 82, "tenure_years": 28, "loan_amount": 6_000_000, "property_value": 7_300_000, "age_at_maturity": 58, "property_type": "residential", "title_status": "CLEAR"},
    "LAP_UW": {"applicant_name": "Arun Constructions", "cibil_score": 712, "foir": 54, "ltv": 62, "tenure_years": 12, "loan_amount": 9_000_000, "property_value": 14_500_000, "property_type": "commercial", "business_continuity_years": 7},
    "APF_TRANCHE": {"project_name": "Sai Heights", "tranche_amount": 45_000_000, "construction_progress_pct": 58, "disbursed_pct": 64, "rera_valid": True, "presales_pct": 71, "escrow_cover": 1.3, "ltv": 52, "cibil_score": 760},
    "CPC_FTR_ROUTING": {"file_id": "F-10244", "docs_complete_pct": 91, "signature_match": True, "kyc_verified": True, "branch_ftr_errors_30d": 3, "stamping_ok": True, "loan_amount": 1_800_000},
    "LEGAL_TITLE": {"property_address": "12, Anna Nagar, Chennai", "survey_number": "118/2", "chain_of_title_years": 24, "ec_clean": True, "rera_valid": True, "litigation_count": 0, "mutation_done": False, "unregistered_poa": False, "property_value": 12_500_000},
    "DEALER_TA": {"dealer_name": "Sri Balaji Motors", "advance_amount": 14_000_000, "stock_value": 17_500_000, "limit_utilisation_pct": 88, "aged_stock_pct": 9, "cibil_score": 731, "overdue_advances": 0, "ltv": 80},
    "ENACH_RECOVERY": {"loan_account": "LA-884201", "overdue_amount": 42_000, "bounce_reason": "Insufficient funds", "mandate_active": True, "debit_pct_of_emi": 108, "bounces_6m": 2, "current_dpd": 34, "broken_ptp": 0, "loan_amount": 950_000},
}


async def seed_cases(manifests: list[AppManifest], seed: int = 21, conc: int = 4) -> int:
    if sm.list_cases(limit=1):
        return 0
    rng = random.Random(seed)
    ora = get_oracle()
    branches = list(BRANCHES)
    jobs = []
    now = time.time()
    for m in manifests:
        n = 4 if m.app_code in DEEP else 1
        for i in range(n):
            attrs = SCRIPTED[m.app_code].copy() if (i == 0 and m.app_code in SCRIPTED) else gen_attrs(m, rng)
            bid = f"B-{m.app_code[:5]}-{i}"
            attrs["borrower_id"] = bid
            if m.cluster in ("Legal & Tech", "Origination", "Credit"):
                ref = f"PR-{m.app_code[:4]}-{i}"
                attrs["property_ref"] = ref
                if not (m.app_code == "LEGAL_TITLE" and i == 0):
                    ora._sim_insert("rera_legal", {"property_ref": ref, "rera_no": f"TN/RERA/{rng.randint(1000, 9999)}", "rera_valid": int(rng.random() > 0.15), "litigation_count": rng.choice([0, 0, 0, 1]),
                                                   "ec_clean": int(rng.random() > 0.12), "chain_years": rng.randint(14, 42), "notes": ""})
            _seed_borrower(ora, bid, rng.uniform(0.0, 0.8) if i else 0.05, rng, m.app_code[:3])
            age_h = rng.choice([2, 5, 9, 20, 30, 51, 62, 77, 96, 118]) if i else rng.choice([3, 14, 55])
            jobs.append((m, attrs, rng.choice(branches) if i else "CHN001", now - age_h * 3600, f"CASE-{m.app_code[:6]}-{1000 + len(jobs)}"))
    sem = asyncio.Semaphore(conc)

    async def one(m, attrs, br, ts, cid):
        async with sem:
            sm.create_case(m.app_code, br, attrs, user_role="manager", case_id=cid, created_at=ts)
            await sm.run_pipeline(cid)

    await asyncio.gather(*[one(*j) for j in jobs])
    return len(jobs)


# name, mobile, app, amount, tenure_months, credit score – candidates for the customer directory (lifecycle stages are assigned greedily by AI outcome)
CUSTOMER_POOL = [
    ("Meenakshi Traders", "9840011223", "CV_UNDERWRITING", 1_800_000, 48, 790), ("Kumar Logistics", "9841122334", "CV_UNDERWRITING", 2_200_000, 60, 770),
    ("S. Lakshmi", "9842233445", "HOME_LOAN_UW", 4_200_000, 240, 800), ("Vikram Agro", "9843344556", "CV_UNDERWRITING", 1_500_000, 36, 810),
    ("Fathima Textiles", "9844455667", "LAP_UW", 5_500_000, 120, 780), ("Gopal & Sons", "9845566778", "CV_UNDERWRITING", 1_200_000, 36, 800),
    ("Priya Dental Clinic", "9846677889", "HOME_LOAN_UW", 3_600_000, 216, 795), ("Anand Motors", "9847788990", "CV_UNDERWRITING", 2_000_000, 48, 780),
    ("Bala Hardware", "9848899001", "LAP_UW", 4_000_000, 96, 790), ("Nirmala Foods", "9849900112", "CV_UNDERWRITING", 1_600_000, 48, 805),
    ("Arun Constructions", "9850011223", "HOME_LOAN_UW", 3_000_000, 180, 810), ("Rajan Transports", "9851122334", "CV_UNDERWRITING", 1_400_000, 36, 800),
    ("Sri Balaji Motors", "9852233445", "DEALER_TA", 9_000_000, 12, 790), ("Sai Heights LLP", "9853344556", "LEGAL_TITLE", 6_000_000, 120, 780),
    ("Orchid Park Pvt Ltd", "9854455667", "ENACH_RECOVERY", 42_000, 12, 770), ("Kavya Enterprises", "9855566778", "CV_UNDERWRITING", 1_700_000, 48, 800),
    ("Thiru Agencies", "9856677889", "LAP_UW", 3_500_000, 84, 790), ("Deepa Boutique", "9857788990", "HOME_LOAN_UW", 2_800_000, 180, 805),
]
LIFECYCLE_NEED = ["DRAFT", "DRAFT", "WITH_MANAGER", "WITH_MANAGER", "MODIFIED", "MODIFIED", "APPROVED", "APPROVED", "DISBURSED", "DISBURSED"]


async def seed_customers() -> int:
    """Employee-workspace directory: customers in every lifecycle stage. Idempotent (marker = created_via 'seed')."""
    from config.db import get_db
    sm._init()
    if get_db().execute("SELECT 1 FROM cases WHERE stage_meta LIKE '%\"created_via\": \"seed\"%' LIMIT 1").fetchone():
        return 0
    need, made = list(LIFECYCLE_NEED), 0
    for i, (name, mobile, app, amt, ten, score) in enumerate(CUSTOMER_POOL):
        if not need:
            break
        c = await sm.create_customer(name, mobile, "CHN001", app, amt, ten, score, True, "Seeded demo customer", seed=100 + i, created_via="seed")
        approvable = c["result"]["rl"]["recommended"]["kind"] in ("approve", "approve_modified")
        want = need[0]
        if want in ("MODIFIED", "APPROVED", "DISBURSED") and not approvable:
            want = next((w for w in ("DRAFT", "WITH_MANAGER") if w in need), "WITH_MANAGER")
        if want not in need:  # spare case: just hand it to the manager
            sm.submit_case(c["case_id"], {})
            continue
        need.remove(want)
        made += 1
        if want == "WITH_MANAGER":
            sm.submit_case(c["case_id"], {})
        elif want == "MODIFIED":
            form = dict(c["result"]["form_draft"])
            m = get_app_manifest(app)
            f = next((f for f in m.target_form_schema if f.source == "$approved_amount" and isinstance(form.get(f.key), (int, float))), None)
            if f:
                form[f.key] = round(form[f.key] * 0.95, -3)
            else:
                form["conditions"] = (form.get("conditions") or "") + " | Manager: co-applicant guarantee added"
            sm.submit_case(c["case_id"], {})
            sm.override(c["case_id"], c["version"], "branch.manager", None, form, ["COLLATERAL_STRENGTH"], "Adjusted terms after reviewing collateral")
        elif want in ("APPROVED", "DISBURSED"):
            sm.submit_case(c["case_id"], {})
            sm.approve(c["case_id"], c["version"], "branch.manager")
            if want == "DISBURSED":
                sm.complete_downstream(c["case_id"], "cpc.officer")
    return made


async def seed_all() -> dict:
    from registry.app_manifest_engine import ensure_catalog
    from engine.runtime import bootstrap_rl
    ensure_catalog()
    manifests = list_apps()
    seed_oracle()
    n_ep = seed_episodic(manifests)
    rep = bootstrap_rl()
    n_cases = await seed_cases(manifests)
    n_cust = await seed_customers()
    return {"apps": len(manifests), "episodic_seeded": n_ep, "cases_seeded": n_cases, "customers_seeded": n_cust, "rl": rep}
