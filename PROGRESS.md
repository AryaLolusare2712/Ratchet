# Progress

Status of each milestone in [PLAN.md](PLAN.md). Dates are 2026-12-05 unless noted.

| # | Milestone | Status | Commit(s) |
|---|---|---|---|
| 1 | Research | done | `docs/related-work-research.md`, `docs/research-notes.md` |
| 2 | Core runtime + ShopDesk | done | 4e92005 |
| 3 | Chaos | done | 1e0b2c6 |
| 4 | ITDesk + workspace | done | 7bb2334 |
| 5 | MCP + reports | done | 98bc600 |
| 6 | CLI + API | done | 7c674b5 |
| 7 | Tests | done | df6b99c, e072ecd |
| 8 | Benchmarks | done (scripted model by design; real-model runs are next on the roadmap) | 7f2d7de, 89727c0, 2abe9c1 |
| 9 | Docs and project files | done | 2f61d32, 2abe9c1, 19b9b17, a168e09 |
| 10 | Verification | done (independent review; findings fixed) | see log |

## Log

* Research verified against primary sources; model defaults are each vendor's cheapest current model; prices recorded with their source pages.
* Bugs found by the test suite and fixed (df6b99c): unredacted task input in the journal; OTel bridge lost parent links; CSV `RATCHET_REDACT_FIELDS` crashed settings loading; generic `HOME`/`MODEL`/`PROVIDER` env vars leaked into settings; `improve` recorded before validating arguments; a coverage exclusion regex excluded everything; backspace characters in a linter regex.
* Docs milestone: wrong CLI flag in two error hints fixed (`--force` → `--override-linter`); LLM proposer prompt now passes through the workspace redactor (test added).
* Independent review findings fixed, each with a regression test (`tests/unit/test_review_fixes.py`): an irreversible effect marked "did not happen" by a human could run again on every later resume if the re-execution crashed (now re-marked pending, so a second crash escalates); a second process resuming the same run could execute the same tool call (intent write now reports whether it inserted; if not, the call is reconciled instead of run); policy `max_value`/`approval_above` failed open on non-numeric arguments (now deny / require approval); untrusted text could close the proposer's `<untrusted_trace>` wrapper (angle brackets neutralised; cluster labels wrapped too); the proposer crashed on unexpected JSON shapes; run status reason/final text and CLI tables were not redacted; OTLP header values were not treated as secrets; the escalation tool was not marked sandboxed; a linter override without a reason was accepted; dry-run results were labelled as a real-model run.
* Release v0.1.0 (2026-12-06): README results rewritten from the results files; Ollama guide (`docs/guides/local-models-ollama.md`); `ratchet doctor` reads the Ollama server's context length (`/api/ps`) and warns below 8,192 tokens (threshold from the measured largest prompt, about 6,100 characters); the placeholder key `ollama` is no longer treated as a secret (it would have redacted every mention of Ollama); roadmap added.
