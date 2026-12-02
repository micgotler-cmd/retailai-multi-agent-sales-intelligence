# Agents and Tasks

Who does what, and what passes between them. Flow and gates: [architecture.md](architecture.md). Requirements: M-01 to M-06 in [project-specification.md](project-specification.md).

Rule for every agent: **tools do the computation; the agent decides which tool to call, interprets results and writes the explanation.** Tools are plain tested Python functions (see [architecture.md](architecture.md); location of tool wrappers is TBD, T-20).

## Agent overview

| # | Agent | Crew | Inputs | Outputs | Tools (deterministic) |
|---|---|---|---|---|---|
| 1 | Data Validator | Crew 1 | Raw M5 CSVs | `quality_report.json` | Schema, null, duplicate, date-gap, range checks |
| 2 | Data Cleaner | Crew 1 | Raw CSVs + quality report | `clean_data.csv`, cleaning log | Wide-to-long ETL, calendar/price joins, filtering to the item subset |
| 3 | Business Analyst | Crew 1 | `clean_data.csv` | `eda_report.html`, `insights.md`, `dataset_contract.json` | Matplotlib/Seaborn charts, summary statistics, contract writer |
| 4 | Feature Engineer | Crew 2 | `clean_data.csv` + contract | `features.csv` | Calendar, lag, rolling features with leakage checks |
| 5 | Model Trainer | Crew 2 | `features.csv` | `model.joblib` (both variants) | Chronological split, fit Ridge and Random Forest, seeds |
| 6 | Model Evaluator | Crew 2 | Models + test data | `evaluation_report.md`, `model_card.md`, forecast table | Seasonal Naive, MAE/RMSE overall and per item |
| 7 | Business Recommendation Agent | Independent | `insights.md`, validated forecast summary, retrieved policy excerpts | `recommendation.json` | Retriever, citation verifier |

Agents 1-6 are mandatory (M-01). Agent 7 is an optional, time-boxed enhancement (O-01, D-16).

## Crew 1: Data Analyst (M-02, M-03)

| Task | Owner agent | Done when |
|---|---|---|
| Validate raw files | Data Validator | `quality_report.json` lists schema, missing-value, duplicate and anomaly findings; blocking issues are flagged |
| Clean and document | Data Cleaner | `clean_data.csv` saved; every cleaning action recorded; missing prices examined, not silently imputed (T-13) |
| EDA and insights | Business Analyst | `eda_report.html` with charts; `insights.md` with findings; sales by store/department/time |
| Dataset contract | Business Analyst | `dataset_contract.json` holds types, keys, ranges, allowed values, missing-value policy, assumptions, constraints, schema version, source (M-24, T-12) |

Crew 1 ends at Gate 1 (contract matches clean data). Crew 2 must not start if it fails.

**Implementation (P-04):** agents in `src/agents/data_analyst_agents.py`, tasks and crew in `src/crews/data_analyst_crew.py`, tools in `src/tools/data_tools.py` (T-20). Each agent has only its own tools: Data Validator `validate_raw_data`; Data Cleaner `build_clean_data`; Business Analyst `run_eda`, `write_dataset_contract`, `save_insights`. Tools are bound to one run folder `artifacts/runs/<run_id>/`, so agents never choose file paths, and they return JSON summaries only (no data rows to the LLM, T-04). A tool refuses to run when its prerequisite is missing or failed (for example cleaning after a failed validation). `save_insights` accepts the insights only if they pass `src/data/insights_check.py`: a citation, either right after a number (`2.31 [F39]`) or grouped at the end of a clause (`[F09, F11]`), covers the numbers written since the previous citation in the same paragraph or list item; each number must equal the exact display value (sign and % included) of a different cited fact; a group may not contain two facts with the same unit, so values cannot be swapped; a unit word after a number and a cited weekday, month, item or date must match the fact; a citation after a word, with no number, is a reference. The text must say the SNAP, event and price findings are not causal (negated wording such as 'should not be interpreted as causal' is accepted) and must not claim that they cause, drive or lead to sales. A negative value followed by 'lower', 'less', 'below' or similar is rejected as a double negative ('-14.7% lower' reads as higher); write 'a difference of -14.7%'. `save_insights` allows 3 attempts, returns at most 10 problems per attempt and records every attempt in `insights_attempts.json`. Otherwise the runner uses the deterministic template insights, labeled as fallback at the top of `insights.md` (`<!-- insights_source: template -->` and a note with the reason), and records the reason. After the crew, the runner checks the outputs itself and writes `crew1_report.json` (status, problems, insights source, fallback reason, insights attempts, LLM calls and tokens). Agents run without delegation and with capped iterations (4, Business Analyst 7). The per-run call and token caps (`LLM_MAX_CALLS_PER_RUN`, `LLM_MAX_TOKENS_PER_RUN`) are required arguments of the runner and are enforced for every LLM call; calls and tokens used are saved in `crew1_report.json` (`llm_budget`).

## Crew 2: Data Scientist (M-04, M-05, M-06)

| Task | Owner agent | Done when |
|---|---|---|
| Validate inputs, build features | Feature Engineer | Contract re-checked against `clean_data.csv`; `features.csv` saved; every required feature exists; no feature uses data that is unavailable at forecast time |
| Train two variants | Model Trainer | Both variants fit on training data only; `model.joblib` saved; seeds recorded |
| Evaluate and document | Model Evaluator | Seasonal Naive, Ridge, Random Forest compared by MAE and RMSE (overall, per item and per demand group) on the rolling-origin backtest and, once, on the 28-day test holdout; `evaluation_report.md` and `model_card.md` saved (purpose, training data summary, metrics, limitations, ethical considerations) |

Crew 2 ends at Gate 2 (forecast valid). Method details: [data-and-ml.md](data-and-ml.md).

**Implementation (P-09, tools first):** tools in `src/tools/ml_tools.py`, bound to one run folder like the Crew 1 tools. Feature Engineer: `build_features` (refuses unless Gate 1 passed, re-checks `clean_data.csv` against the contract, builds and validates `features.csv`). Model Trainer: `train_models` (no arguments; the grids, the selection rule and the seed are fixed in code, so the LLM cannot choose or override the model; it returns the tuning summary without test scores). Model Evaluator: `get_evaluation_facts` (numbered facts from this run's `metrics.json`, each labeled with model, metric, period and demand group) and `save_evaluation_narrative` (a short summary and an interpretation). Python renders everything numeric and technical in `evaluation_report.md` and `model_card.md` (`src/ml/reports.py`); the agent writes only the two narrative texts. Backtest results, final test results and the refitted forecasting model are separate sections. The narrative must pass the shared citation checker (`src/data/insights_check.py`, evaluation profile in `src/ml/evaluation_text.py`): numbers only as a fact's exact display value with its id, after naming that fact's own model, metric, period and demand group in the same sentence; dates and day ids need a citation; no causal or explanatory claims; every comparison cites a fact; no claim that another model was selected; no significance, guarantee or future-performance claims. Three attempts at most, recorded in `evaluation_attempts.json`; otherwise the runner (PR 2) writes both files with a deterministic template narrative, labeled `<!-- report_source: template -->`. Every tool deletes its own outputs and everything downstream first, runs only with its inputs present, removes its outputs when it fails and refuses a `metrics.json` that carries another run's id, so stale files are never shown as current. No tool returns data rows (T-04). The citation check does not guarantee that every conclusion is semantically correct: a wrong sentence around a correctly cited number is still possible, so human review of both documents remains necessary (the documents say so themselves). The strict rules are kept for now and are evaluated in the approved real run (false rejections, retries, tokens). Tool refusals and failures are logged with their reason; the runner (PR 2) must record every failure reason, including a failed contract re-check, in `crew2_report.json` and the run log. **Crew and runner (P-09 PR 2):** `src/agents/data_scientist_agents.py` defines the three agents (Agent 4 Feature Engineer, Agent 5 Model Trainer, Agent 6 Model Evaluator), each with only its own tools, no delegation and a capped number of steps. `src/crews/data_scientist_crew.py` builds the crew (three sequential tasks) and the runner `run_data_scientist_crew(llm, raw_dir, scope_path, runs_dir, run_id, *, max_calls, max_tokens, secrets)`. The runner **extends the run folder of a finished Crew 1 run**: it writes and deletes only Crew 2's own files (a rerun replaces those and nothing else), and `crew2_report.json` records `crew1_artifacts_unchanged` from SHA-256 digests of every Crew 1 file taken before and after the crew (a change makes the run fail). It checks Gate 1 evidence first (clean data, contract and a passing `contract_check.json`); without it no LLM call is made and the reason is recorded. After the crew it verifies the outputs itself: `features.csv` against the schema, `metrics.json` (this run, current schema), both forecast files with the shared check `src/ml/outputs_check.py` (exact columns, no actual-sales column, every scoped item and every day of the window once, dates inside the window, one run, store, model and `model_version`, finite non-negative predictions; Gate 2 will call the same function), and that the forecast agrees with `metrics.json`. An invalid forecast file is deleted and the run fails. If Agent 6's narrative is missing or rejected, the template narrative is written and labeled, and the reason is recorded; the model is never chosen by an agent. `crew2_report.json` holds `status`, `problems`, `narrative_source`, `fallback_reason`, `narrative_attempts`, `selected_model`, `model_version`, `precondition`, `artifacts`, `crew1_artifacts_unchanged`, `llm_budget`, `tool_failures` and `agent_summaries`. Tool failure reasons are collected by a handler attached to one dedicated logger (`src/utils/run_failures.py`): only records carrying this run's id are kept, each is appended to `crew2_failures.jsonl` as it happens (so it survives a crash or a budget stop), redacted and capped, and the handler is removed at the end of the run. A report with status `running` is written at the start, and a final report is written even when the run is interrupted. Command (calls the OpenAI API, needs both developers' approval): `uv run python -m src.crews.data_scientist_crew --run-id <Crew 1 run id>`.

#### First real run of Crew 2 (2026-12-01)

Approved by both developers. Run folder `artifacts/runs/20261201-094833-5d2878` (deterministic Crew 1 tools only, no Crew 1 agent run), caps 25 calls and 120,000 tokens set for this command only. The LLM saw tool summaries and the numbered evaluation facts only, never data rows (T-04).

| Item | Result |
|---|---|
| Status | `completed`, no problems, no tool failures |
| LLM use | 9 calls (cap 25), 17,262 tokens (cap 120,000), no budget stop |
| Gate 1 and Crew 1 files | Gate 1 evidence passed before the crew started; Crew 1 files unchanged (digests) |
| Files | all 8 Crew 2 files present: `features.csv`, `contract_recheck.json`, `model.joblib`, `metrics.json`, `test_forecast.csv`, `forecast.csv`, `evaluation_report.md`, `model_card.md` |
| Forecast checks | `test_forecast.csv` and `forecast.csv` passed the shared check and agree with `metrics.json` |
| Model | Ridge (alpha 100), selected by Python; `model_version` `ridge-d1941-20261201-094833-5d2878`; test MAE 1.3496 against 1.6536 for Seasonal Naive (same as the deterministic run) |
| Narrative | Agent 6's own text, saved on attempt 3 of 3; `narrative_source` is `agent`; **no template fallback** |

Narrative attempts (`evaluation_attempts.json`):

1. Rejected, 12 problems: facts with the same unit were cited in one group (the values could be swapped), and the model named before several values was not the fact's own (the period or the model was missing in the same sentence).
2. Rejected, 1 problem: a bullet ranked models ("consistently outperforms ...") without citing the values it rests on.
3. Accepted.

All rejections were judged genuine format violations, not false rejections. Three of three attempts were used, so there was no margin: a slightly worse draft would have fallen back to the template, which is the designed behavior.

**Limitations found in human review** (the checker passed both): (1) the interpretation says the results "provide a reliable basis for using the Ridge model for future demand forecasting", which is a claim about future reliability that a backtest and one test window do not prove; (2) it calls the improvement "meaningful" although no significance test or business threshold supports the word. The checker proves that every number is a cited, correctly labeled fact; it does not prove that every sentence is a sound conclusion, so **human review of `evaluation_report.md` and `model_card.md` remains necessary** (the documents say so in their Limitations section).

**Decision (both developers, 2026-12-01):** no further keyword restrictions in the checker (they risk false rejections), the retry limit stays at 3, and the checker is not changed. Instead Agent 6's task instructions now carry explicit wording rules (approved by both developers, built in the same PR, tested for presence): report observed results only; never state or imply guaranteed or expected future reliability; keep observed test performance apart from the unscored future forecast; describe differences objectively with cited numbers and do not call them significant, meaningful, substantial, reliable or robust; do not recommend relying on the model; with examples of acceptable and unacceptable wording. These are instructions to the agent, not checker rules. Any further real run, for example to see whether the wording takes effect and how many attempts it needs, needs a new approval from both developers.

#### First real Flow run (2026-12-01)

The first real run of the whole Flow (`uv run python -m src.flows.retailai_flow`), approved by both developers beforehand: run `20261201-134501-fbe260`, model `gpt-4.1-mini`, Flow caps 40 calls and 150,000 tokens set on the command line, code at commit `dca7929` with no uncommitted changes. A network-audit wrapper (a Python audit hook, kept as `docs/evidence/net_audit.py.txt`) recorded hostnames and ports only. The record with the numbers below, and the digests of the run's files, is [docs/evidence/real-flow-run-20261201-134501-fbe260.json](evidence/real-flow-run-20261201-134501-fbe260.json); the run folder itself is local and git-ignored.

| Item | Result |
|---|---|
| Status | **COMPLETED_WITH_WARNINGS**, no errors, final report written; one warning: Crew 1's template insights replaced Agent 3's |
| Time | 162 s: ingestion 3 s, Crew 1 and Gate 1 90 s, Crew 2 and Gate 2 69 s |
| Gates | ingestion 11, Gate 1 7 and Gate 2 14 named checks, all passed |
| LLM use | 17 calls (cap 40) and 57,824 tokens (cap 150,000): Crew 1 9 calls and 44,483 tokens, Crew 2 8 calls and 13,341 tokens; Crew 2 received the remaining 31 calls and 105,517 tokens; no budget refusal; cost about 3 to 4 US cents at list rates |
| Crew 1 files | unchanged during Crew 2 (digests) |
| Deterministic reproducibility | `clean_data.csv`, `features.csv`, `cleaning_log.json`, `quality_report.json` and `dataset_contract.json` byte-identical to the earlier real run; every number in `metrics.json` (leaving out the run id, the schema version and the new evidence block) and both forecasts (560 rows each) identical: Ridge, test MAE 1.349639, RMSE 2.29274. The LLM-written narrative is not part of this comparison |
| Network | only `api.openai.com:443` was looked up (2 lookups) and connected to (2 connections, one address, which `api.openai.com` resolves to); no other host. This closes the coverage gap of the phase gate |
| Secrets and data | no API key, key-shaped string, absolute path or user name in 27 files (run folder, console output, network summary); the CrewAI output store has 3 rows with none of these and no data rows |
| Manifest | commit, no uncommitted changes, library versions, seed 42, fingerprints of the three raw files |

**Agent 3 (insights): template fallback after three rejected attempts.** Problems per attempt: 22 (17 same-unit facts grouped under one citation, 5 numbers without a citation), 10 (5 grouped, 5 uncited) and 5 (4 percentages that are not the value of the cited fact, so the agent computed values itself, and 1 uncited number, `25th`). Four of the five problems in the last attempt are genuine. `25th` is a **possible false rejection**: the checker treats an ordinal as a number that needs a citation. The sentence it came from is not recorded, because rejected texts are not saved, so this cannot be confirmed (it was probably the 25 December closure day). The fallback is the designed behavior: the labeled template insights were used and the run stayed valid. History: runs 1 and 2 (2026-11-23) fell back because of checker defects, fixed in #19 and #20; run 3 (2026-11-24) saved the agent's own text on attempt 3 of 3; this run fell back. After the fixes, 1 of 2 real runs passed, and both needed all three attempts, with grouped same-unit citations the most frequent problem every time. **Recorded as a future improvement (P-19). The checker and the prompt are not changed.**

**Agent 6 (evaluation): own text saved on attempt 2 of 2** (attempt 1: 4 problems, a wrong model named before two values, each in both texts). The first real Crew 2 run needed three attempts and nine calls; this one used two and eight. **Observed compliance with the revised wording instructions:** none of `reliable`, `meaningful`, `significant`, `robust`, `substantial`, `recommend` or `will` appears in the agent's text of the evaluation report or the model card; the narrative reports observed results only (backtest, final test, per demand group). The one `guarantee` is the sentence in the Limitations section written by Python. The two problems found in the first real run (a future-reliability claim and "meaningful") did not recur. This is one observation, not a guarantee.

**Human review remains necessary.** The citation check proves that every number is a cited, correctly labeled fact; it does not prove that every sentence is a sound conclusion, and the wording rules are instructions to the model, not checks. Both developers review `evaluation_report.md` and `model_card.md` of this run before the release (the Streamlit app has no page for them yet, so they are read as files).

**Human review outcome (2026-12-02, both developers, with a cross-check against `metrics.json`): PASS WITH MINOR NOTES.**
- *Confirmed:* the numbers agree (backtest, hyperparameters, per item, per demand group); the model selection is the deterministic one; backtest, final test and refit are kept apart; the MAE improvement of about 18.4% is correct; the agent-written narrative has no future-performance guarantee and no claim of statistical significance; the limitations and intended use are documented appropriately.
- *Minor, non-blocking observations (future improvements, P-20; nothing is changed now):* (1) Agent 6's interpretation mostly restates the metrics and offers little analysis; (2) a future report could point out the trade-off in the low-demand group, where Ridge has the worse MAE (0.6465 against 0.6190 for Seasonal Naive) but the better RMSE (0.8560 against 1.2344); (3) some static limitation statements could be more precise; (4) the reproducibility wording in the reports should separate deterministic ML results from LLM-written narrative (the project documentation already does, see [data-and-ml.md](data-and-ml.md#reproducibility-m-20)); (5) the look-ahead of product selection and EDA in backtest windows 1 and 2 is now documented in [data-and-ml.md](data-and-ml.md#leakage-prevention-m-17), but not yet in the reports and the model card.
- *Not changed by this review:* the checker, the prompts, the report templates and the ML pipeline, and no further LLM run was made.

## Agent 7: Business Recommendation Agent (O-01)

Runs once, after Gate 2. Does not rerun the Business Analyst. Full design: [rag-and-recommendations.md](rag-and-recommendations.md).

| Aspect | Rule |
|---|---|
| Input | `insights.md`, a structured forecast summary (item, store, horizon, predicted units, trend, error metrics, `run_id`), retrieved policy excerpts with `source_id` |
| Output | `recommendation.json` with the fields listed in [rag-and-recommendations.md](rag-and-recommendations.md) |
| May | Retrieve policy, quote it, propose a recommendation for human review, state uncertainty, abstain |
| Must not | Train or retrain models, modify sales data, activate promotions, fabricate policies or citations, give unsupported numeric discount advice, claim causal effects |
| Failure | Retrieval error or no applicable source gives `insufficient_evidence` or `unavailable`; the forecast stays valid and visible |

## Handoff contracts

| From | To | Contract |
|---|---|---|
| Crew 1 | Crew 2 | Four artifacts plus `dataset_contract.json`; Gate 1 verifies the contract against `clean_data.csv` |
| Crew 2 | Flow | Model, features, metrics, forecast table; Gate 2 verifies features, horizon and holdout metrics |
| Flow | Agent 7 | Forecast summary JSON tied to a `run_id` and read-only access to `insights.md`; no write access to data or models |
| Agent 7 | Flow | `recommendation.json`; validated by the citation checks before it is stored |

Contract file format: versioned JSON (T-12, Approved; see [data-and-ml.md](data-and-ml.md)). Which item(s) get a recommendation: TBD (T-14).

## Ownership (spec s15, T-11 structure Approved)

Developer A is Lilach, Developer B is Michal (T-11, confirmed 2026-11-18); [progress.md](progress.md) shows roles (Dev A, Dev B, Shared).

| Area | Developer A | Developer B | Shared |
|---|---|---|---|
| Data | M5 ingestion and preprocessing, validation and cleaning, EDA, dataset contract | | |
| Crews | Data Analyst Crew (3 agents) | Data Scientist Crew (3 agents) | |
| ML | | Feature engineering, model training and evaluation, 28-day product-level forecasting | |
| UI | Data Streamlit screens (Home, Data Quality, EDA, Insights) | Forecasting screens (Forecast, Model Evaluation) | Run History |
| Integration | | | CrewAI Flow orchestration and integration, end-to-end testing |
| Extensions | | | Agent 7, RAG, Supabase |
| Delivery | | | Final presentation and demo |

## Interfaces between workstreams (Proposed)

To allow parallel work, each handoff has an agreed file format. These are frozen at the end of week 1; changing one needs a PR that updates this table, the producer and the consumer's tests.

| Interface | From | To | Content |
|---|---|---|---|
| `clean_data.csv` | A | B, Flow | Columns as in the contract: the spec s5 fields plus `store_closed` (0/1, T-13); one row per `date` x `store_id` x `item_id` from each item's first sale to d_1941, no gaps; sorted by `item_id`, `date`; no future dates; no missing `sell_price` |
| `dataset_contract.json` | A | B, Flow | See [data-and-ml.md](data-and-ml.md) |
| `quality_report.json` | A | UI | List of checks with status and message |
| Test fixture | A | A, B, Flow | Small synthetic M5-shaped dataset under `tests/` (not real M5 rows) |
| `features.csv` | B | B, Flow | Keys, target and feature columns; the required features are defined in `src/ml/feature_spec.py`, which Gate 2 and the Model Trainer also use |
| `test_forecast.csv` | B | Flow, UI (Model Evaluation) | Forecast for the test window d_1914 to d_1941 from origin d_1913: `run_id`, `store_id`, `item_id`, `forecast_date`, `model`, `predicted_units`. Used only for the final evaluation; local, git-ignored (T-22) |
| `forecast.csv` | B | Flow, UI, Agent 7, Repository | Future forecast for d_1942 to d_1969 from origin d_1941: `run_id`, `store_id`, `item_id`, `forecast_date`, `model`, `predicted_units`, `model_version` (matches [database-design.md](database-design.md)). `model` is the variant (`ridge` or `random_forest`); `model_version` identifies the exact fitted model: `<variant>-d<last training day>-<run_id>`, for example `ridge-d1941-20261126-171500-a1b2c3`, the pipeline stored for that variant in the run's `model.joblib`, refitted on all history through d_1941 with the hyperparameters in `metrics.json` (`refit.model_version`). The same value is in every row of a run |
| `metrics.json` | B | Flow, UI, Agent 7 | MAE and RMSE overall, per item and per demand group for the baseline and both models, from the test holdout; backtest results per window; hyperparameter grids and the selection metric; split boundaries, origins and seeds |
| `run_manifest.json`, `flow_report.json`, `flow.log` | Flow | UI (Run History, later), Repository | Written by the Flow into the run folder: what the run was made of (written once, before the first LLM call), the final status with every gate and warning, and the run log; see [architecture.md](architecture.md) |
| Forecast summary JSON | Flow | Agent 7 | As in the handoff table above |
| Repository interface | Shared | All | See [database-design.md](database-design.md) |
| Streamlit app | A (shell), B (forecasting pages) | UI | One app, `app/streamlit_app.py` (P-13). A page is a script in `app/views/` (not `app/pages/`, which would make Streamlit skip the entry script on a deep link) registered in `PAGES` (B adds a "Forecasting" section). Pages get the run chosen in the sidebar with `app.common.selected_run()` and read its files only through `src/repositories/run_artifacts.py` (read-only, never `clean_data.csv`). Crew 2 outputs go in the same run folder `artifacts/runs/<run_id>/`; their names are added to `run_artifacts.py` with Crew 2. Each page has an `AppTest` smoke test in `tests/app/` (loads with runs and without any run) |

## LLM usage

All seven agents use OpenAI models through shared configuration; limits and cost controls are in [architecture.md](architecture.md) (T-01). Week-by-week plan: [implementation-plan.md](implementation-plan.md).
