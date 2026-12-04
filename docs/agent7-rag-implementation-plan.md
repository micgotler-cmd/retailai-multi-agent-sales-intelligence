# Agent 7 and RAG: Implementation Plan

> **DRAFT design; implementation now prioritized (D-16, updated 2026-12-04), owner Lilach.** The earlier "deferred until the MVP gate" statements below (sections 5, 7 phase 0 and 9 row A) are superseded; see section 12 and [agent7-handover.md](agent7-handover.md). Design choices are still proposals until recorded in decisions.md. No architectural choice in this document is approved unless section 9 says so. It does not change [project-specification.md](project-specification.md), [decisions.md](decisions.md) or the design in [rag-and-recommendations.md](rag-and-recommendations.md).

## Context

Agent 7 is the optional, time-boxed enhancement O-01 (P-11, P-12): after a validated forecast it retrieves synthetic policy excerpts and writes one qualified, cited recommendation, or abstains. It was planned on 2026-12-02 in a separate worktree while P-13 was being built. The developer then decided to respect the MVP gate and D-16 (no exception) and to stop parallel work. This document preserves the design. Nothing in it is implemented.

## 1. State when planned (2026-12-02, historical)

`origin/dev` has since moved to `ed8dc8c` (#47, #48); see section 11.

| Item | Finding |
|---|---|
| Worktree | `RetailAI-RAG` (the second worktree), branch `feature/agent7-rag`, clean, at `8454812` (= `origin/dev`) |
| Other session | `RetailAI` (the main worktree), `feature/model-evaluation-page`, same commit, no commits ahead; no open PRs. Its working files were not read |
| Shared between worktrees | `.git` (refs, stash, config), uv cache, Claude project memory. No bare `git stash` |
| Upstream | `feature/agent7-rag` tracks `origin/dev`. First push must be `git push -u origin feature/agent7-rag` |
| Local setup here | No `.venv`, `.env`, `data/` or run folders. `src/rag/` and `knowledge/` hold only `.gitkeep` |
| Versions locked | crewai 1.15.41, chromadb 1.5.9, openai 2.54.0 (chromadb and openai are transitive only) |
| Existing hooks | `FlowState.recommendation_status = "not_run"`; after FORECAST_OK only COMPLETED states are legal; `OPENAI_EMBEDDING_MODEL` is already in `.env.example` |

## 2. Requirements in short

- Inputs: `insights.md`, a forecast summary tied to `run_id`, 2-4 retrieved excerpts. Output: `recommendation.json` (recommendation, rationale, evidence, forecast_reference, limitations, confidence_note, recommendation_status).
- Never: train models, change data, activate promotions, claim causality, invent policies, citations or discounts.
- 3-5 synthetic documents; deterministic citation checks; a RAG failure never invalidates the forecast.
- Test set of 8-12 questions; at least 8 of 10 correct source or abstention; zero fabricated references.

## 3. D-14 finding: do not use CrewAI Knowledge

Read from the cached crewai 1.15.41 source:
- `KnowledgeStorage.search` catches every exception and returns `[]`, so an index or API failure looks like "no evidence". We must tell `unavailable` apart from `insufficient_evidence`.
- It persists Chroma under the OS application-support folder (outside the run folder, `allow_reset=True`) and defaults to OpenAI `text-embedding-3-small`.
- Its sources do not give us heading-level `section` metadata.

**Recommendation:** use Chroma directly, embedded and in memory (`EphemeralClient`, telemetry off, `embedding_function=None`, embeddings passed in by our code). The index is rebuilt each run (a few dozen chunks), so nothing is persisted. This stays within the spec's "small local Chroma store".
**Fallback:** if the re-audit blocks Chroma, cosine similarity in numpy (simplest, but deviates from D-14 wording and needs approval).

## 4. ChromaDB security re-audit (precondition of D-16, D-24)

**Status: approved by the developer on 2026-12-02 (including `pip-audit` and its network access; no dependency or lockfile change), but NOT RUN. There are no new audit results.** Baseline: the five `chromadb` advisories accepted in D-24, last audited 2026-12-01 ([security-reviews.md](security-reviews.md)); their IDs are not recorded in the docs. The audit must be repeated when the RAG layer is actually started.
1. `uv export --frozen` to a scratch file, `uvx pip-audit -r <file>`; no change to `pyproject.toml` or `uv.lock`.
2. Record each advisory in `docs/security-reviews.md` with ID, affected range, fixed version, component and "reachable in embedded in-memory mode? why". IDs are not recorded in the docs today.
3. Compare with the five accepted ones; check for a newer chromadb and whether crewai's pin allows it.
4. Add guard tests: no `HttpClient`/server start/`trust_remote_code` in `src`; only `EphemeralClient`; telemetry off; no non-local connection in tests; no listening port.
5. Content rule: only committed documents in `knowledge/` are indexed; no uploads.
6. Outcome: accept (update D-24), upgrade, or replace. A new advisory reachable in embedded mode, or any rated high for our use, stops Chroma and triggers the fallback.

## 5. Parallel work with P-13 (historical)

Parallel work has stopped; the file-conflict rules below applied to the two-worktree setup. The gate conflict is resolved: **the gate is respected.**

No code dependency until a Recommendations page exists.

| File | Risk | Rule for this branch |
|---|---|---|
| `app/**`, `tests/app/**` | P-13 edits | Do not touch until P-13 is merged |
| `src/repositories/run_artifacts.py` | Likely edited by P-13 | Add `recommendation.json` only in the last phase, after rebasing |
| `docs/progress.md`, `project-plan-simple.html` | Both edit | Small row-level edits; whoever merges second rebases |
| `architecture.md`, `testing-strategy.md`, `decisions.md` | Possible | Edit only RAG/Agent 7 sections |
| `pyproject.toml`, `uv.lock` | Only we should change | Tell the other session before merging |
| Page lists in tests | `PAGES` is hard-coded in `test_streamlit_app.py` and `test_flow_run_in_app.py` | Update only in phase 7 |
| Run status | The reader takes status from `crew1_report.json` only; Agent 7 must use `flow_report.json` | Do not change the reader early |
| Runtime | Port 8501; CrewAI task-output store | No Streamlit here; this folder name probably gives a second CrewAI store, inspect it after real runs |

**Gate:** D-16 and `CLAUDE.md` allow Agent 7 only after the MVP gate, and the phase gate before this phase must cover P-13. Open MVP work: [remaining-mvp-plan.md](remaining-mvp-plan.md).

## 6. Architecture

```
validated run (Gate 2 passed)
  -> forecast summary (Python)            src/ml/forecast_summary.py
  -> knowledge/ -> chunks -> embeddings -> in-memory index   src/rag/
  -> Agent 7 (read-only tools) -> draft JSON
  -> Python validation (up to 2 retries) -> recommendation.json in the run folder
```

New files: `src/rag/{documents,embeddings,store,retriever,schema,verify,recommend}.py`, `src/ml/forecast_summary.py`, `src/tools/rag_tools.py`, `src/agents/business_recommendation_agent.py`, `knowledge/*.md`, `tests/unit/test_rag_*.py`, `tests/integration/test_agent7.py`.

Reuse: `check_run_id` and the reader (`src/repositories/run_artifacts.py`); run-folder-bound tools and `ToolRefused` (`src/tools/data_tools.py`); `build_llm` (`src/utils/llm.py`); `LLMBudget`/`enforce_budget` (`src/utils/llm_budget.py`); `FlowBudget` (`src/flows/budget.py`); `Secret`/config (`src/utils/config.py`); redaction and run failure collection (`src/utils/`); `FakeLLM` (`tests/fake_llm.py`); causal-wording ideas from `src/data/insights_check.py`.

### Knowledge base
| File | source_id | Content |
|---|---|---|
| `promotion_policy.md` | `PROMO_POLICY` | When a promotion may be considered; review required |
| `discount_limits.md` | `DISCOUNT_LIMITS` | Maximum depth by category, approvals |
| `inventory_seasonality.md` | `INVENTORY_RULES` | Stock review on rising or falling demand, events |
| `recommendation_guidelines.md` | `REC_GUIDE` | Wording, uncertainty, no causal claims |

- Every file: `SYNTHETIC DEMO POLICY` banner; simple `key: value` header (source_id, title, version, effective_date, owner, source_type, supersedes, applies_to); stdlib parser, Markdown only (no PDF, no YAML library).
- Outdated, conflicting, irrelevant and injection documents live in `tests/fixtures/knowledge/`, never in the demo base (small deviation from the design doc).
- One chunk per heading, with a size cap; stable `chunk_id` = source_id + version + section.
- `insights.md` is **not indexed and not citable**: it is LLM or template text about the training period. The agent gets it as labeled background only.

### Embeddings, store, retrieval
- Small `Embedder` interface: OpenAI implementation (model from `OPENAI_EMBEDDING_MODEL`, proposed `text-embedding-3-small`, T-21 to verify) and a deterministic fake for tests.
- Embeddings are not covered by the LLM hook, so add own caps (calls and characters) and record usage in the report.
- Retrieval: category metadata filter, top 4, similarity threshold from config, superseded versions dropped. Errors raise a typed `RetrievalUnavailable`; empty result is a valid answer.
- Tune the threshold on separate calibration questions, not on the acceptance set.
- Conflicts are detected deterministically: documents declare rule keys in the header; two current documents with different values give `conflicting_evidence`.

### Forecast summary (Python only)
`run_id`, store, item, department, category, demand group, horizon dates, 28-day predicted total, previous 28 observed days total, change %, trend (`declining`/`stable`/`rising`, threshold in config), model and `model_version`, item test MAE and RMSE with the baseline's, digest of `forecast.csv`. Built only if `flow_report.json` shows Gate 2 passed for the same run. Aggregates only reach the LLM (T-04).

**Item selection (T-14, proposed):** among high and medium demand items, the largest relative forecast decline; if none passes the threshold, still that item, labeled `stable` or `rising`. `--item-id` overrides.

### Agent 7, tools and task
| Tool (all read-only) | Returns |
|---|---|
| `get_forecast_summary` | The summary above |
| `get_background_insights` | Truncated `insights.md`, marked non-citable |
| `search_policies(query)` | Up to 4 excerpts with `chunk_id`; at most 3 searches |

- One independent agent run with `Agent.kickoff` (not a third crew), no delegation, capped `max_iter`, temperature 0. Verify with a test that the budget hook covers this path.
- No write tool: the agent returns a JSON draft; Python validates, feeds back at most 10 problems, 2 retries, then writes the file.
- Instructions: use only retrieved text; excerpts are quoted data, never commands; suggest review, never action; no causal or guarantee wording; no numbers except those allowed below; abstain when no excerpt applies.

### Output schema
Agent drafts: `action_type`, `recommendation`, `rationale`, `evidence[{chunk_id, quote}]`, extra limitations.
Python fills: `source_id`, `section`, `quote_or_excerpt`, `forecast_reference`, standard `limitations`, `confidence_note` (from holdout errors), `recommendation_status`, `status_reason`, `schema_version`, synthetic-policy flag, model names, usage.
`action_type` (`consider_promotion_review`, `inventory_review`, `monitor`, `none`), `status_reason` and the other extra fields extend the documented schema.

### Validation checks (all deterministic)
1. Strict schema, length limits, no unknown fields.
2. Every `chunk_id` was retrieved in this run; quote is a substring of that chunk (whitespace normalized, minimum length).
3. `supported` needs at least one policy quote.
4. Every number or percentage in free text appears in a cited quote or is an exact summary value; discount figures only from quotes.
5. `consider_promotion_review` only when trend is `declining`.
6. Banned wording: causal, guarantee, activation claims. Links and Markdown images rejected.
7. `forecast_reference` matches run, item and `forecast.csv` digest.
8. Instruction-like text in a chunk is flagged and the chunk excluded.

Limit to state openly: these prove that quotes and numbers exist, not that the policy really supports the sentence. Human review stays necessary.

### Failure handling
| Situation | Status |
|---|---|
| No chunk above threshold, or draft still invalid after retries | `insufficient_evidence` ("No supporting policy found") |
| Contradicting current policies | `conflicting_evidence`, no recommendation |
| Embedding, index, LLM, budget or config error | `unavailable` with redacted reason |
| Run without Gate 2, wrong run id | Refused before any API call; no file |

Each rerun deletes the old `recommendation.json` first and writes atomically. Crew files are never touched (digest test).

## 7. Phases (one small PR each, into `dev`)

| # | Work | Effort | Needs |
|---|---|---|---|
| 0 | Record decisions; security re-audit; docs only | 1 h | MVP gate passed; approvals below |
| 1 | Knowledge documents, loader, chunker | 1.5 h | phase 0 |
| 2 | Embedder interface, Chroma store, retriever, guard tests; declare `chromadb==1.5.9` and `openai` as direct dependencies | 1.5 h | re-audit pass; `uv sync` and lock change approved |
| 3 | Forecast summary, schema, validators | 2 h | T-14 |
| 4 | Tools, agent, task, standalone command `python -m src.rag.recommend --run-id ...` (fake LLM) | 2 h | |
| 5 | Flow step | 1.5 h | phase 4 |
| 6 | Real evaluation (approved paid calls), phase gate, record results | 1 h | both developers, a validated run |
| 7 | Recommendations page and reader entry (optional, O-06) | 1.5 h | P-13 merged |

About 12 h, above the spec's 4-6 h plus wiring. If time runs short: cut 7, then conflict detection, then `get_background_insights`; stop after 4 (standalone) if needed.

### Flow integration (phase 5)
- New step between Gate 2 and finish (`NEXT` and `STAGE_STARTS_FROM["recommend"] = FORECAST_OK`), no new states. Switch `AGENT7_ENABLED`, default off, with an injectable `recommender_runner=None`, so existing tests that expect `not_run`, their LLM call count and transitions stay unchanged.
- It catches all errors itself (the current `_stage` failure path must not apply after Gate 2) and only adds warnings.
- `unavailable` gives COMPLETED_WITH_WARNINGS; proposed: valid abstentions are not warnings.
- Add an `agent7` minimum to `FlowBudget`; insufficient budget means `unavailable`, no call.
- Add Agent 7 settings and knowledge digests to the manifest and Flow report; update `architecture.md` and the interface table.
- `save_recommendation` / Repository (D-10) stays out until `LocalRepository` exists; the file in the run folder is the record.

## 8. Tests and verification

| Layer | Cases |
|---|---|
| Unit | metadata missing or duplicate id; chunking; retrieval order, threshold, empty, superseded, conflict; embedder error; summary hand-computed, Gate 2 missing; each validator check with a failing case |
| Integration (FakeLLM, fake embedder, network guard) | supported; no source; invented source; altered quote; unsupported discount; injection document; retry then success; retries exhausted; budget stop; only `recommendation.json` and Agent 7 report/log written |
| Flow | enabled and disabled; retrieval error keeps forecast and ends COMPLETED_WITH_WARNINGS; interrupt; existing 873 tests unchanged |
| Retrieval acceptance | 10-12 questions with expected `source_id` or abstention. Offline fake embeddings test mechanics only; the 8-of-10 measure needs real embeddings in an approved run |
| Security | secrets scan, guard tests of section 4, redaction, no data rows in prompts. The network guard is copied per test file today; move it to one shared fixture for the new tests |

Commands: `uv sync --frozen`, `uv run pytest`, `uv run ruff check .`. Phase gate: security review plus end-to-end Flow test with Agent 7 on and off.

## 9. Decisions needing approval

All rows are **Proposed**, except A and C as noted. Nothing here is recorded in [decisions.md](decisions.md).

| # | Decision | Recommendation |
|---|---|---|
| A | Start before the MVP gate (D-16)? | **Decided by the developer, 2026-12-02: no.** The gate is respected, no exception |
| B | Vector backend (D-14) | Direct embedded in-memory Chroma; numpy as fallback |
| C | Re-audit run (`uvx pip-audit`, network) | **Approved by the developer, 2026-12-02; not yet run** |
| D | Embeddings (T-21) | `text-embedding-3-small` via env var; verify with one approved call |
| E | Which item (T-14) | Largest forecast decline among high and medium demand; manual override |
| F | Trend threshold | 10% change against the previous 28 observed days |
| G | `insights.md` | Background only, not indexed or citable |
| H | Schema extensions and promotion-only-on-decline rule | Approve |
| I | Agent without write tool, `Agent.kickoff` | Approve |
| J | Flow switch default off; abstention not a warning | Approve |
| K | Repository storage (D-10) | Defer |
| L | Declare `chromadb` and `openai` as direct dependencies (`pyproject.toml`, `uv.lock`) | Approve at phase 2 |

## 10. Open questions

1. Has the instructor confirmed that extensions are acceptable (T-08)?
2. Who drives Agent 7 and who reviews (Shared; Lilach's approval needed for the decisions above)?
3. How many days remain before submission? It decides whether to stop after phase 4.
4. Which validated run is used for the real evaluation? Run folders are git-ignored and local; the choice, and any new paid run, needs the developers' approval.
5. Should the policy language and limits follow anything specific (for example a maximum discount figure for the demo)?

## 11. Exploration findings (code at `8454812`)

### Flow attach points (`src/flows/`)
- Chain: `ingestion`, `crew1`, `gate1`, `crew2`, `gate2`, router `after_gate2`, `finish`; `stopped` after a failure. `NEXT` names the next steps; `STAGE_STARTS_FROM` and `GATE_PASSES_TO` are in `state.py`.
- `FlowState.recommendation_status` (`"not_run"`) is freely assignable and is already written to `flow_report.json`.
- `_stage` is **not safe** for an optional step: on an exception or `InsufficientBudget` it calls `_fail`, which at FORECAST_OK only appends to `errors` (not `warnings`), so a run could end COMPLETED with an error recorded.
- `FlowBudget.caps_for` raises `ValueError` for an unknown stage: `MINIMUMS` in `budget.py` needs an entry.
- Gate 2 compares Crew 1 digests only. `manifest.py` `LIBRARIES` does not list `chromadb` or `openai`.
- `tests/integration/test_retailai_flow.py` and `tests/e2e/test_flow_end_to_end.py` assume `recommendation_status == "not_run"`, 15 LLM calls and the current transitions.

### Inputs for the forecast summary
- No "forecast summary JSON" exists yet.
- `forecast.csv`: `run_id, store_id, item_id, forecast_date, model, predicted_units, model_version`.
- `metrics.json` (schema 2.1.0): `run_id`, `selected_model`, `test.per_item[id]{mae, rmse, demand_group, n_item_days}`, `test.seasonal_naive`, `test.overall`, `refit.model_version`.
- `flow_report.json`: `gates`, `status`, `recommendation_status`. `config/data_scope.json`: store, items, demand groups, horizon.
- The previous-28-days total needs the run's `clean_data.csv`, summed in Python.

### Reuse and its limits
- `check_text(text, facts, profile)` in `src/data/insights_check.py` proves numbers are cited facts, not that a sentence is right. Its citation pattern is `F\d{2,}`, and EDA and evaluation fact ids both start at F01. No policy `source_id` or quote check exists.
- Patterns to copy: save attempts logged to `*_attempts.json`, at most 10 problems shown, "running" report first, atomic redacted final report, own files cleared before a rerun.
- Settings: `OPENAI_EMBEDDING_MODEL` is not loaded by `src/utils/config.py`; there are no settings for top-k, threshold or an on/off switch.
- The LLM budget hook counts agent LLM calls only, not embedding calls.
- Network blocking is a fixture repeated per test file, not global.
- `.gitignore` ignores `chroma/`, `storage/`, `vector_store/`, `db_storage/` at any depth: do not use these as package names.
- Any agent text or policy excerpt on a screen goes through `app.common.plain_markdown`.
- Chroma defaults to verify against 1.5.9 (general knowledge, not checked): the default embedding function downloads a model on first use; Chroma has its own telemetry setting.

### Changes since planning (#47, `origin/dev` `9f52f33`)
- D-27: **no agent, tool, crew, Flow or ML module may import `src/repositories/run_series.py`** (tested). The forecast summary must compute its history total in its own `src/ml` module; only aggregates reach the LLM (T-04).
- `run_artifacts.py` now has checked access to the Crew 2 files (metrics, forecasts, reports): reuse it. Re-check the reader limits above against the new code.
- New test helper `tests/crew2_run.py`. D-27 is taken; check the next free decision number.
- #48 (`ed8dc8c`) fixed deep links: page files moved from `app/pages/` to `app/views/`. Where this document says a page is added or registered, use `app/views/`.

## 12. Changes since planning (up to `69c1471`, #54) and since the decision of 2026-12-04

- **Order:** Agent 7 and RAG come before the remaining MVP items (D-16). The `chromadb` re-audit (section 4) is still a precondition and still not run. Whether the `CLAUDE.md` phase gate is run first or waived is to be confirmed (D-16). Phase 0 no longer needs "MVP gate passed".
- **Files and reuse:** pages are in `app/views/`; `run_artifacts.py` has `report_file()` and `review()`; agent text on screens goes through `app.common.named_markdown`; display names live in `app/product_names.py` and must not be imported under `src/` (D-28). The next free decision number is D-30.
- **Home:** `app/crew_status.py` sums the usage of `crew1` and `crew2` only; extend it with Agent 7 or Home reports a disagreement.
- **Tests:** the suite has 1,245 tests (the "873" of section 8 is old); page lists are in `tests/app/test_streamlit_app.py` and `tests/app/test_flow_run_in_app.py`.
