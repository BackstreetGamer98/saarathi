# Where the copied code came from

| In Saarathi | From | Licence |
|---|---|---|
| `engine/`, `workflow/`, `registry/`, `rl_core/`, `connectors/`, `ingestion/`, `brain/`, `config/`, `seed/`, `proxy/`, `static/`, `tests/test_scrutiny_suite.py` | SF_Decision_Command | Your own project |
| `policy_brain/classifier.py` | SF Intelligence, `core/policy_bridge.py` and `core/rag_engine.py` | Your own project |
| `sf_intelligence/`, `tests/intelligence/test_policy_bridge.py`, `tests/intelligence/test_redteam_exploits.py` | SF Intelligence, changed to run inside Saarathi. Its two web pages were replaced by Saarathi's `web/ask` and `web/expert` | Your own project |
| `saarathi/property.py` | The five Legal & Tech apps, and the onboarding KYC, document audit and file routing apps, in SF Decision Command: their rules and answers, rewritten for Saarathi's screens | Your own project |
| `saarathi/servicing.py` | The five Servicing apps in SF Decision Command: their rules and answers, rewritten for Saarathi's screens | Your own project |
| `saarathi/recovery.py` | The five Collections apps in SF Decision Command: their rules and answers, rewritten for Saarathi's screens | Your own project |
| `saarathi/projects.py` | The APF project finance app in SF Decision Command: its rules and answers, rewritten for Saarathi's screens | Your own project |
| `saarathi/dealers.py`, and three requests in `saarathi/servicing.py` | The dealer trade advance, working capital review, credit line and bureau refresh apps in SF Decision Command, rewritten for Saarathi's screens | Your own project |
| `saarathi/_detect.py` | Venus, `src/venus/redact/detect.py`; Venus is built on Freefall | MIT, see `docs/FREEFALL_LICENSE` |
| `saarathi/mixed.py`, `web/remind.js`, `web/guide.js` | Ideas from Venus (`voice/language.py`, `core/workflows.py`, `core/cursor_overlay.py`), written new for Saarathi, with a few of its everyday words | MIT, see `docs/FREEFALL_LICENSE` |
