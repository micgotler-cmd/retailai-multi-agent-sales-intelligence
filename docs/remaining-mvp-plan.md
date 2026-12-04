# Roadmap and Remaining Work

> **Revised 2026-12-04** after #54, following the developers' joint decision to build Agent 7 and RAG first (D-16); **amended the same day (D-16):** UI/UX redesign part 1 comes before Agent 7. Status of single tasks: [progress.md](progress.md); requirements: [project-specification.md](project-specification.md); decisions: [decisions.md](decisions.md). Replaces the order of the draft of 2026-12-02.

## State of `dev` on 2026-12-04

- `dev` at `69c1471` (#54). No open pull request. Full suite on that code: 1,245 passed on a machine with the M5 files and local runs; ruff clean.
- Built: both crews, the Flow with the ingestion gate and Gates 1 and 2, the eight artifacts, the screens Home, Data Quality, Exploratory Data Analysis, Business Insights, Forecast and Model Evaluation, fictional display names (D-28).
- Not built: Agent 7 and RAG, Run History / Logs, Recommendations screen, Supabase, `LocalRepository`, CI.
- `main` is behind `dev`: nothing since #46 is released (#47, #48, #50 to #54 and the documentation PRs between).
- Last phase gate: after P-10 (2026-12-01). The `chromadb` re-audit is approved and **not run**.

## Order

| Step | Work | Owner | Needs |
|---|---|---|---|
| **0 (now)** | **UI/UX redesign part 1**: E-1, E-2, E-3, E-6, E-7, E-9 and E-10 of the [redesign plan](ui-ux-redesign-plan.md) (DT-043), the items that do not depend on Agent 7 | Lilach; Michal reviews | The phase-gate question of D-16 settled before the first UI code PR; D-12, D-27, D-28, D-29 and T-04 unchanged |
| **1 (next)** | **Agent 7 and RAG**, fully implemented and integrated into `dev` ([handover](agent7-handover.md), [plan](agent7-rag-implementation-plan.md)) | Lilach; Michal reviews | `chromadb` re-audit first; D-14, T-14, T-21; the phase-gate question in D-16; paid calls approved by both |
| 2 | Remaining bug fixes and UI improvements ([backlog](deferred-tasks.md)) | Shared | PR review |
| 3 | Run History / Logs (M-23, mandatory) | Shared | The D-12 amendment is the approved policy |
| 4 | UI/UX redesign part 2: E-4, E-5 and E-8 (Dashboard, Product Explorer, AI Advisor, which replaces the Recommendations page, O-06) | Shared | Step 1 |
| 5 | Final security review and regression testing | Both | Steps 1 to 4 |
| 6 | End-to-end validation (a real run only with both developers' approval) | Both | Step 5 |
| 7 | Final README and documentation, including the Hebrew presentation guide | Shared | The complete system |
| 8 | Final release: `dev` into `main` | Both | Steps 5 to 7 and the other developer's approval |
| 9 | Presentation (10-12 slides), live demo and demo video of at most 5 minutes (M-14) | Both | Release; aggregates, charts and forecasts only (T-04, D-27) |

**Risk to watch.** Mandatory items (M-23, M-14, the final M-15) now come after an optional one. The specification says an extension must never endanger them. The submission date is not recorded (T-19): set a **cut-off date** for Agent 7, after which it is merged as far as it works (the plan allows stopping after phase 4) or left out, and step 2 starts.

## Open work

Every known issue, improvement and open item, with details and acceptance criteria, is in the backlog: **[deferred-tasks.md](deferred-tasks.md)**. Its flagged items (`BLK-*`) are handled now; the rest (`DT-*`) after Agent 7 and RAG are integrated.

## MVP gate

[implementation-plan.md](implementation-plan.md) defines it: a local end-to-end run (both crews, both gates, Streamlit) with no RAG and no Supabase. D-16 now allows Agent 7 before the remaining MVP items; the gate itself is unchanged: the pipeline must keep running without RAG.

## Testing requirements

- Every change ships with tests, including at least one failure case; small synthetic fixtures; mocked LLM (`tests/fake_llm.py`); no network.
- Every Streamlit page has `AppTest` smoke tests (with a run, without runs, with missing files); add new pages to the page lists in `tests/app/`.
- `uv run pytest` and `uv run ruff check .` before each PR; `docs/progress.md` updated in the PR.
- Phase gate and traceability: [testing-strategy.md](testing-strategy.md).
- No OpenAI call without the developers' approval.
