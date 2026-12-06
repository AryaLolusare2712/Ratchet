# Local models with Ollama

Run Ratchet against an open model on your own machine: no API key, no per-token cost, and no data leaves the computer. Ratchet talks to [Ollama](https://ollama.com) through Ollama's OpenAI-compatible endpoint, using the `openai_compatible` provider.

## 1. Install Ollama and pull a tool-capable model

Install Ollama from [ollama.com/download](https://ollama.com/download). Ratchet's agents act through tools, so the model **must support tool calling**. On the Ollama library these models carry the **tools** tag; [ollama.com/search?c=tools](https://ollama.com/search?c=tools) lists them.

```bash
ollama pull qwen3:4b        # an example of a model with the tools tag; pick one that fits your hardware
ollama list
```

Choose a size that fits in your GPU's memory if you can. A model that does not fit is split between GPU and CPU and runs much more slowly (`ollama ps` shows the split in the `PROCESSOR` column). Small models are also weaker at multi-step tool use, so expect lower task success than with large hosted models.

## 2. Give the server enough context

Ollama decides the context length on the **server**. Its OpenAI-compatible endpoint, which Ratchet uses, has no way to set the context size per request ([Ollama docs](https://docs.ollama.com/openai)). Ollama's documented default is **4096 tokens on GPUs with less than 24 GiB of VRAM** ([context length](https://docs.ollama.com/context-length)). A prompt that does not fit gets shortened, which can cut off the harness instructions.

Ratchet's largest request on the bundled suites is about 6,100 characters (system prompt, tool schemas and conversation; measured over every ShopDesk and ITDesk task with the scripted model), roughly 1,500-2,000 tokens, plus 1,024 tokens reserved for the reply. Real models write longer turns. **Use at least 8,192; 16,384 is a good start.** Ollama's own guidance for agent workloads is 64,000 or more, which needs more memory; use it if your hardware allows.

Set `OLLAMA_CONTEXT_LENGTH` for the Ollama server, then restart Ollama:

* **Windows:** quit Ollama, open *Edit environment variables for your account*, add `OLLAMA_CONTEXT_LENGTH` = `16384`, click OK, start Ollama again.
* **macOS (app):** `launchctl setenv OLLAMA_CONTEXT_LENGTH 16384`, then restart the Ollama app.
* **Linux (systemd):** `sudo systemctl edit ollama.service`, add `Environment="OLLAMA_CONTEXT_LENGTH=16384"` under `[Service]`, then `sudo systemctl daemon-reload && sudo systemctl restart ollama`.
* **Started by hand:** `OLLAMA_CONTEXT_LENGTH=16384 ollama serve`.

The Ollama app's settings also have a context-length slider. Alternatively, bake the size into a model of its own with a Modelfile (`FROM qwen3:4b` and `PARAMETER num_ctx 16384`, then `ollama create qwen3-16k -f Modelfile`) and use that model name in Ratchet.

Check it: load the model once (`ollama run qwen3:4b "hi"`), then `ollama ps` shows the size in the `CONTEXT` column.

## 3. Configure Ratchet

In `.env`:

```bash
RATCHET_PROVIDER=openai_compatible
OPENAI_COMPAT_BASE_URL=http://localhost:11434/v1
OPENAI_COMPAT_API_KEY=ollama            # Ollama ignores the key; any value or empty works
RATCHET_OPENAI_COMPAT_MODEL=qwen3:4b
```

Ollama's docs use `ollama` as the placeholder key. Ratchet recognises it as a placeholder and does not redact the word as if it were a secret. Install the OpenAI SDK extra, which this provider uses:

```bash
uv sync --extra openai
uv run ratchet doctor
```

With this provider configured, `ratchet doctor` asks the Ollama server for its version and the context length of the loaded model (`GET /api/ps`). It **warns if the context is below 8,192 tokens**, or if it cannot see the size (model not loaded and `OLLAMA_CONTEXT_LENGTH` not set in your shell), and says how to fix it.

## 4. Run

```bash
uv run ratchet run --task sd-001-simple --provider openai_compatible
uv run ratchet eval --provider openai_compatible --split held_out --repeats 3
uv run ratchet eval --provider openai_compatible -d itdesk --split held_out --repeats 3
uv run ratchet eval --provider openai_compatible --record --repeats 1
uv run ratchet improve --provider openai_compatible --proposer llm
uv run python benchmarks/improve_benchmark.py --proposer llm --provider openai_compatible --name improve_ollama
```

Crash safety needs nothing extra: the journal, effect ledger and resume work the same with any model. Try `ratchet chaos` or kill a run and `ratchet resume RUN_ID`.

## Cost and limits

* Local models have no price in Ratchet's price table, so their calls are counted as $0 and flagged, and the `--max-cost` cap never triggers. To track a notional cost, set `RATCHET_PRICE_OVERRIDES='{"qwen3:4b": [0.1, 0.4]}'` (USD per million input and output tokens).
* The improvement loop's LLM proposer currently uses the same model as the agent. A small local model is a weak proposer; the linter, replay validation, regression set and human approval still gate every change. A separate proposer model setting is on the roadmap (see the project README).
* `RATCHET_TIMEOUT_S` (default 60 s) applies per call. Raise it for slow CPU-only machines.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| The agent answers in text and never calls tools | The model has no tool support | Pick a model with the **tools** tag |
| Instructions seem ignored, or behaviour gets worse in long runs | Context too small, prompt shortened | Raise `OLLAMA_CONTEXT_LENGTH`; check with `ratchet doctor` and `ollama ps` |
| Calls time out | Model split onto CPU or too large | Smaller model, or raise `RATCHET_TIMEOUT_S` |
| `doctor`: no Ollama server answered | Ollama not running, or a different host or port | Start Ollama; check `OPENAI_COMPAT_BASE_URL` |
