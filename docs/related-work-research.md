# Related work: verified notes (as of 2026-12-05)

Every entry below was checked against a primary page (arXiv abstract or HTML, GitHub repo or API, official docs, PyPI JSON) on 2026-12-05. Numbers are the authors' own claims, quoted from the current abstract version. Nothing here was re-run.

"Our framework" means crash-safe agent execution plus record/replay-sandboxed, eval-gated, human-approved harness improvement.

Verification status at a glance:

| # | Item | Status |
|---|------|--------|
| 1 | Meta-Harness | VERIFIED |
| 2 | Self-Harness | VERIFIED |
| 3 | HarnessFix | VERIFIED (the paper title differs from the system name) |
| 4 | NeoSigma auto-harness | VERIFIED |
| 5 | Agent Self-Improvement with Frozen Weights | VERIFIED |
| 6 | ClawBenchPro | VERIFIED (NeurIPS 2026 poster; no arXiv link found) |
| 7 | tau-bench / tau2 / tau3 / tau-bench 2.0 | VERIFIED |
| 8 | Temporal, DBOS, Restate, LangGraph | VERIFIED |
| 9 | OTel GenAI semconv | VERIFIED (moved to a new repo; see notes) |
| 10 | Langfuse, Phoenix, DeepEval, Ragas | VERIFIED |
| 11 | DSPy, GEPA, Reflexion, ExpeL, others | VERIFIED |
| 12 | MCP spec and Python SDK | VERIFIED |

---

## 1. Meta-Harness

- **Title:** Meta-Harness: End-to-End Optimization of Model Harnesses
- **Authors:** Yoonho Lee, Roshen Nair, Qizheng Zhang (Stanford); Kangwook Lee (KRAFTON); Omar Khattab (MIT); Chelsea Finn (Stanford). Affiliations are from the arXiv HTML.
- **Year / venue:** 2026. arXiv preprint submitted 2026-03-30; no venue is listed on the abstract page.
- **URL:** https://arxiv.org/abs/2603.28052. Code (MIT license): https://github.com/stanford-iris-lab/meta-harness
- **Summary:** Meta-Harness is an outer-loop search over harness *code*, meaning what to store, retrieve and show the model. An agentic proposer reads the source, scores and execution traces of every earlier candidate through a filesystem, instead of a compressed summary. Reported results: +7.7 points over a state-of-the-art context-management system on online text classification, using 4x fewer context tokens; +4.7 points on average on 200 IMO-level problems across five held-out models; and harnesses that beat hand-engineered baselines on TerminalBench-2.
- **Relation to our framework:** It is the closest "automated harness search" baseline, but it has no crash-safety, replay sandbox or human approval gate. Our framework adds safety and governance around the same kind of proposer loop.

## 2. Self-Harness

- **Title:** Self-Harness: Harnesses That Improve Themselves
- **Authors:** Hangfan Zhang, Shao Zhang, Kangcong Li, Chen Zhang, Yang Chen, Yiqun Zhang, Lei Bai, Shuyue Hu (Shanghai Artificial Intelligence Laboratory)
- **Year / venue:** 2026. arXiv v1 on 2026-06-08, v3 on 2026-08-20; no venue listed.
- **URL:** https://arxiv.org/abs/2606.09498. Code: https://github.com/qzzqzzb/Self-Harness
- **Summary:** The agent improves its *own* harness, with no human engineers and no stronger external agent. The loop mines model-specific failure patterns from traces, proposes minimal harness edits tied to those failures, and accepts an edit only after regression testing. Tested on Terminal-Bench-2.0, SWE-bench Verified and AppWorld with MiniMax M2.5, Qwen3.5-35B-A3B and GLM-5, the final harness improved held-in and held-out pass rates in all nine combinations, with relative gains of up to 132% (v3 abstract).
- **Relation to our framework:** It shares the "mine failures, propose, accept only if regressions pass" gate. Our framework adds human approval, deterministic replay of the evaluation environment, and durable execution of the agent itself.

## 3. HarnessFix

- **Title:** From Failed Trajectories to Reliable LLM Agents: Diagnosing and Repairing Harness Flaws. The system is called **HarnessFix**; the abstract says the paper "proposes HarnessFix".
- **Authors:** Mengzhuo Chen, Junjie Wang, Zhe Liu, Yawen Wang, Haiming Zheng, Qing Wang (Institute of Software, Chinese Academy of Sciences, and related labs)
- **Year / venue:** 2026. arXiv v1 on 2026-06-04, v2 on 2026-07-02 (cs.SE, cs.MA); no venue listed.
- **URL:** https://arxiv.org/abs/2606.06324
- **Summary:** HarnessFix compiles execution traces and harness artifacts into an intermediate representation called HTIR. It attributes each failure to specific runtime steps and harness layers, then generates scoped repair specifications and regression-validated patches using four LLM agents: abstraction, diagnosis, repair and validation. It is evaluated on SWE-Bench Verified, Terminal-Bench 2.0 Verified, GAIA and AppWorld. The **v2** abstract reports gains of 6.3% to 18.4% over the initial harnesses. The v1 text, as seen in search snippets, reported 15.2% to 50.0%, so cite v2.
- **Relation to our framework:** Its trace-to-flaw attribution and scoped patches fit our "propose change from trace" stage. It does not cover crash-safe execution or a human sign-off.

## 4. NeoSigma auto-harness

- **Title / repo:** neosigmaai/auto-harness
- **Org:** NeoSigma
- **Year / venue:** 2026, open-source repo with an MIT license; not a paper. Background write-up: neosigma.ai/blog/self-improving-agentic-systems, linked from the README.
- **URL:** https://github.com/neosigmaai/auto-harness
- **Summary:** A coding agent improves another agent's code (`agent/agent.py`) by following a loop defined in `PROGRAM.md`. It runs a benchmark, reads failure traces from the train split only, edits the prompt and tools, and records learnings in `workspace/learnings.md`. The agent keeps a living regression suite in `workspace/suite.json`. A change is gated three ways: the suite must pass a threshold (80% by default), the test-split mean must be at least the best score so far, and newly fixed tasks are promoted into the suite. Supported benchmarks are tau-bench, Terminal-Bench 2.0 and BIRD-Interact. The README reports 0.56 → 0.78 on tau-bench tasks.
- **Relation to our framework:** Its "living evals plus gated harness change" design is the nearest open-source analogue to our eval gate. It has no human approval step, no record/replay sandbox for side effects, and no durable execution.

## 5. Failure-derived lessons and transfer

- **Title:** Agent Self-Improvement with Frozen Weights: The Added Value and Limits of Failure Traces
- **Authors:** Arkid Mitra, Snehil Saluja
- **Year / venue:** 2026. arXiv v1 on 2026-11-08, v2 on 2026-11-11 ("6 pages, 1 figure, 1 table"); no venue listed.
- **URL:** https://arxiv.org/abs/2611.11342
- **Summary:** The paper asks whether harness notes written from failure traces beat a matched search that never sees the failures. It uses a frozen 9B model with a larger model writing the notes. On customer-service decisions, failure-based notes beat failure-free notes by 4.0 points, but about 60% of that gain came from the search alone. On full customer-service conversations there was no demonstrated gain. The one tool-use lesson tested on new tasks showed no demonstrated gain, and an exploratory neutral note outscored the learned lessons. A blind audit also judged 146 of 240 tool-use test items defective.
- **Relation to our framework:** This is direct evidence for keeping held-out gates and human review. Lessons mined from failures often do not transfer, so in-distribution gains should not be trusted on their own.

## 6. ClawBenchPro

- **Title:** ClawBenchPro: Benchmarking How Well Agent Harnesses Work
- **Authors:** Yufei Liu, Yirong Zeng, Yuxiang He, Yutai Hou, Yuxian Wang, Qunyao Du, WangXu, Xiao Ding, Wu Ning, Hao Cong, Dandan Tu, Qixun Zhang, Ting Liu
- **Year / venue:** NeurIPS 2026, Evaluations & Datasets Track. The track name comes from the slide PDF metadata; the session is a poster. No arXiv link appears on the NeurIPS page.
- **URL:** https://neurips.cc/virtual/2026/poster/139365. Project: https://github.com/Herrieson/nanoclaw
- **Summary:** The benchmark has 1,000 tasks across 43 domains, with domain skills, noisy and fragmented environments, and multi-session dependencies. It evaluates 14 frontier LLMs on four harnesses (OpenClaw, NanoClaw, Hermes-Agent and others). It reports ranking reversals across harnesses, a 33.3–38.6 pp reliability gap, and an ~11x token difference. The poster slides state that "State recovery is the shared bottleneck: partial progress rarely becomes complete execution." In 100 annotated failed trajectories (Fleiss' κ = 0.81), state recovery accounted for 33–42% of failures, ahead of noisy retrieval (21–25%) and orchestration (17–24%). These figures come from the slide text; the full paper was not read.
- **Relation to our framework:** This is independent evidence that state recovery, which crash-safe and durable execution addresses, is the main harness bottleneck.

## 7. tau-bench family (Sierra)

- **τ-bench:** "τ-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains". Shunyu Yao, Noah Shinn, Pedram Razavi, Karthik Narasimhan. arXiv, 2024-06-17. https://arxiv.org/abs/2406.12045
  - An LM-simulated user talks to a tool-using agent that must follow domain policy. Grading "compares the database state at the end of a conversation with the annotated goal state". The paper introduces **pass^k**, which measures reliability over k trials; retail pass^8 was below 25% for gpt-4o-class agents.
- **τ²-bench:** "τ²-Bench: Evaluating Conversational Agents in a Dual-Control Environment". Victor Barres, Honghua Dong, Soham Ray, Xujie Si, Karthik Narasimhan. arXiv, 2025-06-09. https://arxiv.org/abs/2506.07982
  - Adds a dual-control Telecom domain where both the user and the agent act with tools, plus a compositional task generator and an environment-coupled user simulator.
- **τ³-bench and later:** These ship in the same repo, https://github.com/sierra-research/tau2-bench (MIT). The README now lists **τ-bench 2.0** as current and "τ³-bench (v1.0)" as the previous release.
  - τ³ added the `banking_knowledge` domain (Sierra page "τ³-bench: Knowledge", 2026-03-18) and full-duplex voice. Related reports: τ-Knowledge arXiv 2603.04370, τ-Voice arXiv 2603.13686, task fixes arXiv 2512.07850. The repo CHANGELOG has a v1.0.1 entry dated 2026-07-15.
  - τ-bench 2.0 adds τ-i18n (six languages), an `intake` domain (τ-Entity) and `tau2 judges`. Its English scores are not directly comparable with the 1.x leaderboard.
- **Relation to our framework:** pass^k and end-state database grading are the right metrics for an eval gate on a stateful tool API, such as our payment-API model.

## 8. Durable execution

| System | Python package (PyPI, 2026-12-05) | Import | Repo |
|---|---|---|---|
| Temporal | `temporalio` 1.37.0 | `temporalio` | https://github.com/temporalio/sdk-python |
| Temporal + OpenAI Agents SDK | `temporalio-openai-agents` 2.0.0 | `temporalio.openai_agents` | (docs below) |
| DBOS Transact | `dbos` 3.7.0 | `from dbos import DBOS` | https://github.com/dbos-inc/dbos-transact-py |
| Restate | `restate-sdk` 1.5.5 | `import restate` | https://github.com/restatedev/sdk-python |
| LangGraph | `langgraph` 1.2.25; `langgraph-checkpoint` 4.3.2; `langgraph-checkpoint-sqlite` 3.1.3; `langgraph-checkpoint-postgres` 3.2.1 | `langgraph.checkpoint.*` | https://github.com/langchain-ai/langgraph |

- **Temporal:** Workflows are deterministic, and side effects run as Activities.
  - OpenAI Agents SDK integration (https://docs.temporal.io/develop/python/integrations/openai-agents): the agent loop runs in the Workflow and model calls run as Activities. Temporal's blog says it became GA on 2026-03-23.
  - Integration v1.0.0 moved out of the core SDK. Old: `temporalio[openai-agents]` / `temporalio.contrib.openai_agents`. New: `temporalio-openai-agents` / `temporalio.openai_agents`. Version 2.0.0 has breaking changes.
  - **Temporal Agent Harness:** blog post "Temporal Agent Harness: An early look at durable agent infrastructure" by Cornelia Davis, 2026-08-20 (https://temporal.io/blog/temporal-agent-harness-durable-agent-infrastructure). It is pre-preview and wraps an inner SDK (Gemini, OpenAI Agents SDK, PydanticAI). It runs each agent as a Workflow, uses "turns", and has a durable tool-approval policy that can pause for hours or days. The repo URL in the post (`temporal-community/temporal-agent-harness`) now redirects to `temporal-community/temporal-agent-kit` on GitHub.
- **DBOS:** `@DBOS.workflow()` and `@DBOS.step()` checkpoint workflow and step state to a system database: SQLite by default, Postgres recommended via `DBOS_SYSTEM_DATABASE_URL`. After a crash, a workflow resumes from its last completed step. Docs: https://docs.dbos.dev/python/programming-guide
- **Restate:** A server-side journal records every `ctx.run()` / `run_typed()` result. On a crash, completed steps are replayed from the journal, not re-executed, so LLM calls and side effects are not duplicated. Integrations include OpenAI Agents SDK (`DurableRunner`), Pydantic AI (`RestateAgent`), Google ADK and LangChain. Docs: https://docs.restate.dev/ai/patterns/durable-agents
- **LangGraph persistence:** Checkpointers save thread-scoped graph-state snapshots, keyed by `config={"configurable": {"thread_id": ...}}`. Options are `InMemorySaver`, `SqliteSaver` (for development) and `PostgresSaver` / `AsyncPostgresSaver` (for production). Docs: https://docs.langchain.com/oss/python/langgraph/persistence
- **Relation to our framework:** These are the baseline for crash-safe execution. Our framework would differ by combining journaling with record/replay *for harness evaluation* and adding an approval gate on harness changes. Restate's journal-replay and Temporal's event history are the closest mechanisms.

## 9. OpenTelemetry GenAI semantic conventions (read carefully)

- **Where they live now:** The opentelemetry.io pages under `/docs/specs/semconv/gen-ai/` now show only a notice: "GenAI semantic conventions have moved to the OpenTelemetry GenAI semantic conventions repository", and they are no longer maintained. The new home is https://github.com/open-telemetry/semantic-conventions-genai, created 2026-05. Its **first standalone release is v0.1.0 (2026-11-21)**. That release depends on core semconv v1.45.0 and lists changes since core v1.41.0, the last core release that contained GenAI.
- **Status:** Every GenAI doc page and every `gen_ai.*` attribute is **Development**, not stable. Only borrowed core attributes are Stable: `error.type`, `server.address`, `server.port`.
- **`OTEL_SEMCONV_STABILITY_OPT_IN`:**
  - In core semconv v1.41.0 and earlier, instrumentations SHOULD read this variable. The value **`gen_ai_latest_experimental`** means "emit the latest experimental GenAI conventions and not the old one (v1.36.0 or prior)". By default, instrumentations kept emitting whatever version they already emitted.
  - The new repo's v0.1.0 CHANGELOG says: "Remove the `OTEL_SEMCONV_STABILITY_OPT_IN` transition guidance for instrumentations using GenAI conventions v1.36.0 or earlier."
  - So the value is still what existing instrumentations (for example opentelemetry-python-contrib) recognise, but the spec no longer documents it.
- **Inference span (client-inference.md):**
  - Span name SHOULD be `{gen_ai.operation.name} {gen_ai.request.model}`, falling back to `{gen_ai.operation.name}`. Example: `chat gpt-4`. Span kind SHOULD be `CLIENT`.
  - Required: `gen_ai.operation.name`, `gen_ai.provider.name`.
  - Conditionally required: `error.type` (on error), `gen_ai.request.model` (if available), `gen_ai.conversation.id`, `gen_ai.output.type`, `server.port`, and others.
  - Recommended: `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.response.id`, `gen_ai.response.model`, `gen_ai.response.finish_reasons`, `gen_ai.request.temperature`, `gen_ai.request.max_tokens`, `server.address`, `gen_ai.usage.cache_read.input_tokens`, `gen_ai.usage.reasoning.output_tokens`, and others.
  - Opt-In (content capture): `gen_ai.input.messages`, `gen_ai.output.messages`, `gen_ai.system_instructions`, `gen_ai.tool.definitions`, plus `*_ref` variants for external storage.
- **Tool execution span (execute-tool.md):**
  - Span name SHOULD be `{gen_ai.operation.name} {gen_ai.tool.name}`, which renders as `execute_tool {tool}`, and `gen_ai.operation.name` SHOULD be `execute_tool`. Span kind SHOULD be `INTERNAL`.
  - Required: `gen_ai.operation.name`, `gen_ai.tool.name`.
  - Conditionally required: `gen_ai.tool.call.id`.
  - Recommended: `gen_ai.tool.description`, `gen_ai.tool.type` (`function` / `extension` / `datastore`).
  - Opt-In: `gen_ai.tool.call.arguments`, `gen_ai.tool.call.result`.
- **Agent spans:** `create_agent` and `invoke_agent` spans are named `{gen_ai.operation.name} {gen_ai.agent.name}`. Remote invocations use kind `CLIENT`; in-process invocations use `INTERNAL`. v0.1.0 merged `invoke_workflow` into `gen_ai.invoke_agent.internal`; `gen_ai.operation.name` stays `invoke_workflow` and `gen_ai.workflow.name` was replaced by `gen_ai.agent.name`.
- **Well-known `gen_ai.operation.name` values:** `chat`, `create_agent`, `embeddings`, `execute_tool`, `fetch_response`, `generate_content`, `invoke_agent`, `invoke_workflow`, `realtime_inference`, `retrieval`, `text_completion`, plus others in the registry.
- **Deprecated names (do NOT emit), per the core v1.41.0 registry:**
  - `gen_ai.system` → replaced by **`gen_ai.provider.name`**
  - `gen_ai.usage.prompt_tokens` → `gen_ai.usage.input_tokens`
  - `gen_ai.usage.completion_tokens` → `gen_ai.usage.output_tokens`
  - `gen_ai.prompt` and `gen_ai.completion`: removed with no replacement (use the message attributes or events)
  - `gen_ai.openai.request.seed` → `gen_ai.request.seed`
  - `gen_ai.openai.request.response_format` → `gen_ai.output.type`
- **Python package:** `opentelemetry-semantic-conventions` is at 0.67b1 (2026-12-04).
- **Relation to our framework:** Use `gen_ai.provider.name` (not `gen_ai.system`) and `chat {model}` / `execute_tool {tool}` span names, so recorded traces load cleanly into Langfuse or Phoenix and can drive replay. Treat all of these as Development: pin a version and expect churn.

## 10. Observability and evaluation tools

- **Langfuse** (`langfuse` 5.3.0, https://github.com/langfuse/langfuse-python). OTLP docs: https://langfuse.com/integrations/native/opentelemetry
  - Endpoint base is `/api/public/otel`; the traces-specific path is `/api/public/otel/v1/traces`. Cloud hosts are `cloud.langfuse.com` (EU), `us.`, `jp.` and `hipaa.`; self-hosted v3.22.0+ uses `http://localhost:3000/api/public/otel`.
  - Transport is OTLP over HTTP, JSON or protobuf. **gRPC is not supported.**
  - Auth: `Authorization: Basic base64(pk-lf-...:sk-lf-...)`.
  - The docs also add **`x-langfuse-ingestion-version=4`** to `OTEL_EXPORTER_OTLP_HEADERS`. Without it, directly ingested OTel data can be delayed by up to 10 minutes.
- **Arize Phoenix:** `arize-phoenix-otel` 0.17.3, imported as `from phoenix.otel import register`.
  - Environment variables: `PHOENIX_COLLECTOR_ENDPOINT`, `PHOENIX_API_KEY`, `PHOENIX_PROJECT_NAME`, `PHOENIX_CLIENT_HEADERS`, `PHOENIX_GRPC_PORT`.
  - Endpoints: HTTP `http://localhost:6006/v1/traces`; gRPC on port 4317. A URL with no path means gRPC; a URL with a path means HTTP.
  - Phoenix uses **OpenInference** conventions, not OTel GenAI semconv, as its native schema.
  - The docs page on arize.com returned 403; details above are from the PyPI README.
- **DeepEval:** `deepeval` 4.3.7, "The LLM Evaluation Framework", https://github.com/confident-ai/deepeval
- **Ragas:** `ragas` 0.4.4, "Evaluation framework for RAG and LLM applications". The repo is now https://github.com/vibrantlabsai/ragas (per PyPI metadata); docs at https://docs.ragas.io
- **Relation to our framework:** Langfuse and Phoenix are trace sinks, and DeepEval and Ragas are metric libraries. Our eval gate could call them, but none of them provides gating, replay or approval.

## 11. Prompt and harness optimisation, self-improvement, record/replay

- **DSPy:** "DSPy: Compiling Declarative Language Model Calls into Self-Improving Pipelines". Khattab, Singhvi, Maheshwari, Zhang, Santhanam, Vardhamanan, Haq, Sharma, Joshi, Moazam, Miller, Zaharia, Potts. arXiv 2023-10-05: https://arxiv.org/abs/2310.03714. Package `dspy` 3.5.0, https://github.com/stanfordnlp/dspy. The abstract page lists no venue; it is commonly cited as ICLR 2024, but that was not verified here.
  - DSPy writes LM pipelines as declarative modules and compiles them, optimising prompts and demonstrations, against a metric.
- **GEPA:** "GEPA: Reflective Prompt Evolution Can Outperform Reinforcement Learning". Agrawal, Tan, Soylu, Ziems, Khare, Opsahl-Ong, Singhvi, Shandilya, Ryan, Jiang, Potts, Sen, Dimakis, Stoica, Klein, Zaharia, Khattab. ICLR 2026 (Oral) per the arXiv comment. https://arxiv.org/abs/2507.19457. Package `gepa` 0.1.4, https://github.com/gepa-ai/gepa
  - GEPA reflects on traces in natural language and runs a Pareto-front evolutionary search. The authors report beating GRPO by ~6% on average (up to 20%) with up to 35x fewer rollouts, and beating MIPROv2 by over 10%.
- **Reflexion:** "Reflexion: Language Agents with Verbal Reinforcement Learning". Shinn, Cassano, Berman, Gopinath, Narasimhan, Yao. arXiv 2023-03-20: https://arxiv.org/abs/2303.11366. The abstract page lists no venue.
  - Agents write verbal self-reflections into episodic memory across trials instead of updating weights. Reports 91% pass@1 on HumanEval.
- **ExpeL:** "ExpeL: LLM Agents Are Experiential Learners". Zhao, Huang, Xu, Lin, Liu, Huang. AAAI-24. https://arxiv.org/abs/2308.10144
  - The agent distils natural-language insights from training-task experiences, with no weight updates, and recalls them at inference.
- **Other verified 2026 work on self-improving harnesses:**
  - "Agentic Harness Engineering: Observability-Driven Automatic Evolution of Coding-Agent Harnesses". Lin et al. arXiv 2604.25850; v5 on 2026-11-22. https://arxiv.org/abs/2604.25850
    - The loop is built on three observability layers, and each edit carries a self-declared prediction that is checked later. Terminal-Bench 2 pass@1 rose from 69.7% to 77.0%.
  - "AutoSaddler: Automatic Harness Optimization with Durable Updates from Agent Execution Traces". Park et al. NeurIPS 2026 poster. https://neurips.cc/virtual/2026/poster/151256
    - It diagnoses failure traces in mini-batches, generates structured patches and selects updates by validation. Reports +9.0 pp on GAIA2 and +10.0 pp on Terminal-Bench 2.0.
  - "Harnesses That Improve Themselves: A Unifying Framework for Self-Improving Agent Harnesses". Deep Shah, Nehal Kathrotia. arXiv 2026-11-17. https://arxiv.org/abs/2611.22299
    - Defines four editable components and a diagnose → patch → validate → deploy loop. On SWE-bench Lite, gated modular updates beat prompt reflection and full rewrites.
- **Record/replay for agents (verified):**
  - "Chronicle: Cut-Point Replay for Regression Testing of LLM Agents". Tisha Chawla, Susheem Koul. arXiv 2026-09-17. https://arxiv.org/abs/2609.20625
    - Records runs at non-deterministic boundaries. Cut-point replay serves some boundaries from the recording and runs the rest live, which turns recorded incidents into regression tests.
  - "The Log is the Agent: Event-Sourced Reactive Graphs for Auditable, Forkable Agentic Systems". Yohei Nakajima. arXiv 2026-05-21. https://arxiv.org/abs/2605.21997
    - The ActiveGraph runtime treats an append-only event log as authoritative, which enables deterministic replay and fork-and-diff. Apache-2.0.
  - Further candidates appeared only in search results and were not opened: "Deterministic Replay for AI Agent Systems" (arXiv 2607.16200, agrepl) and NovaFabric (arXiv 2610.34594).
- **Stripe idempotency keys:** canonical URL https://docs.stripe.com/api/idempotent_requests
  - Header: `Idempotency-Key`, up to 255 characters; V4 UUIDs are suggested.
  - API v1 saves the status code and body of the first request once endpoint execution begins, *including 500 errors*. Results are not saved when parameters fail validation or the request conflicts with a concurrent one.
  - Keys may be pruned after they are at least 24 hours old.
  - Reusing a key with different parameters returns an error.
  - All POST requests accept keys; sending one on GET or DELETE has no effect.
  - API v2 behaves differently: it retries failed work to completion.
- **Relation to our framework:**
  - DSPy, GEPA, Reflexion and ExpeL are the "propose improvement from feedback" lineage, with no crash-safety and no approval step.
  - Chronicle and ActiveGraph are the closest prior art for our record/replay sandbox.
  - Stripe's semantics are the contract our mock payment API should copy for exactly-once side effects under replay.

## 12. MCP

- **Spec:** https://modelcontextprotocol.io/specification/latest currently resolves to revision **2026-07-28**; it links `schema/2026-07-28/schema.ts` and pages under `/specification/2026-07-28/`.
  - This revision describes "Stateless, self-contained requests" and "Per-request capability negotiation", with servers declaring capabilities in a `server/discover` result. Tasks, Skills over MCP and MCP Apps are opt-in extensions.
  - The Python SDK marks client-to-server progress and the logging capability as deprecated as of 2026-07-28.
- **Python SDK:** `mcp` 2.3.0 (released 2026-10-02), https://github.com/modelcontextprotocol/python-sdk, docs https://py.sdk.modelcontextprotocol.io/
  - **The old names still exist in 2.3.0.** `mcp/__init__.py` exports `ClientSession`, `StdioServerParameters`, `stdio_client` (also `ClientSessionGroup`, `stdio_server`). `StdioServerParameters` has the fields `command`, `args`, `env`, `cwd`, `encoding` and `encoding_error_handler`. `stdio_client(server)` is an async context manager that yields a `(read, write)` stream tuple. `ClientSession` still has `initialize()`, `list_tools()` and `call_tool()`.
  - **The new recommended high-level API** is `from mcp import Client`. `Client(...)` accepts a URL string (Streamable HTTP), a `StdioServerParameters` (it launches the command via `stdio_client`), a `Transport`, or an in-process server. Use it as `async with Client(StdioServerParameters(command=..., args=[...])) as client:`, then `await client.list_tools()` and `await client.call_tool(name, args)`. Results expose `structured_content`.
  - `Client(mode=...)`: `"auto"` (the default) probes `server/discover` and falls back to the legacy initialize handshake; `"legacy"` forces the pre-2026 handshake; a version string such as `"2026-07-28"` pins that version.
  - A v1 line is still maintained (v1.30.0 released 2026-09-07).
- **Relation to our framework:** Tool calls over MCP are a natural record/replay boundary. Use `Client` with `StdioServerParameters` for stdio servers, and keep `mode` explicit, since the 2026-07-28 revision is stateless. Recordings may differ between legacy and modern sessions.

---

## Sources checked (date 2026-12-05)

- https://arxiv.org/abs/2603.28052 ; https://arxiv.org/html/2603.28052v1 ; https://github.com/stanford-iris-lab/meta-harness
- https://arxiv.org/abs/2606.09498 ; https://arxiv.org/html/2606.09498v1
- https://arxiv.org/abs/2606.06324 ; https://arxiv.org/html/2606.06324
- https://github.com/neosigmaai/auto-harness (README.md)
- https://arxiv.org/abs/2611.11342
- https://neurips.cc/virtual/2026/poster/139365 ; https://neurips.cc/media/neurips-2026/Slides/139365.pdf
- https://arxiv.org/abs/2406.12045 ; https://arxiv.org/abs/2506.07982 ; https://github.com/sierra-research/tau2-bench (README.md) ; https://sierra.ai/resources/research/tau-3-bench-knowledge
- https://docs.temporal.io/develop/python/integrations/openai-agents ; https://temporal.io/blog/temporal-agent-harness-durable-agent-infrastructure ; https://github.com/temporalio/sdk-python
- https://docs.dbos.dev/python/programming-guide ; https://github.com/dbos-inc/dbos-transact-py
- https://docs.restate.dev/ai/patterns/durable-agents ; https://github.com/restatedev/sdk-python
- https://docs.langchain.com/oss/python/langgraph/persistence
- https://opentelemetry.io/docs/specs/semconv/gen-ai/ (moved notice) ; https://opentelemetry.io/docs/specs/semconv/gen-ai/gen-ai-spans/ (moved notice)
- https://github.com/open-telemetry/semantic-conventions-genai: docs/gen-ai/README.md, client-inference.md, execute-tool.md, gen-ai-spans.md, gen-ai-agent-spans.md, client-invoke-agent.md, docs/registry/attributes/gen-ai.md, CHANGELOG.md, release v0.1.0
- https://github.com/open-telemetry/semantic-conventions @ v1.41.0: docs/gen-ai/README.md, docs/registry/attributes/gen-ai.md
- https://langfuse.com/integrations/native/opentelemetry
- PyPI JSON API (https://pypi.org/pypi/<name>/json) for: temporalio, temporalio-openai-agents, dbos, restate-sdk, langgraph, langgraph-checkpoint(-sqlite/-postgres), mcp, arize-phoenix-otel, deepeval, ragas, langfuse, dspy, gepa, opentelemetry-semantic-conventions
- https://arxiv.org/abs/2310.03714 ; https://arxiv.org/abs/2507.19457 ; https://arxiv.org/abs/2303.11366 ; https://arxiv.org/abs/2308.10144
- https://arxiv.org/abs/2604.25850 ; https://arxiv.org/abs/2611.22299 ; https://neurips.cc/virtual/2026/poster/151256
- https://arxiv.org/abs/2609.20625 ; https://arxiv.org/abs/2605.21997
- https://docs.stripe.com/api/idempotent_requests
- https://modelcontextprotocol.io/specification/latest ; https://github.com/modelcontextprotocol/python-sdk (README.md, src/mcp/__init__.py, client/client.py, client/session.py, client/stdio.py, client/_transport.py @ v2.3.0; releases list)
- Failed or blocked: https://arize.com/docs/phoenix/... returned 403, so the PyPI README was used instead. The pypi.org HTML pages did not render, so the JSON API was used instead.
