# Security reviews

One section per phase gate (`CLAUDE.md`: a security review and the end-to-end test before the next phase). Severity policy, approved by both developers: **high and medium findings block the gate; low findings are fixed or documented here as accepted risks; every fix has a regression test.** Decisions and accepted risks are indexed in [decisions.md](decisions.md) (D-24, D-26); test coverage is in [testing-strategy.md](testing-strategy.md#traceability-phase-gate-after-p-10-2026-12-01).

Earlier gates: data foundation (2026-11-23) and Crew 1 (2026-11-24), recorded in [progress.md](progress.md).

## Phase gate after P-10 (the Flow), 2026-12-01

**Scope:** everything since `dbe37c7` (the Crew 1 gate): 36 source and app files, about 6,100 lines, including the four data screens (never reviewed before), the baseline, features, models, Crew 2, the gates and the Flow. **Method:** manual review of the code and a set of scans (below). The `security-review` skill was not available in the session, so it was not used. **Result:** no high or medium finding; the gate passes.

### What was checked

| Area | Check | Result |
|---|---|---|
| Secrets | The real key searched in all tracked files, all local run folders and the full git history (every commit, every branch); key-shaped strings (`sk-...`) searched in the same places | No key anywhere. The only key-shaped strings are four fake keys in redaction tests; `test_no_secrets.py` now allows only those prefixes (`sk-abc`, `sk-fake`, `sk-test`) |
| Dangerous calls | `eval`, `exec`, `pickle`, `joblib.load`, `os.system`, `shell=True`, `yaml.load`, `unsafe_allow_html`, `components.html` in `src` and `app` | None. One `subprocess` call: `git` with fixed arguments, no shell, 5 s timeout, in the run manifest |
| Personal data | The user's name or e-mail in tracked files and run folders | None |
| Dependencies | `pip-audit` through `uvx` on the locked set (`uv export --frozen`, 159 packages); no upgrade, `pyproject.toml` and `uv.lock` unchanged | Only the five known `chromadb` advisories (D-24), no fixed version |
| Telemetry and network | CrewAI telemetry and tracing set off on the Flow path; the network guard in the tests | Off (new test); no non-local connection in any test. Not yet observed in a real Flow run (see limitations) |
| Paths | Run id to folder name; tools bound to the run folder; reader's `NEVER_READ` list | One gap (finding 1), fixed. Tools take no path input; the reader never opens `clean_data.csv`, `features.csv` or `model.joblib` |
| Screens | How agent text and the EDA report are shown | One gap (finding 2), fixed; the EDA iframe is accepted risk 3 |
| Data to the LLM (T-04) | Tool results and prompts of a Crew 2 run on the real data | Tool summaries and numbered facts only; no row of `clean_data.csv` or `features.csv` appears in any prompt (end-to-end test) |
| Logs and reports | Redaction in `flow.log`, `flow_report.json`, `crew2_report.json`, `crew2_failures.jsonl`, `run_manifest.json` | Redacted (tests); no absolute path or user name in any existing run folder |

### Findings and fixes (all low; each fixed with a regression test)

| # | Finding | Fix | Regression tests |
|---|---|---|---|
| 1 | The crew runners did not check the run id, so `--run-id ../x` made Crew 2 write and delete its own files in another folder; the shared check used `$`, which accepts a trailing newline | One `check_run_id` (anchored with `\Z`) used by `FlowState`, both runners and the reader | `test_a_run_id_that_could_leave_the_runs_folder_is_refused_and_nothing_is_touched` (Crew 2, files outside stay untouched), `..._refused_before_anything_is_created` (Crew 1), `test_run_ids_with_a_newline_or_path_parts_are_invalid_everywhere`, the `FlowState` cases |
| 2 | Agent-written Markdown (`insights.md`, later `evaluation_report.md` and `model_card.md`) is checked for numbers but not for links or images, and the insights page rendered it, so an external image URL could make the browser fetch it | `app.common.plain_markdown` removes images, links, link definitions and URLs, keeps headings, lists, tables, emphasis and fact citations; bounded patterns (a hostile input took 3.8 s before the bound, under 0.01 s after) | `tests/app/test_plain_markdown.py` (23), including the page test and the hostile-input timing test |
| 3 | The Flow context and the LLM budget (dataclasses holding the LLM object) printed the object in their `repr`; a CrewAI LLM's repr contains the API key. The test also showed that the secrets tuple itself leaked | `field(repr=False)` on the LLM object and on the secrets | `test_the_flow_context_never_shows_the_llm_object_in_its_repr`, `test_the_budget_repr_never_shows_the_llm_object` |
| 4 | The testing strategy lists a secrets scan (spec s10A test 6) but no automated test existed | `tests/unit/test_no_secrets.py` (4 tests): tracked files, the real key, `.env` and artifacts not tracked, local run folders | itself |
| 5 | **Reproducibility defect (not a security finding), found by the new test.** The Random Forest gave results that differ by about 1e-15 from call to call, because threads add the trees' predictions in a varying order | Prediction is single-threaded; fitting still uses all cores | `test_a_fitted_forest_predicts_single_threaded_and_gives_identical_bytes` (fails without the fix), `test_refitting_the_forest_...`, `test_two_complete_runs_give_byte_identical_...`, and the two Flow reproducibility tests on synthetic and real data |
| 6 | Hardening, no gap found: no Flow-level test of the telemetry settings | A test sets the opposite environment and checks the Flow turns them off | `test_the_flow_turns_crewai_telemetry_and_tracing_off_even_if_the_environment_says_on` |

### Accepted risks (low)

**1. CrewAI keeps the latest task outputs outside the run folder.** CrewAI writes the outputs of the latest crew kickoff to `~/Library/Application Support/RetailAI/latest_kickoff_task_outputs.db` (SQLite, a few KB; the folder name comes from the project folder). It is not in the run folder, so it is outside run isolation and outside our redaction. *Why this is low:* (a) the file holds only the agents' task outputs, which are aggregates and text computed from tool results; no tool, prompt or task ever contains the API key, so the key cannot reach it unless a model invents it; (b) it was inspected on 2026-12-01: 3 rows, no key, no key-shaped string, no absolute path, no data rows; (c) it stays on the developer's computer, under a user-only directory (`~/Library/Application Support` is mode 700) and is overwritten by the next kickoff; (d) it is never committed (outside the repository). *What would raise it:* a tool or prompt that carries a secret or a row of data, or a shared machine. *Handling:* delete the folder to clear it (`rm -r "$HOME/Library/Application Support/RetailAI"`); re-inspect it after every real run; revisit if CrewAI offers a supported way to turn the store off.

**2. Absolute paths in failure reasons.** A tool failure reason is shown to the LLM and written to reports; if a developer passes absolute folders on a command line, an operating-system error text can contain them (with the user's home directory). The defaults are relative (`data/raw`, `artifacts/runs/<id>`), and no existing run folder contains one. Low because the developer controls the arguments and the text goes only to OpenAI and the local run folder. *Revisit* if a command ever takes a path from someone other than the developer.

**3. The EDA page embeds the report in an iframe.** `st.iframe` runs the HTML with scripts and same-origin access, so the page first refuses any report that matches a pattern for active content (`<script`, `<iframe`, `<object`, `<embed`, `javascript:`, event handlers) and offers it only as a download. The pattern is a safety net, not a sanitizer: it does not cover every way to run or redirect (for example a meta refresh). **Trust assumptions, all of which must hold:** (a) `eda_report.html` is written only by the `run_eda` tool (`src/tools/data_tools.py`) from `src/data/eda.py`, which is deterministic Python that HTML-escapes every value, embeds charts as base64 PNG images and writes no script (tested: `test_report_is_self_contained_with_eight_charts` and the page tests); (b) no LLM text and no user input goes into that HTML (the EDA facts are computed numbers and fixed captions; an agent only writes `insights.md`, which is shown through `plain_markdown`); (c) only the local developer can write to the `artifacts/` folder, and the app serves `localhost` only (`.streamlit/config.toml`); (d) a run folder is not taken from a person we do not trust. If any of these stops being true (for example, runs from a shared server, an uploaded report, or an agent that writes HTML), the report must be shown as a download only or sanitized with an allow-list before this risk stands.

**4. `chromadb` advisories (D-24).** Five advisories, no fixed version: the pulled-in `chromadb` has server code injection with `trust_remote_code` and authorization flaws in server mode. Not exposed today: no Chroma server runs and nothing in the code imports it. Re-audited on 2026-12-01: the same five, no new ones. **Must be revisited before the RAG layer is built (D-16, P-11):** re-run `pip-audit`, check for a fixed version, confirm embedded local mode only, no server and no `trust_remote_code`, and decide whether to pin, replace the vector store, or accept again. This is recorded as a precondition in D-16.

### Rules that follow from the review

- `model.joblib` is a pickle. It is written by the training step and never loaded by a page, Agent 7 or pipeline code; Gate 2 checks only that it exists and is not empty. Only a test, or code that loads a file made by a trusted run of this pipeline, may load one.
- Any agent-written text that a screen shows goes through `plain_markdown`; `unsafe_allow_html` is never used.
- A run id becomes a folder name only after `run_artifacts.check_run_id`.
- A dataclass that holds the LLM object or a secret hides it from `repr`.
- The forest predicts single-threaded, so results are identical from run to run.

### Limitations of this review

- It is a code and configuration review plus scans, not a penetration test; it did not use the `security-review` skill.
- The network claim ("only `api.openai.com` is contacted") was enforced in tests by a guard and observed in the three real Crew 1 runs. **It was observed in a real Flow run on 2026-12-01 (see the follow-up below), so this limitation is closed.**
- The agents' wording is checked for numbers, not for meaning; human review of every report and model card remains necessary.
- No CI workflow exists (follow-up task P-18 in [progress.md](progress.md)); until then, tests and ruff are run by hand before every PR.
- Agent 7, RAG, Supabase and the forecasting pages are not built and were not reviewed.

### Follow-up: the first real Flow run, 2026-12-01

Run `20261201-134501-fbe260`, both developers' approval beforehand; evidence [docs/evidence/real-flow-run-20261201-134501-fbe260.json](evidence/real-flow-run-20261201-134501-fbe260.json).

| Check | Result |
|---|---|
| Network | A wrapper installed a Python audit hook (all threads) and recorded hostnames and ports only. Lookups: `api.openai.com:443` (2). Connections: one address on port 443 (2), which `api.openai.com` resolved to when checked after the run. No other host. Method kept as `docs/evidence/net_audit.py.txt` |
| Secrets | The API key, any `sk-` string, any absolute path and the user's name searched in 27 files (the run folder, the console output, the network summary): 0 hits |
| Accepted risk 1 (CrewAI output store) | Re-inspected after the run, as the risk entry requires: 3 rows; no key, no key-shaped string, no absolute path, no row of `clean_data.csv`. The classification stays low |
| Data to the LLM (T-04) | Tool summaries and numbered facts only, by design; the end-to-end tests check that no data row appears in any prompt. The real prompts themselves were not recorded |
| Logs | `flow.log`: 172 lines, each stamped with its stage; the warnings and errors in it are the expected rejected attempts and the zero-sales-day notice |
| Findings | None. No change to the severity of any accepted risk |

The temporary wrapper and its summary were deleted after the evidence was copied; the record above is what remains.

## Forecasting pages: data access and the real-browser check (P-13 step 1, 2026-12-02)

New code that touches data: `run_artifacts.py` (checked Crew 2 files), `src/repositories/run_series.py` (the narrow aggregator of D-27) and the Model Evaluation page. Review basis: D-27 and the approved plan; the pages were verified in a real Streamlit session in Chrome against the real run `20261201-134501-fbe260`, not only with `AppTest`.

| Check | Result |
|---|---|
| `NEVER_READ` (`clean_data.csv`, `features.csv`, `model.joblib`) | Unchanged; `text()` and `report_text()` still refuse them (test) |
| Aggregator | Reads only the given run's own `clean_data.csv`; refuses a symlink, a path outside the run folder, a forged run object, invalid product ids, windows over 120 days and windows with missing days; returns dates and sums only (tests, including run isolation: two runs with different data give each its own sums) |
| Agents and LLMs | No `src/` module imports the aggregator, and no tools, agents, crews, Flow, ML or data module mentions it (tests); the pages are not reachable from any agent |
| Model file | No `joblib` or `pickle` import and no `load(`, `open(` or file read anywhere in `app/` (test); a test also makes `joblib.load` and `pickle.load` raise and shows the page still renders |
| Agent text | The report, the model card and the Limitations panel go through `plain_markdown` (hostile images, links, URLs and `<script>` tested); no `unsafe_allow_html` |
| Forecast files | `predictions()` refuses an actual-sales column, another run's id, wrong columns, empty or duplicate rows, negative or non-finite values, bad dates, and a model or `model_version` that disagrees with `metrics.json` |
| Metrics | `metrics()` refuses another schema major version (a numeric `2` is also refused), another run's file and any missing value the pages need, so no page fails on a missing key |

### Findings from the real-browser session

1. **Built-in chart toolbar (new, fixed in this PR; medium relevance to D-27).** Streamlit's interactive charts carry a toolbar with "Show data" (a table of the chart's values), "Download as PNG" and "Copy Vega-Lite spec". Opening "Show data" on the first version of the actual-versus-predicted chart displayed a table of the actual daily sums, exactly what D-27 excludes. `client.disableDataExport = true` (tried with a second server) does **not** remove the toolbar or the data view, and Streamlit's own documentation says the setting is not a data-protection control. **Fix:** the chart is drawn as a static picture (`charts.actual_vs_predicted` returns a matplotlib figure shown with `st.pyplot`); the browser receives an image, not a data set. Regression tests: the page has one image and five interactive charts, none of which carries a `Series` or `Units` field or the word "Actual"; reintroducing an interactive chart for actual sales fails a test (checked by breaking it on purpose). The charts of model scores keep the toolbar (they hold metrics only). A picture still shows the numbers, so this is not a data-protection guarantee either.
2. **Deep links failed on a fresh server (pre-existing; fixed 2026-12-02 on `feature/deep-links`).** Opening a page's URL directly (for example `http://localhost:8503/insights`) before the app has been entered through its home page fails with `ModuleNotFoundError: No module named 'app'`, and the sidebar shows Streamlit's legacy page list. Cause: `app/pages/` next to the entry script makes Streamlit run that page script directly, skipping `streamlit_app.py`, which is the only place that puts the repository root on `sys.path`. It affects every page since P-13 steps 1 to 4 (shown on the existing Business Insights page) and was invisible to all automated tests, because `AppTest` always starts from the entry script. Verified fix on a throwaway copy: renaming the folder (for example `app/pages/` to `app/views/`) makes deep links work. Proposed as a small separate PR (all `pages/` paths in `streamlit_app.py`, the tests and the docs). **Fix:** the page files moved to `app/views/`, so every visit runs `streamlit_app.py`; page addresses are unchanged. Regression tests: `tests/e2e/test_app_deep_links.py` starts a real server per page and opens its address directly over the same WebSocket protocol the browser uses (it failed for four of the five pages and the multi-page visit before the fix), and `tests/app/test_page_folder.py` forbids a `pages` folder next to the entry script. Confirmed in Chrome on a fresh server: `/insights` as the first request and `/model_evaluation` both render with the normal sidebar. The findings above that name `app/pages/` describe the layout before this fix.
3. **Cosmetic:** the window labels of the backtest chart were cut off; they are now "Window 1" to "Window 3" with the dates in the table and the tooltip.

Not new: a Streamlit server keeps imported modules in memory (README note, #42), so the server was restarted before each browser check.

### Manual verification checklist (for the developers)

Start a fresh server (`uv run streamlit run app/streamlit_app.py --server.port 8503`), open `http://localhost:8503/model_evaluation` directly (deep links work since the folder fix), select the run `20261201-134501-fbe260`.
1. Sidebar: a "Forecasting" group with "Model Evaluation".
2. Header: Ridge (alpha = 100.0), the model version, 20 products, a note that the selection is made by a fixed rule in code.
3. KPIs: Ridge test MAE 1.3496, RMSE 2.2927, Seasonal Naive MAE 1.6536, improvement 18.4% (+0.3039).
4. Limitations panel is open and says a person must review the reports.
5. Backtest tab: banner "model comparison and tuning only"; three models in the table; windows labeled 1 to 3; an expander with 12 tuning candidates.
6. Final test tab: banner "scored once"; only Ridge and Seasonal Naive; a line saying the refit model is not evaluated.
7. By group and product: both models side by side; check the low group (Ridge worse on MAE, better on RMSE).
8. Actual vs predicted: a picture (hover shows no toolbar, no "Show data"); change the Demand group and Products filters and see it redraw; clearing all products shows a message.
9. Report and Model card tabs: a banner naming the source (agent or template); no links or images; no `report_source` text.
10. Switch the run in the sidebar to the other two local runs (`20261201-094833-5d2878`, older metrics schema 2.0.0; `20261126-171701-c72df7`, the demo run, whose reports show the fallback banners): both render without an error. A run without any Crew 2 file gets a clear message instead of the page; no such run exists locally, it is covered by tests.

## Forecast page and Home update (P-13 step 2, 2026-12-03)

| Check | Result |
|---|---|
| Actual sales | Only in the history part of one static picture (`charts.history_and_forecast`), 84 days of daily sums from the narrow aggregator (D-27). Every interactive chart, table and the download hold predictions only (tests; in the browser the picture has no chart toolbar) |
| Download | `RunArtifacts.prediction_bytes()` returns the file only if it passes `predictions()`; the page reads no file itself. The download is `forecast.csv` byte for byte, whatever the filters. The interactive tables have Streamlit's built-in export, which holds predictions only |
| Failed runs | `RunArtifacts.validation()`: a forecast from a Flow that failed, did not finish, did not pass Gate 2, has an unreadable report or another run's report, or from a Crew 2 that reports failure, is neither shown nor offered. A run made without the Flow is shown with a "not validated" warning |
| Agent and error text on Home | Flow errors and warnings go through `plain_markdown` |
| Model file | Not loaded (test) |

**Real-browser check** (Chrome, fresh server, run `20261201-134501-fbe260`, opened directly at `/forecast`): header, filters, picture with the divider and shaded forecast region (dark theme), daily and 28-day views, detailed table, download button and the Home page's Flow section. The category filter FOODS showed 13 products and 716.8 units, equal to a direct sum of `forecast.csv`. Two cosmetic faults that no test had seen were fixed, each now tested: the 28-day bar chart hid every other product name and truncated the rest, and the daily line had points in another color. The download button was not clicked in the browser; its bytes are covered by tests.

**Open, not changed here:** the run picker takes a run's status from Crew 1's report only, so a Flow run that failed after Crew 1 is listed as "completed" and can be the default (the Forecast and Home pages flag it); the Model Evaluation page does not yet warn about a run that failed validation.

### Manual checklist, Forecast page and Home
1. Open `http://localhost:8503/forecast` on a fresh server: header with Ridge, the model version and 23 May 2016 to 19 June 2016; a green note that the Flow ended and Gate 2 passed.
2. 20 of 20 products, 953.6 predicted units, 34.1 per day.
3. Remove HOBBIES and HOUSEHOLD from Category: 13 products, 716.8 units, 25.6 per day.
4. The history picture: sales left of the dotted line, forecast shaded right of it; hovering shows no "Show data".
5. Switch View to "28-day total": every product name is readable.
6. Download `forecast.csv`: columns `run_id` to `model_version`, no actual sales.
7. Select `20261201-094833-5d2878`: a "not validated by the Flow" warning.
8. Home: Crew 2 in the diagram, the Flow result, three passed gates, Crew 2 outputs.

## Text filter for saved texts (`plain_markdown`), 2026-12-04

Two faults in the filter added by the phase gate after P-10, both fixed:

| Fault | Effect | Fix |
|---|---|---|
| Text after a citation was read as a link target | The screen dropped content of correct files: `29.0% [F53] (2.63 [F51] vs 2.04 [F52])` showed as `29.0% F53`, `[F77] (FOODS_1_015)` lost the product, `[F14][F15]` lost the second citation | A target must follow with no space (the Markdown rule); a citation is never a link text to unwrap or a `[ref]` target |
| A link definition inside a quote or list item was not removed | With a protocol-relative address it made a clickable link (confirmed with a Markdown parser) | After the removal rules, no `](` and no `]:` is left outside code blocks, so no link, image or definition can form |

Also tightened: code blocks are left unchanged only when opened by exactly three backticks and the text has no `~~~` or HTML block; otherwise the whole text is cleaned.

**Checks:** the three real report files are displayed identically to the saved text; tests with a Markdown parser cover named hostile cases and 40,000 random combinations (400,000 more were run once by hand); no link or image resulted. The tests use the CommonMark rules of `markdown-it`, not the browser's renderer, so the browser check below is the second line of evidence. No run file was changed.

## Phase gate before the UI/UX redesign and Agent 7, 2026-12-04

Required by `CLAUDE.md` and D-16 (amended 2026-12-04) before the first UI code PR; closes BLK-01 and BLK-02.

**Scope:** everything on `dev` not yet on `main` (`origin/main...dev` at `bb6d44e`): #46 to #56, about 5,700 changed lines of code and tests: the Model Evaluation and Forecast pages, checked Crew 2 file access in `run_artifacts.py`, the narrow aggregator `run_series.py` (D-27), the page folder move, both crews on Home, fictional names (D-28), the saved-text filter fix. **Method:** the `security-review` skill (first use in a gate) over the full diff, with its false-positive filter (findings below confidence 8 dropped), plus the checks below. Severity policy as before (D-26).

| Area | Check | Result |
|---|---|---|
| Code review (`security-review` skill) | Injection, path traversal, deserialization, XSS through `st.markdown`/`st.iframe`, secrets, data exposure, in every changed `app/` and `src/` file | **No high or medium finding.** One low candidate (confidence 2 of 10, filtered out): the EDA page's active-content pattern misses some HTML spellings (`<svg/onload=...>`, entity-encoded `javascript:`, `<meta http-equiv>`). Exploiting it needs write access to a local run folder, and the report is written by escaping Python, not by the LLM. Already accepted risk 3 of the previous gate and backlog DT-019 (hardening later) |
| EDA display copy (`app/eda_display.py`, #54) | The check runs on the original report, a modified copy is embedded | Safe: every insertion is a fixed tag, a hard-coded name through `html.escape`, base64 image data or text already in the original; no new active content can form |
| Actual sales (T-04, D-27) | Interactive charts, tables, tooltips, downloads | Actual sums only in two static pictures (`st.pyplot`); every interactive chart and table holds predictions, metrics or EDA aggregates; `run_series.py` is the only reader (symlink and outside-path refusal, 120-day cap), imported only by two pages |
| Files and pickle | `NEVER_READ`, `model.joblib`, file access in `app/` | Unchanged; no `joblib`, `pickle`, `eval`, `open(` or `read_csv` in `app/` |
| Agent text | Rendering of `insights.md`, `evaluation_report.md`, `model_card.md` | Through `plain_markdown`/`named_markdown`; no `unsafe_allow_html`, no `st.html` |
| Run ids and links | Run picker, query parameters | No `st.query_params`; run ids from the listed folders and re-checked before use |
| Dependencies (BLK-01) | `pip-audit` through `uvx` on the locked set (`uv export --frozen`), no change to `pyproject.toml` or `uv.lock` | Only `chromadb` 1.5.9, see the table below. `chromadb` 1.5.9 is the latest release (PyPI, checked 2026-12-04), so no fixed version exists; `crewai` pins `chromadb~=1.5.9` |
| Tests | Full suite on Lilach's Windows machine with the M5 files | **1,244 passed, 1 skipped**, ruff clean; the end-to-end tests ran on the real data |

### `chromadb` advisories (re-audit, D-24)

The "five" of D-24 are four advisories; `pip-audit` lists PYSEC-2026-311 twice (two affected components). All four are in Chroma's **server** mode: its HTTP API and its authorization providers.

| ID (aliases) | What | Reachable in embedded in-memory mode? |
|---|---|---|
| PYSEC-2026-311 (GHSA-f4j7-r4q5-qw2c, CVE-2026-45829) | Pre-authentication code injection through a model repository with `trust_remote_code` sent to the server API | No: needs the HTTP server and `trust_remote_code`; neither is used |
| PYSEC-2026-3814 (GHSA-36p7-vc44-83pf, CVE-2026-45833) | Authenticated code injection, same mechanism, collection API | No: same reason |
| PYSEC-2026-3815 (GHSA-xph7-9rjv-w5fr, CVE-2026-45831) | `SimpleRBACAuthorizationProvider` ignores tenant and collection scope | No: server authorization only |
| PYSEC-2026-3813 (GHSA-2wm9-hf6c-p5cr, CVE-2026-45830) | Any authenticated user can access any tenant's collections | No: server authorization only |

**Outcome:** accept (D-24 updated). The Agent 7 plan may use Chroma only embedded and in memory (`EphemeralClient`), never a server or `HttpClient`, never `trust_remote_code`; the guard tests of plan section 4 come with the first RAG code. A new advisory reachable in embedded mode stops Chroma (fallback: numpy).

### Findings and fixes

| # | Finding | Fix | Regression |
|---|---|---|---|
| 1 | Test portability (not a security finding): two tests failed on Windows without Developer Mode, because they create symbolic links (WinError 1314), so the gate could not pass on Lilach's machine | `tests/conftest.py`: `symlink_or_skip` (the test about refusing symlinks skips with the reason where links cannot be made) and `link_without_copy` (the real-data ingestion test uses a hard link instead, so it still runs on Windows) | The two tests themselves |
| 2 | Test portability: the seven real-server deep-link tests (`tests/e2e/test_app_deep_links.py`) always skipped on Windows, because they looked for `streamlit` next to Python and Windows names it `streamlit.exe`; the deep-link check had never run on Lilach's machine | The test accepts either name | The seven tests now run and pass on Windows |

**Accepted risks:** unchanged from the previous gate (CrewAI output store, absolute paths in failure reasons, EDA iframe, `chromadb`).

### Limitations

- A code review and scans, not a penetration test; no new real-browser session (the pages were checked in a browser when they were built, see the sections above).
- No paid run was made; the network claim rests on the tests' guard and the real Flow run of 2026-12-01.
