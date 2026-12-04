# Remaining MVP Tasks: Proposed Plan

> **Updated 2026-12-03** after #52, from the draft of 2026-12-02. The two-PR plan below was approved by both developers; the phase gate, the release and any real run are separate approvals. Status lives in [progress.md](progress.md); requirements in [project-specification.md](project-specification.md).

## Approved next steps (2026-12-03)

1. **PR 1** (`feature/docs-and-fixes`): README, Home caption, Model Evaluation review status, guide and trackers.
2. **PR 2** (`feature/run-history`): Run History / Logs (M-23) under the D-12 amendment.
3. Phase gate, including the ChromaDB re-audit; then the release into `main`; then presentation and video. Each needs its own approval.

Outstanding requirement item: pipeline execution and dataset selection in the UI (D-29). Done since the draft: the Forecast page and the Home update (#50, #51). The table below keeps the original order for reference.

## MVP gate

[implementation-plan.md](implementation-plan.md): a local end-to-end run (both crews, both gates, Streamlit) with no RAG and no Supabase; one command runs the pipeline and the UI shows its results. Agent 7/RAG (D-16) and Supabase (D-15) start only after it.

| Requirement area | State on 2026-12-02 |
|---|---|
| Crews, Flow, gates, eight artifacts (M-01 to M-11), forecasting and security (M-16 to M-22), contract (M-24) | Built and gate-checked up to P-10 |
| M-13, M-23 screens | All screens merged except Run History / Logs |
| M-15 README | Rewritten in PR 1 |
| M-14 presentation, demo, deliverables | Not started (P-17) |
| M-12 PR from each developer | Both have merged PRs; confirm at submission |

## Tasks in proposed order

| Order | Task | Detail | Approval |
|---|---|---|---|
| 1 | Remaining P-13 forecast page | The main worktree is on `feature/forecast-page`. The deep-link fix is merged (#48: pages moved from `app/pages/` to `app/views/`). Follow D-27 | PR review |
| 2 | Run History and Logs (M-23, mandatory, Shared) | Reader for `flow_report.json`, `run_manifest.json`, `flow.log` (for example a new `src/repositories/run_history.py`), a page registered in `app/streamlit_app.py`, `AppTest`s with missing and broken files, log text redacted and shown safely (`plain_markdown`). The run list takes its status from `crew1_report.json` only, so a run that failed in Crew 2 can look completed: use `flow_report.json` | PR review |
| 3 | Home page | The pipeline graph still labels Crew 2 "(next)". **Open question:** spec s11 expects pipeline execution on Home; D-12 deferred a run button until the Flow existed, which it now does. A run costs OpenAI tokens | Developers decide |
| 4 | README (M-15) | It still says "no application code yet". Add status, Flow command, inputs and outputs, artifacts, app pages, limitations, approval rule for paid runs. Verify by following it from a clean checkout (`uv sync --frozen`, `uv run pytest`). Keep the Streamlit restart note | PR review |
| 5 | ChromaDB security re-audit | **Outstanding: approved 2026-12-02, not run.** `uv export --frozen` to a temporary file, `uvx pip-audit -r <file>`. Record advisory IDs, affected and fixed versions, reachability in embedded mode, newer releases and new findings in [security-reviews.md](security-reviews.md); note it in D-24. No change to `pyproject.toml` or `uv.lock` without separate approval. Details: [agent7-rag-implementation-plan.md](agent7-rag-implementation-plan.md), section 4 | Approved; upgrades need a new one |
| 6 | P-18 CI | New `.github/workflows/ci.yml`: `uv sync --frozen`, `uv run ruff check .`, `uv run pytest` on PRs into `dev` and `main`; read-only token, no secrets, no data (real-data tests skip), actions pinned by commit | Both developers |
| 7 | Phase gate after P-13 | Security review and end-to-end test of everything built, including Run History and the D-27 rules; fix findings and re-run | Both developers |
| 8 | MVP gate and release `dev` into `main` | By PR after the phase gate | Both developers |
| 9 | Presentation (10-12 slides) and demo video (at most 5 minutes) (M-14) | Suggested flow: problem, data and terms, two crews and the Flow, gates and safeguards, results against the baseline, screens, security, limitations, next steps. Demo: an existing run in the app. Aggregates, charts and forecasts only (T-04, D-27). An outline can start earlier | Content review |
| 10 | Submission checks | Reproduction on a clean machine; T-07 (commit final artifacts), T-08 (instructor confirmation of extensions), T-10 (supplementary PDF); refresh [project-plan-simple.html](project-plan-simple.html), whose "What comes next" section was stale at `8454812` | Developers |

## Follow-ups and later work

- P-19 (Agent 3 insights fallbacks): needs approval and paid real runs to judge.
- P-20 (report and model card wording): touches templates, prompt or checker; needs both developers.
- Moving the duplicated test network guard into one shared fixture: optional.
- After the MVP gate: Agent 7 and RAG ([draft](agent7-rag-implementation-plan.md)), then Supabase. `LocalRepository` is not built; D-11 is still Proposed.
- If late, cut in this order: Supabase, Agent 7/RAG, promotions analysis. Never the mandatory work.

## Testing requirements

- Every change ships with tests, including at least one failure case; small synthetic fixtures; mocked LLM (`tests/fake_llm.py`); no network.
- Every Streamlit page has `AppTest` smoke tests (with a run, without runs, with missing files); add new pages to the page lists in `tests/app/`.
- `uv run pytest` and `uv run ruff check .` before each PR; `docs/progress.md` updated in the PR.
- Phase gate and traceability: [testing-strategy.md](testing-strategy.md).
- No OpenAI call without the developers' approval.
