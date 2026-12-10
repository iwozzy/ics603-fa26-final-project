"""Typed task definitions and common native fixture validation."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from openai import AsyncOpenAI
from pydantic_ai.messages import UserContent
from pydantic_evals import Dataset
from pydantic_evals.evaluators import Evaluator

Prompt = str | list[UserContent]


@dataclass(frozen=True)
class EvaluationTask[InputsT]:
    dataset_type: type[Dataset[InputsT, list[str], None]]
    prepare_prompt: Callable[[InputsT, Path], Prompt]
    validate_dataset: (
        Callable[[Dataset[InputsT, list[str], None], Path], None] | None
    ) = None
    custom_evaluator_types: tuple[type[Evaluator[InputsT, list[str], None]], ...] = ()
    bind_evaluators: (
        Callable[[Dataset[InputsT, list[str], None], AsyncOpenAI], dict[str, object]]
        | None
    ) = None
    cost_metric: str = "cost"

    def load_dataset(
        self, name: str, *, dataset_dir: Path
    ) -> Dataset[InputsT, list[str], None]:
        if not re.fullmatch(r"[A-Za-z0-9_]+", name):
            raise ValueError("Select a dataset name, without a path or extension")
        directory = dataset_dir.resolve()
        path = (directory / f"{name}.yaml").resolve()
        if not path.is_relative_to(directory):
            raise ValueError("Dataset must resolve inside the dataset directory")
        dataset = self.dataset_type.from_file(
            path, custom_evaluator_types=self.custom_evaluator_types
        )
        if not dataset.cases:
            raise ValueError("Dataset must contain cases")
        names: set[str] = set()
        for case in dataset.cases:
            if not case.name or not case.name.strip() or case.name in names:
                raise ValueError("Case names must be nonempty and unique")
            names.add(case.name)
        if self.validate_dataset is not None:
            self.validate_dataset(dataset, directory)
        return dataset
