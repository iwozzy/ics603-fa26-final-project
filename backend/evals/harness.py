"""Typed native datasets and shared extraction experiment orchestration."""

import math
import re
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

from pydantic_ai import Agent
from pydantic_ai.settings import ModelSettings
from pydantic_evals import Dataset, set_eval_attribute
from pydantic_evals.reporting import EvaluationReport

from evals.costs import GatewayCostLifecycle
from evals.evaluators import TitleRecall
from evals.inputs import ExtractionInput, ImageInput, prepare_prompt
from evals.movie_title_text_extraction import (
    OutputMode,
    build_agent,
    create_client,
    validate_model_settings,
    validate_output_mode,
)
from evals.observability import configure_observability, flush_observability

ExtractionDataset = Dataset[ExtractionInput, list[str], None]
ExtractionReport = EvaluationReport[ExtractionInput, list[str], None]
_DATASET_DIR = Path(__file__).resolve().parent / "datasets"


def load_dataset(name: str) -> ExtractionDataset:
    if not re.fullmatch(r"[A-Za-z0-9_]+", name):
        raise ValueError("Select a dataset name, without a path or extension")
    directory = _DATASET_DIR.resolve()
    path = (directory / f"{name}.yaml").resolve()
    if not path.is_relative_to(directory):
        raise ValueError("Dataset must resolve inside the dataset directory")
    dataset = ExtractionDataset.from_file(path, custom_evaluator_types=[TitleRecall])
    if not dataset.cases:
        raise ValueError("Dataset must contain cases")
    names: set[str] = set()
    for case in dataset.cases:
        if not case.name or not case.name.strip() or case.name in names:
            raise ValueError("Case names must be nonempty and unique")
        names.add(case.name)
        if not isinstance(case.inputs, (str, ImageInput)):
            raise ValueError("Case inputs must be text or an image object")  # noqa: TRY004 — fixture validation has one error contract
        if isinstance(case.inputs, ImageInput):
            prepare_prompt(case.inputs, dataset_dir=directory)
        expected = case.expected_output
        if (
            not isinstance(expected, list)
            or not expected
            or not all(isinstance(title, str) for title in expected)
        ):
            raise ValueError("Expected output must be a nonempty list of strings")
    _validate_scoring(dataset)
    return dataset


@dataclass(frozen=True, init=False)
class Variant:
    name: str
    model: str
    instructions: str
    output_mode: OutputMode
    _model_settings: ModelSettings

    def __init__(
        self,
        name: str,
        model: str,
        instructions: str,
        model_settings: ModelSettings | None = None,
        *,
        output_mode: OutputMode = "prompted",
    ) -> None:
        validate_output_mode(output_mode)
        if not name.strip() or not instructions.strip():
            raise ValueError("Variant name and instructions must be nonempty")
        prefix, separator, model_id = model.partition(":")
        if prefix != "openai-chat" or not separator or not model_id.strip():
            raise ValueError("Models must use openai-chat:<model-id>")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "model", model)
        object.__setattr__(self, "instructions", instructions)
        object.__setattr__(self, "output_mode", output_mode)
        object.__setattr__(self, "_model_settings", deepcopy(model_settings or {}))

    @property
    def model_settings(self) -> ModelSettings:
        return deepcopy(self._model_settings)


def _validate_controls(
    variants: Sequence[Variant],
    datasets: Sequence[str],
    experiment: str,
    repeat: int,
    max_concurrency: int,
    case_timeout: float,
) -> None:
    for value in (repeat, max_concurrency):
        if type(value) is not int or value <= 0:
            raise ValueError("Repeat and concurrency must be positive integers")
    if (
        isinstance(case_timeout, bool)
        or not math.isfinite(case_timeout)
        or case_timeout <= 0
    ):
        raise ValueError("Case timeout must be positive and finite")
    if not variants or not datasets or not experiment.strip():
        raise ValueError("Select variants, datasets, and a nonempty experiment name")
    if len({variant.name for variant in variants}) != len(variants):
        raise ValueError("Variant names must be unique")


async def run(
    variants: Sequence[Variant],
    *,
    datasets: Sequence[str],
    experiment: str = "movie_title_text_extraction",
    repeat: int = 1,
    max_concurrency: int = 1,
    case_timeout: float = 60.0,
) -> list[ExtractionReport]:
    _validate_controls(
        variants, datasets, experiment, repeat, max_concurrency, case_timeout
    )
    for variant in variants:
        validate_model_settings(variant.model_settings)
    loaded = [(name, load_dataset(name)) for name in datasets]
    reports: list[ExtractionReport] = []
    try:
        remote = configure_observability()
        print(
            "Evaluation telemetry: OTLP export"
            if remote
            else "Evaluation telemetry: terminal-only"
        )
        async with create_client() as client:
            for dataset_name, dataset in loaded:
                baseline: ExtractionReport | None = None
                for variant in variants:
                    agent = build_agent(
                        model=variant.model,
                        instructions=variant.instructions,
                        model_settings=variant.model_settings,
                        client=client,
                        output_mode=variant.output_mode,
                    )

                    async def extract(
                        inputs: ExtractionInput,
                        bound_agent: Agent[None, list[str]] = agent,
                    ) -> list[str]:
                        result = await bound_agent.run(
                            prepare_prompt(inputs, dataset_dir=_DATASET_DIR)
                        )
                        assert result.usage.cost is not None
                        set_eval_attribute("gateway_cost", float(result.usage.cost))
                        return result.output

                    metadata = {
                        "experiment": experiment,
                        "dataset": dataset_name,
                        "variant": variant.name,
                        "model": variant.model,
                        "instructions": variant.instructions,
                        "model_settings": variant.model_settings,
                        "repeat": repeat,
                        "max_concurrency": max_concurrency,
                        "case_timeout": case_timeout,
                        "output_mode": variant.output_mode,
                        "sdk_retries": 0,
                        "output_retries": 0,
                        "task_retries": 0,
                        "evaluator_retries": 0,
                    }
                    report = await dataset.evaluate(
                        extract,
                        name=f"{experiment}/{dataset_name}/{variant.name}",
                        repeat=repeat,
                        max_concurrency=max_concurrency,
                        task_timeout=case_timeout,
                        metadata=metadata,
                        lifecycle=GatewayCostLifecycle,
                    )
                    report.print(
                        baseline=baseline,
                        include_durations=True,
                        include_errors=True,
                        include_evaluator_failures=True,
                    )
                    reports.append(report)
                    if baseline is None:
                        baseline = report
    finally:
        await flush_observability()
    return reports


def reports_failed(reports: Sequence[ExtractionReport]) -> bool:
    return any(
        report.failures
        or report.report_evaluator_failures
        or any(case.evaluator_failures for case in report.cases)
        for report in reports
    )


def _validate_scoring(dataset: ExtractionDataset) -> None:
    if dataset.report_evaluators:
        raise ValueError("Only TitleRecall case scoring is supported")
    for case in dataset.cases:
        evaluators = [*dataset.evaluators, *case.evaluators]
        if len(evaluators) != 1 or not isinstance(evaluators[0], TitleRecall):
            raise ValueError(
                "Every case must receive exactly one TitleRecall and no other evaluators"
            )
