# Saarathi: for any AI coding assistant

Read `CLAUDE.md` first: it says where everything is and the rules that must never be broken. They hold for every assistant, whatever its name. `docs/BUILD_ON_IT.md` is the guide for connecting a company's data, backend and AI model.

- Change `company/` first. Most requests (people, customers, circulars, rates, backend) need nothing else.
- Start with `python run.py`, look at what is left with `python run.py check`, and run `python run.py test` after every change. Add a test with every change.
- Never let software approve a loan, skip consent or release money without the checks in `saarathi/service.py`. No circular is never a pass.
- A payment has one `payment_id` for ever. Never make a new one for a retry.
- Text goes to an AI model only through `saarathi/redaction.py`.
- Keys belong in `.env`, never in code, a log, a page or a chat. Never commit `.env`, `data/` or the files in `company/` that git ignores.
- Real customers only after real sign-in exists. Don't make Saarathi answer on a network before that.
- Write everything on screen in plain, simple English.
