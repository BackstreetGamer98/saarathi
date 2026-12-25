# Saarathi

The product is called Saarathi. Never "Sundaram Saarathi": the user asked for just the one word. Code, settings (`SAARATHI_`), tables and Docker names use it too. Never bring back the older name this project had, except that old entries in the tamper-checked history keep the actor they were signed with. Use Saarathi in anything people see.

Loan assistant for Sundaram Finance, demo version. README.md explains what it does and how to show it.

## Run
- "Run Saarathi" means: start `./start.sh` in the background from this folder, wait until http://localhost:8600/api/setup answers (the first run installs packages and can take several minutes), then open http://localhost:8600.
- If port 8600 is in use, check whether Saarathi is already running before starting another.
- If it fails, read the output, fix the cause and start it again.
- Test: `.venv/bin/python -m pytest -q` (use `tests/saarathi` for Saarathi's own tests).

## Where things are
- `saarathi/loans.py` the fourteen loans, home finance first and deepest: fields, limits, papers, checklists. Add or change a loan there, then its words in `saarathi/languages.py`, areas in `policy_brain/domains.json` and circulars in `policy_brain/practice_circulars.json`.
- `saarathi/property.py` the checks on a case (identity and file for every loan, legal and technical for homes) and building stages; `saarathi/property_desk.py` who does them and what follows. `service.py` asks it what is missing before any approval or release.
- `saarathi/servicing.py` requests after the loan and their sums; `saarathi/service_desk.py` the accounts, who decides, and the customer's yes.
- `saarathi/recovery.py` the collections steps and fair-treatment rules; never move a rule from `basics` there to something that can be signed away.
- `saarathi/projects.py` builder projects and their sums; `saarathi/project_desk.py` who does what, stopping and restarting. Home loans link to a project in `property_desk.py`.
- `saarathi/dealers.py` dealers and their sums; `saarathi/dealer_desk.py` who does what. `saarathi/signoff.py` the signing steps shared by projects and dealers, and `web/items.js` their screens.
- `saarathi/documents.py` reads a customer's documents (PDF, Office, photos through Tesseract) and gives the page and line of every figure; an empty answer is better than a wrong one, so add a sample to `tests/saarathi/paper_samples.py` with every change. `saarathi/match.py` compares them with the form and the circulars: no line may quote a circular unless the sentence is really in it, and a rule that can't be shown is never a match. Its `outside` list makes `service.two_signatures` ask for the senior credit head; removing a document after sending never lifts that, and the credit manager can't remove one. `web/documents.js` is their screen. Files are never kept, and ID numbers are hidden.
- `saarathi/evidence.py` customer papers and visit notes: they fill empty boxes and point out differences, and never change a confirmed value. `saarathi/overview.py` the overview, history and what-if: it only shows things. `saarathi/custom.py` requests set up on screen: a rule with no circular is never a pass, and the senior head turns each one on.
- `saarathi/mixed.py` which language a sentence is in, and spoken notes in English; `saarathi/asking.py` answers about one record, from the record only, and it must never act; `saarathi/today.py` what needs one person and the rest of their Today page, which must never be empty; `saarathi/practice.py` made-up customers, always through the real steps, never written into the records by hand; the sidebar in other systems: `web/plugin.js` is the only code that touches that system's page (it reads, points and types when asked; it never clicks, saves or reads passwords), `web/assist.js` works out what a screen means and the next step (add labels there and a case to `tests/saarathi/assist.test.mjs`), `web/panel.js` shows it. Every page must also fit the sidebar (`.beside` in `web/saarathi.css`, 360 px and wider); only addresses in `SAARATHI_PLUGIN_SITES` may show Saarathi; `web/guide.js` the pointer: only the customer or loan this person opened (it never picks one), only this person's own steps (`data-mine`), and it never clicks; add a step there when a screen gets a new button, and `web/remind.js`.
- `saarathi/explain.py` the plain words on every record. It only describes; when a step or request is added, add its sentence there.
- `saarathi/service.py` the loan's rules; `saarathi/extract.py` understanding speech; `saarathi/english.py` names in English letters; `web/` the screens.
- `policy_brain/taxonomy.json` policy categories and their names; `policy_brain/ontology.py` connects rules to them. It explains only: no limit, decision or signature may depend on it.
- `sf_intelligence/` SF Intelligence, run in Docker by `start.sh` (port 8610); `saarathi/intelligence.py` is the only way in. Its tests: `tests/intelligence/run.sh`. The user's original one is on port 8000: never stop or change it.
- `engine/`, `workflow/`, `rl_core/`, `registry/` came from SF Decision Command. Change them only when there is no other way.

## Rules
- No circular is never a pass: keep `not_covered` in `service.py` in every loan check and decision.
- Everything on screen is in English. Tamil, Telugu and Hindi are only listened to and read aloud.
- Laptop and PC only. No phone layout. The narrow layout is only for the sidebar inside other systems.
- Look: like SF Decision Command. Navy (`--accent`) on slate, white cards with a thin border, pages as pill tabs in the top bar (the rest under More), customers in one card on the left, numbered steps, tables with a grey heading, small bordered pills for status, the guide in an amber bar. One navy button per screen. The logo is the temple chariot (ther), because Saarathi means charioteer: `web/logo.svg` on pages, `web/tab.svg` in the browser tab, the white copy in `web/plugin.js`. One colour, never in a tile. Shared parts are in `web/saarathi.css` and `web/saarathi.js`; use their colours, never a new one in a page.
- A field officer must understand every screen. Each record starts with its story: what is happening, whose turn it is, what comes next. Every row opens; if it is someone else's job, say whose and why. Never switch a row off without a reason.
- Made-up customers and circulars only.
- Never let software approve a loan, skip consent, or release money without the checks in `service.py`.
- Text goes to an AI model only through `saarathi/redaction.py`.
- Never print `.env` or ask for an API key in chat.
- Work only in this folder. Don't change SF_Decision_Command, Sf-Intelligence or Free Fall.
- Don't serve `tests/engine_app.py`; it has no sign-in.
