"""Typed movie preferences, suggestion fixtures and gateway judge setup."""

from pathlib import Path
from typing import Annotated

from openai import AsyncOpenAI
from pydantic import BaseModel, ConfigDict, StringConstraints
from pydantic_evals import Dataset
from pydantic_evals.reporting import EvaluationReport

from evals.evaluators import LLMJudge
from evals.models import build_model, validate_model_name, validate_model_settings
from evals.tasks import EvaluationTask


class MoviePreferences(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    following: list[Annotated[str, StringConstraints(pattern=r"\S")]]
    watchlist: list[Annotated[str, StringConstraints(pattern=r"\S")]]
    seen: list[Annotated[str, StringConstraints(pattern=r"\S")]]


SuggestionDataset = Dataset[MoviePreferences, list[str], None]
SuggestionReport = EvaluationReport[MoviePreferences, list[str], None]


def _validate_dataset(dataset: SuggestionDataset, directory: Path) -> None:
    if (
        dataset.report_evaluators
        or any(case.evaluators for case in dataset.cases)
        or len(dataset.evaluators) != 1
        or not isinstance(dataset.evaluators[0], LLMJudge)
    ):
        raise ValueError("Suggestions require one dataset-level LLMJudge")
    judge = dataset.evaluators[0]
    if not judge.include_input or not isinstance(judge.model, str):
        raise ValueError("Suggestion judge requires inputs and an explicit model")
    validate_model_name(judge.model)
    if not judge.rubric.strip():
        raise ValueError("Judge rubric must be nonempty")
    validate_model_settings(judge.model_settings or {})


def _bind_judge(dataset: SuggestionDataset, client: AsyncOpenAI) -> dict[str, object]:
    """Bind the native judge to the runner's endpoint, client and cost hook."""
    judge = dataset.evaluators[0]
    assert isinstance(judge, LLMJudge) and isinstance(judge.model, str)
    model = judge.model
    judge.model = build_model(model=model, client=client, output_mode=judge.output_mode)
    return {
        "judge_model": model,
        "judge_model_settings": judge.model_settings or {},
        "judge_output_mode": judge.output_mode,
    }


def _prepare_prompt(inputs: MoviePreferences, directory: Path) -> str:
    return inputs.model_dump_json()


TASK = EvaluationTask(
    dataset_type=SuggestionDataset,
    prepare_prompt=_prepare_prompt,
    validate_dataset=_validate_dataset,
    bind_evaluators=_bind_judge,
    custom_evaluator_types=(LLMJudge,),
    cost_metric="generation_cost",
)
