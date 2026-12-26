"""Made-up files as a company would send them, in every form: lists, forms, staff, rates, circulars and papers that do not belong here."""
from __future__ import annotations

import io

from saarathi.documents import as_photo, make_pdf


def xlsx(rows, before=()):
    from openpyxl import Workbook
    wb = Workbook()
    for r in [*before, *rows]:
        wb.active.append(list(r))
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def docx(table=(), lines=()):
    import docx as d
    doc = d.Document()
    for x in lines:
        doc.add_paragraph(x)
    if table:
        t = doc.add_table(0, len(table[0]))
        for r in table:
            for c, v in zip(t.add_row().cells, r):
                c.text = v
    b = io.BytesIO()
    doc.save(b)
    return b.getvalue()


def page(rows, widths):
    return ["".join(str(c).ljust(w) for c, w in zip(r, widths)).rstrip() for r in rows]


CUSTOMERS_XLSX = xlsx([("Sl No", "Customer ID", "Customer Name", "Mobile No", "PAN", "Product", "Loan Amount (Rs.)", "Tenure", "Monthly Salary", "Existing EMI", "Relationship Officer"),
                       (1, "C1001", "Asha Rao", "9876543210", "ABCPR1234F", "Housing Loan", 3500000, "20 years", "95,000", 8000, "Asha Menon"),
                       (2, "C1002", "Imran Sheikh", "9876543211", "ABCPS1234F", "Auto loan", "9.5 lakh", "60", "₹70,000", "Nil", "Ravi Kumar"),
                       (3, "C1003", "Lakshmi Devi", "9876543212", "ABCPD1234F", "LAP", "Rs. 25,00,000", "120 months", "1.2 lakh", "-", "Somebody Else")], before=[("ACME BRANCH, LEADS FOR DECEMBER",), ()])
W = (12, 20, 16, 16, 14, 10)
CUSTOMERS_PDF = make_pdf([["Leads for the branch, December 2026", "", *page([("Cust No", "Customer Name", "Loan Type", "Loan Amount", "Income", "Age"), ("K101", "Ramesh Naidu", "Tractor", "6,50,000", "45,000", "39"), ("K102", "Priya Devi", "Home Loan", "", "80,000", "33")], W), "Total    2"],
                          page([("Cust No", "Customer Name", "Loan Type", "Loan Amount", "Income", "Age"), ("K103", "Kavin Raj", "Car", "8,00,000", "60,000", "29")], W)])
STAFF_DOCX = docx([("Employee Name", "Designation", "Email"), ("Sundar Rajan", "Branch Credit Manager", "s@x.example"), ("Meena Kumari", "Field Sales Executive", "m@x.example"), ("Sundar Vel", "Legal Officer", "v@x.example"), ("Gopal", "Watchman", "")])
FORM_DOCX = docx(lines=["LOAN APPLICATION FORM", "Name of the applicant: Kavya Raman", "Type of loan: Plot loan", "Loan amount required: Rs. 18 lakhs", "Repayment period: 15 years", "Monthly income: 62,000", "Mobile: 9876543210"])
RATES = ["INTEREST RATES FROM 1 JANUARY 2027", "", *page([("Credit score from", "Rate of interest"), ("300", "14.00"), ("650", "12.25"), ("750", "9.50")], (28, 20))]
RATES_PDF, RATES_PHOTO = make_pdf([RATES]), as_photo(make_pdf([RATES]))
CIRCULAR = ["SAMPLE FINANCE LIMITED", "Circular No: HO/CREDIT/2026/14            Date: 01-12-2026", "Subject: Lending rules for used cars", "",
            "1. The maximum loan-to-value (LTV) ratio for used cars is", "   75% of the valuation given by a panel valuer.", "2. The FOIR for used car loans must not exceed 50% of net monthly income.",
            "3. The minimum credit bureau score for used car loans is 720.", "4. The loan tenure must not exceed 5 years for used cars.", "", "Page 1 of 1"]
CIRCULAR_PDF, CIRCULAR_DOCX, CIRCULAR_PHOTO = make_pdf([CIRCULAR]), docx(lines=CIRCULAR), as_photo(make_pdf([CIRCULAR]), turn=0.4)
SLIP_PDF = make_pdf([["ACME TEXTILES", "Salary Slip for November 2026", "Employee Name: Ramesh Naidu", "Employee ID: 4417", "Net Pay: 90,000.00"]])
