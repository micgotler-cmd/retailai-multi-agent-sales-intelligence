# UI/UX Redesign Plan: from analytical report to decision support

> **Status: plan only, not approved, nothing implemented.** Written 2026-12-04 against `dev` at `bb6d44e` (#56). **Order amended 2026-12-04 (D-16):** **part 1** (E-1, E-2, E-3, E-6, E-7, E-9 and E-10, the items without an Agent 7 dependency) is built **now**, before Agent 7 and RAG; **part 2** (E-4, E-5 and E-8) follows Agent 7, because it needs its output and forecast summary. The decisions in section 11 are still needed before the items that depend on them. Backlog entry: [DT-043](deferred-tasks.md#dt-043). Requirements are not changed here ([project-specification.md](project-specification.md), M-13, M-23, O-06); every point below that touches an approved decision (D-12, D-27, D-28, D-29, T-04) is marked **needs decision** and is not built before both developers approve it.

## 1. Goal

Turn the app from a long analytical report into a business-oriented decision support tool: the most important information first, technical detail one click away, fewer and more useful charts, and the same transparency, evidence and data protections as today. Not a restyling: information architecture, navigation and interaction change; the ML logic, agents, Flow, gates and run files do not.

## 2. Current application (reviewed)

**Platform:** Streamlit 1.67.0, Altair 6.3.0 (all interactive charts), Matplotlib 3.11 (static pictures, including every actual-sales chart), pandas 3.1. **Plotly is not installed.** Pages are in `app/views/`; helpers in `app/common.py`, `app/tables.py`, `app/charts.py` (438 lines), `app/crew_status.py`, `app/product_names.py`, `app/eda_display.py`. Navigation: Overview (Home), Data (Data Quality, EDA, Business Insights), Forecasting (Forecast, Model Evaluation); a sidebar run picker.

| Page | What it shows today | Elements (approx.) | Main problems |
|---|---|---|---|
| **Home** | Pipeline diagram, data scope, product-name table, Flow gates, Crew 2 outputs, per-crew LLM usage, total Flow usage, Crew 1 outputs, run commands | 3 headers, 5 subheaders, 5 tables, 7 captions, 4 warnings | An operations page, not an overview: no business number on it; LLM tokens and file checklists come before anything a manager needs |
| **Data Quality** | 11 checks, cleaning actions, 13 contract fields, assumptions, limitations, 9 Gate 1 rules | 4 headers, 5 tables | Fine for technical users; it is a business-facing menu item today |
| **EDA** | Two named product charts, the full EDA report in an iframe, download | iframe 1400 px, 1 chart | A very long report inside a page; charts duplicate Business Insights; product charts shown twice (DT-018) |
| **Business Insights** | Source banner, `insights.md` text, 6 charts each with a table view, 78-fact list | 5 subheaders, 6 charts, 8 expanders | Six fixed charts answer one question ("where is demand higher?") six times; long text before any chart |
| **Forecast** | Validation banner, filters, 3 KPIs, static history-plus-forecast picture, daily/28-day views, detailed forecast table, download | 3 subheaders, 2 Altair charts, 1 picture, 2 tables | Closest to the target; the history is a static picture by design (D-27); the detailed table is long |
| **Model Evaluation** | 5 tabs: backtest, final test, group and product, actual vs predicted (static), report and model card | 5 tabs, 7 Altair charts, 1 picture, 6 tables | Rich and correct, but entirely technical; a manager cannot tell "can I trust this forecast?" quickly |

### Findings

**Excessive information:** Home (operations detail), Model Evaluation (all tabs at equal weight), Business Insights (text, six charts, six tables, 78 facts), the EDA iframe.

**Charts that can be consolidated:**
- Business Insights' six bar charts (category, demand group, weekday, month, SNAP, events) → **one "Demand patterns" chart with a dimension selector** (and SNAP/events as a "compare days" mode), the six tables → one table view.
- EDA's two product charts and the report's product charts → the Product Explorer.
- Forecast's daily line and 28-day bars → one forecast chart with an aggregation control (day / week / 28-day total).
- Model Evaluation's metric bars for backtest, test and groups → one configurable "error" chart (scope: backtest window, test; grouping: overall, demand group, product).

**Redundant information:** product names (Home table, EDA, Forecast filters); validation status (Home, Forecast, Model Evaluation banners, while Data Quality/EDA/Insights do not show it at all, DT-012); run identity (sidebar caption and banners); demand-group facts (Insights and EDA report); the source/fallback banner logic (Insights and Model Evaluation reports).

**Opportunities for meaningful interaction:** shared product/category/demand-group filters across pages; click a product in a list to drill down; aggregation and date-range controls on forecast charts; selection on a chart filters the table next to it (Altair selections with `st.altair_chart(on_select=...)`); row selection in `st.dataframe` to open a product; deep links to a product (`st.query_params`); expandable evidence and citations.

## 3. Constraints that shape the design

| Constraint | Consequence for the UI |
|---|---|
| T-04 condition 4, D-12, **D-27** | Actual sales appear only as **static pictures of daily sums** for chosen products, never as an interactive chart, tooltip, table or download. **An interactive historical-versus-forecast chart (tooltips, zoom, brushing over actual sales) is a data view and needs an amendment of D-27 (needs decision).** Without it: the actual part stays a static picture; interaction applies to forecasts, errors and EDA aggregates only. Weekly aggregation of the static picture is allowed (it is still a sum) |
| D-27 access rule | Only `src/repositories/run_series.py` reads actual sales; windows of at most 120 days; no new reader |
| D-28 | Fictional names next to every code; ids stay the keys; nothing under `src/` imports `app/product_names.py`; screens say names are fictional |
| D-29 | No run button for the MVP; any UI action that could start a run or a paid call needs its own approval and safeguards. The redesign adds **none** |
| D-26 security rules | Agent and policy text only through `plain_markdown` / `named_markdown`; `model.joblib` never loaded; `check_run_id`; EDA iframe safety net kept |
| Citation integrity | `[Fnn]` and policy quotes shown exactly as validated; never shortened in a way that changes meaning; evidence always one click away |
| Validation states | A forecast that failed validation is never shown as a result; "not validated by the Flow" stays visible |
| Labels | Actual, forecast, synthetic (names, demo policies), simulated and hypothetical values each get a distinct, consistent label (component C-4) |
| No invented numbers | M5 has no costs, margins or promotion data: no revenue impact, profit or ROI figures unless computed in `src/` from real fields and labeled as estimates (see O-5, O-6) |

## 4. Target information architecture

Two clearly separated areas in `st.navigation`, plus one shared filter state:

| Section | Pages | Audience |
|---|---|---|
| **Business** | Dashboard (new default), Product Explorer (new), AI Advisor (Agent 7, replaces the planned Recommendations page DT-039), Demand Insights (Business Insights consolidated) | Store and category managers |
| **Analysis & trust** | Forecast details, Model Evaluation, Data Quality, EDA report | Analysts, reviewers |
| **Operations** | Run History / Logs (DT-001), Pipeline & architecture (today's Home operations content: gates, crew usage, outputs, commands) | Developers, instructor |

- Sidebar: run picker (unchanged), the validation status of the selected run as one badge on **every** page (fixes DT-012), a short "names are fictional" note.
- Shared filters (category, demand group, products) live in `st.session_state` and are honored by Dashboard, Product Explorer, Demand Insights and Forecast; a "reset filters" action.
- Each business page links to its evidence ("How was this computed?" → Model Evaluation / Data Quality / EDA) with `st.page_link`.

## 5. Wireframes (main screens)

All figures and percentages in the wireframes are **placeholders**, not results; product names are the fictional display names of D-28.

### 5.1 Dashboard (Business, default page)
```
┌ RetailAI · Westside Market (CA_1) · Run 2026-12-01 [✔ Validated] ───────────────┐
│ [Category ▼] [Demand group ▼]                                   [Reset filters] │
├───────────────┬───────────────┬───────────────┬────────────────────────────────┤
│ Next 28 days  │ vs previous   │ Forecast      │ AI recommendation               │
│ 1,234 units   │ 28 days ▼ 6%  │ error (MAE)   │ "Consider an inventory review   │
│ (forecast)    │ (needs D-27b) │ 1.12 · beats  │  for …" [Supported ▸ details]   │
│               │               │ baseline ✔    │                                 │
├───────────────┴───────────────┴───────────────┴────────────────────────────────┤
│ Sales outlook  [Day | Week | 28 days]           (actual = static picture, D-27) │
│ ▁▂▃▅▆▇█  actual ▏ forecast ░░░░                                                  │
├──────────────────────────────────────┬─────────────────────────────────────────┤
│ Needs attention (largest decline)    │ Opportunities (largest growth)          │
│ 1. Trash Bags       ▼ 18%  [Open ▸]  │ 1. Salted Crackers ▲ 12% [Open ▸]       │
│ 2. …                                 │ 2. …                                    │
├──────────────────────────────────────┴─────────────────────────────────────────┤
│ Key demand patterns: Sunday busiest (+56% vs Thursday) · SNAP days +23% (assoc.)│
│ [See Demand Insights ▸]  [How was this computed? ▸]                             │
└─────────────────────────────────────────────────────────────────────────────────┘
```
"vs previous 28 days" needs actual-sales totals: computed in `src/` (Agent 7's forecast summary, `src/ml/forecast_summary.py`, plan section 6) and shown as a number; **showing an aggregated actual total as a KPI is an interpretation of D-27 → needs decision (D-27b)**; without it the tile shows forecast change vs the backtest/test period or is omitted.

### 5.2 Product Explorer
```
┌ Products ─────────────────────────────────────── [Category ▼][Group ▼][Search 🔎] ┐
│ ┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐                   │
│ │ Salted Crackers  │ │ Trash Bags       │ │ Acrylic Paint Set│   [Cards | List]  │
│ │ FOODS_3_234·high │ │ HOUSEHOLD_1_494  │ │ HOBBIES_1_002    │                   │
│ │ 28d: 261 ▲ 12%   │ │ 28d: 88 ▼ 18%    │ │ 28d: 9  ■ stable │                   │
│ │ MAE 3.1 ✔        │ │ MAE 1.4 ✔        │ │ MAE 0.6 ✖ naive  │                   │
│ │ [Open] [Compare] │ │ [Open] [Compare] │ │ [Open] [Compare] │                   │
│ └──────────────────┘ └──────────────────┘ └──────────────────┘                   │
└──────────────────────────────────────────────────────────────────────────────────┘
Product detail (drill-down, st.query_params ?item=…)
┌ Salted Crackers (FOODS_3_234) · Foods · high demand ──────────── [◂ All products] ┐
│ [Overview] [Forecast] [Model performance] [Recommendation]                         │
│ Overview: 4 KPI tiles · history+forecast picture (static) · key facts [Fnn]        │
│ Forecast: interactive forecast chart (day/week), forecast table (predictions only) │
│ Model performance: MAE/RMSE vs Seasonal Naive for this item, error explanation     │
│ Recommendation: the AI Advisor card if this item was chosen (T-14), else "none"    │
└────────────────────────────────────────────────────────────────────────────────────┘
Compare (2-4 products): side-by-side KPI tiles + one forecast chart, one series per product
```

### 5.3 AI Advisor (Agent 7)
```
┌ AI Business Advisor ──────────────────────────── Run … [✔ Validated] ┐
│ ┌ Recommendation · Trash Bags ─────────────────── [Supported] ─────┐ │
│ │ Consider an inventory review for the next 4 weeks.               │ │
│ │ Forecast: 88 units (▼ 18% vs previous 28 days) · MAE 1.4         │ │
│ │ Why: demand is forecast to decline; INVENTORY_RULES §2 …         │ │
│ │ ⚠ Human approval required · Synthetic demo policy                │ │
│ │ ▸ Evidence (2 citations)   ▸ Limitations   ▸ Forecast reference  │ │
│ └──────────────────────────────────────────────────────────────────┘ │
│ States: Supported · Insufficient evidence ("No supporting policy     │
│ found") · Conflicting evidence · Unavailable ("Knowledge-grounded    │
│ recommendation unavailable", forecast unaffected) · Not run          │
└──────────────────────────────────────────────────────────────────────┘
```
"Expected business impact" is limited to forecast changes in units; no money, margin or uplift claims (no cost data; no causal claims).

### 5.4 Analysis & trust pages
- **Forecast details:** today's page with one forecast chart (aggregation control), the static history picture, the detailed table collapsed by default, the download.
- **Model Evaluation:** a one-line verdict first ("The selected model beats Seasonal Naive on X of 20 products; test MAE …"), then the existing tabs, unchanged in substance; one configurable error chart.
- **Data Quality:** a status summary row (validation ✔, cleaning, Gate 1 ✔) with the four sections collapsed.
- **EDA report:** unchanged report and download; the product charts move to the Product Explorer.
- **Pipeline & architecture:** today's Home operations content (diagram, gates, crew usage, outputs, commands), unchanged.

## 6. Reusable components (`app/ui/`, presentation only)

| ID | Component | Purpose |
|---|---|---|
| C-1 | `kpi_tile(label, value, delta, provenance, help)` | `st.metric` in a bordered container, with a provenance label and a help text that names the source file |
| C-2 | `status_badge(state)` | Validated / Not validated / Failed / Running, and recommendation states; icon + text, never color alone |
| C-3 | `page_header(title, run)` | Title, store, run, validation badge, one line |
| C-4 | `provenance(kind)` | Labels: Actual · Forecast · Synthetic · Simulation · Hypothetical; one style each |
| C-5 | `filter_bar(keys)` | Shared category / group / product filters backed by `st.session_state` |
| C-6 | `product_card(item, figures)` | Name + id, group, 28-day forecast, change, model check, actions |
| C-7 | `evidence_panel(evidence)` | Expandable citations: `source_id`, section, exact quote, "synthetic demo policy" |
| C-8 | `empty_state(kind, reason)` | Missing, failed, not run, insufficient evidence, unavailable: one wording per case |
| C-9 | `chart_frame(chart, caption, table)` | Chart + caption + "Show as table" (predictions and aggregates only) |
| C-10 | Theme tokens | Colors, spacing, status colors in one module and `.streamlit/config.toml` `[theme]` |

Rules: components receive prepared values (no file access, no computation of statistics); all text through `plain_markdown`/`named_markdown`; names from `product_names` only.

## 7. Charts

- **Library: keep Altair** (installed, already used, supports tooltips, interval and point selections, linked views and `on_select` in Streamlit 1.67). **Plotly would be a new dependency** (lockfile change, `pip-audit`, approval) and offers nothing essential here; it stays an option only if a needed interaction proves impossible in Altair.
- **Consolidated charts:** (1) Demand patterns (dimension selector); (2) Forecast (aggregation day / week / 28-day, products as series or summed, date range within the 28 days); (3) Errors (scope and grouping selectors); (4) the static actual+forecast picture (D-27), with a weekly option.
- **Interaction rules:** tooltips on every interactive chart, values formatted like the facts (`eda.fmt`); selections drive the table beside the chart; never more than one chart per question; palette validated for color-vision deficiency in light and dark mode (as in `app/charts.py`); a table view for every interactive chart.
- **Never interactive:** anything holding actual sales (unless D-27 is amended).

## 8. Visual identity

- `[theme]` in `.streamlit/config.toml`: primary color, background, text and a font from Streamlit's supported options; light and dark both checked.
- One RetailAI logo/wordmark (`st.logo`), no real retailer branding (the store and products are fictional, D-28).
- Typography and spacing: one heading scale (title, section, card title), bordered containers for cards, consistent 3-4 KPI rows; wide layout with columns that stack on narrow screens.
- Status colors reserved for states (validated, warning, failed) and always paired with an icon and a word.

## 9. Prioritized plan

**Essential (E): high impact, inside the coordinated phase.** Complexity: S < 0.5 day, M ≈ 1 day, L ≈ 2 days.

| ID | Improvement | Complexity | Depends on |
|---|---|---|---|
| E-1 | Navigation: Business / Analysis & trust / Operations; Home's operations content moves to "Pipeline & architecture". **In review (`feature/ui-navigation`):** Home becomes the Overview (run at a glance, links, data scope); "Business Insights" keeps its name (the spec's screen name, M-23); page addresses unchanged | S | Page-list tests updated |
| E-2 | Components C-1 to C-5, C-8, C-10 and the theme. **In review (`feature/ui-header-badge`):** `app/ui.py` with the page header, status badge, KPI tile, provenance labels and empty states, and the theme color; the filter bar (C-5) comes with its first user (E-6/E-7) | M | — |
| E-3 | Validation badge and run header on every page (also fixes DT-012). **In review (`feature/ui-header-badge`)** | S | E-2 |
| E-4 | Dashboard: KPIs, outlook, needs-attention and opportunity lists, advisor summary, links | L | E-2; forecast summary from Agent 7 work; D-27b for the actual-total tile |
| E-5 | Product Explorer: cards/list, filters, drill-down tabs, deep links | L | E-2, E-6 |
| E-6 | Consolidated Forecast chart (aggregation control) used by Forecast and Product Explorer. **In review (`feature/ui-forecast-chart`):** one chart with a Per day / Per week / 28-day total control and a "one line per product" switch (up to 8 products, fixed palette, never cycled); a table view under it; the detailed table collapsed; KPIs as shared tiles with their source; the duplicate green banner removed (the header badge says it) | M | — |
| E-7 | Demand Insights: one configurable patterns chart replacing six; text sectioned; facts list kept. **In review (`feature/ui-demand-patterns`):** the page keeps the name Business Insights; one chart with a "Compare by" control (Category, Demand group, Weekday, Month, SNAP days, Events), one table view, the association note on SNAP and events; the written insights in one tab per `##` section (nothing dropped, tested); facts list unchanged | M | — |
| E-8 | AI Advisor page and Dashboard card, all recommendation states | M | Agent 7 output (replaces DT-039) |
| E-9 | Model Evaluation verdict line and configurable error chart; tabs kept. **In review (`feature/ui-verdict-summary`):** a one-sentence verdict first (on how many products the model's test MAE is lower than Seasonal Naive's, from `metrics.json`; labeled "not validated, for diagnosis only" when it applies); the duplicate "Validated run" banner removed (warnings of a run validated with warnings stay). **Scope change:** no merged error chart, because the page keeps the backtest and the final test apart by rule and never mixes them in one chart | M | — |
| E-10 | Data Quality summary row, sections collapsed. **In review (`feature/ui-verdict-summary`):** three tiles (validation, cleaning, Gate 1) with their counts and source files; the four sections as boxes, closed when they pass and open by themselves on a problem or a missing file | S | E-2 |
| E-11 | Run History / Logs inside Operations (DT-001, approved design) | L | Mandatory item, scheduled anyway |

**Optional (O): future features, each needs its own approval.**

| ID | Feature | Note |
|---|---|---|
| O-1 | Product comparison (2-4 products) | M; after E-5 |
| O-2 | Interactive historical-vs-forecast chart with tooltips and brushing | **Needs an amendment of D-27 and a T-04 review**; otherwise the static picture stays |
| O-3 | Revenue estimate (units × last known price) | Only if computed in `src/`, labeled "estimate, prices may change" (D-07 excludes price from models); no margins (no cost data) |
| O-4 | Plotly | Only if an essential interaction needs it; dependency approval and audit |
| O-5 | **New Product Assessment** (input, comparable products, sales estimate, financial feasibility, what-if) | **Not in the requirements; needs a decision first.** M5 has no costs, margins or new-product data, so feasibility and what-if results would be **hypothetical**, computed in `src/`, labeled "simulation", never mixed with forecasts; comparable-product analysis must use training-period aggregates only; policy grounding through Agent 7 rules. Large (several days) |
| O-6 | What-if price or promotion scenarios | Overlaps DT-042; no promotion data, causal risk; simulation labels |
| O-7 | Custom logo and fonts beyond the theme options | Cosmetic |
| O-8 | Run button | D-29: its own approval and safeguards; not part of this redesign |

**Order (one small PR each), amended 2026-12-04 (D-16):** **part 1, now:** E-1 + E-2 + E-3 → E-6 → E-7 → E-10 + E-9; **then Agent 7 and RAG;** **part 2:** E-5 → E-8 → E-4 (needs the most inputs) → E-11 if not already done → optional items by decision.

## 10. Regression tests required

**Functional (AppTest):** every page loads with a complete run, a Crew-1-only run, a failed and an unvalidated run, and no run; navigation sections and page lists; shared filters survive page changes; deep links open the right product; every recommendation state; aggregation controls change the chart data; KPI values equal the values in the run files (no recomputation in pages).

**Usability:** the business pages show their key figures without scrolling at 1366×768 (browser check, DT-024); every chart has a table view or an equivalent; every status has text, not color alone; palette validator in light and dark mode; empty and error states have one consistent wording; manual walkthrough with both developers.

**Security and data integrity (must not regress):**
- No actual-sales values in any interactive chart spec, tooltip, table, selection payload or download (inspect the Vega-Lite specs and `st.dataframe` contents in tests); `run_series` remains the only reader, 120-day cap kept (D-27).
- `clean_data.csv`, `features.csv`, `model.joblib` never read or offered; downloads only from the D-12 allowlist.
- Agent and policy text only through `plain_markdown`/`named_markdown` (HTML injection tests); EDA iframe safety net kept.
- Every code shown with its name (existing name tests extended to new pages); `product_names` still not imported under `src/`.
- Citations and quotes displayed byte-identical to `recommendation.json` / `insights.md` after name substitution rules.
- No widget, callback or page load starts a run or makes a network call (network guard over the app tests); usage statistics off.
- Failed forecasts never shown as results; provenance labels present on every KPI and chart.
- Phase gate after the redesign: security review and end-to-end test (`CLAUDE.md`).

## 11. Decisions needed before implementation

1. Approve this plan and its order (after Agent 7, D-16).
2. **D-27b:** may an aggregated actual-sales total (for example "previous 28 days, all products") appear as a KPI number? Recommendation: yes, computed in `src/`, sums only, local use only.
3. **O-2:** keep actual sales static (recommended for the MVP) or amend D-27 for interactive history.
4. **O-5:** whether New Product Assessment is in scope at all (recommended: no for the MVP; a separate plan if wanted).
5. Theme colors and logo.

## 12. Out of scope

Changes to ML logic, agents, the Flow, gates or run files; new data sources; public deployment (D-17 needs a fresh T-04 review); the run button (D-29).
