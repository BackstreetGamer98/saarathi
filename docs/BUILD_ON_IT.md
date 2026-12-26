# Build on Saarathi

Everything a company changes is in one folder, `company/`. You need no other file to connect your people, customers, circulars, rates and backend.

## 1. Start it (once)

You need [Python 3.11 or newer](https://www.python.org/downloads/) and [Docker Desktop](https://www.docker.com/products/docker-desktop/) (open it once).

```
python run.py
```

On a Mac type `python3` if `python` is not found. The first start installs everything and takes several minutes. The page opens by itself at http://localhost:8600, with made-up customers to look around.

| Command | What it does |
|---|---|
| `python run.py` | Start |
| `python run.py check` | What is ready and what is left. The **Set up** page shows the same list |
| `python run.py company` | Use your own data. Makes the files to fill in |
| `python run.py practice` | Back to the made-up customers. Nothing is lost either way |
| `python run.py load` | Bring in new customers and circulars without a restart |
| `python run.py backend` | Start the example backend at http://localhost:8700 |
| `python run.py test` | Run the tests |

## 2. Put your data in

Open **Set up** as the senior credit head and press **Use my own data**. Saarathi starts again without the made-up customers. Then drop in your files as they are. You see what was read, correct anything, and only then is it saved.

| Drop in | As | Saarathi finds |
|---|---|---|
| Customers | A list, or a filled-in application form | Name, loan, amount, income and any other field of the loan. *35 lakh*, *20 years* and *Housing Loan* are understood |
| Staff | A list with names and designations | Each person's role. A role nobody has yet is kept open |
| Interest rates | A table with the credit score each rate starts from | The rates |
| Circulars | One file each | The number, what it is about and every limit in it |

Any of these may be **PDF, Word (.docx), Excel (.xlsx), CSV, JSON, text, or a photo or scan** (PNG, JPG, TIFF). Photos and scans need [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) on this computer, and every value should be compared with the paper. Old `.doc` and `.xls` files: save them as `.docx` or `.xlsx` first. Everything is read on this computer. Phone, PAN and Aadhaar columns are never kept. You can also copy files into `company/inbox/`; they are waiting on the Set up page.

One customer's papers, such as a salary slip, go into that customer's loan under *Customer's documents*.

**What is saved** is plain CSV in `company/`, which you or Kiro can also edit directly. None of it goes to GitHub.

| File in `company/` | One line is | Columns |
|---|---|---|
| `people.csv` | One member of staff | `id` (small letters), `name`, `role`, `title` (may be empty) |
| `customers.csv` | One customer to meet | `officer` (an id), `loan`, `applicant_name`; optional `customer_number`, `language` (`ta`, `te`, `hi`, `en`) and any field of the loan |
| `circulars.csv` | One circular | `file` (in `company/circulars/`), `number`, `area`, `managers_only` (yes or no), `replaces` (an older number) |
| `rates.csv` | One interest rate | `score_from`, `rate` (% a year from that credit score up) |

Roles: `officer`, `service`, `collector`, `legal`, `technical`, `projects`, `expert`, `cpc`, `collhead`, `credit`, `senior`. Each needs at least one person.

After editing a CSV by hand, start Saarathi again. If a line is wrong, `python run.py load` says which line and why; the other lines still go in. A customer from the file appears in their officer's list. The officer asks for consent first and confirms every value, as always.

Saarathi finds a limit when a circular says it in a clear sentence like these. Without a circular a loan is never a pass: it needs two signatures.

| Limit | A sentence it understands |
|---|---|
| Loan to value | The maximum loan-to-value (LTV) ratio for new cars is 85% of the price. |
| Share of income going to EMIs | The FOIR for new car loans must not exceed 50% of net monthly income. |
| Credit score | The minimum credit bureau score for new car loans is 700. |
| Loan period | The loan tenure must not exceed 7 years for new cars. |

`policy_brain/practice_circulars.json` has a sentence for every other limit. After loading a circular, open one loan of that kind: anything Saarathi did not find is listed under *No circular covers this*.

## 3. Connect your backend

See it work first, with the example:

1. In one window: `python run.py backend`
2. In `.env`: `SAARATHI_BACKEND_URL=http://localhost:8700`
3. Start Saarathi again. In a loan form, find customer number `C1001`.

Then make your own backend, in any language, with these four addresses. `company/example_backend.py` is a complete one to copy.

| Address | It gets | It answers |
|---|---|---|
| `GET /customers/{number}` | | Any fields of the loan, such as `{"applicant_name": "Asha Rao", "monthly_income": 95000}`, or 404 |
| `POST /credit-score` | `customer_number`, `applicant_name`, `loan`, `loan_amount` | `{"score": 782}` |
| `POST /payouts` | `payment_id`, `case_id`, `customer_number`, `applicant_name`, `loan`, `amount` | `{"reference": "UTR123"}` |
| `GET /loans/{case_id}/emis` | | `{"paid": 6, "missed": 0}`: paid since the start, overdue now, or 404 |

**Payouts:** the same `payment_id` may come twice, for example after a lost connection. Pay it once and give the first reference again. Saarathi asks only after every check has passed, and records the release only after you answer.

Every request carries `Authorization: Bearer <SAARATHI_BACKEND_KEY>`. If you can't build these addresses, change the insides of the four functions in `company/connect.py` instead; what goes in and out is written above each one. Have only some ready? Shorten the `READY` list there. For everything else Saarathi can do, set `SAARATHI_API_DOCS=yes` and open http://localhost:8600/docs.

## 4. Choose the AI model

Sign in as the senior credit head, open **More, AI model**, choose **Google Gemini** and paste the key (`gemini-3.8-flash` is already filled in), or choose **Local model**. *Test it and use it* checks it first. To set it without the screen, fill in `SAARATHI_BRAIN=gemini` and `GEMINI_API_KEY` in `.env`. Saarathi works without any AI model too.

## 5. Change Saarathi with Kiro

Open the folder in Kiro. It reads `.kiro/steering` and `AGENTS.md` by itself, so it already knows the rules. Paste one of these and change the words in capitals:

| You want | Paste into Kiro |
|---|---|
| Your own database behind it | *Make company/example_backend.py read and write our POSTGRES database instead of the made-up dictionaries. Keep the four addresses. payment_id must be unique in the database. Add tests.* |
| Your credit bureau | *In company/connect.py, make credit_score call OUR BUREAU. Its documentation is in FILE. Read the key from .env. Show a plain sentence when it is closed.* |
| A new field on a loan | *Add the field NUMBER OF CHILDREN to the home loan: saarathi/loans.py, its question in saarathi/languages.py, and a test. Run python run.py test.* |
| A new loan | *Add a TWO-WHEELER loan by copying how the car loan is done everywhere CLAUDE.md says a loan has to be. Run the tests.* |
| Another AI model | *Add OUR MODEL to saarathi/brains.py the way GeminiBrain is done, and to CARDS in saarathi/ai_choice.py. Text may go to it only through redact(). Add tests.* |
| Passwords | *Add real sign-in: a password and a phone code for each person in people.csv, sign-ins that end after 30 minutes without use and can be ended, and a lock after five wrong tries. Company mode must refuse to start without it. Add tests for every way in.* |
| Suggestions from your own past loans | *Write a script that reads PAST_LOANS.csv and adds each loan with engine/episodic_memory.add, source "own", in company mode only, and leaves out the made-up ones.* |

After any change: `python run.py test`, then try it on screen.

## Before other people or real customers use it

Saarathi has **no passwords yet**, so it answers only on the computer it runs on. Don't open it to a network, and don't put real customers in, until it has: real sign-in, a server with HTTPS, backups you have tested, your own checked circulars, and a security and legal review.

## The words the files accept

**Loans and their fields**

| `loan` | Name | Fields |
|---|---|---|
| `home` | Home loan | `applicant_name`, `home_use`, `property_kind`, `asset_value`, `work_cost`, `loan_amount`, `tenure_months`, `monthly_income`, `joint_income`, `existing_emi`, `age_years`, `work` |
| `affordable` | Affordable home loan | `applicant_name`, `property_kind`, `asset_value`, `loan_amount`, `tenure_months`, `monthly_income`, `joint_income`, `existing_emi`, `age_years`, `work`, `owns_home` |
| `plot` | Plot loan | `applicant_name`, `asset_value`, `loan_amount`, `tenure_months`, `monthly_income`, `joint_income`, `existing_emi`, `age_years`, `work` |
| `improve` | Home improvement loan | `applicant_name`, `property_kind`, `asset_value`, `work_cost`, `loan_amount`, `tenure_months`, `monthly_income`, `joint_income`, `existing_emi`, `age_years`, `work` |
| `extend` | Home extension loan | `applicant_name`, `property_kind`, `asset_value`, `work_cost`, `loan_amount`, `tenure_months`, `monthly_income`, `joint_income`, `existing_emi`, `age_years`, `work` |
| `topup` | Top-up loan | `applicant_name`, `asset_value`, `old_balance`, `months_paid`, `loan_amount`, `tenure_months`, `monthly_income`, `joint_income`, `existing_emi`, `age_years`, `work` |
| `takeover` | Balance transfer loan | `applicant_name`, `asset_value`, `old_balance`, `months_paid`, `loan_amount`, `tenure_months`, `monthly_income`, `joint_income`, `existing_emi`, `age_years`, `work` |
| `lap` | Loan against property | `applicant_name`, `property_kind`, `asset_value`, `purpose`, `loan_amount`, `tenure_months`, `monthly_income`, `joint_income`, `existing_emi`, `age_years`, `work` |
| `cv` | Commercial vehicle loan | `applicant_name`, `vehicle`, `condition`, `vehicle_year`, `asset_value`, `loan_amount`, `tenure_months`, `monthly_income`, `existing_emi`, `experience_years` |
| `car` | Car loan | `applicant_name`, `vehicle`, `condition`, `vehicle_year`, `asset_value`, `loan_amount`, `tenure_months`, `monthly_income`, `existing_emi`, `work` |
| `tractor` | Tractor loan | `applicant_name`, `vehicle`, `condition`, `vehicle_year`, `asset_value`, `loan_amount`, `tenure_months`, `monthly_income`, `existing_emi`, `land_acres` |
| `ce` | Construction equipment loan | `applicant_name`, `vehicle`, `condition`, `vehicle_year`, `asset_value`, `loan_amount`, `tenure_months`, `monthly_income`, `existing_emi`, `experience_years` |
| `wc` | Working capital loan | `applicant_name`, `business_kind`, `yearly_sales`, `loan_amount`, `tenure_months`, `monthly_income`, `existing_emi`, `experience_years` |
| `business` | Small business loan | `applicant_name`, `business_kind`, `yearly_sales`, `loan_amount`, `tenure_months`, `monthly_income`, `existing_emi`, `experience_years` |

**Areas for circulars:** Home Loans, all; Home Loans, up to 30 lakh; Home Loans, 30 to 75 lakh; Home Loans, above 75 lakh; Affordable Home Loans; Plot Loans; Home Improvement Loans; Home Extension Loans; Top-up Loans; Balance Transfer Loans; Loans Against Property, all; Loans Against Property, residential; Loans Against Property, commercial; Property Title and Legal Opinion; Property Valuation; RERA; Mortgage and CERSAI; Builder Projects; Closing a Loan Early; Changing EMIs; Interest Rate Changes; Customer Complaints; Yearly Reviews; Lending More; Credit Score Rechecks; Dealers; Commercial Vehicles, new and used; Commercial Vehicles, used; Commercial Vehicles, new; Cars, new and used; Cars, used; Cars, new; Tractors, new and used; Tractors, used; Tractors, new; Construction Equipment, new and used; Construction Equipment, used; Construction Equipment, new; Working Capital; Small Business Loans; e-NACH Mandates; KYC/AML; File Checks; Papers After Payout; Credit Appraisal; Collections; Calls and Visits; Settlements; Legal Notice and Possession; Operations
