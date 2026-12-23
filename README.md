# Kural

Kural listens to a loan conversation, fills the form, checks policy as it goes, and lets people decide. This version handles **used commercial vehicle loans**, from the first conversation to the release step. It is a demo: every customer, circular, credit score and past case in it is made up.

## Start it

Double-click **Start Kural.command**, or run `./start.sh` in Terminal and open http://localhost:8600. The first start takes a few minutes. The page works only while that Terminal window is open; stop it with Control-C. To start again with no cases, stop Kural and delete everything inside `data/`.

To use the microphone, run `./start.sh --voice` once. It installs speech reading that runs on this Mac; the model (about 1.6 GB) downloads the first time you speak.

## Show it in five minutes

1. **Field officer:** choose a language, tap *Practise without a customer*, then *Play a practice conversation*.
2. The meter says the loan is outside policy. Change *Loan needed* to 13,50,000 and it passes.
3. Confirm, add the credit score, and send.
4. **Credit manager:** approve. Leave the loan at 14,00,000 instead to show that two people must sign.
5. **Field officer:** open the case and read the terms aloud.
6. **CPC head:** try *Practice papers with a mistake*. The chassis number differs by two swapped digits, and the release stays locked.
7. **Plug-in:** from the first page, open the new and old loan systems. On the old one, click a line in the panel and then its box; Kural remembers it.

## Settings

They are in `.env`. Restart after changing one.

| Setting | Choices |
|---|---|
| `KURAL_BRAIN` | `offline` (default), `claude` for the demo, `onprem` for the company's own model |
| `POLICY_MODE` | `practice` (made-up circulars) or `sf_intelligence` (your running SF Intelligence) |

An AI model only suggests values for empty fields. Names, phone and ID numbers are hidden first. It cannot spot the name of someone other than the customer, so use made-up customers with Claude.

## Rules the code enforces

- No listening before the customer agrees. If they say no, their recording is not kept.
- The recording and running transcript are encrypted. The transcript is deleted when the case is sent; one short quote per field stays.
- Kural never approves a loan. A decision outside policy needs the credit manager and the senior head.
- Money cannot be released until the terms are read, the papers match and the checklist is done, by someone who did not send or approve the loan.
- The plug-in fills boxes. It never presses Save.

## Not ready for real customers

- Sign-in has no passwords.
- The payment, loan system, credit bureau and Oracle connections are stand-ins.
- The suggested decision and similar cases come from computer-made data.
- Photos of papers can't be read yet; PDFs and text files can.
- There is no offline mode and no Windows companion for desktop software yet.
- A fluent speaker must check the Tamil, Telugu and Hindi. Compliance must check the consent wording, and how long recordings are kept.

## For Claude Code

New code is in `kural/` and `web/`; `kural/service.py` holds the loan's rules. Test with `.venv/bin/python -m pytest -q`. Do not serve `tests/engine_app.py`, and never let the pipeline commit a case.
