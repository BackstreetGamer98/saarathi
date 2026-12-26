"""YOUR BACKEND. This is the only code file you need to change to connect Saarathi to your own systems.

The easy way: build four addresses in your backend (company/example_backend.py shows all four, ready to copy),
put its address in .env as SAARATHI_BACKEND_URL, and restart. You don't have to change anything in this file.

Your own way: replace the inside of any function. Call another service, read a database, anything. Keep what goes in and what comes out.
To say something to the person at the screen, use: raise BackendError("The credit bureau is closed until 9")
Try it:  python run.py check"""
from saarathi.backend import BackendError, backend  # noqa: F401

# The connections that are ready. Saarathi works without any of them; the people then type the details themselves.
READY = ["find_customer", "credit_score", "pay_out", "emis"] if backend.on else []


def find_customer(number: str) -> dict | None:
    """What your company already knows about a customer, or None if there is no such number.
    Out: any of {"applicant_name", "monthly_income", "existing_emi", "age_years", "work", ...}. The officer still confirms every value."""
    return backend.get(f"/customers/{number}")


def credit_score(customer: dict) -> int | None:
    """In: {"customer_number", "applicant_name", "loan", "loan_amount"}. Out: a score from 300 to 900, or None if there is none."""
    reply = backend.post("/credit-score", customer)
    return reply and reply.get("score")


def pay_out(payment: dict) -> str:
    """Sends the money, after every check in Saarathi has passed. Out: your payment reference.
    In: {"payment_id", "case_id", "customer_number", "applicant_name", "loan", "amount"}.
    IMPORTANT: the same payment_id may come twice, for example after a lost connection. Pay it once, and return the first reference again."""
    reply = backend.post("/payouts", payment)
    if not reply or not reply.get("reference"):
        raise BackendError("Your backend did not give a payment reference")
    return str(reply["reference"])


def emis(loan: dict) -> dict | None:
    """In: {"case_id", "customer_number"}. Out: {"paid": EMIs paid since the loan began, "missed": EMIs overdue now}, or None if not known."""
    return backend.get(f"/loans/{loan['case_id']}/emis")
