# Model comparison

Command: `python benchmarks/model_comparison.py --dry-run`  
Commit: `a168e09-dirty`, Ratchet 0.1.0, Python 3.11.15  
Domain itdesk, split held_out (9 tasks), 3 attempts per task, baseline spec, total cost cap $2.00.

> **Dry run: no model was called.** Estimates come from a scripted run of the same tasks (5,682 tokens per attempt) times 3 as a safety margin, priced with Ratchet's price table (see `src/ratchet/models/pricing.py`, checked 2026-12-05). They are planning numbers, not results.

| provider | configured | model | price in/out per Mtok | estimated tokens | estimated cost | cost cap |
|---|---|---|---|---|---|---|
| anthropic | no (key/model not set) | claude-haiku-5-5 | $0.1 / $0.5 | 460,206 | $0.083 | - |
| openai | no (key/model not set) | gpt-6-luna | $0.1 / $0.5 | 460,206 | $0.083 | - |
| gemini | no (key/model not set) | gemini-3.5-flash-lite | $0.3 / $2.5 | 460,206 | $0.341 | - |
| openai_compatible | no (key/model not set) | - | unknown (counted as $0) | 460,206 | - | - |

No provider is configured, so a real comparison cannot run here. Add keys to `.env` (see `.env.example`), then:

```
uv run python benchmarks/model_comparison.py --domain itdesk --split held_out --repeats 3 --max-cost 2
```
