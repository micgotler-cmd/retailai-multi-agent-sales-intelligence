# RetailAI: Multi-Agent Sales Intelligence

Final project for an AI Developers course (two developers, four weeks). RetailAI analyzes historical retail sales, explains demand patterns and forecasts the next 28 days of daily unit sales per product, using the Kaggle M5 (Walmart) dataset. It is built with Python and CrewAI: two crews of three agents each, run in order by a CrewAI Flow with quality gates, and a Streamlit app that shows the results. Deterministic Python computes every number; the agents run the tools and write explanations.

**Store and product names are fictional.** The M5 dataset has anonymous ids; the store name ("Westside Market" for `CA_1`) and the product, department and category names in the app are labels invented for demonstration only, not Walmart's names (D-28).

## Status

| Part | State |
|---|---|
| Data Analyst Crew, Data Scientist Crew, Flow with the ingestion gate and Gates 1 and 2 | Built |
| Streamlit app: Overview, Business Insights, Forecast (Business); Model Evaluation, Data Quality, EDA report (Analysis & trust); Pipeline & architecture (Operations) | Built |
| Run History / Logs screen (M-23) | **Not built yet** |
| Running the pipeline from the app | **Not built**: runs are started from the command line (see [decisions.md](docs/decisions.md)) |
| Business Recommendation Agent (Agent 7), RAG, Supabase | Optional, **not built** |

Details: [progress.md](docs/progress.md).

## Setup

Requires [uv](https://docs.astral.sh/uv/) (`brew install uv`). Python 3.12 is used (pinned in `.python-version`); your system Python is not touched.

```
git clone https://github.com/micgotler-cmd/retailai-multi-agent-sales-intelligence.git
cd retailai-multi-agent-sales-intelligence
git checkout dev
uv python install 3.12     # once
uv sync --frozen           # creates .venv with the locked versions from uv.lock
uv run pytest              # the tests; no data and no API key needed
uv run ruff check .        # lint
```

- Run commands inside the environment with `uv run <command>` (or activate `.venv`).
- The tests use small synthetic data and a fake LLM; they make no API calls. Tests that need the real M5 files or local run folders are skipped when those are absent.

## Data source

Kaggle [M5 Forecasting - Accuracy](https://www.kaggle.com/competitions/m5-forecasting-accuracy) (Walmart sales data). The competition rules allow non-commercial use for academic research and education and forbid redistribution to anyone who has not accepted them (decision T-04 in [decisions.md](docs/decisions.md)). **This repository contains no M5 data.** To run the project:

1. Sign in to Kaggle, open the competition, read the Rules and accept them with your own account.
2. Download the files from the Data tab and unzip them into `data/raw/` at the repository root (Git ignores this folder). The pipeline reads `sales_train_evaluation.csv`, `calendar.csv` and `sell_prices.csv`.
3. Do not share the files with anyone; each person downloads their own copy.

The scope (store `CA_1`, 20 products, split days, 28-day horizon) is fixed in `config/data_scope.json`.

## Configuration

Copy `.env.example` to `.env` and fill in `OPENAI_API_KEY` and `OPENAI_MODEL`. The limits `LLM_MAX_CALLS_PER_RUN` and `LLM_MAX_TOKENS_PER_RUN` are the budget of one whole run; the example file holds generous starting values, so set them to what the team has approved. `.env` is never committed. No key is needed for the tests, the data steps or the app.

## Run the pipeline

**A run calls the OpenAI API and costs money. Start one only with the team's approval.**

```
uv run python -m src.flows.retailai_flow          # the whole pipeline: both crews and the gates
```

Each run writes its own folder, `artifacts/runs/<run_id>/` (local, ignored by Git). The Flow ends `COMPLETED`, `COMPLETED_WITH_WARNINGS` (everything passed, but for example a labeled template text replaced an agent's text) or `FAILED`.

Single crews, also with the OpenAI API:

```
uv run python -m src.crews.data_analyst_crew                       # Crew 1 into a new run folder
uv run python -m src.crews.data_scientist_crew --run-id <run_id>   # Crew 2 in a finished Crew 1 run
```

A run made this way is not checked by the Flow, and the app says so.

Data steps without any LLM (they write under `artifacts/`):

```
uv run python -m src.data.cleaning     # validate, reshape and clean
uv run python -m src.data.contract     # write and check the dataset contract
```

## Inputs and outputs

| Step | Input | Main outputs |
|---|---|---|
| Crew 1, Data Analyst | the three M5 files, `config/data_scope.json` | **`clean_data.csv`**, **`eda_report.html`**, **`insights.md`**, **`dataset_contract.json`** |
| Crew 2, Data Scientist | the clean data and contract of the same run | **`features.csv`**, **`model.joblib`**, **`evaluation_report.md`**, **`model_card.md`** |

The eight files in bold are the required artifacts. A run folder also holds the checks and reports behind them (for example `quality_report.json`, `metrics.json`, `forecast.csv`, `test_forecast.csv`) and, for a Flow run, `flow_report.json`, `run_manifest.json` and `flow.log`.

## The app

```
uv run streamlit run app/streamlit_app.py      # then open http://localhost:8501
```

The app only reads finished runs: it never trains, calls an LLM or loads `model.joblib`. It serves on this computer only, and Streamlit usage statistics are off (`.streamlit/config.toml`). Without a run folder it shows how to create one. Pick the run in the sidebar.

The sidebar groups the screens in three sections: **Business**, **Analysis & trust** and **Operations**. Every page starts with the store, the run and a validation badge.

| Screen | Shows |
|---|---|
| Overview (Business) | What the system does, the selected run at a glance (one line per crew), links to the pages, the data scope |
| Pipeline & architecture (Operations) | The pipeline diagram, the Flow result and gates, both crews and the total LLM usage, the run's files and the run commands |
| Data Quality | Validation, cleaning, the dataset contract and its check |
| EDA report | The EDA report and charts by product |
| Business Insights | The insights text with fact citations, and demand-pattern charts |
| Forecast | The next 28 days with filters, history against forecast, tables and the `forecast.csv` download |
| Model Evaluation | Whether the run is validated, backtest, final test, results by group and product, report and model card |

**After every `git pull` or branch switch, stop the app (Ctrl+C) and start it again.** A running Streamlit server keeps the Python modules it already loaded (for example `app/common.py`) and re-reads only the page scripts, so after an update a page can fail with an `AttributeError`. Restarting is the fix.

## Limitations

- One store and 20 products; results may not generalize.
- No inventory or stock-out data: a zero can mean no demand or no stock. The forecast is of sales, not of customer demand.
- M5 has no promotion or discount fields, so no causal claims are made.
- Intermittent-demand products are harder to forecast.
- The final test is a single 28-day window, with no uncertainty range. The future forecast has no score.
- Product selection and exploratory analysis used days that include two of the three backtest windows (see [data-and-ml.md](docs/data-and-ml.md)).
- The citation check proves that numbers in agent text are computed facts, not that every sentence is a sound conclusion; a person must review the reports.
- Forecasts are expected values for human review, not orders.
- Charts of actual sales are for local use only (D-27); the app is not prepared for public deployment.

## Documentation

| Document | Content |
|---|---|
| [project-specification.md](docs/project-specification.md) | All requirements (mandatory vs optional), source of truth |
| [architecture.md](docs/architecture.md) | System design, Flow, gates, diagrams, repository layout |
| [agents-and-tasks.md](docs/agents-and-tasks.md) | The seven agents, tasks and handoffs |
| [data-and-ml.md](docs/data-and-ml.md) | M5 dataset, ETL, 28-day forecasting, evaluation |
| [rag-and-recommendations.md](docs/rag-and-recommendations.md) | Agent 7 and RAG design (optional) |
| [database-design.md](docs/database-design.md) | Repository abstraction and Supabase schema (optional) |
| [implementation-plan.md](docs/implementation-plan.md) | Four-week plan and workflow |
| [testing-strategy.md](docs/testing-strategy.md) | Test layers and acceptance criteria |
| [security-reviews.md](docs/security-reviews.md) | Security reviews and accepted risks |
| [decisions.md](docs/decisions.md) | Decision log and open items |
| [progress.md](docs/progress.md) | Shared progress tracker |
| [deferred-tasks.md](docs/deferred-tasks.md) | Backlog of flagged and deferred tasks |
| [project-plan-simple.html](docs/project-plan-simple.html) | The whole plan in simple words (open in a browser) |
| [project-presentation-guide-he.md](docs/project-presentation-guide-he.md) | Hebrew guide for the presentation and demo ([HTML](docs/project-presentation-guide-he.html)) |
| [architecture-plan.md](docs/architecture-plan.md) | The planning document these docs were generated from |

Original inputs kept for reference: [Word specification](docs/RetailAI_Project_Specification.docx), [instructor brief](docs/final_project_brief_1.html). Contributor and Claude Code conventions: [CLAUDE.md](CLAUDE.md).

## Branching strategy

| Branch | Purpose |
|---|---|
| `main` | Stable, production-ready version; GitHub default branch. Changes arrive only by Pull Request from `dev` |
| `dev` | Shared integration and testing branch; all new work starts here |
| `feature/<task>`, `docs/<topic>` | Short-lived branches created from `dev`, merged back into `dev` by Pull Request |

Flow: branch from `dev`, implement and test, update [docs/progress.md](docs/progress.md), open a PR into `dev`, get review, merge. At a stable milestone, open a PR from `dev` into `main` after the phase gate. Details: [implementation-plan.md](docs/implementation-plan.md) and decision D-23 in [decisions.md](docs/decisions.md).
