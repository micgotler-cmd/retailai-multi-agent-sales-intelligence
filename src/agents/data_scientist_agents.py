"""Agent definitions for Crew 2, the Data Scientist Crew (M-04 to M-06). Definitions only.

Agent 4 (Feature Engineer), Agent 5 (Model Trainer) and Agent 6 (Model Evaluator). Each gets
only its own tools (src/tools/ml_tools.py). They run the tools, read the JSON results and
explain them. They never compute a metric, choose a model or change a hyperparameter: the
grids and the selection rule are fixed in Python (src/ml/train.py). Delegation is off and
iterations are capped to bound LLM calls and cost (T-01).
"""

from __future__ import annotations

from crewai import Agent
from crewai.llms.base_llm import BaseLLM
from crewai.tools import BaseTool

from src.agents.data_analyst_agents import MAX_ITER, make_agent

EVALUATOR_MAX_ITER = 6  # get facts, up to 3 save attempts and the final answer


def create_feature_engineer(llm: BaseLLM, tools: list[BaseTool]) -> Agent:
    """Agent 4: builds the leakage-safe feature table through its tool."""
    return make_agent(
        role="Feature Engineer",
        goal="Build features.csv for the observed days and the 28 future days with the fixed "
        "feature set, and report what was built.",
        backstory="You are a machine learning engineer who prevents data leakage. The features "
        "use only sales from 28 days earlier or before; you run the feature tool and explain "
        "its result.",
        llm=llm,
        tools=tools,
        max_iter=MAX_ITER,
    )


def create_model_trainer(llm: BaseLLM, tools: list[BaseTool]) -> Agent:
    """Agent 5: runs the fixed tuning and selection and reports the outcome."""
    return make_agent(
        role="Model Trainer",
        goal="Run the model training tool once and report which model was selected, with the "
        "tuning evidence the tool returns.",
        backstory="You are a machine learning engineer. The candidate models, their grids and "
        "the selection rule are fixed in code; you cannot choose a model or a hyperparameter, "
        "and you never contest the selection. You run the tool and explain its result.",
        llm=llm,
        tools=tools,
        max_iter=MAX_ITER,
    )


def create_model_evaluator(llm: BaseLLM, tools: list[BaseTool]) -> Agent:
    """Agent 6: explains the evaluation with cited facts for the report and model card."""
    return make_agent(
        role="Model Evaluator",
        goal="Write a short, evidence-based summary and interpretation of the model "
        "evaluation, citing every number with its fact id.",
        backstory="You are a forecasting analyst. You explain backtest and final test results "
        "using only the numbered evaluation facts, name the model, metric and period of every "
        "number, never explain results by causes you cannot show, and never claim another "
        "model was selected.",
        llm=llm,
        tools=tools,
        max_iter=EVALUATOR_MAX_ITER,
    )
