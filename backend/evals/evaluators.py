"""Deterministic title recall without hidden title normalization."""

from dataclasses import dataclass

from pydantic_evals.evaluators import Evaluator, EvaluatorContext


@dataclass
class TitleRecall(Evaluator[str, list[str], None]):
    def evaluate(self, ctx: EvaluatorContext[str, list[str], None]) -> float:
        if not ctx.expected_output:
            raise ValueError("TitleRecall requires a nonempty expected title list")
        expected = {title.casefold() for title in ctx.expected_output}
        actual = {title.casefold() for title in ctx.output}
        return len(expected & actual) / len(expected)
