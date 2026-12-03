"""Typed native datasets and shared extraction experiment orchestration."""
import re
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path

from pydantic_ai.settings import ModelSettings
from pydantic_evals import Dataset
from pydantic_evals.reporting import EvaluationReport

from evals.evaluators import TitleRecall

ExtractionDataset = Dataset[str, list[str], None]
ExtractionReport = EvaluationReport[str, list[str], None]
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
        if not isinstance(case.inputs, str):
            raise ValueError("Case inputs must be text")  # noqa: TRY004 — fixture validation has one error contract
        expected = case.expected_output
        if not isinstance(expected, list) or not expected or not all(isinstance(title, str) for title in expected):
            raise ValueError("Expected output must be a nonempty list of strings")
    return dataset


@dataclass(frozen=True, init=False)
class Variant:
    name: str
    model: str
    instructions: str
    _model_settings: ModelSettings

    def __init__(self, name: str, model: str, instructions: str, model_settings: ModelSettings | None = None) -> None:
        if not name.strip() or not instructions.strip():
            raise ValueError("Variant name and instructions must be nonempty")
        prefix, separator, model_id = model.partition(":")
        if prefix != "openai-chat" or not separator or not model_id.strip():
            raise ValueError("Models must use openai-chat:<model-id>")
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "model", model)
        object.__setattr__(self, "instructions", instructions)
        object.__setattr__(self, "_model_settings", deepcopy(model_settings or {}))

    @property
    def model_settings(self) -> ModelSettings:
        return deepcopy(self._model_settings)
