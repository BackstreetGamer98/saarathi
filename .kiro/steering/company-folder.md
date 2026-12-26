---
inclusion: fileMatch
fileMatchPattern: "company/**"
---
# Working in the company folder

- `connect.py`: keep the four function names, what goes in and what comes out. Raise `BackendError("a plain sentence")` for anything the person at the screen should read. Read keys with `os.environ`, never write them here. Update `READY` when a connection is ready.
- `pay_out` must be safe to call twice with the same `payment_id`: pay once, give the first reference again. Test exactly that.
- `example_backend.py` is the pattern for a real backend. Keep the four addresses when you put a database behind it.
- Any other file (PDF, Word, Excel, photo) is read by `saarathi/inbox.py` on the Set up page and saved into the CSV files after a person agreed. If a column is not recognised, add its name to `_C`, `_P` or `_R` there, with a sample in `tests/saarathi/inbox_samples.py`.
- The CSV files are read by `saarathi/company.py`. If a line is refused, fix the line, not the check.
- To try it: `python run.py check`, then `python run.py test tests/saarathi/test_company.py`.
