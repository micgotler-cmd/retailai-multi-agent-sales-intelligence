# Handover: Agent 7 and RAG (to Lilach), 2026-12-04

Decision: D-16 in [decisions.md](decisions.md). Plan: [agent7-rag-implementation-plan.md](agent7-rag-implementation-plan.md) (design draft; read section 12 for what changed since). Design: [rag-and-recommendations.md](rag-and-recommendations.md). Requirements: section 10 of [project-specification.md](project-specification.md). Everything else that is still open: [backlog](deferred-tasks.md) (read its flagged `BLK-*` items before starting); order: [roadmap](remaining-mvp-plan.md).

## Message for the Claude Code session (copy and paste)

```text
I am Lilach (Dev A) on RetailAI. By joint decision (D-16, 2026-12-04) I now own Agent 7 and RAG.
Start from the latest origin/dev. Read CLAUDE.md, docs/agent7-handover.md,
docs/agent7-rag-implementation-plan.md (including section 12), docs/rag-and-recommendations.md,
docs/decisions.md (D-14, D-16, D-24, T-08, T-14, T-21) and section 10 of docs/project-specification.md.
Do not write code yet. First check the current state of the repository, then propose: (1) how to run
the chromadb security re-audit, (2) recommendations for the open decisions, (3) the first small PR
and where to stop within the timebox. Wait for my approval. No paid API call, dependency or
lockfile change without approval; every paid call needs both developers. Do not work on other
tasks from the roadmap.
```

## Where things stand

| Item | State |
|---|---|
| `dev` | `69c1471` (#54), no open pull request |
| Agent 7 and RAG | Nothing implemented: `src/rag/` and `knowledge/` are empty. P-11 and P-12 are not started |
| Hooks already there | `FlowState.recommendation_status = "not_run"`; after `FORECAST_OK` only completed states are legal; `OPENAI_EMBEDDING_MODEL` is in `.env.example` (not yet loaded by the settings) |
| Locked versions | Python 3.12, crewai 1.15.41, chromadb 1.5.9 and openai 2.54.0 (both only transitive) |
| Tests | 1,245 passed on Michal's machine; without data and key some tests skip |

## Do first, in this order

1. **`chromadb` re-audit** (D-24, plan section 4). Approved on 2026-12-02, never run. No dependency change without separate approval.
2. **Decide** with Michal: D-14 (backend), T-14 (which item), T-21 (embedding model), plan section 9 rows E to L, and the **cut point** (spec timebox 4-6 h; the plan estimates about 12 h) with a cut-off date.
3. **Settle the phase-gate question** in D-16: run the gate before the first code PR, or record a waiver by both developers.
4. **T-08:** ask the instructor whether the extension is acceptable; no answer is recorded.

## Rules that must hold

- Agent 7 runs once, after a validated forecast (Gate 2). A RAG or agent failure never invalidates or hides the forecast; the pipeline keeps running with Agent 7 off.
- It never trains, changes data, activates promotions, claims causality, or invents policies, citations or discounts. Demo policies are labeled synthetic. Python checks every quote and number.
- Only aggregates reach the LLM and the embeddings (T-04). No agent, tool, crew, Flow or ML module imports `src/repositories/run_series.py` (D-27) or `app/product_names.py` (D-28): both are tested.
- One small PR at a time from `dev` into `dev`, reviewed by Michal; tests mock the LLM; update `docs/progress.md`.

## What your machine needs

| Needed | Note |
|---|---|
| `uv sync --frozen` | Same lockfile |
| Your own M5 download in `data/raw/` | T-04: never shared, never committed |
| Your own `.env` | Never committed; needed only for approved paid runs |
| A validated run for the real evaluation | Run folders are local and git-ignored, so Michal's run `20261201-134501-fbe260` is not in Git. Either run the Flow on your machine (paid, both approve) or agree another way |

## Traps found since the plan was written

- **Home totals:** `app/crew_status.py` adds up `crew1` and `crew2` only. Once Agent 7 usage is in the Flow budget, Home will warn that the total differs from the sum. `FlowBudget.MINIMUMS` also needs an `agent7` entry.
- **Existing tests** assume `recommendation_status == "not_run"`, the current LLM call count and transitions: keep Agent 7 off by default (plan section 7).
- **Screens:** pages live in `app/views/`; show agent or policy text only through `app.common.named_markdown` (safe Markdown plus display names). A test fails if a page shows a code without its name; add a new page to the page lists in `tests/app/`.
- **Review states:** use `RunArtifacts.review()` and `report_file()`; `COMPLETED_WITH_WARNINGS` with Gate 2 passed is a validated run.
- **Run History (later)** has an approved download allowlist (D-12 amendment); `recommendation.json` will have to be added to it explicitly.

## Not part of this handover

Run History, UI fixes, Home and Recommendations page polish, final security review, README and presentation material: they come after Agent 7 ([roadmap](remaining-mvp-plan.md)). Michal's session starts no development while Agent 7 is built, apart from reviews.
