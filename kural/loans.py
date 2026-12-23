"""Every loan, with the most depth in home finance: what each one asks, which policy area and limits it is checked against, and the papers it needs.
Everything that differs between loans is here. The list was put together for the demo; it is not an official one."""
from __future__ import annotations

from dataclasses import dataclass, field, replace

FIELDS = {  # key: (label, kind, low, high)
    "applicant_name": ("Customer name", "text", 0, 0),
    "vehicle": ("Vehicle", "choice", 0, 0),
    "condition": ("New or used", "choice", 0, 0),
    "vehicle_year": ("Model year", "year", 1995, 2100),
    "home_use": ("What the loan is for", "choice", 0, 0),
    "property_kind": ("Property", "choice", 0, 0),
    "business_kind": ("Kind of business", "choice", 0, 0),
    "asset_value": ("Vehicle price", "money", 50_000, 50_000_000),
    "work_cost": ("Cost of the work", "money", 10_000, 100_000_000),
    "old_balance": ("Home loan balance now", "money", 0, 200_000_000),
    "months_paid": ("Months repaid so far", "paid", 0, 360),
    "yearly_sales": ("Yearly sales", "money", 100_000, 1_000_000_000),
    "loan_amount": ("Loan needed", "money", 50_000, 50_000_000),
    "purpose": ("What the money is for", "choice", 0, 0),
    "tenure_months": ("Repay over (months)", "months", 6, 120),
    "monthly_income": ("Monthly income", "money", 5_000, 10_000_000),
    "joint_income": ("Co-applicant's monthly income", "money", 0, 10_000_000),
    "existing_emi": ("EMIs paid now", "money", 0, 5_000_000),
    "experience_years": ("Years in business", "years", 0, 60),
    "land_acres": ("Farm land (acres)", "acres", 0, 1000),
    "age_years": ("Customer's age", "age", 18, 90),
    "work": ("Type of work", "choice", 0, 0),
    "owns_home": ("Owns another home", "choice", 0, 0),
}
YES_NO = ["Yes", "No"]
VEHICLES = {"Tipper": "HCV", "Truck": "HCV", "Mini truck": "SCV", "Van": "LCV", "Bus": "Bus"}
RESIDENTIAL = {"House": "residential", "Flat": "residential", "Shop": "commercial", "Office": "commercial", "Factory": "commercial"}

CHECKS = {  # limit in a circular: (what it is, the loan's own figure, unit)
    "max_ltv": ("Loan to value", "ltv", "%"),
    "max_foir": ("Share of income going to EMIs", "foir", "%"),
    "min_credit_score": ("Credit score", "cibil_score", ""),
    "max_tenure_years": ("Loan period", "tenure_years", " years"),
    "max_asset_age_at_end": ("Age of the vehicle or machine when the loan ends", "asset_age_at_end", " years"),
    "max_age_at_maturity": ("Customer's age when the loan ends", "age_at_maturity", " years"),
    "max_loan_lakh": ("Loan amount", "loan_lakh", " lakh"),
    "max_turnover_pct": ("Loan against yearly sales", "turnover_pct", "%"),
    "max_cost_pct": ("Loan against the cost of the work", "cost_pct", "%"),
    "min_months_repaid": ("Months repaid so far", "months_paid", " months"),
    "min_months_before_topup": ("Months repaid so far", "months_paid", " months"),
    "min_business_continuity_years": ("Years in business", "experience_years", " years"),
}
CHECKS |= {  # limits on the property itself, used by property.py
    "min_title_years": ("Years of ownership traced", "chain_of_title_years", " years"),
    "max_open_charges": ("Open charges on the property", "open_charges", ""),
    "max_court_cases": ("Court cases pending", "litigation_count", ""),
    "max_opinion_days": ("Age of the legal opinion", "opinion_age_days", " days"),
    "max_open_conditions": ("Conditions still open in the opinion", "open_conditions", ""),
    "max_open_complaints": ("Open RERA complaints", "open_complaints", ""),
    "max_valuer_gap_pct": ("Difference between the two valuations", "valuer_variance_pct", "%"),
    "max_site_visit_days": ("Age of the site visit", "site_visit_age_days", " days"),
    "min_distress_pct": ("Quick-sale value against the valuation", "distress_pct", "%"),
    "max_cersai_days": ("Days from the mortgage to CERSAI filing", "cersai_age_days", " days"),
}
CHECKS |= {  # limits on requests after the loan, used by servicing.py. A "-" is a figure the circular gives us, not one we compare
    "max_close_charge_floating_pct": ("Charge for closing a floating-rate loan early", "-", "%"),
    "max_close_charge_fixed_pct": ("Charge for closing a fixed-rate loan early", "-", "%"),
    "min_close_months": ("Months before the loan can be closed", "months_run", " months"),
    "max_overdue_emis": ("Overdue EMIs", "overdue_emis", ""),
    "max_waiver_pct": ("Waiver of the closing charge", "waiver_pct", "%"),
    "max_return_papers_days": ("Days to return the papers", "-", " days"),
    "max_days_past_due": ("Days past due", "current_dpd", " days"),
    "max_prior_reschedules": ("Earlier EMI changes", "prior_reschedules", ""),
    "min_clean_months": ("Months of payments on time", "clean_track_months", " months"),
    "max_rate_cut": ("Cut in the interest rate", "rate_cut", " percentage points"),
    "max_complaint_days": ("Days the complaint has been open", "open_days", " days"),
    "max_goodwill_rupees": ("Goodwill payment in rupees", "goodwill", ""),
    "max_kyc_years_low": ("Years between KYC checks, low risk", "-", " years"),
    "max_kyc_years_medium": ("Years between KYC checks, medium risk", "-", " years"),
    "max_kyc_years_high": ("Years between KYC checks, high risk", "-", " years"),
    "max_kyc_overdue_days": ("Days the KYC is overdue", "kyc_overdue_days", " days"),
}
CHECKS |= {  # limits on collecting missed EMIs, used by recovery.py
    "max_debit_pct_of_emi": ("Amount collected against one EMI", "debit_pct_of_emi", "%"),
    "max_bounces_6m": ("Failed EMIs in six months", "bounces_6m", ""),
    "max_broken_promises": ("Broken promises to pay", "broken_ptp", ""),
    "min_contact_hour": ("Earliest hour to call or visit", "visit_hour", " hours"),
    "max_contact_hour": ("Latest hour to call or visit", "visit_hour", " hours"),
    "max_contacts_week": ("Calls and visits in a week", "contacts_week", ""),
    "max_standard_visit_dpd": ("Days past due for a visit by a standard agent", "visit_dpd", " days"),
    "min_settlement_pct": ("Settlement against the balance", "offer_pct", "%"),
    "min_settlement_dpd": ("Days past due for a settlement", "current_dpd", " days"),
    "max_prior_settlements": ("Earlier settlements", "prior_ots", ""),
    "min_recovery_dpd": ("Days past due for legal action", "recovery_dpd", " days"),
    "min_notice_balance_lakh": ("Balance for a legal notice", "balance_lakh", " lakh"),
    "min_repossession_notice_days": ("Days since the legal notice", "notice_days", " days"),
}
CHECKS |= {  # limits on builder projects, used by projects.py
    "max_project_ltv": ("Project loan against the project's value", "project_ltv", "%"),
    "min_builder_projects": ("Projects the builder has finished", "builder_projects", ""),
    "min_presales_pct": ("Flats sold", "presales_pct", "%"),
    "min_escrow_cover": ("Buyers' money against the loan paid out", "escrow_cover", " times"),
    "max_rera_check_days": ("Days since RERA was checked", "rera_age_days", " days"),
}
CHECKS |= {  # limits on identity, the file and papers after the money is paid
    "max_address_proof_days": ("Age of the address proof", "address_proof_days", " days"),
    "max_missing_fields": ("Boxes left empty", "missing_fields", ""),
    "max_unclear_pages": ("Pages that can't be read", "illegible_pages", ""),
    "max_returned_files": ("Files sent back to this officer in 30 days", "returned_files", ""),
    "max_rc_days": ("Days for the RC to show our name", "-", " days"),
    "max_after_papers_days": ("Days for papers after the money is paid", "-", " days"),
}
CHECKS |= {  # limits on reviews, line increases, score checks and dealers
    "min_dscr": ("Cash earned against loan payments", "dscr", " times"),
    "max_debt_times": ("Debts against the owners' own money", "debt_times", " times"),
    "min_current_ratio": ("Short-term assets against short-term debts", "current_ratio", " times"),
    "max_review_months": ("Months since the last review", "review_months", " months"),
    "max_score_drop": ("Drop in the credit score", "score_drop", " points"),
    "max_new_enquiries": ("Loans asked for elsewhere in three months", "enquiries_3m", ""),
    "max_external_overdue": ("Loans overdue with other lenders", "external_overdue", ""),
    "max_dealer_limit_pct": ("Dealer limit against yearly sales", "dealer_limit_pct", "%"),
    "max_limit_used_pct": ("Part of the limit in use", "limit_utilisation_pct", "%"),
    "max_old_stock_pct": ("Stock older than 90 days", "aged_stock_pct", "%"),
    "max_stock_advance_pct": ("Advances against the stock", "stock_advance_pct", "%"),
    "max_advance_days": ("Days until the advance is paid back", "advance_days", " days"),
}
CHECKS |= {"max_processing_fee_pct": ("Processing fee", "-", "%"), "max_file_lakh": ("Size of the file in lakh", "file_lakh", " lakh")}
ENGINE_CHECKS = ("max_ltv", "max_foir", "min_credit_score", "max_tenure_years")  # the engine enforces these itself
BASIC = ["max_foir", "min_credit_score", "max_tenure_years"]


@dataclass(frozen=True)
class Papers:
    papers: dict  # key: name
    ids: dict  # numbers that must be the same on every paper
    extra: tuple = ()  # (paper, key, label, box type, check)
    old_loan: str = ""  # what the "is an earlier loan still open?" question is about
    only: dict = field(default_factory=dict)  # numbers that are on some of the papers, not all

    def ids_on(self, paper: str) -> dict:
        return {i: label for i, label in self.ids.items() if paper in self.only.get(i, self.papers)}


@dataclass(frozen=True)
class Variant:
    """New or used, residential or commercial: same form, different rules and papers."""
    app: str
    domain: str
    product: str
    papers: Papers
    needs: tuple  # limits that must come from a real circular before anything can pass
    backup: dict  # used only while the policy service is down; that is never a pass


@dataclass(frozen=True)
class Loan:
    key: str
    label: str
    group: str
    domain: str
    fields: tuple
    variants: dict
    split: str = ""  # the field that decides the variant
    split_map: dict = field(default_factory=dict)
    choices: dict = field(default_factory=dict)
    labels: dict = field(default_factory=dict)
    ranges: dict = field(default_factory=dict)
    checklist: tuple = ()
    papers_for: dict = field(default_factory=dict)  # {(field, value): papers}, where one answer changes the papers
    by_amount: tuple = ()  # (up to this many rupees, variant), for limits that depend on the loan amount
    look: tuple = ()  # (label, figure, op, value): shown to the manager, not a limit

    def label_of(self, key: str) -> str:
        return self.labels.get(key, FIELDS[key][0])

    def spec(self, key: str) -> tuple:
        _, kind, low, high = FIELDS[key]
        low, high = self.ranges.get(key, (low, high))
        return self.label_of(key), kind, low, high

    def options(self, key: str) -> list[str]:
        return self.choices.get(key, YES_NO if key == "owns_home" else [])

    def asks(self, values: dict) -> list[str]:
        skip = {"vehicle_year"} if values.get("condition") == "New" else set()
        if self.key == "home" and values.get("home_use") != "Build a home":
            skip.add("work_cost")
        return [f for f in self.fields if f not in skip]

    def variant(self, values: dict) -> Variant | None:
        if self.by_amount:
            amount = values.get("loan_amount")
            v = self.variants[next(name for top, name in self.by_amount if not top or amount <= top)] if amount else None
        else:
            v = self._named(values)
        papers = next((p for (k, x), p in self.papers_for.items() if values.get(k) == x), None)
        return replace(v, papers=papers) if v and papers else v

    def _named(self, values: dict) -> Variant | None:
        return self.variants.get(self.split_map.get(values.get(self.split), values.get(self.split)) if self.split else "")


NAME_FIRST = ("applicant_name",)
MONEY = ("loan_amount", "tenure_months", "monthly_income", "existing_emi")
CONDITION = ["New", "Used"]
_VALID = ("insurance", "valid_till", "Valid until", "date", "not_past")
RC, ROAD_IDS = {"rc": "RC", "invoice": "Sale invoice", "insurance": "Insurance"}, {"registration": "Registration number", "chassis": "Chassis number", "engine": "Engine number"}
USED_ROAD = Papers(RC, ROAD_IDS, (("rc", "year", "Model year", "text", "same_year"), _VALID), "Old loan on the vehicle")
NEW_ROAD = Papers({"invoice": "Tax invoice", "delivery": "Delivery note", "insurance": "Insurance"}, {"chassis": "Chassis number", "engine": "Engine number"}, (_VALID,))
MACHINE_IDS = {"serial": "Machine serial number", "engine": "Engine number"}
USED_MACHINE = Papers({"first_invoice": "First owner's invoice", "invoice": "Sale invoice", "insurance": "Insurance"}, MACHINE_IDS, (("first_invoice", "year", "Model year", "text", "same_year"), _VALID), "Old loan on the machine")
NEW_MACHINE = Papers({"invoice": "Tax invoice", "delivery": "Delivery note", "insurance": "Insurance"}, MACHINE_IDS, (_VALID,))
_VALUED = ("valuation", "amount", "Value in the report", "text", "value_enough")
_EC = ("ec", "years", "Years it covers", "text", "years_13")
_INCOME = ("income", "amount", "Monthly income on the papers, with any co-applicant", "text", "income_enough")
_BUYER, _OWNER = ("agreement", "buyer", "Buyer's name", "text", "same_name"), ("title", "owner", "Owner's name", "text", "same_name")
_ESTIMATE = ("estimate", "amount", "Cost in the estimate", "text", "cost_enough")
PROPERTY_IDS = {"survey": "Survey number", "document": "Registered document number"}
_AGREEMENT, _TITLE = {"agreement": "Sale agreement", "ec": "Encumbrance certificate", "valuation": "Valuation report"}, {"title": "Title deed", "ec": "Encumbrance certificate", "valuation": "Valuation report"}
_PLAN, _PROOF = {"plan": "Approved plan"}, {"income": "Income papers (salary slips or tax returns)"}


def _property(first: dict, more: dict, extra: tuple, old_loan: str = "Old loan on the property") -> Papers:
    return Papers(first | more | _PROOF, PROPERTY_IDS, (*extra, _EC, _VALUED, _INCOME), old_loan, {"survey": (*first, "plan"), "document": tuple(first)})


BUYING = _property(_AGREEMENT, _PLAN, (_BUYER,))
BUYING_PLOT = _property(_AGREEMENT, {"layout": "Layout approval"}, (_BUYER,))
BUILDING = _property(_TITLE, _PLAN | {"estimate": "Builder's estimate"}, (_OWNER, _ESTIMATE))
OWNED = _property(_TITLE, {}, (_OWNER,))
WORKS = _property(_TITLE, _PLAN | {"estimate": "Contractor's estimate"}, (_OWNER, _ESTIMATE))
TOPPING_UP = _property(_TITLE, {"statement": "Home loan statement"}, (_OWNER, ("statement", "balance", "Balance in the statement", "text", "balance_within"), ("statement", "months", "Months repaid without a miss", "text", "months_enough")), "")
TAKING_OVER = _property(_TITLE, {"lender": "Letter from the present lender"}, (_OWNER, ("lender", "balance", "Balance in the letter", "text", "balance_within"), ("lender", "months", "Months repaid without a miss", "text", "months_enough")), "")
TRADING = Papers({"gst": "GST returns", "bank": "Bank statement", "udyam": "Udyam certificate"}, {"pan": "PAN of the business"}, (("gst", "sales", "Yearly sales in the returns", "text", "sales_enough"),))

VEHICLE_LIST = ("e-NACH mandate checked", "Form 34 signed, so the loan can be noted on the RC", "Customer's own share received", "Insurance names Sundaram Finance")
MACHINE_LIST = ("e-NACH mandate checked", "Loan noted on the machine's papers", "Customer's own share received", "Insurance names Sundaram Finance")
PROPERTY_LIST = ("e-NACH mandate checked", "Loan agreement signed", "Original title deeds received", "Property insurance received")
PLOT_LIST = ("e-NACH mandate checked", "Loan agreement signed", "Original title deeds received", "Plot boundary checked on site")
TOPUP_LIST = ("e-NACH mandate updated", "Top-up agreement signed", "Home is complete and occupied", "Property insurance is current")
TAKEOVER_LIST = ("e-NACH mandate checked", "Payment made out to the present lender only", "Present lender agreed to hand over the title deeds", "Property insurance received")
BUSINESS_LIST = ("e-NACH mandate checked", "Guarantor has signed", "Business bank account checked", "Loan agreement signed")

_ROAD_LOOK = (("Vehicle no older than 8 years", "vehicle_age_years", "<=", 8),)
_EXPERIENCE = (("Two or more years in the business", "experience_years", ">=", 2),)


def _new_used(code: str, domain: str, product: str, used: Papers, new: Papers, backup_used: dict, backup_new: dict) -> dict:
    needs = ("max_ltv", *BASIC)
    return {"Used": Variant(f"{code}_USED", f"{domain}_used", f"product.used_{product}", used, (*needs, "max_asset_age_at_end"), backup_used),
            "New": Variant(f"{code}_NEW", f"{domain}_new", f"product.new_{product}", new, needs, backup_new)}


def _caps(ltv, foir, score, years):
    return {k: v for k, v in {"max_ltv": ltv, "max_foir": foir, "min_credit_score": score, "max_tenure_years": years}.items() if v}


WHEELS, PROPERTY, BUSINESS = "Vehicles and equipment", "Sundaram Home Finance", "Business"
_PROP_RANGES = {"asset_value": (200_000, 500_000_000), "loan_amount": (100_000, 200_000_000), "tenure_months": (12, 360)}
_BIZ_NEEDS = ("max_turnover_pct", "min_business_continuity_years", *BASIC)
_BIZ_FIELDS = (*NAME_FIRST, "business_kind", "yearly_sales", *MONEY, "experience_years")
_BIZ_KINDS = ["Shop or trading", "Manufacturing", "Services", "Transport"]
_WORK = ["Salaried", "Self-employed"]
_HOMES = ["House", "Flat"]
_PEOPLE = ("loan_amount", "tenure_months", "monthly_income", "joint_income", "existing_emi", "age_years", "work")
_PROP_NEEDS = ("max_ltv", "max_age_at_maturity", *BASIC)


def _one(app: str, domain: str, product: str, papers: Papers, backup: dict, *more: str) -> dict:
    return {"": Variant(app, domain, product, papers, (*_PROP_NEEDS, *more), backup)}


LOANS = {x.key: x for x in [
    Loan("home", "Home loan", PROPERTY, "home_loan", (*NAME_FIRST, "home_use", "property_kind", "asset_value", "work_cost", *_PEOPLE),
         {n: Variant(f"HOME_{n.upper()}", f"home_loan_{n}", "product.home", BUYING, _PROP_NEEDS, _caps(ltv, 45, 750, 20)) for n, ltv in (("small", 80), ("middle", 75), ("large", 70))},
         by_amount=((3_000_000, "small"), (7_500_000, "middle"), (0, "large")), papers_for={("home_use", "Build a home"): BUILDING},
         choices={"home_use": ["Buy a new home", "Buy a resale home", "Build a home"], "property_kind": _HOMES, "work": _WORK}, labels={"asset_value": "Property price", "work_cost": "Cost of building"}, ranges=_PROP_RANGES, checklist=PROPERTY_LIST),
    Loan("affordable", "Affordable home loan", PROPERTY, "affordable_housing", (*NAME_FIRST, "property_kind", "asset_value", *_PEOPLE, "owns_home"),
         _one("AFFORDABLE_HOME", "affordable_housing", "product.affordable", BUYING, _caps(80, 45, 700, 20), "max_loan_lakh"),
         choices={"property_kind": _HOMES, "work": _WORK}, labels={"asset_value": "Property price"}, ranges=_PROP_RANGES, checklist=PROPERTY_LIST, look=(("This is the family's only home", "owns_home", "==", "No"),)),
    Loan("plot", "Plot loan", PROPERTY, "plot_loan", (*NAME_FIRST, "asset_value", *_PEOPLE), _one("PLOT", "plot_loan", "product.plot", BUYING_PLOT, _caps(60, 45, 750, 10)),
         choices={"work": _WORK}, labels={"asset_value": "Plot price"}, ranges=_PROP_RANGES, checklist=PLOT_LIST),
    Loan("improve", "Home improvement loan", PROPERTY, "home_improvement", (*NAME_FIRST, "property_kind", "asset_value", "work_cost", *_PEOPLE),
         _one("HOME_IMPROVEMENT", "home_improvement", "product.improve", WORKS, _caps(60, 45, 725, 10), "max_cost_pct"),
         choices={"property_kind": _HOMES, "work": _WORK}, labels={"asset_value": "Property value"}, ranges=_PROP_RANGES, checklist=PROPERTY_LIST),
    Loan("extend", "Home extension loan", PROPERTY, "home_extension", (*NAME_FIRST, "property_kind", "asset_value", "work_cost", *_PEOPLE),
         _one("HOME_EXTENSION", "home_extension", "product.extend", WORKS, _caps(60, 45, 725, 15), "max_cost_pct"),
         choices={"property_kind": _HOMES, "work": _WORK}, labels={"asset_value": "Property value"}, ranges=_PROP_RANGES, checklist=PROPERTY_LIST),
    Loan("topup", "Top-up loan", PROPERTY, "top_up", (*NAME_FIRST, "asset_value", "old_balance", "months_paid", *_PEOPLE),
         _one("TOP_UP", "top_up", "product.topup", TOPPING_UP, _caps(60, 45, 750, 10), "min_months_before_topup"),
         choices={"work": _WORK}, labels={"asset_value": "Property value", "loan_amount": "Top-up needed"}, ranges=_PROP_RANGES, checklist=TOPUP_LIST),
    Loan("takeover", "Balance transfer loan", PROPERTY, "balance_transfer", (*NAME_FIRST, "asset_value", "old_balance", "months_paid", *_PEOPLE),
         _one("BALANCE_TRANSFER", "balance_transfer", "product.takeover", TAKING_OVER, _caps(70, 45, 750, 20), "min_months_repaid"),
         choices={"work": _WORK}, labels={"asset_value": "Property value"}, ranges=_PROP_RANGES, checklist=TAKEOVER_LIST,
         look=(("The loan is no more than the balance being moved", "over_balance_pct", "<=", 0),)),
    Loan("lap", "Loan against property", PROPERTY, "lap", (*NAME_FIRST, "property_kind", "asset_value", "purpose", *_PEOPLE),
         {"residential": Variant("LAP_RESIDENTIAL", "lap_residential", "product.lap_residential", OWNED, _PROP_NEEDS, _caps(50, 45, 750, 10)),
          "commercial": Variant("LAP_COMMERCIAL", "lap_commercial", "product.lap_commercial", OWNED, _PROP_NEEDS, _caps(40, 45, 750, 10))},
         "property_kind", RESIDENTIAL, {"property_kind": list(RESIDENTIAL), "purpose": ["Business", "Education", "Medical", "Marriage", "Other"], "work": _WORK}, {"asset_value": "Property value"}, _PROP_RANGES, PROPERTY_LIST),
    Loan("cv", "Commercial vehicle loan", WHEELS, "commercial_vehicle", (*NAME_FIRST, "vehicle", "condition", "vehicle_year", "asset_value", *MONEY, "experience_years"),
         _new_used("CV", "commercial_vehicle", "cv", USED_ROAD, NEW_ROAD, _caps(70, 50, 725, 4), _caps(80, 50, 725, 5)), "condition",
         choices={"vehicle": list(VEHICLES), "condition": CONDITION}, checklist=VEHICLE_LIST, look=_ROAD_LOOK + _EXPERIENCE),
    Loan("car", "Car loan", WHEELS, "car", (*NAME_FIRST, "vehicle", "condition", "vehicle_year", "asset_value", *MONEY, "work"),
         _new_used("CAR", "car", "car", USED_ROAD, NEW_ROAD, _caps(70, 45, 725, 4), _caps(80, 45, 725, 6)), "condition",
         choices={"vehicle": ["Hatchback", "Sedan", "SUV", "MPV"], "condition": CONDITION, "work": _WORK}, labels={"vehicle": "Car", "asset_value": "Car price"}, checklist=VEHICLE_LIST, look=_ROAD_LOOK),
    Loan("tractor", "Tractor loan", WHEELS, "tractor", (*NAME_FIRST, "vehicle", "condition", "vehicle_year", "asset_value", *MONEY, "land_acres"),
         _new_used("TRACTOR", "tractor", "tractor", USED_ROAD, NEW_ROAD, _caps(65, 45, 700, 4), _caps(75, 45, 700, 6)), "condition",
         choices={"vehicle": ["Tractor", "Harvester", "Power tiller"], "condition": CONDITION}, labels={"vehicle": "Machine", "asset_value": "Price"}, checklist=VEHICLE_LIST,
         look=(("Three or more acres of farm land", "land_acres", ">=", 3),)),
    Loan("ce", "Construction equipment loan", WHEELS, "construction_equipment", (*NAME_FIRST, "vehicle", "condition", "vehicle_year", "asset_value", *MONEY, "experience_years"),
         _new_used("CE", "construction_equipment", "ce", USED_MACHINE, NEW_MACHINE, _caps(65, 50, 725, 3), _caps(75, 50, 725, 4)), "condition",
         choices={"vehicle": ["Excavator", "Backhoe loader", "Crane", "Road roller", "Concrete mixer"], "condition": CONDITION}, labels={"vehicle": "Machine", "asset_value": "Machine price"},
         ranges={"asset_value": (50_000, 200_000_000), "loan_amount": (50_000, 200_000_000)}, checklist=MACHINE_LIST, look=_EXPERIENCE),
    Loan("wc", "Working capital loan", BUSINESS, "working_capital", _BIZ_FIELDS, {"": Variant("WORKING_CAPITAL", "working_capital", "product.wc", TRADING, _BIZ_NEEDS, _caps(None, 45, 725, 2))},
         choices={"business_kind": _BIZ_KINDS}, labels={"monthly_income": "Monthly profit"}, ranges={"loan_amount": (50_000, 200_000_000)}, checklist=BUSINESS_LIST),
    Loan("business", "Small business loan", BUSINESS, "small_business", _BIZ_FIELDS, {"": Variant("SMALL_BUSINESS", "small_business", "product.business", TRADING, _BIZ_NEEDS, _caps(None, 45, 725, 3))},
         choices={"business_kind": _BIZ_KINDS}, labels={"monthly_income": "Monthly profit"}, checklist=BUSINESS_LIST),
]}


def manifests() -> list:
    """The same loans, described for the decision engine."""
    from registry.app_manifest_engine import AppManifest
    from registry.catalog import DEC, F, R
    out = []
    for x in LOANS.values():
        for name, v in x.variants.items():
            b = v.backup
            secured = "max_ltv" in b
            smaller = ("APPROVE_REDUCED_LTV", "Approve a smaller loan, inside the loan to value limit") if secured else ("APPROVE_REDUCED_AMOUNT", "Approve a smaller loan, inside the limits")
            profile = {"cibil_score": ["int", 600, 830], "foir": ["num", 25, 65], "tenure_years": ["int", 1, int(b["max_tenure_years"]) + 3], "loan_amount": ["int", 300_000, 5_000_000]}
            if secured:
                profile |= {"ltv": ["num", b["max_ltv"] - 25, b["max_ltv"] + 20], "asset_value": ["int", 500_000, 9_000_000]}
            if "experience_years" in x.fields:
                profile["experience_years"] = ["int", 0, 15]
            rules = [R(f"{v.app.lower()}_score", "Credit score of 650 or more", "cibil_score", ">=", 650, "FAIL"), R(f"{v.app.lower()}_foir", "EMIs take 65% of income or less", "foir", "<=", 65, "FAIL")]
            rules += [R(f"{v.app.lower()}_look{i}", label, fig, op, val, "FLAG") for i, (label, fig, op, val) in enumerate(x.look) if not (fig == "vehicle_age_years" and name == "New")]
            out.append(AppManifest(
                app_code=v.app, app_name=f"{name} {x.label.lower()}".strip().capitalize() if name in CONDITION else x.label, cluster="Origination", sf_intel_domain=v.domain, query_credit_domain=True,
                default_escalation_role="RCM", criteria_rules=rules, seed_profile=profile, fallback_hard_caps=b, okf_required_entities=["applicant_name", "cibil_score", "loan_amount"],
                candidate_actions=[dict(name="APPROVE_AS_APPLIED", kind="approve", label="Approve as applied"), dict(name=smaller[0], kind="approve_modified", label=smaller[1]),
                                   dict(name="APPROVE_WITH_CONDITIONS", kind="approve_modified", label="Approve with conditions, such as a co-applicant"),
                                   dict(name="ESCALATE_RCM", kind="escalate", label="Escalate to Regional Credit Manager"), dict(name="REJECT", kind="reject", label="Reject")],
                target_form_schema=[F("sanction_amount", "Sanction Amount", "number", "$approved_amount", unit="₹"), F("tenure_months", "Tenure", "number", "$approved_tenure_months", unit="mo"),
                                    F("conditions", "Conditions", "textarea", "$conditions")] + ([F("sanctioned_ltv", "Sanctioned LTV", "number", "$approved_ltv", unit="%")] if secured else []) + DEC))
    return out
