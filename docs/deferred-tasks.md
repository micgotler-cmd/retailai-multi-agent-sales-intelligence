# Backlog: Flagged and Deferred Tasks

The one list of open bugs, fixes, improvements, technical debt and missing work. Written 2026-12-04 against `dev` at `ab0606e` (#55). Order of work: [remaining-mvp-plan.md](remaining-mvp-plan.md). Component status: [progress.md](progress.md). Requirements are not redefined here ([project-specification.md](project-specification.md)); decisions live in [decisions.md](decisions.md).

**Status.** Items `DT-*` are **deferred until Agent 7 and RAG are completed and integrated** (D-16). Items `BLK-*` are **flagged, not deferred**: they can block Agent 7 or RAG, or carry a data-terms, schedule or process risk that waiting would worsen. No open **critical** security or data-integrity defect is known; BLK-01 (dependency advisories), BLK-02 (unreviewed code) and BLK-07 (data terms against a deliverable) are the highest risks.

**Class:** Mandatory (required by the brief, the team specification or a project rule) · Recommended · Optional. **Severity:** impact if left as it is. **Priority:** P1 needed before submission · P2 before the final release · P3 when time allows · P4 optional.

**Keeping it current:** add new findings here with the next free number; when an item is done, change its status, name the PR and move it to the "Done" list; never reuse a number.

## Flagged: handle now (6)

| ID | Title | Class | Severity | When |
|---|---|---|---|---|
| [BLK-03](#blk-03) | Agent 7 design decisions open | Mandatory | High | Before Agent 7 code |
| [BLK-04](#blk-04) | No instructor confirmation of the extension | Mandatory | High | Now |
| [BLK-05](#blk-05) | Integration points Agent 7 will break or trip | Mandatory | Medium | Inside the Agent 7 work |
| [BLK-06](#blk-06) | Validated run and demo evidence exist on one computer only | Recommended | Medium | Before Agent 7 evaluation |
| [BLK-07](#blk-07) | Brief wants artifacts in the repository; data terms forbid part of them | Mandatory | High | Decide now; apply before submission |
| [BLK-08](#blk-08) | No cut-off date for Agent 7 while mandatory work waits | Recommended | High | Now |

## Deferred: index (42)

**Mandatory requirements still open**

| ID | Title | Class | Severity | Priority |
|---|---|---|---|---|
| [DT-001](#dt-001) | Run History / Logs screen is missing | Mandatory | High | P1 |
| [DT-002](#dt-002) | Pipeline execution and dataset selection are not in the UI | Mandatory | Medium | P1 (decision) |
| [DT-003](#dt-003) | Presentation and demo video | Mandatory | High | P1 |
| [DT-004](#dt-004) | Final README and documentation | Mandatory | Medium | P1 |
| [DT-005](#dt-005) | Submission checks | Mandatory | Medium | P1 |
| [DT-006](#dt-006) | Final security review and regression test | Mandatory | High | P1 |
| [DT-007](#dt-007) | End-to-end validation of the complete system | Mandatory | High | P1 |
| [DT-008](#dt-008) | Release `dev` into `main` | Mandatory | Medium | P1 |

**Known bugs and UI/UX improvements**

| ID | Title | Class | Severity | Priority |
|---|---|---|---|---|
| [DT-009](#dt-009) | Forecast of a run the Flow never checked can be downloaded | Recommended | Medium | P2 |
| [DT-010](#dt-010) | Broken or foreign Crew 2 report counts as merely 'unchecked' | Recommended | Medium | P2 |
| [DT-011](#dt-011) | Forecast says 'The Flow ended SCIENTIST_DONE' for an unfinished run | Recommended | Low | P2 |
| [DT-013](#dt-013) | Data Quality 'Period' value is cut off | Recommended | Low | P3 |
| [DT-014](#dt-014) | 'No run found' message suggests Crew 1 only | Recommended | Low | P3 |
| [DT-015](#dt-015) | Raw codes in Home's error and warning texts | Recommended | Low | P3 |
| [DT-016](#dt-016) | Two EDA report pictures keep codes or no labels | Recommended | Low | P3 |
| [DT-017](#dt-017) | 'Synthetic' and 'fictional' used for the same names | Recommended | Low | P3 |
| [DT-018](#dt-018) | EDA page shows the two product charts twice | Recommended | Low | P3 |

**Security and reliability**

| ID | Title | Class | Severity | Priority |
|---|---|---|---|---|
| [DT-019](#dt-019) | EDA iframe safety net and its trust assumptions | Recommended | Low | P2 |
| [DT-020](#dt-020) | CrewAI keeps task outputs outside the run folder | Recommended | Low | P2 |
| [DT-021](#dt-021) | Failure reasons can contain absolute paths | Recommended | Low | P3 |
| [DT-022](#dt-022) | Branch rules require no approving review | Recommended | Low | P3 |

**Testing gaps**

| ID | Title | Class | Severity | Priority |
|---|---|---|---|---|
| [DT-023](#dt-023) | No CI workflow | Recommended | Medium | P2 |
| [DT-024](#dt-024) | Browser behavior not verified | Recommended | Low | P2 |
| [DT-025](#dt-025) | Network guard copied across test files | Recommended | Low | P3 |
| [DT-026](#dt-026) | Text-filter tests rely on a transitive dependency | Recommended | Low | P3 |

**Technical debt**

| ID | Title | Class | Severity | Priority |
|---|---|---|---|---|
| [DT-027](#dt-027) | Settings that nothing uses, and misleading example values | Recommended | Low | P3 |
| [DT-028](#dt-028) | Guide HTML cannot be regenerated from the repository | Recommended | Low | P2 |
| [DT-029](#dt-029) | Old branches and a second worktree | Recommended | Low | P3 |
| [DT-030](#dt-030) | Streamlit keeps old modules after a pull | Recommended | Low | P3 |

**Documentation**

| ID | Title | Class | Severity | Priority |
|---|---|---|---|---|
| [DT-031](#dt-031) | Stale entries in the progress tracker | Recommended | Low | P2 |
| [DT-032](#dt-032) | Stale statements in design and review documents | Recommended | Low | P2 |
| [DT-033](#dt-033) | Open items and statuses not maintained | Recommended | Low | P2 |
| [DT-034](#dt-034) | Item means differ between the selection table and the EDA | Recommended | Low | P3 |

**Improvements**

| ID | Title | Class | Severity | Priority |
|---|---|---|---|---|
| [DT-035](#dt-035) | Agent 3 often falls back to template insights | Recommended | Medium | P3 |
| [DT-036](#dt-036) | Report and model card wording | Recommended | Low | P2 |
| [DT-037](#dt-037) | Forecast quality and uncertainty | Optional | Low | P4 |
| [DT-038](#dt-038) | LLM usage accounting limits | Optional | Low | P4 |
| [DT-043](#dt-043) | UI/UX redesign: from analytical report to decision support | Recommended | Medium | Part 1 now, part 2 after Agent 7 (D-16 amended) |

**Missing optional functionality**

| ID | Title | Class | Severity | Priority |
|---|---|---|---|---|
| [DT-039](#dt-039) | Recommendations screen and Home update for Agent 7 | Optional | Medium | P2 after Agent 7 |
| [DT-040](#dt-040) | LocalRepository and Supabase | Optional | Low | P4 |
| [DT-041](#dt-041) | Cloud deployment | Optional | Low | P4 |
| [DT-042](#dt-042) | Promotions analysis, weak periods, discount simulator | Optional | Low | P4 |

## Flagged items

<a id="blk-01"></a>

### BLK-01: `chromadb` security re-audit not run

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · High · Before RAG code · **Flagged, not deferred** · **Done 2026-12-04 (phase gate, #58)** |
| Affected | `pyproject.toml`/`uv.lock` (transitive `chromadb` 1.5.9), `docs/security-reviews.md` |
| Current → expected | Five advisories accepted in D-24 (last audit 2026-12-01); the re-audit approved on 2026-12-02 was never run; advisory IDs are not recorded. Expected: re-audited, IDs and reachability recorded, then accept, upgrade or replace. |
| Reproduce | n/a |
| Approach | `uv export --frozen` to a scratch file, `uvx pip-audit -r <file>`; plan section 4. No lockfile change without approval. |
| Dependencies and risks | Network access; a new advisory reachable in embedded mode stops Chroma (fallback: numpy). |
| Acceptance and tests | IDs, affected and fixed versions and reachability in security-reviews.md; D-24 updated; guard tests (no server, no `trust_remote_code`, telemetry off). |
| References | D-16 precondition, D-24, accepted risk 4 |

<a id="blk-02"></a>

### BLK-02: Phase gate before Agent 7 neither run nor waived

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · High · Before Agent 7 code · **Flagged, not deferred** · **Done 2026-12-04 (phase gate, #58)** |
| Affected | All code since the gate after P-10: #47 to #55 (forecast screens, narrow actual-sales reader, names, text filter) |
| Current → expected | `CLAUDE.md` requires a security review and an end-to-end test before a new phase. Last gate: 2026-12-01. Expected: gate run and passed, or a waiver by both developers recorded in D-16. |
| Reproduce | n/a |
| Approach | Run the gate on `dev`, or record the waiver with what it leaves unreviewed. The `security-review` skill has not been used in any gate so far. |
| Dependencies and risks | Findings could change code Agent 7 builds on (`plain_markdown`, `run_artifacts`). |
| Acceptance and tests | A dated section in security-reviews.md, or the waiver text in D-16. |
| References | D-16, D-26, DT-006 |

<a id="blk-03"></a>

### BLK-03: Agent 7 design decisions open

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · High · Before Agent 7 code · **Flagged, not deferred** |
| Affected | `src/rag/`, `knowledge/` (both empty), `src/utils/config.py`, `.env.example` |
| Current → expected | D-14 (backend), T-14 (which item), T-21 (embedding model) and plan section 9 rows B and D to L are undecided; `OPENAI_EMBEDDING_MODEL` is in `.env.example` but not loaded. Declaring `chromadb`/`openai` as direct dependencies changes the lockfile. |
| Reproduce | n/a |
| Approach | Decide with both developers and record in decisions.md; agree the cut point (spec 4-6 h, plan about 12 h). |
| Dependencies and risks | Paid verification of the embedding model needs approval. |
| Acceptance and tests | Decisions recorded; settings loaded and tested. |
| References | D-14, T-14, T-21, P-11, P-12 |

<a id="blk-04"></a>

### BLK-04: No instructor confirmation of the extension

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · High · Now · **Flagged, not deferred** |
| Affected | Submission as a whole |
| Current → expected | T-08 asks whether Agent 7, RAG and Supabase are acceptable; due before week 3, no answer recorded. Expected: answer recorded. |
| Reproduce | n/a |
| Approach | Ask; ask DT-002 (run button) and BLK-07 (artifacts) in the same message. |
| Dependencies and risks | A 'no' or a condition would change the priority set by D-16. |
| Acceptance and tests | Answer recorded in decisions.md. |
| References | T-08, spec section 17 |

<a id="blk-05"></a>

### BLK-05: Integration points Agent 7 will break or trip

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · Medium · Inside the Agent 7 work · **Flagged, not deferred** |
| Affected | `app/crew_status.py`, `src/flows/budget.py`, `src/flows/retailai_flow.py`, Flow and e2e tests, page lists in `tests/app/` |
| Current → expected | Home adds up `crew1` and `crew2` only, so Agent 7 usage in the Flow budget would show a false 'totals differ' warning; `FlowBudget` has no `agent7` minimum; tests assume `recommendation_status == "not_run"`; the Flow's `_stage` wrapper is unsafe after Gate 2. |
| Reproduce | Add Agent 7 usage to a Flow report and open Home. |
| Approach | Handle in the Agent 7 PRs: switch off by default, own error handling, extend the Home totals. |
| Dependencies and risks | A failure after Gate 2 must never invalidate the forecast. |
| Acceptance and tests | Tests with Agent 7 on and off; Home shows its usage without a false warning; display-name and safe-text tests cover any new page. |
| References | agent7-handover.md, plan sections 7 and 12 |

<a id="blk-06"></a>

### BLK-06: Validated run and demo evidence exist on one computer only

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Medium · Before Agent 7 evaluation · **Flagged, not deferred** |
| Affected | `artifacts/runs/20261201-134501-fbe260` (local, git-ignored) |
| Current → expected | Run folders are not in Git. Lilach cannot evaluate Agent 7 on it, and losing this computer loses the demo run. Expected: a backup and an agreed way to get a validated run. |
| Reproduce | `git ls-files artifacts` shows only `.gitkeep`. |
| Approach | Back the folder up privately (not to the public repository), or approve a paid run on Lilach's machine. |
| Dependencies and risks | T-04: the folder holds row-level M5 data. |
| Acceptance and tests | A restorable backup exists; the run for Agent 7 evaluation is named. |
| References | T-04, plan section 10 |

<a id="blk-07"></a>

### BLK-07: Brief wants artifacts in the repository; data terms forbid part of them

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · High · Decide now; apply before submission · **Flagged, not deferred** |
| Affected | `.gitignore` (`artifacts/*`), the eight artifacts; the repository is **public** |
| Current → expected | M-09/M-14 ask for artifacts saved in the repository; all run artifacts are git-ignored, and `clean_data.csv` and `features.csv` are row-level M5 data that T-04 forbids publishing. **Data-terms risk if they are committed.** Expected: an agreed, compliant way to deliver artifacts. |
| Reproduce | n/a |
| Approach | Ask the instructor. Options: commit only aggregate artifacts and describe the rest; or deliver row-level files privately. Check `model.joblib` too. |
| Dependencies and risks | Committing row-level data cannot be undone in a public repository. |
| Acceptance and tests | Decision recorded under T-07; a test or check that no row-level file is tracked. |
| References | M-09, M-14, T-04, T-07 |

<a id="blk-08"></a>

### BLK-08: No cut-off date for Agent 7 while mandatory work waits

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · High · Now · **Flagged, not deferred** |
| Affected | Roadmap |
| Current → expected | Agent 7 (optional) now precedes M-23, M-14 and the final M-15; the submission date is not recorded (T-19). Expected: a date after which Agent 7 is merged as far as it works or left out. |
| Reproduce | n/a |
| Approach | Both developers set submission and cut-off dates. |
| Dependencies and risks | The specification says an extension must never endanger mandatory items. |
| Acceptance and tests | Dates recorded in the roadmap. |
| References | D-16, T-19 |

## Mandatory requirements still open

<a id="dt-001"></a>

### DT-001: Run History / Logs screen is missing

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · High · P1 · Deferred until Agent 7 and RAG are integrated |
| Affected | New `src/repositories/run_history.py`, new page in `app/views/`, `app/streamlit_app.py` |
| Current → expected | No screen lists runs, errors or artifact links. Expected: the approved design: all runs, the selected run's status, timeline, gates and manifest, a redacted log, artifact list with allowlisted downloads. |
| Reproduce | Sidebar has no such page. |
| Approach | Follow the two-PR plan's screen design and the D-12 amendment: read-only; explicit allowlist; downloaded logs redacted like displayed ones; no unredacted path; reports and JSON checked for secrets, restricted data and local paths; no forecast download from unvalidated runs; missing is not zero; label `flow.log` times (local) apart from UTC. |
| Dependencies and risks | After Agent 7: add `recommendation.json` to the allowlist deliberately. Log text is free text and may carry data values: redact again and cap lines. |
| Acceptance and tests | AppTests for completed, failed, interrupted, running and non-Flow runs; missing, broken, oversized and wrong-run files; unsafe log text; the allowlist; no run file modified; browser check. |
| References | M-23, D-12 amendment, P-13 |

<a id="dt-002"></a>

### DT-002: Pipeline execution and dataset selection are not in the UI

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · Medium · P1 (decision) · Deferred until Agent 7 and RAG are integrated |
| Affected | `app/views/home.py` |
| Current → expected | Home shows status and commands only. The team specification (section 11) lists 'supported dataset selection, pipeline execution, and status'; the instructor brief does not ask for it. Expected: confirmed as not needed, or built. |
| Reproduce | Open Home. |
| Approach | Confirm with the instructor. If built: explicit user confirmation before spending, budget limits, duplicate-run prevention, progress reporting; its own plan. |
| Dependencies and risks | Spends API money; concurrency; the Flow runs one run per process. |
| Acceptance and tests | Decision recorded; if built, tests with a fake LLM for every safeguard. |
| References | M-23, spec section 11, D-29 |

<a id="dt-003"></a>

### DT-003: Presentation and demo video

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · High · P1 · Deferred until Agent 7 and RAG are integrated |
| Affected | Slides, video, `docs/project-presentation-guide-he.md` |
| Current → expected | Not started. Expected: 10-12 slides and a demo of at most 5 minutes describing the complete system. |
| Reproduce | n/a |
| Approach | Use the guide's slide order and script after updating it; screenshots stay out of Git. |
| Dependencies and risks | Needs the final system and a validated run (BLK-06). Aggregates, charts and forecasts only. |
| Acceptance and tests | Both deliverables reviewed by both developers. |
| References | M-14, P-17, T-04, D-27 |

<a id="dt-004"></a>

### DT-004: Final README and documentation

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · Medium · P1 · Deferred until Agent 7 and RAG are integrated |
| Affected | `README.md`, Hebrew guide (`.md` and `.html`), `project-plan-simple.html`, `architecture.md` |
| Current → expected | Accurate for `dev` at #55; will not describe Agent 7, Run History or Recommendations. Expected: the complete system, verified from a fresh clone. |
| Reproduce | n/a |
| Approach | Update after the other items; repeat the fresh-clone check (`uv sync --frozen`, tests, ruff, no key). |
| Dependencies and risks | Depends on DT-001, Agent 7, DT-031. |
| Acceptance and tests | Fresh-clone result recorded; no statement about missing parts that exist, or the reverse. |
| References | M-15, #53 |

<a id="dt-005"></a>

### DT-005: Submission checks

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · Medium · P1 · Deferred until Agent 7 and RAG are integrated |
| Affected | Repository |
| Current → expected | Clean-machine reproduction with data, supplementary PDF and deployment target are unchecked. (M-12 is met today: merged PRs authored by both developers.) |
| Reproduce | n/a |
| Approach | Checklist run by the developer who did not write the instructions. |
| Dependencies and risks | T-10: the PDF is not in the repository. |
| Acceptance and tests | Each check ticked with date. |
| References | M-12, M-15, T-10, T-15 |

<a id="dt-006"></a>

### DT-006: Final security review and regression test

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · High · P1 · Deferred until Agent 7 and RAG are integrated |
| Affected | Whole code base, including Agent 7, D-27, D-28 and the text filter |
| Current → expected | Last gate predates the forecast screens. Expected: a full gate on the final code. |
| Reproduce | n/a |
| Approach | Security review (use the `security-review` skill if available), full suite, dependency audit, fresh clone. |
| Dependencies and risks | Findings block the release (D-26 severity policy). |
| Acceptance and tests | Dated section in security-reviews.md; no open high or medium finding. |
| References | D-26, P-16 |

<a id="dt-007"></a>

### DT-007: End-to-end validation of the complete system

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · High · P1 · Deferred until Agent 7 and RAG are integrated |
| Affected | Flow, both crews, Agent 7, app |
| Current → expected | The only real Flow run predates the later screens and Agent 7. |
| Reproduce | n/a |
| Approach | Fake-LLM end-to-end on real data, then one real run approved by both developers; re-inspect accepted risk 1; record usage and network. |
| Dependencies and risks | Paid; a new run changes the demo numbers, so update DT-003 and DT-004 after it. |
| Acceptance and tests | Run record and human review of report and model card. |
| References | P-16, M-07, M-20 |

<a id="dt-008"></a>

### DT-008: Release `dev` into `main`

| Field | Content |
|---|---|
| Class · severity · priority · status | Mandatory · Medium · P1 · Deferred until Agent 7 and RAG are integrated |
| Affected | `main` |
| Current → expected | Nothing since #46 is released. |
| Reproduce | `git log origin/main..origin/dev` |
| Approach | PR `dev` to `main` after DT-006 and DT-007, with the other developer's approval. |
| Dependencies and risks | Brief reviewers may look at `main` (default branch). |
| Acceptance and tests | `main` holds the submitted version; histories aligned. |
| References | D-23 |

## Known bugs and UI/UX improvements

<a id="dt-009"></a>

### DT-009: Forecast of a run the Flow never checked can be downloaded

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Medium · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | `app/views/forecast.py` |
| Current → expected | A non-Flow run shows a 'Not validated by the Flow' warning but still offers the table export and `forecast.csv`. Expected (D-12 amendment): no download from unvalidated runs; confirm first whether it covers this page. |
| Reproduce | Select run `20261201-094833-5d2878`, open Forecast. |
| Approach | Decide, then gate the button (and the table's built-in export) on `review().approved`. |
| Dependencies and risks | The two older local runs lose their download. |
| Acceptance and tests | AppTest per review state; the download exists only for approved runs. |
| References | D-12 amendment, #53 |

<a id="dt-010"></a>

### DT-010: Broken or foreign Crew 2 report counts as merely 'unchecked'

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Medium · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | `RunArtifacts.validation()` in `src/repositories/run_artifacts.py` |
| Current → expected | For a non-Flow run with an unreadable `crew2_report.json`, or one naming another run, `validation()` returns `unchecked`, so Forecast shows and offers the file; `review()` says `unvalidated`. Expected: one consistent, refusing answer. |
| Reproduce | Verified 2026-12-04 on a temporary folder holding only such a report. |
| Approach | Base `validation()` on `report_file()`; treat unreadable and foreign as failed. |
| Dependencies and risks | Changes shared behavior of Forecast and Home. |
| Acceptance and tests | Unit tests for both cases; Forecast shows nothing for them. |
| References | found while writing this backlog |

<a id="dt-011"></a>

### DT-011: Forecast says 'The Flow ended SCIENTIST_DONE' for an unfinished run

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | `RunArtifacts.validation()` |
| Current → expected | Expected wording: the Flow has not finished (as Model Evaluation says). |
| Reproduce | Open Forecast on a run whose Flow report is not final. |
| Approach | Reuse the wording of `review()`. |
| Dependencies and risks | None. |
| Acceptance and tests | Test of the message. |
| References | K-2, #53 |

<a id="dt-012"></a>

### DT-012: Data Quality, EDA and Business Insights do not say whether the run is validated

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Medium · P2 · Deferred until Agent 7 and RAG are integrated · **Done 2026-12-04 (redesign E-3, `feature/ui-header-badge`)** |
| Affected | `app/views/data_quality.py`, `eda.py`, `insights.py` |
| Current → expected | A failed or unfinished run can be read on these pages without any warning (Home, Forecast and Model Evaluation warn). |
| Reproduce | Select a failed run, open Business Insights. |
| Approach | Show the `review()` banner on every page, worded for that page's content. |
| Dependencies and risks | Avoid presenting a template fallback warning as a failure. |
| Acceptance and tests | AppTest per state and page. |
| References | found while writing this backlog; #53 |

<a id="dt-013"></a>

### DT-013: Data Quality 'Period' value is cut off

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | `app/views/data_quality.py` |
| Current → expected | The metric shows '2011-01-29 to 2016-05...' in a narrower window. |
| Reproduce | Open Data Quality at about 1570 px width or less. |
| Approach | Wider column or a caption instead of a metric. |
| Dependencies and risks | None. |
| Acceptance and tests | Browser check at two widths. |
| References | K-4 |

<a id="dt-014"></a>

### DT-014: 'No run found' message suggests Crew 1 only

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | `app/common.py` (`no_runs_message`) |
| Current → expected | It suggests the Data Analyst Crew alone, which gives no forecast and no Flow validation. Expected: suggest the Flow command first. |
| Reproduce | Start the app with an empty runs folder. |
| Approach | Show the Flow command; keep the approval note. |
| Dependencies and risks | Both commands cost money. |
| Acceptance and tests | AppTest. |
| References | fresh-clone check, #53 |

<a id="dt-015"></a>

### DT-015: Raw codes in Home's error and warning texts

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | `app/views/home.py` |
| Current → expected | Flow notes, crew problems and tool failures show codes without display names. |
| Reproduce | Open a run whose problems mention a product. |
| Approach | Pass them through `annotate` after the safe filter, or keep codes on purpose for diagnosis (decide). |
| Dependencies and risks | Diagnostics must stay exact. |
| Acceptance and tests | Test either way. |
| References | K-6, D-28 |

<a id="dt-016"></a>

### DT-016: Two EDA report pictures keep codes or no labels

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | `src/data/eda.py`, `app/eda_display.py` |
| Current → expected | The monthly chart's legend shows codes (explained in a caption); the price chart has no product labels at all. |
| Reproduce | Open Exploratory Data Analysis. |
| Approach | A legend in the generator, which needs a new run; the generator must stay free of display names (D-28). |
| Dependencies and risks | Changes a pipeline artifact. |
| Acceptance and tests | Report test; new run approved. |
| References | K-5, #54 |

<a id="dt-017"></a>

### DT-017: 'Synthetic' and 'fictional' used for the same names

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | Home and EDA expander titles, the EDA table column header |
| Current → expected | Notes say 'fictional'; titles say 'synthetic'. Expected: one word. |
| Reproduce | Open Home. |
| Approach | Rename titles. |
| Dependencies and risks | Tests match on the titles. |
| Acceptance and tests | Updated tests. |
| References | D-28 |

<a id="dt-018"></a>

### DT-018: EDA page shows the two product charts twice

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | `app/views/eda.py` |
| Current → expected | 'Products by name' repeats the two report pictures that are now drawn with names. |
| Reproduce | Open Exploratory Data Analysis. |
| Approach | Drop one of the two (the interactive pair has hover values). |
| Dependencies and risks | None. |
| Acceptance and tests | AppTest; browser check. |
| References | #52, #54 |

## Security and reliability

<a id="dt-019"></a>

### DT-019: EDA iframe safety net and its trust assumptions

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | `app/views/eda.py`, `app/eda_display.py`, security-reviews.md |
| Current → expected | The active-content pattern checks the original report; the app then embeds a copy it modified. The recorded assumption 'written only by `run_eda`' predates this. Expected: assumptions updated, check applied to what is embedded. |
| Reproduce | n/a |
| Approach | Run the pattern on the displayed copy too; update accepted risk 3. |
| Dependencies and risks | The pattern is not a sanitizer. |
| Acceptance and tests | Test that an active displayed copy is refused. |
| References | accepted risk 3, #54 |

<a id="dt-020"></a>

### DT-020: CrewAI keeps task outputs outside the run folder

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | `~/Library/Application Support/RetailAI/` |
| Current → expected | Outside run isolation and redaction; must be re-inspected after every real run, including Agent 7 runs. |
| Reproduce | Inspect the SQLite file after a run. |
| Approach | Re-inspect; delete if needed; revisit if CrewAI can turn it off. |
| Dependencies and risks | Policy text would enter this store with Agent 7. |
| Acceptance and tests | Inspection recorded per run. |
| References | accepted risk 1 |

<a id="dt-021"></a>

### DT-021: Failure reasons can contain absolute paths

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | Tool failure reasons, reports, logs |
| Current → expected | Only if a developer passes absolute folders; the text reaches the LLM and reports. |
| Reproduce | Run a command with an absolute missing folder. |
| Approach | Make paths relative in reasons; DT-001 must not offer such text in downloads. |
| Dependencies and risks | None. |
| Acceptance and tests | Test with an absolute path. |
| References | accepted risk 2 |

<a id="dt-022"></a>

### DT-022: Branch rules require no approving review

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | GitHub ruleset `protect-main-and-dev` |
| Current → expected | Required approvals: 0; some PRs were merged by their author; D-18 (review by the other developer) is still 'Proposed'. |
| Reproduce | `gh api repos/{owner}/{repo}/rulesets` |
| Approach | Set 1 required approval and mark D-18 approved. |
| Dependencies and risks | Remote setting: needs both developers' approval. |
| Acceptance and tests | Ruleset shows 1. |
| References | D-18, D-23 |

## Testing gaps

<a id="dt-023"></a>

### DT-023: No CI workflow

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Medium · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | `.github/workflows/ci.yml` (missing) |
| Current → expected | Tests and ruff are run by hand; testing-strategy.md assumes CI. |
| Reproduce | `ls .github` |
| Approach | `uv sync --frozen`, ruff, pytest on PRs into `dev` and `main`; read-only token, no secrets, no data; actions pinned by commit. |
| Dependencies and risks | Needs both developers' approval. Real-data tests skip. |
| Acceptance and tests | A green run on a PR. |
| References | P-18 |

<a id="dt-024"></a>

### DT-024: Browser behavior not verified

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | App and guide |
| Current → expected | Never clicked: the forecast download button. Test-only: the plain 'Validated run' banner, Home's failed-crew states. Hostile text was checked in the browser with one document. Guide HTML not fully proofread; PDF export and light mode untried. |
| Reproduce | n/a |
| Approach | A manual checklist before the demo. |
| Dependencies and risks | None. |
| Acceptance and tests | Checklist with results in security-reviews.md. |
| References | #47-#55 |

<a id="dt-025"></a>

### DT-025: Network guard copied across test files

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | Six files under `tests/integration` and `tests/e2e` |
| Current → expected | Expected: one shared fixture, also used by Agent 7 tests. |
| Reproduce | n/a |
| Approach | Move to `conftest.py`. |
| Dependencies and risks | Must not weaken any copy. |
| Acceptance and tests | All tests pass; a test that the guard blocks. |
| References | remaining-mvp-plan.md |

<a id="dt-026"></a>

### DT-026: Text-filter tests rely on a transitive dependency

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | `tests/app/test_plain_markdown.py`, `pyproject.toml` |
| Current → expected | `markdown-it-py` is used but not declared; its rules are not the browser's renderer. |
| Reproduce | n/a |
| Approach | Declare it as a dev dependency (lockfile change, needs approval). |
| Dependencies and risks | Lockfile change. |
| Acceptance and tests | Clean sync runs the tests. |
| References | K-9, #54 |

## Technical debt

<a id="dt-027"></a>

### DT-027: Settings that nothing uses, and misleading example values

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | `src/utils/config.py`, `.env.example` |
| Current → expected | `RANDOM_SEED` and `REPOSITORY_BACKEND` are loaded but not used (seed 42 is fixed in code); the fallback model is reachable only from tests; `STORE_ID` is read only by the inspection script; the example LLM caps (100 calls, 200,000 tokens) are far above the approved run caps (40, 150,000). |
| Reproduce | Search `src` for the names. |
| Approach | Use or remove each; put approved caps or a comment in the example. |
| Dependencies and risks | `.env` files of both developers. |
| Acceptance and tests | Config tests. |
| References | found while writing this backlog |

<a id="dt-028"></a>

### DT-028: Guide HTML cannot be regenerated from the repository

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | `docs/project-presentation-guide-he.html` |
| Current → expected | Built by a one-off script that is not committed (it also reuses the page's own style). |
| Reproduce | n/a |
| Approach | Commit a small build script, or generate the final HTML another way. |
| Dependencies and risks | `markdown-it-py` (DT-026). |
| Acceptance and tests | Running it reproduces the page. |
| References | K-10 |

<a id="dt-029"></a>

### DT-029: Old branches and a second worktree

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | Remote branches (more than 40 merged), local `docs/*`, `feature/agent7-rag`, worktree `../RetailAI-RAG` |
| Current → expected | Clutter; the worktree was clean with nothing unpushed on 2026-12-04. |
| Reproduce | `git branch -r` |
| Approach | Delete merged branches; remove the worktree without `--force`. |
| Dependencies and risks | Deletion needs approval; check Lilach does not use `feature/agent7-rag`. |
| Acceptance and tests | Only live branches remain. |
| References | parallel-session-handover.md |

<a id="dt-030"></a>

### DT-030: Streamlit keeps old modules after a pull

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | Developer setup |
| Current → expected | A running server can raise `AttributeError` after an update; documented in the README (restart). |
| Reproduce | Pull while the app runs. |
| Approach | Optionally add `watchdog` (dependency change). |
| Dependencies and risks | Lockfile change. |
| Acceptance and tests | n/a |
| References | #42 |

## Documentation

<a id="dt-031"></a>

### DT-031: Stale entries in the progress tracker

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | `docs/progress.md` |
| Current → expected | P-13 note still lists the run picker and Model Evaluation warning as open (fixed in #51 and #53); P-15 describes 136 tests; P-16 and 'Overall status' are old; old handover and next-action text remains. |
| Reproduce | Read the rows. |
| Approach | Rewrite the status rows; keep history. |
| Dependencies and risks | None. |
| Acceptance and tests | Matches `dev`. |
| References | D-22 |

<a id="dt-032"></a>

### DT-032: Stale statements in design and review documents

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | `architecture.md`, `testing-strategy.md`, `security-reviews.md` |
| Current → expected | architecture.md: state names 'a proposal', screens table says Home starts a run, spend-limit amount 'pending', Repository drawn as built; testing-strategy.md: tests run in CI; security-reviews.md (Forecast section): 'open, not changed' items since fixed. |
| Reproduce | Read the sections. |
| Approach | Correct, without rewriting dated records: add a note. |
| Dependencies and risks | None. |
| Acceptance and tests | Review by the other developer. |
| References | #50-#54 |

<a id="dt-033"></a>

### DT-033: Open items and statuses not maintained

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | `docs/decisions.md` |
| Current → expected | T-06 (collaborator) looks done but is listed open; D-18 'Proposed' though followed; T-19 (dates) empty; T-01 spend amount not recorded in architecture.md. |
| Reproduce | Read the open-items table. |
| Approach | Confirm each with both developers and update. |
| Dependencies and risks | Only developers know the facts. |
| Acceptance and tests | No resolved item listed open. |
| References | T-01, T-06, T-19, D-18 |

<a id="dt-034"></a>

### DT-034: Item means differ between the selection table and the EDA

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | `docs/data-and-ml.md` |
| Current → expected | For example 9.29 against 9.32 units per day; probably the EDA excludes closure days (not verified). |
| Reproduce | Compare the T-03 table with the EDA items table. |
| Approach | Verify and add one sentence. |
| Dependencies and risks | None. |
| Acceptance and tests | Explanation matches a recomputation. |
| References | K-8 |

## Improvements

<a id="dt-035"></a>

### DT-035: Agent 3 often falls back to template insights

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Medium · P3 · Deferred until Agent 7 and RAG are integrated |
| Affected | `src/data/insights_check.py`, Crew 1 task text |
| Current → expected | In the real Flow run all three attempts were rejected (22, 10, 5 problems); '25th' may be a false rejection; rejected drafts are not saved. |
| Reproduce | See the run's `insights_attempts.json`. |
| Approach | Ideas in P-19; save rejected text. |
| Dependencies and risks | Needs both developers and paid runs to judge. |
| Acceptance and tests | Fake-LLM tests plus approved real comparison. |
| References | P-19 |

<a id="dt-036"></a>

### DT-036: Report and model card wording

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Low · P2 · Deferred until Agent 7 and RAG are integrated |
| Affected | `src/ml/reports.py`, Agent 6 prompt |
| Current → expected | Interpretation restates metrics; low-demand trade-off and the backtest look-ahead are not stated; reproducibility and LLM wording mixed. The citation check cannot catch over-strong wording. |
| Reproduce | Read the report of the real run. |
| Approach | P-20 points; look-ahead sentence first. |
| Dependencies and risks | Templates only change new runs. |
| Acceptance and tests | Report tests; human review. |
| References | P-20, K-7, data-and-ml.md |

<a id="dt-037"></a>

### DT-037: Forecast quality and uncertainty

| Field | Content |
|---|---|
| Class · severity · priority · status | Optional · Low · P4 · Deferred until Agent 7 and RAG are integrated |
| Affected | `src/ml/` |
| Current → expected | No uncertainty range; one 28-day test; Ridge's chosen `alpha` is at the grid edge; MAE worse than the baseline for the low group and 7 of 20 products. |
| Reproduce | Model Evaluation, By group and product. |
| Approach | More backtest windows, intervals, intermittent-demand methods. |
| Dependencies and risks | **The test window has been seen: tuning against it would leak.** Needs new decisions and a new run. |
| Acceptance and tests | New evaluation protocol approved first. |
| References | D-04, T-16, T-23 |

<a id="dt-038"></a>

### DT-038: LLM usage accounting limits

| Field | Content |
|---|---|
| Class · severity · priority · status | Optional · Low · P4 · Deferred until Agent 7 and RAG are integrated |
| Affected | `src/utils/llm_budget.py` |
| Current → expected | CrewAI's token-count preflight requests are not counted; the token cap can be passed by one call; embeddings will not be covered by the hook. |
| Reproduce | See architecture.md, cost controls. |
| Approach | Count them or document; Agent 7 adds its own embedding caps. |
| Dependencies and risks | Provider behavior. |
| Acceptance and tests | Unit tests. |
| References | D-25, plan section 6 |

<a id="dt-043"></a>

### DT-043: UI/UX redesign: from analytical report to decision support

| Field | Content |
|---|---|
| Class · severity · priority · status | Recommended · Medium · **Part 1 (E-1, E-2, E-3, E-6, E-7, E-9 and E-10) now, before Agent 7; part 2 (E-4, E-5 and E-8) after Agent 7** (D-16 amended 2026-12-04) · Part 1 in progress, part 2 deferred |
| Affected | `app/` (navigation, all pages, new `app/ui/` components), `.streamlit/config.toml` theme, `tests/app/` |
| Current → expected | The app reads like a long analytical report: Home is an operations page, Business Insights has six fixed charts and six tables, Model Evaluation is fully technical, business and technical pages are mixed. Expected: business pages first (Dashboard, Product Explorer, AI Advisor, Demand Insights), technical and operational pages separate, consolidated configurable charts, shared filters, consistent components and theme, with all evidence, limitations and data protections kept. |
| Reproduce | Open the app and look for the store's 28-day outlook or the products needing attention. |
| Approach | Plan: [ui-ux-redesign-plan.md](ui-ux-redesign-plan.md). Essential items E-1 to E-11 in its order; optional items O-1 to O-8 only with their own approval. Keep Altair (Plotly is not installed and would be a new dependency). |
| Dependencies and risks | Agent 7 output (AI Advisor, Dashboard card); the forecast summary of the Agent 7 work (attention and opportunity lists). **Decisions needed:** D-27b (an aggregated actual-sales total as a KPI), keeping actual sales static (an interactive history needs a D-27 amendment and a T-04 review), whether New Product Assessment is in scope at all. Absorbs DT-039 (Recommendations screen = E-8), DT-012 (validation badge = E-3), DT-018 (duplicate EDA charts) and hosts DT-001 (Run History) under Operations. |
| Acceptance and tests | Plan section 10: functional AppTests for every page and run state, usability checks (key figures without scrolling, table views, text plus color for status, palette validated), and security and data-integrity regressions (no actual sales in interactive specs, tooltips, tables or downloads; allowlisted downloads only; safe text; names next to codes; no run or network call from the UI); phase gate afterwards. |
| References | M-13, M-23, O-06, D-12, D-16, D-27, D-28, D-29, T-04 |

## Missing optional functionality

<a id="dt-039"></a>

### DT-039: Recommendations screen and Home update for Agent 7

| Field | Content |
|---|---|
| Class · severity · priority · status | Optional · Medium · P2 after Agent 7 · Deferred until Agent 7 and RAG are integrated |
| Affected | New page in `app/views/`, Home diagram and sections |
| Current → expected | No screen shows a recommendation; Home shows two crews only. Expected: recommendation, evidence, forecast reference, limitations, abstention status; no causal claim or invented discount. |
| Reproduce | n/a |
| Approach | Use `named_markdown`, `review()` and the display names; extend Run History allowlist. |
| Dependencies and risks | Agent 7 output schema. Mandatory only in the sense that O-06 applies if Agent 7 exists; it stays optional. |
| Acceptance and tests | AppTests for every status; safe-text and name tests. |
| References | O-06, D-28, plan phase 7 |

<a id="dt-040"></a>

### DT-040: LocalRepository and Supabase

| Field | Content |
|---|---|
| Class · severity · priority · status | Optional · Low · P4 · Deferred until Agent 7 and RAG are integrated |
| Affected | `src/repositories/` |
| Current → expected | Neither backend exists; the app reads run folders. D-08 (Repository with `LocalRepository` first) is approved as design for the optional persistence. |
| Reproduce | n/a |
| Approach | LocalRepository first, then Supabase. |
| Dependencies and risks | D-10, D-11, T-05, T-17, T-18. |
| Acceptance and tests | Repository contract tests; pipeline runs without Supabase. |
| References | O-02, P-14, D-08, D-15 |

<a id="dt-041"></a>

### DT-041: Cloud deployment

| Field | Content |
|---|---|
| Class · severity · priority · status | Optional · Low · P4 · Deferred until Agent 7 and RAG are integrated |
| Affected | Hosting |
| Current → expected | Local only; the brief calls deployment optional but recommended. |
| Reproduce | n/a |
| Approach | Decide target. |
| Dependencies and risks | **T-04 and D-27 need a fresh check: actual-sales pictures are for local use only.** A public app would need authentication and no run button without limits. |
| Acceptance and tests | Data-terms check recorded before any deployment. |
| References | O-05, D-17, T-15 |

<a id="dt-042"></a>

### DT-042: Promotions analysis, weak periods, discount simulator

| Field | Content |
|---|---|
| Class · severity · priority · status | Optional · Low · P4 · Deferred until Agent 7 and RAG are integrated |
| Affected | `src/data/`, app |
| Current → expected | Only descriptive price information exists. M5 has no promotion field. |
| Reproduce | n/a |
| Approach | Descriptive analysis only; simulator only with real discount data. |
| Dependencies and risks | Causal over-claiming. |
| Acceptance and tests | Wording tests; synthetic labels. |
| References | O-03, O-04, O-07 |

## Done, do not reopen

| Was | Fixed by |
|---|---|
| Deep links failed on every page | #48 |
| Home showed Crew 1 only; missing usage shown as zero; run picker ignored a later Flow failure | #51 |
| Codes without names on screens; three Business Insights charts hid labels | #52, #54 |
| README said there was no code; inaccurate Home sentence about training data; Model Evaluation did not warn about unvalidated runs | #53 |
| Saved-text filter dropped text after citations and let some link definitions through | #54 |
| Phase-gate findings after P-10 (run id check, agent Markdown, secrets in `repr`, secrets scan, forest reproducibility) | #40 |
| BLK-01 `chromadb` re-audit: four advisories, IDs recorded, server mode only, accepted again (D-24) | #58 |
| BLK-02 phase gate before the UI/UX redesign and Agent 7: no high or medium finding; Windows symlink and deep-link tests fixed | #58 |
| DT-012 Data Quality, EDA and Business Insights did not say whether the run is validated: every page now has the shared header with the validation badge (redesign E-3) | `feature/ui-header-badge` |

## Accepted, not tasks

Documented limitations of the design, listed so they are not mistaken for bugs: one store and 20 products; no inventory, promotion or cost data; intermittent demand; single test window; backtest windows 1 and 2 overlap product selection; the citation check proves numbers, not meaning, so human review stays necessary; reproducibility covers deterministic files, not LLM text; display names are not in saved files or downloads; Gate 2 cannot see pipelines outside its run. See [data-and-ml.md](data-and-ml.md) and [security-reviews.md](security-reviews.md).

## Earlier numbering

| Roadmap `K-` | Now |
|---|---|
| K-1, K-2, K-3, K-4 | DT-009, DT-011, DT-002, DT-013 |
| K-5, K-6, K-7, K-8 | DT-016, DT-015, DT-036, DT-034 |
| K-9, K-10 | DT-026, DT-028 |

Existing task IDs stay valid: P-14 (DT-040), P-16 (DT-006, DT-007), P-17 (DT-003), P-18 (DT-023), P-19 (DT-035), P-20 (DT-036). The repository has no GitHub issues.
