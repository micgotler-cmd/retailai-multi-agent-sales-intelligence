# Testing Strategy

Practical tests for a two-developer, four-week project. Acceptance scenarios from section 13 of [project-specification.md](project-specification.md). Design under test: [architecture.md](architecture.md), [data-and-ml.md](data-and-ml.md).

## Principles

- Tests use a small fixture dataset (about 3 items, around 200 days, M5-shaped) committed under `tests/`; no real M5 data and no network.
- LLM calls are mocked in automated tests. Numeric logic is tested directly because it is deterministic.
- Optional layers (Supabase, RAG) are skipped automatically when their configuration is missing, and never block the mandatory suite.
- Tests run locally and in CI on every pull request (pytest, ruff).

## Test layers

| Layer | Positive cases | Negative / failure cases | Acceptance criterion |
|---|---|---|---|
| Unit (config, logging, helpers) | Config loads defaults; log redacts secrets | Missing env value gives a clear error | All pass |
| Data validation | Fixture passes schema, null, duplicate, range checks | Missing column, negative `units_sold`, duplicate keys, null `store_id` | Readable error; Crew 2 never starts (M-19) |
| Dataset contract | Contract matches `clean_data.csv` | Wrong type, out-of-range value, unknown column | Controlled failure at Gate 1, logged (M-08) |
| Flow gates and state | A complete run folder passes the ingestion gate, Gate 1 and Gate 2; the state follows the legal path | Every missing, stale, empty or other-run file; a changed Crew 1 file; leaked, double-scored or mixed-up test evidence; every illegal state transition; a stage started after a failed gate | Each failure names its check and reason, no gate raises, no later stage can start (M-08, M-10, M-19) |
| ETL | Wide-to-long row count equals items x days; calendar and price joins correct | Missing price weeks handled per documented policy | Row counts and keys verified |
| Feature engineering | Lags and rolling values equal hand-computed values | A feature using data newer than the forecast origin is detected | Leakage test passes; all required features present |
| Model evaluation | MAE/RMSE match hand computation on a tiny case; final metrics use the test holdout; each backtest window's fit uses only data up to its origin; Seasonal Naive equals the last 7 days repeated | Random split, test rows in training or a fit that sees data after its origin detected | Seasonal Naive plus two models reported overall and per item (M-16, M-17) |
| Reproducibility | Same seed and inputs give identical metrics; the manifest records seeds, versions, dataset fingerprints and windows | Seed missing from the manifest; a manifest overwritten | Identical results across two runs; the manifest is written once (M-20) |
| Flow | The whole Flow runs with a fake LLM and ends COMPLETED; fallbacks end COMPLETED_WITH_WARNINGS | Each gate and stage failure stops later stages; budget exhaustion is refused and recorded; an interrupt writes a final report; a used run folder is refused | Statuses, reasons and files as designed; Crew 1 files unchanged; runs isolated (M-07, M-10) |
| Flow integration | Fixture run produces all eight artifacts | Gate failure stops the Flow with status FAILED; Crew 2 not started | States and logs as designed (M-07, M-10) |
| RAG retrieval and citations (optional) | Section retrieval returns the expected `source_id` | No-source case, conflicting policy, irrelevant document, injection text in a document | At least 8 of 10 correct source or abstention; zero fabricated references |
| Agent 7 output checks (optional) | Valid `recommendation.json` | Unknown `source_id`, quote not in source, unsupported discount percentage, wrong `run_id` | Rejected; status `insufficient_evidence` |
| RAG failure (optional) | | Index missing or retrieval error | Forecast still available; UI shows "Knowledge-grounded recommendation unavailable" |
| Repository contract | Same suite passes on `LocalRepository` and `SupabaseRepository` | Retry writes no duplicates; Supabase unreachable | Consistent behavior; local artifacts intact (spec s10A tests 1-5) |
| Secrets | | Scan source and logs for key patterns | None found (spec s10A test 6) |
| Streamlit smoke | Each page loads with fixture artifacts (`streamlit.testing.v1.AppTest`) | Missing artifacts give a message, not an exception | No uncaught exception |
| End to end | Real run on the chosen 20-50 items completes and writes eight artifacts | Corrupt input file fails gracefully | Reproducible metrics with the same seed |

## Traceability (phase gate after P-10, 2026-12-01)

Every row of the test layers above, mapped to the tests that cover it. `tests/unit` = U, `tests/integration` = I, `tests/app` = A, `tests/e2e` = E. All tests use the scripted fake LLM; none calls the OpenAI API.

| Layer | Covered by | Status |
|---|---|---|
| Unit (config, logging, helpers) | U `test_config.py` (defaults, missing env value, redaction of keys, tracebacks and LLM objects, no duplicate handlers), `test_run_failures.py`, `test_llm_budget.py`, `test_no_secrets.py` | Covered |
| Data validation | U `test_validation.py` (missing file and column, duplicate item row, null id, units, prices, scope items), `test_inspect_m5.py`, `test_scope.py`; E `test_data_pipeline.py` (corrupt and unreadable input); I/E Flow: an ingestion failure stops before any crew with zero LLM calls (`test_retailai_flow.py`, `test_flow_end_to_end.py` on the real data) | Covered |
| Dataset contract | U `test_contract.py`; U `test_flow_gates.py` Gate 1 (re-run contract check, `contract_check.json` disagreement, malformed contract) | Covered |
| Flow gates and state | U `test_flow_gates.py`, `test_flow_state.py` (every illegal transition), `test_flow_budget.py` | Covered |
| ETL | U `test_etl.py` (one row per item and day, joins, missing prices), `test_cleaning.py` | Covered |
| Feature engineering | U `test_ml_features.py` (hand-computed lags and rolling values, no sales after t-28 read, leakage across items and after the origin, look-back shorter than the horizon rejected), `test_ml_windows.py` | Covered |
| Model evaluation | U `test_ml_metrics.py` (hand computation), `test_ml_baseline.py` (last 7 days repeated, leakage), `test_ml_train.py` (selection on the backtest only, test model fitted before the test window, only the selected model and the baseline scored on the test, refit separate, recorded fit and scoring evidence), `test_ml_evaluate_baseline.py`; U Gate 2 (`test_flow_gates.py`): test data in a fit, a double scoring, an evaluation model equal to the refit, recomputed metrics | Covered |
| Reproducibility | U `test_ml_train.py` (a forest predicts identical bytes; two complete runs are byte-identical), `test_ml_features.py`, `test_ml_evaluate_baseline.py`; E `test_flow_end_to_end.py`: two Flow runs, synthetic and real data, identical in everything except the run id (and the run id inside `model_version`) and the LLM-written narrative; the manifest is written once (`test_retailai_flow.py`) | Covered. The narrative is separate: it is LLM-written, differs from run to run, and only the numbers in it are checked against the facts; the Python-rendered tables are reproduced exactly |
| Flow | I `test_retailai_flow.py`: happy path, each gate and stage failure, budget exhaustion, fallback warnings, interrupt, run isolation, manifest, log, telemetry | Covered |
| Flow integration | I `test_data_analyst_crew.py`, `test_data_scientist_crew.py`, `test_retailai_flow.py`; E `test_crew1.py`, `test_flow_end_to_end.py` | Covered |
| RAG retrieval and citations (optional) | | Not built (Agent 7 and RAG come after the MVP gate) |
| Agent 7 output checks (optional) | | Not built |
| RAG failure (optional) | | Not built |
| Repository contract | | Not built (`LocalRepository` and `SupabaseRepository` do not exist yet; `run_artifacts.py` is covered by `test_run_artifacts.py`) |
| Secrets | U `test_no_secrets.py` (no key-shaped string in tracked files except known fakes, the real key in no tracked file, `.env` ignored, no key in any local run folder); redaction of logs and reports in U/I tests | Covered (the scan test was added in this gate) |
| Streamlit smoke | A `test_streamlit_app.py`, `test_data_quality_page.py`, `test_eda_insights_pages.py`, `test_flow_run_in_app.py` (every page reads a Flow-made run), `test_plain_markdown.py`, `test_model_evaluation_page.py` (the Model Evaluation page: smoke, functional, bad and missing artifacts, run switching, security regressions); `test_forecast_page.py` (the Forecast page and the Home update, including failed runs), `test_page_folder.py`; U `test_run_artifacts_crew2.py`, `test_run_series.py` (the narrow aggregator and its isolation rules), `test_eval_tables.py`, `test_eval_charts.py`, `test_forecast_tables.py`; E `test_app_deep_links.py` | Covered for every page. `AppTest` cannot see browser-only features (the chart toolbar, deep links): see the real-browser check in [security-reviews.md](security-reviews.md#forecasting-pages-data-access-and-the-real-browser-check-p-13-step-1-2026-12-02) |
| End to end | E `test_data_pipeline.py`, `test_crew1.py`, `test_flow_end_to_end.py` on synthetic data and on the real 20 items (fake LLM); real LLM runs of Crew 1 (3), Crew 2 (1) and the whole Flow (1, 2026-12-01) | Covered, including a real Flow run (COMPLETED_WITH_WARNINGS) |

**Coverage gaps (reported at the gate).** (1) There is no CI workflow (`.github/` does not exist), although "Quality gates for a pull request" assumes one: tests and ruff are run by hand before every PR. It is not a phase-gate criterion; it is the follow-up task P-18 in [progress.md](progress.md). (2) The Repository, RAG and Agent 7 layers cannot be tested before those parts exist. (3) ~~The forecasting pages have no smoke test because they are not built.~~ The Model Evaluation page (P-13 step 1) and the Forecast page (step 2) have. A browser session found that deep links (opening a page's URL directly) failed on a fresh server for every page, which `AppTest` cannot see because it always starts from the entry script; fixed 2026-12-02 (page files in `app/views/`) and covered by `tests/e2e/test_app_deep_links.py`, which starts a real server. (4) ~~The claim that only `api.openai.com` is contacted is enforced in tests by a network guard but has not been observed in a real Flow run.~~ **Closed 2026-12-01:** observed in the first real Flow run with a recording wrapper: only `api.openai.com:443` was looked up and connected to ([evidence](evidence/real-flow-run-20261201-134501-fbe260.json)). (5) The wording of the agent narrative is checked for numbers, not for meaning; human review remains necessary (see [agents-and-tasks.md](agents-and-tasks.md#first-real-run-of-crew-2-2026-12-01)). (6) Reproducibility is guaranteed for the deterministic artifacts only, not for LLM-written text (see [data-and-ml.md](data-and-ml.md#reproducibility-m-20)). Security findings and accepted risks: [security-reviews.md](security-reviews.md).

## Spec scenario mapping

| Spec scenario | Covered by |
|---|---|
| Valid CSV: eight artifacts | Flow integration, end to end |
| Missing required field | Data validation |
| Invalid contract value | Dataset contract |
| Evaluation on held-out chronological data | Model evaluation |
| Repeated execution reproducible | Reproducibility |
| RAG retrieval failure | RAG failure |
| GitHub PR and README reproduction | Manual check in week 4 (M-12, M-15) |
| Agent 7 without supporting policy | Agent 7 output checks |

## RAG test set (optional layer)

8-12 questions, each with an expected `source_id` or an expected abstention. Required coverage: policy section retrieval, no-source question, conflicting or outdated policy, irrelevant document, injection attempt embedded in a document. Case list is written when D-16 starts. See [rag-and-recommendations.md](rag-and-recommendations.md).

## Quality gates for a pull request

- Tests and lint pass in CI.
- New behavior has a test, including at least one failure case.
- The other developer reviews and can explain the change.
- No datasets, `.env` files, credentials, vector indexes or large artifacts in the diff.
