"""Movie-title extraction task policy and prompt preparation."""

from pathlib import Path

from pydantic_ai.messages import UserContent
from pydantic_evals import Dataset
from pydantic_evals.reporting import EvaluationReport

from evals.evaluators import TitleRecall
from evals.inputs import ExtractionInput, ImageInput, prepare_prompt
from evals.tasks import EvaluationTask

ExtractionDataset = Dataset[ExtractionInput, list[str], None]
ExtractionReport = EvaluationReport[ExtractionInput, list[str], None]

BASELINE_INSTRUCTIONS = """Extract only movie titles from the supplied note.
Remove commentary and use conventional title spelling. Return one title per
movie, in first-occurrence order. Do not use catalog lookups or external tools.
"""


def _validate_dataset(dataset: ExtractionDataset, directory: Path) -> None:
    for case in dataset.cases:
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
    if dataset.report_evaluators:
        raise ValueError("Only TitleRecall case scoring is supported")
    for case in dataset.cases:
        evaluators = [*dataset.evaluators, *case.evaluators]
        if len(evaluators) != 1 or not isinstance(evaluators[0], TitleRecall):
            raise ValueError(
                "Every case must receive exactly one TitleRecall and no other evaluators"
            )


def _prepare_prompt(
    inputs: ExtractionInput, directory: Path
) -> str | list[UserContent]:
    return prepare_prompt(inputs, dataset_dir=directory)


TASK = EvaluationTask(
    dataset_type=ExtractionDataset,
    prepare_prompt=_prepare_prompt,
    validate_dataset=_validate_dataset,
    custom_evaluator_types=(TitleRecall,),
)
