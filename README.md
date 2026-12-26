# Saarathi

Saarathi listens to a loan conversation in Tamil, Telugu, Hindi or English, fills the form in English, checks policy as it goes, and lets people decide. It handles fourteen loans, with the most depth in **Sundaram Home Finance**, from the first conversation to the release step. It is a demo: every customer, circular, credit score and past case in it is made up.

## Start it

You need [Python 3.11 or newer](https://www.python.org/downloads/) and [Docker Desktop](https://www.docker.com/products/docker-desktop/), opened once. Then, in this folder:

```
python run.py
```

Type `python3` if `python` is not found. Or double-click **Start Saarathi.command** (Mac) or **Start Saarathi.bat** (Windows). It installs what it needs and opens http://localhost:8600. The first start takes several minutes.

**To use your own data, backend and AI model, read [docs/BUILD_ON_IT.md](docs/BUILD_ON_IT.md).** It is one folder to fill in and one command. Kiro and other AI assistants find their instructions in this folder by themselves.

The page works only while Saarathi is running; in Terminal, stop it with Control-C. To start again with no cases, stop Saarathi and delete everything inside `data/`. That keeps the circulars; to reset those too, run `docker volume rm $(docker volume ls -q --filter name=^saarathi-intelligence_)` after `docker rm $(docker ps -aq --filter label=com.docker.compose.project=saarathi-intelligence)`.

To use the microphone, run `python run.py --voice` once. It installs speech reading that runs on this computer; the model (about 1.6 GB) downloads the first time you speak.

## Show it in five minutes

1. **Field officer:** choose a loan and a language. *Home loan* is a good first one; the steps below use *Commercial vehicle loan*. Then tap *Practise without a customer*, then *Play a practice conversation*.
2. The meter says the loan is outside policy. Change *Loan needed* to 13,50,000 and it passes.
3. Confirm, add the credit score, and send.
4. **Credit manager:** approve. Leave the loan at 14,00,000 instead to show that two people must sign.
5. **Field officer:** open the case and read the terms aloud.
6. **CPC head:** try *Practice papers with a mistake*. The chassis number differs by two swapped digits, and the release stays locked.
7. **Policy map:** open it from the top of any screen after signing in. Choose *Loan to value* to see its rule, who approves more, and what it is worked out from. Each case also has *Why these rules apply*.
8. **Ask about policy:** also at the top. Ask *What is the highest loan to value for a used truck?*, then the same for a gold loan. No circular covers gold loans, so the second goes to the policy expert.
9. **Policy expert:** answer that question, add a circular, or see blocked attempts.
10. **Inside another system:** from the first page, open the new or the old practice loan system and click *Saarathi* at the right edge. Everything opens in one sidebar; drag its left edge to make it wider.
    - **It fills the other system for every role, not only the field officer.** Choose a customer in *Guide*. It shows two steps: record your answer in Saarathi, then enter it in the other system. An orange pointer leads through that system's own screens (menu, search, file, form) and Saarathi fills the boxes when asked: a decision for the credit manager, a title check for legal, a call for collections. It never fills a decision nobody has made yet, never clicks and never saves. *Switch* changes the person.
    - Both practice systems have screens for every department, so any of the eleven people can try it.
    - *Guide* reads the screen beside it, says what the screen is for, points at the next box or button, and explains it. Click any box, on the page or in the list, and *Fill this box* fills that one; *Fill all I know* fills the rest. It follows you from screen to screen and explains the other system's error messages.
    - **A new customer:** as Anitha, click *New customer*, take the details by talking, documents or typing, confirm them, then *Use them on the page*. Details already typed in the other system can be taken into Saarathi instead.
    - The other tabs are all of Saarathi's own pages: cases, checks, documents against policy, decisions, questions.
    - It never clicks, never saves in the other system, never sees passwords, and types only values that somebody confirmed.

    To use it on another system: add `<script src="http://localhost:8600/web/plugin.js" defer></script>` to its pages and its address to `SAARATHI_PLUGIN_SITES` in `.env`, then restart. It works on web pages only, not on desktop programs, and in a real company both systems must be under the same web domain, such as `loans.example.com` and `saarathi.example.com`, or the browser will not keep the person signed in.

## Choosing the AI model

Open **More, AI model** (or the AI model line on the first page). A new copy starts with no AI model, and everything works without one. Meera, the senior credit head, can choose:

| Choice | What it needs | Where the text goes |
|---|---|---|
| No AI model | Nothing | Nowhere |
| Google Gemini | The company's Gemini API key. The usual model is `gemini-3.8-flash` | Google. Use a paid key: Google says it uses text sent with a free key to improve its products |
| Local model | The address and name of a model in Ollama, LM Studio, vLLM or any OpenAI-compatible server | Stays inside the company. An internet address is refused |
| Claude Code on this computer | Claude Code installed and signed in | Anthropic. For trying Saarathi on your own laptop, not for a whole company |
| Claude with an API key | The company's Claude API key | Anthropic |

*Test it and use it* sends one made-up sentence and changes nothing unless the model reads it right. The choice and the key are kept in `data/ai.json` on that computer, readable only by its user. That file never goes to GitHub, and a key is never shown again.

For a local model with [Ollama](https://ollama.com): install it, run `ollama pull <a model>`, then choose *Local model* and press *Find models*. Small models may misread the test sentence; try a larger one.

The model helps with two things only: values the built-in rules missed in what a customer said, which the officer still confirms, and saying a policy answer in clearer words, with the circulars' exact words beside it. If its answer has a figure or a circular that is not in those words, the exact words are shown instead. It never decides anything.

## Settings

They are in `.env`. Restart after changing one.

| Setting | Choices |
|---|---|
| `SAARATHI_BRAIN` | The AI model before anyone chooses one on screen: `off` (default), `gemini`, `local`, `claude_code` or `claude`. `.env.example` lists the key, address and model for each |
| `SAARATHI_MONTHLY_CAP_USD` | `10`. Gemini and Claude keys stop at this much in a month, by a high guess |
| `SAARATHI_MODE` | `practice` (default) or `company`, your own data. Change it with `python run.py company` |
| `SAARATHI_BACKEND_URL`, `SAARATHI_BACKEND_KEY` | Your own backend, for customers, credit scores, payments and EMIs |
| `POLICY_MODE` | `auto` (default: the SF Intelligence inside Saarathi if Docker is running), `practice` (made-up circulars, no Docker), `built_in`, or `sf_intelligence` (a separate one) |

Names, phone and ID numbers are hidden before anything is sent to a model. It cannot spot the name of someone other than the customer, so use made-up customers with a model outside the company.

## The loans

| Group | Loans |
|---|---|
| Sundaram Home Finance | Home (buy new, buy resale or build), affordable home, plot, home improvement, home extension, top-up, balance transfer, loan against property |
| Vehicles and equipment | Commercial vehicle, car, tractor, construction equipment (each new or used) |
| Business | Working capital, small business |

Each has its own form, questions in four languages, limits, papers and release checklist, and a practice conversation. The home finance list follows the products on sundaramhome.in, read in December 2026. The limits are made up, even where they resemble published ones; Sundaram should confirm the products and give the real circulars.

Home finance goes deeper: a co-applicant's income, limits by loan size (up to 30 lakh, 30 to 75 lakh, above 75 lakh), the cost of the work, the balance and months repaid on an existing home loan, and the customer's age when the loan ends. The final check compares the title or sale agreement, approved plan, encumbrance certificate (13 years), valuation, estimate and income papers with the form. For affordable homes it points out when the family may qualify for the PMAY subsidy; that is a pointer, not a check.

- `saarathi/loans.py` defines every loan. `saarathi/languages.py` has the questions and practice conversations.
- `policy_brain/domains.json` lists the policy areas, and `policy_brain/practice_circulars.json` the made-up circulars. New and used vehicles have separate areas, and so do homes and shops, so one's limit never applies to the other.
- Besides the four main limits, Saarathi checks the customer's or vehicle's age when the loan ends, the loan amount, the loan against yearly sales, and years in business, where the circulars state them.

## Checks on every loan

These fill the gaps against Decision Command's back-office apps.

| Check | Who | When |
|---|---|---|
| Customer's identity | The field officer who met the customer | Before approval |
| File check: signatures, stamps, empty boxes, pages | CPC team | Before the money is released |
| Papers due after payout: RC, sale deed, bills and so on | CPC team | On the loan account, with a due date from the circulars |

- A customer with a high public office or in the high-risk group also needs the senior credit head. A wrong PAN, an invalid paper or a name on a sanctions list can't be signed away.
- The CPC team can send a file back. The field officer fixes it and it is checked again. If too many files come back to one officer in 30 days, a second person must sign.
- While a paper is late, the interest rate can't be lowered.
- Saarathi doesn't look up PAN, sanctions lists or the RC itself. People do, and record what they found.
- Files are marked Quick, Normal or Senior checker for the CPC team. A file above the size limit in the circulars needs a second signature.
- The processing fee and 18% GST come off the first payment. The customer hears both figures before agreeing. If no circular gives a fee, nothing is taken off and the letter says so.

## Property checks for home finance

These come from Decision Command's five Legal & Tech apps. They apply to all eight home finance loans.

| Check | Who | When |
|---|---|---|
| Property title, legal opinion, RERA | Legal officer (Divya) | Before approval |
| Valuation | Technical officer (Arjun) | Before approval |
| Mortgage and CERSAI | Legal officer | After approval, before the money. For a balance transfer, after it, because the present lender gives up the deeds only once it is paid |

- Nobody can approve the loan until the checks before approval are cleared. Rejecting doesn't have to wait.
- The limits come from circulars. If one is broken, or no circular covers it, the senior credit head must agree too. Basic rules, such as an unregistered mortgage deed, can't be signed away.
- If the property is valued below what the customer said, the loan is checked again on the lower value.
- RERA is checked for a new home, an affordable home and a plot. For the last two, the legal officer can record that it isn't needed, with a reason.
- Conditions the legal officer sets must be ticked off before release.
- Loans to build or extend a home are paid in four stages (25%, 25%, 30%, 20%). The technical officer certifies the work before each payment. The four shares are made up and are set in `saarathi/property.py`.

To try it: send a home loan, sign in as Divya and Arjun, and use *Practice details in order* or *with a problem*.

## Builder projects

This comes from Decision Command's APF project finance app. Open **Builder projects** as Rohan, the project finance officer.

1. Rohan adds the project. The legal officer clears its title, legal opinion and RERA once, with the same rules as a home loan.
2. The credit manager decides the project loan, if the builder wants one.
3. The technical officer certifies the building work and what it is worth now.
4. Rohan asks for each payment. The credit manager decides it and the CPC team releases it.

- Payments never run ahead of the certified work, and RERA must have been checked recently. Flats sold and buyers' money are checked against circulars; a broken limit also needs the senior credit head.
- Legal, technical, project, credit and senior staff can stop a project at once. That blocks payments already signed. Only the senior credit head can restart it, and not if they stopped it themself.
- For a home loan on a new flat, the legal officer can use the project's checks. They are checked again for that loan. The loan is then paid in the same four stages, as the building goes up, and stops if the project stops.

## Dealers

This comes from Decision Command's dealer trade advance app. Open **Dealers** as Rohan, who looks after builder projects and dealers.

- The credit manager decides a dealer's limit, then each advance against the stock in the yard. The CPC team pays it and records what is paid back.
- Overdue advances and uncounted stock block a new advance. The part of the limit in use, old stock, the stock's value, the credit score and the days to pay back are checked against circulars.
- A dealer can be stopped at once, even after an advance is signed. Only the senior credit head can restart it.
- Interest on advances is not worked out yet.

## Decision Command's 32 apps

All 32 are covered. `tests/saarathi/test_last_four.py` checks this against the catalog.

## Parts from Venus

| Part | How to show it |
|---|---|
| **Today** | The first page after choosing a person: what needs them, most urgent first. "Read it to me" says it aloud. One gentle reminder at a time appears later, at most two an hour, never at night or while a customer is talking |
| **Today** | The first page for everyone: their figures, their work with the most urgent first, what is with other people, and what just happened. A new Saarathi starts with 19 made-up customers at every stage; `.venv/bin/python -m saarathi.practice` adds any that are missing |
| **Documents against policy** | On every loan. Drop in PDFs, Word or Excel files, or photos (or click Practice documents). Saarathi reads the figures on this computer, works the loan out again from them, and compares every limit and every paper the circulars ask for. Each line opens to its proof: the document, page and line on the left, the circular and its exact sentence on the right. When a document breaks a circular, the credit manager and the senior credit head must both sign, even if the form is inside every limit |
| **Credit note** | On every case, for the credit manager, the senior credit head and the CPC team. A short paper to read, print and sign: what is asked for, a risk grade from A to D with its reasons, every check against the circulars, the customer, the documents, and who signed and why. It is kept as it stood when the loan was decided. The grade says how far the loan is from each limit and whether the documents prove it; the cut-offs are made up (`policy_brain/risk_grade.json`), and nothing depends on it |
| **Show me how** | At the top right. It explains in an amber bar under the page tabs, and helps with the customer or loan you open, and only that one. It never picks for you: open another and it helps with that one instead. When your part is done it says who has the case next. A pointer shows the next thing to click and why. It never clicks, and never says which decision to take. No reminders appear while it is on |
| **Ask about this** | On every case, account, project, dealer and request. Type or speak, in English, Tamil, Telugu or Hindi. Answers come from the record itself, with no AI model. It can't approve or pay |
| **Mixed languages** | A customer can switch language. After two sentences in a row in another one, the questions are read in it too. The officer can also choose |
| **Spoken visit notes** | On a case, as Anitha or Karthik. English is written down as spoken. From the other languages only figures and warning signs are kept, in English. Nothing is saved until someone reads it |

Speaking needs `./start.sh --voice` once. Telugu is the hardest for the speech model, so check what it writes.

## Decision Command's other tools

| Tool | Where |
|---|---|
| Overview: most urgent cases first, waiting times, money released this month | **Overview**, as Karthik, Meera or Suresh. The monthly target is made up |
| Reading a bank statement, salary slip or credit report (PDF, Excel, Word, CSV, JSON, text) | On the loan form, as Anitha. It fills empty boxes for checking and never changes a confirmed one. The file isn't kept. Scans and photos can't be read |
| Visit notes | On a case, as Karthik. Read on this computer, compared with the form |
| Approving a different amount or period | On a case. Checked against the same limits; outside them the senior credit head must sign the same terms |
| Sanction letter | Link on an approved case. Saarathi doesn't send messages |
| New kinds of request without code | **Requests**. Lakshmi sets one up, Meera turns it on. A rule with no circular always needs two people |
| History, how good the suggestions are, trying a different limit, state of the system | **Records** |
| Short help for presenting | On every page: what it is for, what is happening, whose turn it is, and **Words used here** |

Not copied: Decision Command's local Gemma model files, about 800 MB. Notes and speech are read by built-in rules instead.

## After the loan

These come from Decision Command's five Servicing apps. Every loan gets an account when its money has been released. Open **Loan accounts** as Kavya, the customer service officer.

| Request | Who decides |
|---|---|
| Close the loan early | Service officer. The CPC team records the payment and the return of the papers |
| Lower the EMI for a customer in difficulty | Credit manager |
| Lower the interest rate | Credit manager |
| Lend more on a business loan | Credit manager. The CPC team releases the extra money after the customer agrees to the new EMI |
| Yearly review of a working capital loan | Credit manager |
| Check the credit score again | Credit manager. The customer must have agreed to checks during the loan |
| Complaint | Service officer. The senior head must also agree to turn one down, or if it came through a regulator |
| Update the KYC | Service officer. The senior head must also agree to block an account or accept a high-risk customer |

- A broken limit, or one no circular covers, also needs the senior credit head. A longer loan must still fit the loan's own limits on period and age.
- A closing amount, a new EMI or a new rate is read to the customer in their language, and nothing changes until they agree. For an EMI change they hear how much more they will pay in all.
- If no circular gives the closing charge, Saarathi doesn't guess an amount.
- A weak yearly review or a falling credit score stops new money. It never changes the loan the customer already has.
- *Practise: let months go by* moves an account ahead, with payments made or missed. A real version would read the loan system instead.
- Home finance loans are treated as floating rate and the others as fixed. The figures are for practice: no late fees, and interest is counted in whole months.

## When EMIs are missed

These come from Decision Command's five Collections apps. Open **Loan accounts** as Vikram, the collections officer.

| Step | Who decides |
|---|---|
| Call the customer | Collections officer |
| Try the failed EMI again, or visit | Collections officer |
| Settle for less than the balance | Collections head (Nalini), then the senior credit head |
| Legal notice, or taking the property or vehicle | Collections head, then the senior credit head |

Fair treatment is built in, and nobody can sign it away:

- Calls are refused outside the hours a circular allows, or once a customer has been contacted often enough that week. If no circular gives the hours, no call can be made.
- Every call starts by asking if the customer is in difficulty. If they are, the service officer is asked to look at a lower EMI, and legal steps stop until that is decided.
- An open complaint or a promise to pay also stops a legal notice or possession, even after two people have signed.
- What is read to the customer says how they can still stop it. A settlement message says it will show on their credit record.
- Paying the dues ends a notice, and anything taken goes back.

Selling what was taken is not covered. Real collections also needs a check by Sundaram's legal team.

## SF Intelligence inside Saarathi

`sf_intelligence/` is all of SF Intelligence: circular search, questions with sources, uploads, expert review and the security checks. `./start.sh` starts and stops it with Saarathi, in Docker, with its own databases. It answers only Saarathi, using keys kept in `data/sf_intelligence.env`. Your original SF Intelligence is separate and unchanged.

- Without Docker, loans still work with the practice circulars, but the policy questions, search and expert screens are off.
- Once it has been used, Saarathi does not go back to the practice circulars by itself. If it is not running, no loan passes and every approval needs two signatures.
- If no circular sets a limit for a loan, Saarathi says which one is missing. That is never a pass.
- A new circular with a limit changes loan checks within about 20 seconds of being read. The policy expert adds circulars but can't approve loans.

Test it with `tests/intelligence/run.sh`, which uses a throwaway copy.

## Policy categories and connections

`policy_brain/taxonomy.json` holds the categories (loans, vehicles, borrowers, rule topics, papers, approvers), their other names, and the fixed connections. `policy_brain/ontology.py` connects each circular rule to them. To teach Saarathi a new word, add it to `names` and restart; a wrong edit stops the start and says what to fix. Rules it can't place are shown as *Not sorted yet*. This part only explains: it never changes a limit, a decision or who must sign.

## Rules the code enforces

- The screen is always in English. Customers may speak Tamil, Telugu or Hindi, or have it typed in English letters. Names are written in English letters, and the officer checks the spelling.
- No listening before the customer agrees. If they say no, their recording is not kept.
- The recording and running transcript are encrypted. The transcript is deleted when the case is sent; only the form values stay.
- Saarathi never approves a loan. A decision outside policy needs the credit manager and the senior head.
- Money cannot be released until the terms are read, the papers match and the checklist is done, by someone who did not send or approve the loan.
- The plug-in fills boxes. It never presses Save on the other system.
- The guide understands other systems by their labels, with rules and no AI model. A label it has never seen is shown as it is, and can be taught once by clicking its box.

## Not ready for real customers

- Sign-in has no passwords.
- The payment, loan system, credit bureau and Oracle connections are stand-ins.
- The suggested decision and similar cases come from computer-made data.
- Photos and scans of documents are read with Tesseract, which must be on the computer, and only in English. A blurred photo may give no figure. The document reader was tested on made-up papers, not on real ones. In the final check before the money goes out, only PDFs and text files can be read.
- There is no offline mode and no Windows companion for desktop software yet. The screens are made for laptops and PCs, not phones.
- A fluent speaker must check the Tamil, Telugu and Hindi that is read aloud. Compliance must check the consent wording, and how long recordings are kept.
