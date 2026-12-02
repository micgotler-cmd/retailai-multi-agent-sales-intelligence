# Progress Tracker

Shared development tracker for RetailAI. Requirements: [project-specification.md](project-specification.md). Decisions and open items: [decisions.md](decisions.md). Plan: [implementation-plan.md](implementation-plan.md).

## Project Status

| Field | Value |
|---|---|
| Project name | RetailAI: Multi-Agent Sales Intelligence |
| Current phase | Phase 1 (data foundation) gate passed 2026-11-23. Phase 2 (crews and models): Dev A part (Crew 1, P-04, P-05) complete, Crew 1 gate passed 2026-11-24; Dev A data screens (P-13) complete 2026-11-25. Pair-programming switch 2026-11-26: Dev B drives Crew 2 (P-07 to P-09), Dev A reviews |
| Overall status | On track; data pipeline, Crew 1 and the data screens merged and tested; Crew 2 decisions (D-05 to D-07, T-16, T-22, T-23) recorded; baseline, features, models and Crew 2 tools merged (#31 to #34); Crew 2 agents, crew and runner merged (#36); first real Crew 2 run completed 2026-12-01 (9 LLM calls, 17,262 tokens, agent narrative, no fallback); the Flow, both gates and the phase gate after P-10 merged (#38 to #40); first real Flow run completed 2026-12-01 (COMPLETED_WITH_WARNINGS: Agent 3's template fallback; all gates passed; 17 calls, 57,824 tokens; only `api.openai.com` contacted); human review of the real run's reports, then the release into `main`; the forecast screens (P-13, Dev B) are next |
| Last updated | 2026-12-01 |
| Next milestone | Week 1 exit: clean data (done) and a working baseline (Dev B, P-07/P-08) ([implementation-plan.md](implementation-plan.md)) |

## Development Progress

Task status: Not Started, In Progress, Blocked, In Review, Completed. Test status: Not Run, Passed, Failed, Not Applicable. Owners show the responsibility role (Dev A, Dev B, Shared) from T-11; A is Lilach, B is Michal ([decisions.md](decisions.md), T-11).

| ID | Component | Task | Owner | Status | Branch / PR | Tests | Notes |
|---|---|---|---|---|---|---|---|
| P-01 | Setup | Repository and environment setup | Shared | Completed | `feature/env-setup`, #5 | Not Applicable | Repo, branches and ruleset done. Python 3.12 environment, `pyproject.toml`, `uv.lock` merged; dependency audit run (D-24). Partner runs `uv sync`; `.env` is created later (needs T-01) |
| P-02 | Data | M5 dataset ingestion | Dev A | Completed | #8, #10 | Passed (unit) | Inspection (`src/data/inspect_m5.py`) and wide-to-long ETL (`src/data/etl.py`) merged. Real data: 38,820 long rows (20 items x 1,941 days) |
| P-03 | Data | Data validation and cleaning | Dev A | Completed | #9, #11 | Passed (unit) | Validation (Agent 1 logic) and cleaning (Agent 2 logic, T-13) merged. Real data: validation pass; 31,278 clean rows, 0 missing prices |
| P-04 | Crews | Data Analyst Crew | Dev A | Completed | #17, #18, #19, #20, `feature/crew1-negative-wording` | Passed (unit, integration, 3 real runs) | M-01 to M-03. Step 1 (settings, logging, LLM factory) #17; step 2 (tools, agents, crew, insights check, per-run caps) #18; step 3 real OpenAI runs (`gpt-4.1-mini`, approved each time). Run 1 2026-11-23 (`20261123-175149-8df956`): completed, 12 calls, 89,793 tokens; template insights (one citation without a number); fixed in #19. Run 2 2026-11-23 (`20261123-182519-44fd68`): completed, 8 calls, 39,918 tokens; template insights (grouped citations not understood, 140 problems); fixed in #20 (grouped citations per clause, no same-unit groups, exact signs, causal claims rejected, 3 attempts with at most 10 problems shown, labeled fallback, attempts and fallback reason logged). Run 3 2026-11-24 (`20261124-164623-7d1d1d`): completed, 10 calls, 44,069 tokens; **Agent 3's own insights saved** on attempt 3 of 3 (attempt 1: 19 problems, same-unit groups; attempt 2: 2 problems, minus signs dropped); all 8 outputs present, no problems. Review of the saved text found one wording issue the check could not see: '-14.7% lower' (a double negative); the check now rejects a negative value followed by 'lower', 'less', 'below' and similar, and the prompt asks for 'a difference of -14.7%' |
| P-05 | Data | EDA and business insights | Dev A | Completed | #16 | Passed (unit) | M-02. `src/data/eda.py` (Agent 3 logic): training period only (T-09); 78 numbered facts in `eda_summary.json`, `eda_report.html` with 8 charts and aggregate tables, template `insights.md` citing fact ids. Normalized per-item metrics; SNAP, event and price findings are associations. The CrewAI agent comes in P-04 |
| P-06 | Data | Dataset Contract | Dev A | Completed | #12 | Passed (unit, e2e) | `src/data/contract.py` writes `dataset_contract.json` (T-12, M-24) and runs the Gate 1 check (9 rules). Real clean data: all rules pass |
| P-07 | ML | Feature engineering | Dev B | Completed | #32 | Passed (unit) | Merged (#32): shared schema `src/ml/feature_spec.py` (columns, kinds, look-back rules, `validate_features` for Gate 2 and the Model Trainer; no separate manifest file) and builder `src/ml/features.py` (`uv run python -m src.ml.features` writes `features.csv`, observed and future days d_1 to d_1969, to `artifacts/ml/` or `--out-dir`; failed runs leave no output). Real data: 31,838 rows (31,278 observed + 560 future), all 28 future days complete for every item.  |
| P-08 | ML | Model training and evaluation | Dev B | In Progress | `feature/models` | Passed (unit) | Step 1 merged (#31): Seasonal Naive baseline (`src/ml/baseline.py`), forecast windows from the scope (`src/ml/windows.py`), MAE and RMSE overall, per item and per demand group (`src/ml/metrics.py`) and the command `uv run python -m src.ml.evaluate_baseline` (writes `metrics.json` and `test_forecast.csv`, predictions only, to `artifacts/ml/` or `--out-dir`; failed runs leave no outputs). Real data: all 20 items have at least 722 consecutive observed days at every origin (T-03 asks for 365), no gaps; backtest overall MAE 1.667857, 1.6125 and 1.607143, mean 1.629167 (RMSE mean 3.15756); test MAE 1.653571, RMSE 2.918537. Zero-sales weeks occur for some items at some origins and are valid, so those forecasts are zero. Next: features (P-07), Ridge and Random Forest, future forecast Step 2 (merged, #33): Ridge and Random Forest (`src/ml/models.py`, `src/ml/train.py`; `uv run python -m src.ml.train` writes `metrics.json`, `test_forecast.csv`, `forecast.csv` and `model.joblib`). Fixed grids (4 Ridge alphas, 8 Random Forest settings), selection on the mean backtest MAE only, test window scored once for the selected model and the baseline, refit through d_1941 for the future forecast, predictions clipped at 0. Real data: Ridge `alpha` 100 selected (backtest MAE 1.4599 vs baseline 1.6292); test MAE 1.349639 and RMSE 2.29274 vs baseline 1.653571 and 2.918537. Next: Gate 2 (P-10) |
| P-09 | Crews | Data Scientist Crew | Dev B | In Progress | `feature/crew2-crew` | Passed (unit, integration with a fake LLM, 1 real run) | PR 1 of 2 (merged, #34): deterministic tools only. `src/tools/ml_tools.py` (`build_features`, `train_models`, `get_evaluation_facts`, `save_evaluation_narrative`), numbered evaluation facts and the narrative check (`src/ml/evaluation_text.py`, built on the generalized shared checker in `src/data/insights_check.py` with a profile; Crew 1 behavior unchanged and regression-tested), Python-rendered `evaluation_report.md` and `model_card.md` with a labeled template fallback (`src/ml/reports.py`), and `model_version` in `forecast.csv`. M-04 to M-06. PR 2 (in review): the three Crew 2 agents (Feature Engineer, Model Trainer, Model Evaluator; `src/agents/data_scientist_agents.py`), the crew and runner `run_data_scientist_crew` (`src/crews/data_scientist_crew.py`), which extends a finished Crew 1 run folder and writes only Crew 2's own files (digests prove the Crew 1 files are unchanged); Gate 1 is checked before any LLM call; the shared forecast-file check (`src/ml/outputs_check.py`, reusable by Gate 2); tool failure reasons collected per run (`src/utils/run_failures.py`) into `crew2_failures.jsonl` and `crew2_report.json`; labeled template narrative fallback; Crew 2 file names in `src/repositories/run_artifacts.py` (`features.csv` and `model.joblib` are never opened by the screens). PR 2 merged (#36). First real run 2026-12-01 (approved by both developers; run `20261201-094833-5d2878`, caps 25 calls and 120,000 tokens): status completed, 9 LLM calls and 17,262 tokens, no tool failures, all 8 Crew 2 files present, both forecast files passed the shared check, Crew 1 files unchanged (digests), selected model Ridge (alpha 100) chosen by Python, `model_version` `ridge-d1941-<run id>`. Agent 6's own narrative was saved on attempt 3 of 3; no template fallback. Rejections: attempt 1 (12 problems: several same-unit facts grouped in one citation, and the wrong model named before some values), attempt 2 (1 problem: a bullet ranked models without citing facts); all judged genuine format violations, not false rejections, but no margin was left. Human review found two phrasings the checker cannot catch: a reliability claim for future use and "meaningful" without a significance test. Decision (both developers): no extra keyword restrictions in the checker; instead a small Agent 6 task instruction change (approved and applied in `docs/crew2-real-run`; not yet tried in a real run). Details: [agents-and-tasks.md](agents-and-tasks.md#first-real-run-of-crew-2-2026-12-01). P-09 is complete when that PR is merged |
| P-10 | Flow | CrewAI Flow orchestration | Shared (Dev B drives, Dev A reviews) | Completed | `feature/flow-run` | Passed (unit) | Design approved 2026-12-01 (D-25), two PRs. PR 1 (merged, #38): `src/flows/state.py` (typed `FlowState`, legal transitions only, stage guards so a failed gate stops every later stage), `src/flows/gates.py` (ingestion gate, Gate 1 with an independent contract re-check, Gate 2 with 14 named checks including Crew 1 digests, run isolation and recomputed test metrics), `src/flows/budget.py` (one budget for the whole Flow, explicit refusal when too little is left). Gate 2 reads the new `evidence` block of `metrics.json` (schema 2.1.0, recorded by `src/ml/train.py` from the rows each fit really used and from every scoring). No LLM, no CrewAI code. Checked on the real data: Gate 2 passes after a deterministic retrain (43 s). PR 2 (in review): the CrewAI Flow `run_flow` (`src/flows/retailai_flow.py`; the strict `FlowState` sits in a holder because CrewAI copies and constructs the state), ingestion gate, Crew 1, Gate 1, Crew 2, Gate 2 and finish with a `stop` route after any failure; fallbacks end COMPLETED_WITH_WARNINGS with the reasons kept; one shared budget; `run_manifest.json` (M-20, written once before the first LLM call, read-only, with the Git commit and a dirty-tree flag), `flow_report.json` (running report first, final report also after errors and interrupts) and `flow.log` (stage-stamped, redacted, run-isolated); the command `uv run python -m src.flows.retailai_flow`. First real Flow run 2026-12-01 (both developers approved; run `20261201-134501-fbe260`, caps 40 calls and 150,000 tokens): COMPLETED_WITH_WARNINGS in 162 s; ingestion 11, Gate 1 7 and Gate 2 14 checks passed; 17 calls and 57,824 tokens (Crew 1 9 calls and 44,483 tokens, Crew 2 8 calls and 13,341 tokens, no budget refusal); only `api.openai.com:443` was contacted; deterministic artifacts identical to the earlier real run; the one warning is Agent 3's template fallback. Details: [agents-and-tasks.md](agents-and-tasks.md#first-real-flow-run-2026-12-01). Agent 7, Supabase and the Run History screen are outside P-10 |
| `feature/phase-gate-flow` | `dev` | Phase gate after P-10: security review, end-to-end tests, traceability, fixes (P-16) | Merged | #40 |
| `docs/real-flow-run` | `dev` | Record the first real Flow run, its evidence and the follow-ups (documentation only) | Merged | #41 |
| `docs/readme-restart-note` | `dev` | README: restart the Streamlit app after a pull (a long-running server keeps old modules; found when the Insights page failed with an `AttributeError` on a server started before the code changed) | In review (Dev A reviews) | PR into `dev` |
| P-11 | RAG | RAG knowledge base | Shared | Not Started | | Not Run | Optional, deferred (D-14, D-16) |
| P-12 | Agents | Business Recommendation Agent (Agent 7) | Shared | Not Started | | Not Run | Optional, deferred (D-16) |
| P-13 | App | Streamlit dashboard (A: data screens, B: forecasting screens) | Dev A / Dev B | In Progress | #25, #26, #27, #28 | Passed (unit, integration, app smoke) | D-12 approved 2026-11-24. Dev A plan in 4 steps: (1) read-only run reader `src/repositories/run_artifacts.py`, (2) app shell, run picker and Home, (3) Data Quality, (4) EDA and Business Insights. Step 1 merged (#25): lists runs newest first with status, insights source and LLM usage; loads one run's reports, listing missing and unreadable files instead of failing; refuses run ids that could leave the runs folder; never reads `clean_data.csv` (T-04); strips the fallback marker from `insights.md`. Step 2 merged (#26): `app/streamlit_app.py` with navigation (Overview, Data) and a sidebar run picker (default: newest completed run; the choice is kept across pages); Home shows the pipeline, the data scope, the selected run's status, insights source, fallback reason, problems, LLM calls and tokens, and the 8 Crew 1 files; Data Quality, EDA and Insights are placeholders until steps 3 and 4; `.streamlit/config.toml` turns usage statistics off and serves on localhost only; 15 `AppTest` smoke tests. Step 3 merged (#27): Data Quality page with four sections from the run's reports: validation (11 checks with status, blocking flag and message), cleaning (rows in and out, the three T-13 actions with counts, first sale and rows dropped per product), fields and missing values from the contract (type, allowed values or range, missing-value rule, assumptions, limitations), and Gate 1 (the 9 contract rules); missing or broken files give a message and the other sections still show; no data rows; checked on the real run 3. Step 4 merged (#28, completes the Dev A screens): EDA page embeds `eda_report.html` (generated by Python, no scripts; a report with scripts, event handlers or embedded frames is not embedded, only offered as a download) with a download button; Business Insights page shows `insights.md` as plain Markdown (no raw HTML) under a clear label (written by the agent, with the accepted attempt, or template fallback with the reason; older runs labeled from `crew1_report.json`), six charts drawn from the `eda_summary.json` tables (category, demand group, weekday, month, SNAP vs other days, event types vs no event; association, not causal), a table view under each chart, and the list of all facts cited as [Fnn]; chart colors validated for color-vision deficiency in light and dark mode. Remaining for P-13: Dev B's Forecast and Model Evaluation pages, shared Run History |
| P-14 | Storage | Supabase integration | Shared | Not Started | | Not Run | Optional, deferred (D-15); LocalRepository comes first (D-08) |
| P-15 | Testing | Unit and integration testing | Shared | In Progress | #8 to #12 | Passed | 136 unit tests for the data layer on synthetic data; integration tests come with the crews and the Flow. [testing-strategy.md](testing-strategy.md) |
| P-16 | Testing | End-to-end validation | Shared | In Progress | #13, `feature/phase-gate-crew1` | Passed | `tests/e2e/test_data_pipeline.py`: validation, ETL, cleaning and contract through the CLIs on synthetic data (also reproducibility and graceful failure on corrupt input) and on the real data when `data/raw/` exists. `tests/e2e/test_crew1.py` (Crew 1 gate): the full crew through its runner with a scripted fake LLM (no API call): all 8 outputs, quality and contract checks pass, the crew's `clean_data.csv` is byte-identical to the pipeline's, no data row appears in any LLM prompt; synthetic and real data. Extended at each phase gate; the full run with both crews and the Flow comes later. **Flow gate (2026-12-01, `feature/phase-gate-flow`):** `tests/e2e/test_flow_end_to_end.py`: the whole Flow with both crews and all three gates on synthetic data and on the real 20 items (fake LLM), reproducibility of every deterministic artifact across two Flow runs (only the run id and the LLM-written narrative differ), and an ingestion failure on the real data with zero LLM calls; `tests/app/test_flow_run_in_app.py`: every data page reads a Flow-made run |
| P-17 | Delivery | Final presentation and demo | Shared | Not Started | | Not Applicable | 10-12 slides and a demo of at most 5 minutes (M-14) |
| P-18 | Delivery | CI workflow: ruff and pytest on every pull request (follow-up from the phase gate after P-10) | Shared | Not Started | | Not Run | `.github/` does not exist, although [testing-strategy.md](testing-strategy.md) assumes tests and lint in CI on every PR. Not a phase-gate criterion (`CLAUDE.md`: security review and end-to-end test), so it did not block the gate. A workflow file is a change to the shared repository and needs both developers' approval; the real-data tests skip themselves when `data/raw/` is absent |
| P-19 | Crews | Agent 3 and the insights citation check: reduce template fallbacks (future improvement, from the first real Flow run) | Shared | Not Started | | Not Run | After the checker fixes, 1 of 2 real Crew 1 runs saved the agent's own insights, and both needed all three attempts; in the first real Flow run the agent fell back after 22, 10 and 5 problems (grouped same-unit citations, uncited numbers, values it computed itself, and an ordinal, '25th', that is a possible false rejection). Ideas to evaluate, each needing both developers' approval and a real-run comparison: clearer or shorter task wording for the grouping rule, a different citation example, accepting an ordinal such as '25th' next to a named date, saving the rejected text in `insights_attempts.json` for traceability. **Not changed now**: neither the checker nor the prompt. The fallback is the designed, labeled behavior and the run stays valid |

## Branches and Pull Requests

| Branch | Base | Purpose | Status | PR |
|---|---|---|---|---|
| `main` | n/a | Production, default branch (D-23) | Protected by ruleset (PR required) | #1, #4 merged from `dev` |
| `dev` | `main` | Integration branch (D-23) | Protected by ruleset (PR required) | #2 merged from `main` |
| `docs/add-simple-plan` | `dev` | Simple-language plan overview (`project-plan-simple.html`) | Merged | #3 |
| `feature/env-setup` | `dev` | Python 3.12 environment with uv (D-13) | Merged | #5 |
| `docs/finalize-decisions` | `dev` | Record T-01, T-02, T-03, T-04, T-11, T-12 | Merged | #6 |
| `docs/t04-kaggle-terms` | `dev` | Record the Kaggle M5 terms check (T-04) | Merged | #7 |
| `feature/data-inspection` | `dev` | Read-only M5 inspection; T-09 split and T-03 items (P-02) | Merged | #8 |
| `feature/data-validation` | `dev` | Data Validator logic and `quality_report.json` (P-03) | Merged | #9 |
| `feature/etl-long` | `dev` | Wide-to-long ETL for the approved items (P-02) | Merged | #10 |
| `feature/data-cleaning` | `dev` | Cleaning rules (T-13) and `clean_data.csv` (P-03) | Merged | #11 |
| `feature/dataset-contract` | `dev` | Dataset contract and Gate 1 check (P-06) | Merged | #12 |
| `feature/phase-gate-data` | `dev` | End-to-end data pipeline test and phase gate record | Merged | #13 |
| `dev` (release) | `main` | Data foundation release | Merged | #14 |
| `main` (sync) | `dev` | Align history after the squash-merged release | Merged | #15 |
| `feature/eda-insights` | `dev` | EDA and insights, Agent 3 logic (P-05) | Merged | #16 |
| `feature/config-logging` | `dev` | Settings, redacting logging, LLM factory (P-04 step 1) | Merged | #17 |
| `feature/analyst-crew` | `dev` | Crew 1 tools, agents, crew and runner (P-04 step 2) | Merged | #18 |
| `feature/crew1-run-fixes` | `dev` | Fixes from the first real Crew 1 run; T-01 recorded | Merged | #19 |
| `feature/insights-check-v2` | `dev` | Insights check: grouped citations, no swaps, causal claims, retry limit, labeled fallback | Merged | #20 |
| `feature/crew1-negative-wording` | `dev` | Third real run recorded; double-negative check; P-04 completed | Merged | #21 |
| `feature/phase-gate-crew1` | `dev` | Crew 1 phase gate: security review, e2e test, pip-audit; report redaction fix | Merged | #22 |
| `feature/run-reader` | `dev` | Read-only run reader for the Streamlit screens (P-13 step 1); D-12 approved | Merged | #25 |
| `feature/app-shell-home` | `dev` | Streamlit app shell, run picker and Home page (P-13 step 2) | Merged | #26 |
| `feature/data-quality-page` | `dev` | Data Quality page (P-13 step 3) | Merged | #27 |
| `feature/eda-insights-pages` | `dev` | EDA and Business Insights pages (P-13 step 4) | Merged | #28 |
| `docs/handover-crew2` | `dev` | Handover note for Dev B (Crew 2); pair-programming switch | Merged | #29 |
| `docs/crew2-decisions` | `dev` | Record D-05 to D-07, T-16, T-22, T-23 for Crew 2 (documentation only) | Merged | #30 |
| `feature/crew2-tools` | `dev` | Crew 2 tools, evaluation facts and narrative check, report templates, `model_version` (P-09 PR 1) | Merged | #34 |
| `docs/plan-simple-update` | `dev` | Simple plan updated with the Crew 2 tools and next steps | Merged | #35 |
| `feature/crew2-crew` | `dev` | Crew 2 agents, crew and runner, shared forecast check, failure collection (P-09 PR 2) | Merged | #36 |
| `docs/crew2-real-run` | `dev` | Record the first real Crew 2 run and its limitations, plus the Agent 6 wording rules (documentation and one task-text change) | In review (Dev A reviews) | PR into `dev` |
| `feature/flow-gates` | `dev` | Flow state, gates and Flow-level budget; training evidence for Gate 2 (P-10 PR 1) | Merged | #38 |
| `feature/flow-run` | `dev` | The CrewAI Flow, run manifest, Flow report and Flow log (P-10 PR 2) | In review (Dev A reviews) | PR into `dev` |

Add one row per feature branch and its PR (target `dev`) as work starts.

## Completed Work

| Date | Milestone | PR |
|---|---|---|
| 2026-11-17 | Documentation set created (README, CLAUDE.md, 10 documents under `docs/`) and internal links checked | Initial commit `82aeec9` on `main` (no PR) |
| 2026-11-17 | Public GitHub repository created and `main` pushed | n/a |
| 2026-11-17 | `dev` branch created, ruleset for `main` and `dev` enabled, branching strategy documented (D-23) | #1, #2 |
| 2026-11-18 | Second developer is a collaborator and has cloned the repository | n/a |
| 2026-11-18 | Simple-language plan overview added to `dev` and `main` | #3, #4 |
| 2026-11-18 | Planning decisions recorded: T-11 (responsibilities), T-01 (OpenAI provider), T-02 (`CA_1`), T-03 (approach), T-12 (JSON contract); T-04 pending. Documentation only; no development task is complete | #6 |
| 2026-11-18 | Python 3.12 environment merged (P-01) | #5 |
| 2026-11-18 | Kaggle M5 terms checked and recorded (T-04): allowed for education, with conditions | #7 |
| 2026-11-18 | Roles confirmed: Lilach is Developer A, Michal is Developer B (T-11). M5 data downloaded by Lilach | n/a |
| 2026-11-23 | Split (T-09) and product selection (T-03) approved; 20 `CA_1` items selected by deterministic stratified spread | #8 |
| 2026-11-23 | Data Validator logic and `quality_report.json` (P-03) | #9 |
| 2026-11-23 | Wide-to-long ETL for the 20 items; P-02 completed | #10 |
| 2026-11-23 | Cleaning rules (T-13) and `clean_data.csv`; P-03 completed | #11 |
| 2026-11-23 | Dataset contract and Gate 1 check; P-06 completed | #12 |
| 2026-11-23 | **Phase gate passed (data foundation):** e2e test 5/5 including the real data; security review with no findings; `pip-audit` shows only the 5 known `chromadb` advisories (D-24), no new ones | #13 |
| 2026-11-23 | Data foundation released to `main`; histories aligned (use merge commits for releases) | #14, #15 |
| 2026-11-23 | EDA facts, report and insights (Agent 3 logic); P-05 completed | #16 |
| 2026-11-23 | Crew 1 settings, logging, tools, agents, crew and LLM budget (P-04 steps 1 and 2) | #17, #18 |
| 2026-11-24 | Three real Crew 1 runs; insights check improved; Agent 3's own insights pass; P-04 completed | #19, #20, #21 |
| 2026-11-24 | **Phase gate passed (Crew 1):** e2e 7/7 including the real data (data pipeline 5, Crew 1 2); full suite 299 passed; security review of the code since the last gate (`06fcf91`): key held in `Secret` and revealed only to the LLM client, all log lines redacted, CrewAI telemetry and tracing off (the three real runs contacted only `api.openai.com`), no key-like strings in any run folder, HTML report escaped, tools bound to the run folder with no path input, no data rows to the LLM, no eval/exec/pickle/subprocess; one low-severity finding fixed: `crew1_report.json` stored error messages and agent answers unredacted, now redacted like the logs (regression test added); `pip-audit`: only the 5 known `chromadb` advisories (D-24), no dependency changes since the last gate | `feature/phase-gate-crew1` |
| 2026-11-24 | EDA and Crew 1 released to `main`; histories aligned | #23, #24 |
| 2026-11-25 | Dev A's data screens (P-13 steps 1 to 4) | #25 to #28 |
| 2026-11-26 | Handover to Dev B for Crew 2; pair programming | #29 |
| 2026-11-26 | Crew 2 decisions recorded: D-05, D-06, D-07, T-16 (refit policy), T-22 (test and future forecasts), T-23 (Seasonal Naive definition, three rolling-origin windows). Documentation only; no code | #30 |
| 2026-11-26 | Seasonal Naive baseline, forecast windows, MAE and RMSE and `metrics.json` on the real data; 404 tests pass; ruff clean (P-08 step 1) | #31 merged |
| 2026-11-26 | Feature schema and builder: lags 28, 35 and 42, rolling windows ending at t-28, calendar, event, SNAP and closure features; `features.csv` for observed and future days; leakage tests; 432 tests pass; ruff clean (P-07) | #32 merged |
| 2026-11-26 | Ridge and Random Forest with tuning on the three backtest windows, comparison with Seasonal Naive, final test evaluation, refit through d_1941, `metrics.json`, `test_forecast.csv`, `forecast.csv` and `model.joblib` on the real data (P-08 step 2) | #33 merged |
| 2026-11-26 | Crew 2 tools (features, training, evaluation facts, narrative gate), generalized shared citation checker with regression tests, Python-rendered evaluation report and model card with template fallback, `model_version` in `forecast.csv`; 506 tests pass; ruff clean (P-09 PR 1) | #34 merged |
| 2026-11-26 | Simple plan HTML updated with the Crew 2 tools, checker limits and next steps | #35 merged |
| 2026-12-01 | Crew 2 agents (Feature Engineer, Model Trainer, Model Evaluator), crew and runner; shared forecast-file check in `src/ml/outputs_check.py`; per-run tool failure collection into `crew2_report.json`; Crew 1 files proven unchanged by digests; fake-LLM integration tests; ruff clean (P-09 PR 2) | #36 |
| 2026-12-01 | **First real Crew 2 run** (both developers approved; caps 25 calls, 120,000 tokens): completed, 9 calls, 17,262 tokens, 8 of 8 files, forecast checks passed, Crew 1 files unchanged, agent narrative on attempt 3 of 3, no template fallback; human review limitations recorded | #37 |
| 2026-12-01 | Flow state machine, ingestion gate, Gate 1 (independent contract re-check), Gate 2 (evidence and recomputation), Flow-level budget; `metrics.json` schema 2.1.0 with training evidence (P-10 PR 1) | #38 merged |
| 2026-12-01 | The CrewAI Flow with ingestion gate, both crews, Gate 1 and Gate 2; fallback warnings; run manifest, Flow report and Flow log; fake-LLM tests including a real-data end-to-end (P-10 PR 2) | #39 |
| 2026-12-01 | **Phase gate passed (Flow, after P-10):** 873 tests pass on the working tree and on a fresh clone of `dev` with a new environment from the lockfile and the local M5 data linked in (not copied); e2e 12 of 12 including both real-data Flow tests (fake LLM, no API call). Security review of everything since `dbe37c7` (36 source and app files, about 6,100 lines, including the data screens): no high or medium finding. Checked: no key in any file, any git commit or any run folder (the only `sk-` strings are four fake test keys); no `eval`, `exec`, `pickle`, `joblib.load` or `unsafe_allow_html` in `src` or `app`; one `subprocess` call (`git`, fixed arguments, no shell, 5 s timeout); telemetry and tracing off on the Flow path; `pyproject.toml` and `uv.lock` unchanged; `pip-audit` (via `uvx`, on the locked set, 159 packages): only the five known `chromadb` advisories (D-24). Low findings fixed with regression tests: run ids were not checked by the crew runners and a trailing newline passed the check; agent Markdown on screens could carry external images or links (`plain_markdown`); the Flow context and the LLM budget printed the LLM object, and with it the key, in their repr; no automated secrets scan. A reproducibility defect was found by the new test and fixed: the Random Forest gave results that differed by about 1e-15 from call to call because threads add the trees' predictions in a varying order; prediction is now single-threaded (fitting is not). Findings, fixes, regression tests, accepted risks (with rationale and trust assumptions) and rules: [security-reviews.md](security-reviews.md) and D-26. The `chromadb` advisories are revisited again before RAG (D-16). Coverage gaps (no CI workflow, now follow-up P-18; Repository, RAG and Agent 7 layers not built; no forecasting-page smoke test; network claim not yet observed in a real Flow run): [testing-strategy.md](testing-strategy.md#traceability-phase-gate-after-p-10-2026-12-01). A real Flow run and the release into `main` are separate approvals | `feature/phase-gate-flow` |
| 2026-12-01 | **First real Flow run** (both developers approved; run `20261201-134501-fbe260`): COMPLETED_WITH_WARNINGS, 162 s, all gates passed, 17 calls and 57,824 tokens within the caps (40 and 150,000), only `api.openai.com:443` contacted (the network gap of the phase gate is closed), deterministic artifacts identical to the earlier real run, no key or path in 27 files and in the CrewAI store; Agent 3 fell back to the template after 3 rejected attempts (warning), Agent 6's own text saved on attempt 2 with no word the revised wording rules forbid. Evidence: [docs/evidence/real-flow-run-20261201-134501-fbe260.json](evidence/real-flow-run-20261201-134501-fbe260.json) | #41 |

## Handover to Dev B: Crew 2 (2026-11-26)

We work in pair programming, one task at a time: one developer drives (with their own Claude Code session) and the other watches and reviews. Dev A (Lilach) drove the data foundation, Crew 1 and the data screens (PRs #7 to #28). **Dev B (Michal) now drives Crew 2 (P-07 to P-09); Dev A watches and approves Dev B's PRs.** This section is the starting point for Dev B's Claude session.

**State on `dev` (6d8fa90):** data pipeline, Crew 1 and the four data screens are complete and tested (361 tests); phase gates passed for the data foundation and Crew 1; released to `main` up to the Crew 1 gate (#23). Nothing exists yet in `src/ml/`, `src/flows/` or for Crew 2.

**First steps for Dev B:**
1. Accept the Kaggle rules with your own account and download the M5 files into `data/raw/` (T-04: each developer uses their own copy; never shared or committed).
2. Build the clean data locally: `uv run python -m src.data.cleaning`, then `uv run python -m src.data.contract` (outputs in `artifacts/clean/`, git-ignored). Expected: 31,278 rows, contract check `pass`. Or use the outputs of a Crew 1 run in `artifacts/runs/<run_id>/`.
3. (Done 2026-11-26, #30.) Confirm the open model decisions with Dev A and record them in [decisions.md](decisions.md) before training: **D-05** (Ridge and Random Forest), **D-06** (direct forecast with lags of 28 days or more, plus known calendar and SNAP features), **D-07** (`sell_price` not a model feature), **T-16** (refit on train plus validation before the test forecast, or not; document either way). **D-04** (Seasonal Naive baseline plus two variations, MAE and RMSE) is approved.

**Inputs (from Crew 1):** `clean_data.csv` and `dataset_contract.json` ([agents-and-tasks.md](agents-and-tasks.md) interfaces; field list in [data-and-ml.md](data-and-ml.md)). Gate 1 is `contract_check.json` with status `pass` (`src/data/contract.py`, `check_against_contract`). The approved split is in `config/data_scope.json`: train d_1 to d_1885, validation d_1886 to d_1913, test d_1914 to d_1941 (T-09); the test period is never used for training or tuning. The 28-day horizon is `horizon_days`.

**Outputs required (M-04 to M-06):** `features.csv`, `model.joblib` (or `.pkl`), `evaluation_report.md`, `model_card.md` (purpose, training data, metrics, limitations, ethics), plus `forecast.csv` and `metrics.json` as in the interfaces table. Gate 2 ([architecture.md](architecture.md)): required features exist, model and forecast files exist, the forecast covers 28 days for every selected item, metrics come from the chronological holdout.

**Patterns to reuse from Crew 1:**
- Logic in `src/ml/` as plain, tested Python; agents never compute metrics (CLAUDE.md).
- Thin tools bound to one run folder, returning short JSON summaries and no data rows to the LLM: `src/tools/data_tools.py` (`RunPaths`, `ToolRefused` for missing prerequisites).
- Agents (definitions only, no delegation, capped `max_iter`): `src/agents/data_analyst_agents.py`. Crew and runner (run folder, output checks, `crew1_report.json`, fallback rules): `src/crews/data_analyst_crew.py`.
- LLM settings and cost caps: `src/utils/config.py`, `src/utils/llm.py` (telemetry off), `src/utils/llm_budget.py` (per-run call and token caps); redacting logs in `src/utils/logging_setup.py`.
- Tests: scripted fake LLM `tests/fake_llm.py` (no network, no cost), network guard in `tests/integration/test_data_analyst_crew.py`, synthetic M5 fixture in `tests/conftest.py`, end-to-end tests in `tests/e2e/`.
- Screens: Dev B's Forecast and Model Evaluation pages plug into `app/streamlit_app.py` as described in the Streamlit app row of the interfaces table; Crew 2 file names are added to `src/repositories/run_artifacts.py`.

**Rules that stay in force:** small PRs into `dev` with tests (including a failure case) and `progress.md` updated; Dev A approves; no OpenAI call without both developers' approval (each real run is approved separately; tests mock the LLM); never commit `.env`, data, models or artifacts; phase gate (security review and end-to-end test) before the next phase.

**Shared work after Crew 2:** the CrewAI Flow with Gate 1 and Gate 2 (P-10) and the Run History screen; then the MVP gate before any optional work (Agent 7, RAG, Supabase).

## Current Blockers

| Blocker | Affects | Needed from |
|---|---|---|
| Open items (T-05 to T-08, T-10, T-14 to T-21) | Several tasks | Developers, see [decisions.md](decisions.md) |

## Next Actions

1. Dev B drives Crew 2 (P-07 to P-09): see [Handover to Dev B](#handover-to-dev-b-crew-2-2026-11-26) above; the data download and clean data are done on Dev B's machine; the model decisions are recorded (#30). The baseline (P-08 step 1) is merged (#31); the features (P-07) are merged (#32); the two models (P-08 step 2) are merged (#33); the Crew 2 tools (P-09 PR 1) are merged (#34); the Crew 2 agents, crew and runner (PR 2, #36) are merged; the first real Crew 2 run and the Agent 6 wording rules are merged (#37); the Flow and Gates (P-10, #38 and #39) and the phase gate after P-10 (#40) are merged; the first real Flow run (2026-12-01) is recorded in this PR. Next: the human review of the real run's reports, the release PR from `dev` into `main`, and the forecast screens (P-13, Dev B).
2. Done 2026-11-24: data foundation and Crew 1 released to `main` (#14, #23); histories aligned (#15, #24).
3. Done 2026-11-23: spend limit set, local `.env` created, model verified with one approved call (T-01).
4. Run the data steps yourself: `uv run python -m src.data.cleaning` (validation, ETL and cleaning; writes `artifacts/clean/`), then `uv run python -m src.data.contract` (writes `dataset_contract.json` and `contract_check.json`). Single steps: `src.data.validation`, `src.data.etl`, `src.data.inspect_m5`. All outputs are git-ignored; `clean_data.csv` and `long_data.csv` are row-level M5 data and are never committed.
5. Run Crew 1 yourself (calls the OpenAI API; needs a local `.env`; only with the developers' approval): `uv run python -m src.crews.data_analyst_crew`. Outputs and `crew1.log` go to `artifacts/runs/<run_id>/` (git-ignored).
6. Done 2026-11-25: Dev A's data screens (P-13 steps 1 to 4, #25 to #28). Next shared work after Crew 2: the Flow with Gate 1 and Gate 2 (P-10) and Run History; release the screens to `main` at the next phase gate.
7. Freeze the workstream interfaces in [agents-and-tasks.md](agents-and-tasks.md) at the end of week 1.

## Decision Log References

| Task | Depends on |
|---|---|
| P-02, P-03 | D-02, D-03, T-02, T-03, T-04, T-13 (Approved) |
| P-04 to P-10 | T-01 (OpenAI), T-11 |
| P-06 | T-12 (Approved) |
| P-07, P-08 | D-04 to D-07, T-09, T-16, T-22, T-23 (all Approved; recorded 2026-11-26) |
| P-11, P-12 | D-14, D-16, T-14 |
| P-13 | D-12 |
| P-14 | D-08 to D-11, D-15 |

Full list: [decisions.md](decisions.md).

## Update Rules

Update this file in the same PR whenever:

- a task begins,
- a task is completed,
- a PR is merged,
- a blocker is found or resolved,
- a milestone is reached.

Also refresh [project-plan-simple.html](project-plan-simple.html) (the plain-language overview, section "Where we are now") whenever the status changes.

Mark a task Completed only after the work has been done and validated, with its tests Passed. Generating files does not count as completion.
