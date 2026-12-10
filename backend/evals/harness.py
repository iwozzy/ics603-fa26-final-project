"""Shared orchestration for typed native movie evaluation tasks."""

import math
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

from pydantic_ai import Agent
from pydantic_ai.settings import ModelSettings
from pydantic_evals import Case, set_eval_attribute
from pydantic_evals.reporting import EvaluationReport

from evals.costs import GatewayCostLifecycle
from evals.models import (
    OutputMode,
    build_agent,
    create_client,
    validate_model_name,
    validate_model_settings,
    validate_output_mode,
)
from evals.observability import configure_observability, flush_observability
from evals.tasks import EvaluationTask

_DATASET_DIR = Path(__file__).resolve().parent / "datasets"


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
        validate_model_name(model)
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


async def run[InputsT](
    variants: Sequence[Variant],
    *,
    task: EvaluationTask[InputsT],
    datasets: Sequence[str],
    experiment: str = "evaluation",
    repeat: int = 1,
    max_concurrency: int = 1,
    case_timeout: float = 60.0,
) -> list[EvaluationReport[InputsT, list[str], None]]:
    _validate_controls(
        variants, datasets, experiment, repeat, max_concurrency, case_timeout
    )
    for variant in variants:
        validate_model_settings(variant.model_settings)
    loaded = [
        (name, task.load_dataset(name, dataset_dir=_DATASET_DIR)) for name in datasets
    ]
    reports: list[EvaluationReport[InputsT, list[str], None]] = []

    def lifecycle(
        case: Case[InputsT, list[str], None],
    ) -> GatewayCostLifecycle[InputsT]:
        return GatewayCostLifecycle(case, metric_name=task.cost_metric)

    try:
        remote = configure_observability()
        print(
            "Evaluation telemetry: OTLP export"
            if remote
            else "Evaluation telemetry: terminal-only"
        )
        async with create_client() as client:
            for dataset_name, dataset in loaded:
                evaluator_metadata = (
                    task.bind_evaluators(dataset, client)
                    if task.bind_evaluators is not None
                    else {}
                )
                baseline: EvaluationReport[InputsT, list[str], None] | None = None
                for variant in variants:
                    agent = build_agent(
                        model=variant.model,
                        instructions=variant.instructions,
                        model_settings=variant.model_settings,
                        client=client,
                        output_mode=variant.output_mode,
                    )

                    async def generate(
                        inputs: InputsT,
                        bound_agent: Agent[None, list[str]] = agent,
                    ) -> list[str]:
                        result = await bound_agent.run(
                            task.prepare_prompt(inputs, _DATASET_DIR)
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
                        **evaluator_metadata,
                    }
                    report = await dataset.evaluate(
                        generate,
                        name=f"{experiment}/{dataset_name}/{variant.name}",
                        repeat=repeat,
                        max_concurrency=max_concurrency,
                        task_timeout=case_timeout,
                        metadata=metadata,
                        lifecycle=lifecycle,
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


def reports_failed[InputsT](
    reports: Sequence[EvaluationReport[InputsT, list[str], None]],
) -> bool:
    return any(
        report.failures
        or report.report_evaluator_failures
        or any(case.evaluator_failures for case in report.cases)
        for report in reports
    )
