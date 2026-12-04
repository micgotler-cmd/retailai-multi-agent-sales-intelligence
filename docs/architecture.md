# Architecture

How the system is put together. Requirements: [project-specification.md](project-specification.md). Open choices: [decisions.md](decisions.md). Status of items on this page is given per decision ID.

## Principles

- Deterministic Python tools do all numeric work (ETL, features, training, metrics, citation checks). Agents reason, orchestrate and explain (M-09).
- Exactly two crews of three agents, plus one independent Agent 7 (D-01).
- Agents exchange file paths and small JSON documents, never raw DataFrames through the LLM.
- A failure before the forecast is validated stops the run. A failure after it (RAG, Supabase) never invalidates the forecast (spec s6).
- The app runs end to end without Supabase (D-08).

## End-to-end flow

```mermaid
flowchart TD
    RAW[Raw M5 CSVs] --> ING[Ingestion and schema check]
    ING -->|fail| FAIL[Stop: run FAILED, readable error, log]
    ING --> C1

    subgraph C1[Crew 1: Data Analyst]
        A1[1. Data Validator] --> A2[2. Data Cleaner] --> A3[3. Business Analyst]
    end

    C1 --> ART1[clean_data.csv, eda_report.html, insights.md, dataset_contract.json]
    ART1 --> G1{Gate 1: artifacts exist and contract matches clean data}
    G1 -->|fail| FAIL
    G1 --> C2

    subgraph C2[Crew 2: Data Scientist]
        S1[4. Feature Engineer] --> S2[5. Model Trainer] --> S3[6. Model Evaluator]
    end

    C2 --> ART2[features.csv, model.joblib, evaluation_report.md, model_card.md, metrics.json, test_forecast.csv, forecast.csv]
    ART2 --> G2{Gate 2: required features present, both forecasts valid, metrics on test holdout}
    G2 -->|fail| FAIL
    G2 --> PERSIST[Persist run and forecast via Repository]

    PERSIST --> A7[7. Agent 7: Business Recommendation, independent]
    A7 -->|RAG error or no evidence| ABST[recommendation_status: insufficient_evidence or unavailable]
    A7 -->|evidence found| REC[recommendation.json and citation check]
    ABST --> OUT[Repository and artifacts]
    REC --> OUT
    OUT --> UI[Streamlit]
```

Agent 7 and the optional Supabase writes are enhancements (O-01, O-02). The mandatory path is everything up to and including Gate 2 and the UI.

## Flow states

```mermaid
stateDiagram-v2
    [*] --> PENDING
    PENDING --> INGESTED: schema ok
    PENDING --> FAILED: schema invalid
    INGESTED --> ANALYST_DONE: Crew 1 complete
    ANALYST_DONE --> CONTRACT_OK: Gate 1 passed
    ANALYST_DONE --> FAILED: Gate 1 failed
    CONTRACT_OK --> SCIENTIST_DONE: Crew 2 complete
    SCIENTIST_DONE --> FORECAST_OK: Gate 2 passed
    SCIENTIST_DONE --> FAILED: Gate 2 failed
    FORECAST_OK --> COMPLETED: Agent 7 ok or skipped
    FORECAST_OK --> COMPLETED_WITH_WARNINGS: RAG or Supabase problem
    COMPLETED --> [*]
    COMPLETED_WITH_WARNINGS --> [*]
    FAILED --> [*]
```

Flow state is a typed (Pydantic) object: `run_id`, `status`, artifact paths, metrics, `errors[]`, `recommendation_status`. State names are a proposal; they can change when the Flow is implemented.

## Validation gates

| Gate | Checks | On failure | Maps to |
|---|---|---|---|
| Ingestion | The raw files pass every blocking validation check (files, columns, calendar, sales days, ids, units, prices, scope items) | Stop, readable error with the failed checks, Crew 1 not started | M-19 |
| Gate 1 | Crew 1 completed in this run (`crew1_report.json` carries this run id); the four artifacts exist and are not empty; the raw data validation passed; `dataset_contract.json` is well formed and **the contract check is run again on `clean_data.csv` (columns, types, allowed values, ranges)**, not read from Crew 1's `contract_check.json`, which must agree with it; the clean data holds exactly the approved items and store. It records a digest of every Crew 1 file | Stop, Crew 2 not started, logged | M-08, M-10 |
| Gate 2 | Crew 1 files unchanged since Gate 1 (digests); every Crew 2 file exists; `metrics.json` is this run's and in the current schema; `features.csv` follows the feature schema and its sales equal this run's clean data; `test_forecast.csv` (d_1914 to d_1941) and `forecast.csv` (d_1942 to d_1969) pass the shared forecast check (`src/ml/outputs_check.py`) and agree with `metrics.json`; the test window is the final 28 observed days; the three test-evaluation guarantees below; the test metrics recomputed from `test_forecast.csv`; both reports carry this run's id and a source label | Stop, logged, no recommendation | M-08, M-16 |
| Agent 7 output check | Schema valid; `forecast_reference` points to this run; every `source_id` exists; quotes are substrings of the source | Status set to `insufficient_evidence` or `unavailable`; forecast kept | O-01 |

**How Gate 2 verifies the test evaluation (T-16, T-22, T-23).** The gates are deterministic Python (`src/flows/gates.py`); none calls a model. Gate 2 does not infer the three guarantees from valid files. The training code (`src/ml/train.py`, `metrics.json` schema 2.1.0) records an `evidence` block from the training rows it really passed to each fit (row count, first and last training day, hyperparameters) and every scoring (model, window, role). Gate 2 checks that record and recomputes what it can from `features.csv`, `clean_data.csv` and `test_forecast.csv`:

| Guarantee | Evidence and checks |
|---|---|
| No test data was used to fit the model evaluated on the test window | Exactly one fit has the purpose `test`. It is the selected model with the selected hyperparameters, its last training day is at or before the test origin (d_1913) and before the test window, and its row count and day range equal what is recomputed from `features.csv` for that origin. Every backtest fit also ends at or before its own origin, which lies before the test window; every candidate was fitted once on each of the three backtest windows; the selection is redone from the recorded backtest scores and must give the same model and hyperparameters |
| The final test was scored once | Exactly two scorings carry the test window: the selected model and the Seasonal Naive baseline, once each; no other model has one, no backtest entry carries a test score, and no scoring mixes the test window with a backtest role. The test MAE and RMSE (overall, per demand group, per item) and the baseline's are recomputed from `test_forecast.csv` against the clean data and must equal `metrics.json` |
| The evaluation model is not the final model | The `test` fit (through d_1913) and the `refit` fits (one per variant, through d_1941, with row counts recomputed from `features.csv`) are separate records; the evaluation fit ends before the refit; the `refit` block carries no scores; `model_version` equals `<model>-d1941-<run id>` and is the one in `forecast.csv`; `test_forecast.csv` has no `model_version` |

Limits: the evidence shows what this run's pipeline recorded and that the files agree with it. It cannot show that nobody ran another pipeline outside this run. Gate 2 does not open `model.joblib` (unpickling a file is a risk and its content is not needed for these checks); it checks that the file exists and is not empty.

**Flow state rules (P-10, `src/flows/state.py`).** Status changes only through the state's methods, along the table in the diagram above; every other change raises, and a direct assignment raises too. A stage may start only from its own status (ingestion from PENDING, Crew 1 from INGESTED, Gate 1 from ANALYST_DONE, Crew 2 from CONTRACT_OK, Gate 2 from SCIENTIST_DONE), so a failed gate, which moves the run to FAILED, stops every later stage. FORECAST_OK can only move to a COMPLETED status: after Gate 2 a later problem is a warning, never a failure. A gate result records every named check and the reasons of the failed ones.

**The Flow (P-10 PR 2, `src/flows/retailai_flow.py`, implemented).** `run_flow(llm, raw_dir, scope_path, runs_dir, run_id, *, max_calls, max_tokens, secrets, ...)` runs a real CrewAI Flow: ingestion gate, Crew 1, Gate 1, Crew 2, Gate 2, finish. The steps only sequence tested parts (the gates, the two unchanged crew runners and the shared budget). After each step a router sends the run on to the next stage, or to one `stop` step once the run has failed, so a failed gate or a failed crew skips every later stage. A stage can start only from its own status (`FlowState.ensure_can_start`); starting one out of order raises. CrewAI copies the Flow's initial state, so the strict `FlowState` sits inside a small holder (`Flow[FlowHolder]`; `Flow[FlowState]` itself cannot be built because CrewAI creates the state without arguments) and is read back from `flow.state`; the LLM, the budget and the runners stay on the Flow. A Flow with no initialized `FlowState` and context does not run, and the run id is validated (it becomes a folder name) before anything is created.

- **Crew outcomes.** A Crew 1 or Crew 2 status of `failed` fails the run at that stage. A crew that raises is caught and fails the run with the reason. An interrupt (Ctrl+C) writes the final report and then re-raises; if the run was already at FORECAST_OK it still finishes, with a warning, because the validated forecast stays valid.
- **Fallbacks are warnings, not failures.** If Crew 1's insights or Crew 2's evaluation report and model card are the labeled template fallback, and all mandatory artifacts and gates pass, the run ends COMPLETED_WITH_WARNINGS, with each warning (stage and reason) kept in the state and in `flow_report.json`. A fallback never hides a failed gate.
- **Crew 1 files are never deleted by the Flow.** Gate 1 records a digest of every Crew 1 file and Gate 2 re-checks them, so a Crew 2 failure, or a Crew 2 that changed a Crew 1 file, is visible.
- **`run_manifest.json` (M-20).** Written once, with exclusive creation, and made read-only, after the run folder is created and before the first LLM call; it is never rewritten. It holds the run id, Python and library versions, the seed (the models use seed 42; ETL, features, selection and gates use no random numbers), SHA-256 fingerprints of the raw files, the scope file digest and summary, the split days and the forecast windows, the fixed model grids, the feature and metrics schema versions, the Flow's LLM caps and model name, and the Git commit with a flag for uncommitted changes (both `null` if Git is not available; that never fails a run). A run that fails at ingestion still has it, with what could be collected: a missing raw file or an unusable scope is recorded in it.
- **`flow_report.json`.** A `running` report is written first; the final one (status, failed stage, errors, warnings, the transition log, every gate with its named checks and reasons, the budget record including any refusal, the crew outcomes, which files exist) replaces it atomically at the end, also after an error or an interrupt. It is redacted like the logs.
- **`flow.log`.** One file per Flow run. A handler is attached while the run executes and removed afterwards; each line is redacted and stamped with the stage (`ingestion`, `crew1`, `gate1`, `crew2`, `gate2`, `finish`, `stop`), and the logger name in the line says which module, crew or tool wrote it. A Flow run writes `flow.log` and not `crew1.log` or `crew2.log`; the standalone crew commands keep their own logs. The Flow runs one run at a time per process.
- **Command.** `uv run python -m src.flows.retailai_flow` builds the LLM from the local `.env`, takes the Flow caps from `LLM_MAX_CALLS_PER_RUN` and `LLM_MAX_TOKENS_PER_RUN`, and exits 0 for COMPLETED or COMPLETED_WITH_WARNINGS and 1 for FAILED. It calls the OpenAI API, so each real run needs the developers' approval. Agent 7 and the optional Supabase writes are not part of this Flow yet (`recommendation_status` is `not_run`).

**Flow-level LLM budget (`src/flows/budget.py`).** One pair of caps for the whole run; each crew gets what is left when it starts, and its own `LLMBudget` enforces it. If less than a crew needs at minimum is left (starting values from the real runs: Crew 1 8 calls and 50,000 tokens, Crew 2 7 calls and 20,000 tokens), the crew is not started and the refusal with its reason is recorded in the budget record of the Flow report. A stage can end slightly over its share, because the token cap is checked before each call; the remaining budget never goes below zero.

Details of the contract and features: [data-and-ml.md](data-and-ml.md). Agent handoff details: [agents-and-tasks.md](agents-and-tasks.md).

## Components

```mermaid
flowchart LR
    UI[Streamlit app] --> FLOW[CrewAI Flow]
    UI --> REPO
    FLOW --> CREWS[Crews 1 and 2, Agent 7]
    CREWS --> TOOLS[Deterministic tools: data, ml, rag]
    FLOW --> REPO[Repository interface]
    REPO --> LOCAL[LocalRepository]
    REPO -.optional.-> SUPA[SupabaseRepository]
    TOOLS --> FILES[(artifacts/ run folders)]
    TOOLS --> KB[(knowledge/ synthetic policies, local vector index)]
```

Crews and ML code never call Supabase directly; only the Repository does (spec s10A, D-08).

## Repository layout (Approved, D-21)

```
retailai-multi-agent-sales-intelligence/
  README.md, CLAUDE.md, .gitignore, .env.example
  docs/                      project documentation (this folder), incl. progress.md
  src/
    agents/                  Agent 7 (Business Recommendation) and shared agent definitions
    crews/                   Crew 1 (analyst) and Crew 2 (scientist) agents and tasks
    flows/                   Flow state, gates, orchestration
    data/                    ingestion, wide-to-long ETL, validation, contract
    ml/                      features, models, evaluation, forecast
    rag/                     ingestion, retriever, citation checks
    repositories/            Repository interface, local, supabase
    tools/                   thin typed CrewAI tool wrappers around src/data and src/ml (T-20)
    utils/                   config, logging, shared helpers
  app/                       Streamlit app
  tests/                     unit/, integration/, e2e/
  knowledge/                 synthetic policy documents (Markdown)
  artifacts/                 run outputs (contents git-ignored)
  config/                    non-secret configuration files
```

Local-only, git-ignored: `.env`, `.venv/`, a root `data/` folder for downloaded M5 files, vector indexes, logs. CrewAI tool wrappers live in `src/tools/` (T-20, approved 2026-11-23); where Supabase SQL migrations live is still open. Code is imported as `src.<package>` from the repository root (pytest `pythonpath = ["."]`).

| Directory | Responsibility |
|---|---|
| `src/data/` | Load M5 files, reshape to long form, validate, write the contract |
| `src/ml/` | Features, Seasonal Naive, Ridge, Random Forest, MAE/RMSE, forecasts |
| `src/crews/`, `src/agents/` | Agent, task and crew definitions only; no business logic |
| `src/tools/` | Thin typed CrewAI tools: call the tested logic, take file paths, return short JSON summaries (no data rows to the LLM, T-04) |
| `src/flows/` | State model, gates, orchestration, logging of transitions |
| `src/rag/` | Document ingestion, retrieval, citation verification |
| `src/repositories/` | Storage interface and its two implementations; `run_artifacts.py` is the read-only reader of `artifacts/runs/<run_id>/` used by the Streamlit pages (lists runs, loads reports and texts, reports missing files, checks `metrics.json` and the two forecast files of Crew 2 before a page uses them, says whether a run's forecast passed validation (a failed run's forecast is not shown), never opens the row-level `clean_data.csv`, `features.csv` or the binary `model.joblib`; it knows the Crew 2 file names). `run_series.py` is the one narrow exception (D-27): daily sums of `units_sold` over chosen products for the actual-versus-predicted picture, for one run's own file, never rows, never imported by agents, tools, crews, the Flow or ML code |
| `src/utils/`, `config/` | Config loading, logging setup, non-secret settings |
| `app/` | Streamlit pages; reads artifacts and the Repository. `app/ui.py` holds the shared presentation components (page header with the run's validation badge from `RunArtifacts.review()`, KPI tile, provenance labels, empty states); components read no files and compute nothing |
| `tests/` | Unit, integration, end-to-end |

## Streamlit screens (M-13, M-23, O-06)

| Screen | Purpose | Reads from |
|---|---|---|
| Overview (was Home) | What the system does, the run at a glance, links, data scope (redesign E-1) | Crew and Flow reports |
| Pipeline & architecture | Pipeline diagram, Flow result and gates, crews and LLM usage, files, run commands (redesign E-1; D-29: no run button) | Flow state, crew reports |
| Data Quality | Quality report, cleaning log, contract | Crew 1 artifacts |
| Exploratory Data Analysis | Show `eda_report.html` | Crew 1 artifacts |
| Business Insights | `insights.md`, trends by department/category | Crew 1 artifacts |
| Sales Forecasting | Pick an item, history plus the 28-day future forecast | `forecast.csv` |
| Model Evaluation | MAE/RMSE per model and per item, model comparison | Evaluation outputs |
| Business Recommendations (optional) | Recommendation, evidence, limits, abstention status | `recommendation.json` |
| Run History and Logs | Run status, errors, artifact links | Repository, logs |

The spec lists five core screens; EDA, Model Evaluation and Recommendations are split out here for clarity (Proposed). Pages only read results; no page starts a run (D-29). Navigation sections (redesign E-1): Business (Overview, Business Insights, Forecast), Analysis & trust (Model Evaluation, Data Quality, EDA report), Operations (Pipeline & architecture; Run History later). Streamlit is approved (D-12); until the Flow exists, Home shows the run command instead of a run button.

## LLM provider and cost controls (T-01)

Claude Code is used only to develop the project. At runtime all seven agents call the **OpenAI API**. The provider, models and limits are read from environment variables (see `.env.example`); no key, model name or limit is hard-coded.

| Setting | Value | Status |
|---|---|---|
| Default model (`OPENAI_MODEL`) | `gpt-4.1-mini`: low cost, reliable tool calling and structured outputs, no hidden reasoning tokens, so cost and latency are predictable | Verified (T-01) |
| Fallback (`OPENAI_FALLBACK_MODEL`) | `gpt-4o-mini`: use if the default has compatibility or quality problems | Proposed |
| Escalation | `gpt-4.1` only for a specific agent whose output quality is not acceptable | Proposed |
| Not chosen by default | GPT-5 family (`gpt-5-mini`, `gpt-5-nano`): reasoning models, more tokens and variable cost | Proposed |

**Verification status:** verified 2026-11-23. First real run 2026-11-23 (approved): model check passed (`gpt-4.1-mini`, 15 tokens); Crew 1 run `20261123-175149-8df956` completed in 2.5 minutes with 12 LLM calls and 89,793 provider-reported tokens (about 45% of the 200,000 cap); Agent 3 uses most tokens because the 78 EDA facts are resent with each of its calls. Caps kept at 100 calls and 200,000 tokens per run. A monthly spend limit is set on the OpenAI project (amount kept by the developers).

**Cost controls**

| Control | Rule |
|---|---|
| Deterministic first | ETL, features, training, metrics, citation checks and validation are plain Python; agents only choose tools and write explanations |
| Temperature | 0 for all agents (`LLM_TEMPERATURE`) |
| Retries | At most 2 retries with backoff (`LLM_MAX_RETRIES`); a failed call is logged, never looped |
| Agent limits | Small maximum iterations per agent; a request timeout (`LLM_TIMEOUT_SECONDS`) and an output token limit (`LLM_MAX_OUTPUT_TOKENS`) |
| Per-run caps | A call cap and a token cap per Flow run (`LLM_MAX_CALLS_PER_RUN`, `LLM_MAX_TOKENS_PER_RUN`); hitting a cap stops the LLM stage with a clear error (before Gate 2 the run fails; after it, the run completes with warnings). Starting values are guesses and are tuned after the first real run. **Implemented** in `src/utils/llm_budget.py` with CrewAI's `before_llm_call` hook: once a cap is reached the next call is blocked before it reaches OpenAI, and the run fails with the reason in its report. Tokens are the provider-reported counts; the check runs before each call, so the last call can pass the token cap by at most one call. Every LLM call during a run counts (fail safe) |
| Token monitoring | Token usage per agent and per run is logged and stored in the run manifest. The numbers come from the budget hook (`llm_budget` in `crew1_report.json`); CrewAI's crew-level token_usage is not used, because with one LLM shared by the agents it adds the same usage once per agent (3x in the first run). CrewAI also sends preflight requests to OpenAI's input-token count endpoint before some calls (19 in the first run); they carry the same prompts and are not counted as LLM calls |
| Spend limit | A monthly budget limit and alert on the OpenAI project; each developer uses their own API key. Amount: pending (T-01) |
| Tests | Automated tests mock the LLM, so they cost nothing and are repeatable; real-LLM runs happen only at phase gates and for the demo |
| Telemetry | CrewAI telemetry and tracing are always turned off in code (`CREWAI_DISABLE_TELEMETRY`, `OTEL_SDK_DISABLED`, `CREWAI_TRACING_ENABLED=false`); only OpenAI calls leave the machine. Crew tests use a scripted fake LLM and fail on any non-local network connection |
| Secrets | Keys live only in a local `.env`; they are never printed, logged or committed. Settings hold the key in a `Secret` that never shows its value. CrewAI `LLM` objects include the API key in their repr, so LLM objects must never be printed or logged; as a safety net, every log line is redacted (`sk-...` patterns and known secret values) by `src/utils/logging_setup.py` |

**Two separate costs:** the Claude Code subscription pays for development help (writing code and docs). The OpenAI API is pay-per-token and is billed to the OpenAI account; only running the pipeline's agents (and optional embeddings for RAG, T-21) uses it. They are billed independently.

## Configuration, logging, reproducibility

- Configuration comes from environment variables and a small config module (`src/utils/`, `config/` for non-secret settings; the store id is a setting, T-02); `.env` is never committed, `.env.example` lists the keys (M-21). Backend choice: `REPOSITORY_BACKEND=local|supabase` (default `local`).
- One `run_id` per Flow run; each run writes to its own artifact folder with a log file and a run manifest (seeds, library versions, split boundaries, dataset version) (M-09, M-20). A run folder that already holds files is refused, so a retry is a new run with a new id and an earlier run is never touched.
- Run folder: `artifacts/runs/<run_id>/` (approved 2026-11-23); Crew 1 and later the Flow write every artifact of a run there (git-ignored).
- Implementation: `src/utils/config.py` (`load_settings`, `load_llm_settings`; only `REPOSITORY_BACKEND=local` and `LOG_LEVEL=INFO` have defaults, the OpenAI key, model and every limit must be set), `src/utils/llm.py` (`build_llm`, the only place an LLM is created), `src/utils/logging_setup.py` (redacting log setup used by every command-line entry point).
- Logging redacts secrets; every state transition and gate result is logged.
