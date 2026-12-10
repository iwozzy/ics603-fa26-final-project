"""Evaluation scoring and native evaluator configuration extensions."""

from dataclasses import dataclass

from pydantic_evals.evaluators import EvaluationReason, Evaluator, EvaluatorContext
from pydantic_evals.evaluators import LLMJudge as NativeLLMJudge

from evals.inputs import ExtractionInput
from evals.models import OutputMode, validate_output_mode


@dataclass(repr=False)
class LLMJudge(NativeLLMJudge):
    """Native judging with an output mode configurable in dataset YAML."""

    output_mode: OutputMode = "tool"

    def __post_init__(self) -> None:
        validate_output_mode(self.output_mode)


@dataclass
class TitleRecall(Evaluator[ExtractionInput, list[str], None]):
    def evaluate(
        self, ctx: EvaluatorContext[ExtractionInput, list[str], None]
    ) -> EvaluationReason:
        if not ctx.expected_output:
            raise ValueError("TitleRecall requires a nonempty expected title list")
        expected = {title.casefold(): title for title in ctx.expected_output}
        actual = {title.casefold() for title in ctx.output}
        missing = [title for folded, title in expected.items() if folded not in actual]
        return EvaluationReason(
            value=len(expected.keys() & actual) / len(expected),
            reason=f"Missing: {', '.join(missing)}" if missing else "",
        )
