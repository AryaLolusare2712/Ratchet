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
| 8 | Benchmarks | done (scripted model; real-model runs not executed, no keys) | 7f2d7de, 89727c0, 2abe9c1 |
| 9 | Docs and project files | in progress | |
| 10 | Verification | pending | |

## Log

* Research verified against primary sources; model defaults are each vendor's cheapest current model; prices recorded with their source pages.
* Bugs found by the test suite and fixed (df6b99c): unredacted task input in the journal; OTel bridge lost parent links; CSV `RATCHET_REDACT_FIELDS` crashed settings loading; generic `HOME`/`MODEL`/`PROVIDER` env vars leaked into settings; `improve` recorded before validating arguments; a coverage exclusion regex excluded everything; backspace characters in a linter regex.
* Docs milestone: wrong CLI flag in two error hints fixed (`--force` → `--override-linter`); LLM proposer prompt now passes through the workspace redactor (test added).
