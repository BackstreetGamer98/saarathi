"""A SMALL BACKEND THAT WORKS. Copy it and put your own database behind it. Everything in it is made up.

Start it:           python run.py backend          (it answers at http://localhost:8700)
Tell Saarathi:      SAARATHI_BACKEND_URL=http://localhost:8700  in .env, then restart Saarathi
See and try it:     http://localhost:8700/docs"""
import os

from fastapi import Depends, FastAPI, Header, HTTPException

app = FastAPI(title="Example backend for Saarathi")

# Replace these with your own database.
CUSTOMERS = {
    "C1001": {"applicant_name": "Asha Rao", "monthly_income": 95000, "existing_emi": 8000, "age_years": 34, "work": "Salaried"},
    "C1002": {"applicant_name": "Imran Sheikh", "monthly_income": 70000, "existing_emi": 0, "age_years": 41, "work": "Business"},
}
SCORES = {"C1001": 782, "C1002": 701}
PAYOUTS: dict[str, str] = {}  # payment_id -> reference. Keep this in a real database, so that a payment is never made twice
EMIS: dict[str, dict] = {}  # case_id -> {"paid": 6, "missed": 0}


def allowed(authorization: str = Header("")):
    key = os.environ.get("SAARATHI_BACKEND_KEY", "")
    if key and authorization != f"Bearer {key}":
        raise HTTPException(401)


@app.get("/customers/{number}", dependencies=[Depends(allowed)])
def customer(number: str):
    if number not in CUSTOMERS:
        raise HTTPException(404)
    return CUSTOMERS[number]


@app.post("/credit-score", dependencies=[Depends(allowed)])
def credit_score(customer: dict):
    return {"score": SCORES.get(customer.get("customer_number"), 720)}


@app.post("/payouts", dependencies=[Depends(allowed)])
def pay_out(payment: dict):
    reference = PAYOUTS.setdefault(payment["payment_id"], f"EXAMPLE-{len(PAYOUTS) + 1:05d}")  # the same payment_id is paid once
    EMIS.setdefault(payment["case_id"], {"paid": 0, "missed": 0})
    return {"reference": reference}


@app.get("/loans/{case_id}/emis", dependencies=[Depends(allowed)])
def emis(case_id: str):
    if case_id not in EMIS:
        raise HTTPException(404)
    return EMIS[case_id]
