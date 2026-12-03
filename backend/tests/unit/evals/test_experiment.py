import importlib
from unittest.mock import AsyncMock, Mock

import pytest

pytest.importorskip(
    "pydantic_ai", reason="Install optional dependencies with --group evals"
)
pytest.importorskip(
    "pydantic_evals", reason="Install optional dependencies with --group evals"
)

from pydantic_evals import Case

from evals import harness
from evals.evaluators import TitleRecall
from evals.experiments import movie_title_text_extraction as experiment
from evals.harness import ExtractionDataset
from evals.movie_title_text_extraction import BASELINE_INSTRUCTIONS
from tests.unit.evals.test_harness import BrokenEvaluator


def test_import_has_no_side_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    blocked = Mock(side_effect=AssertionError("import caused a side effect"))
    for name in ("create_client", "configure_observability", "run"):
        monkeypatch.setattr(harness, name, blocked)
    importlib.reload(experiment)
    blocked.assert_not_called()


def test_baseline_declaration() -> None:
    assert len(experiment.VARIANTS) == 1
    variant = experiment.VARIANTS[0]
    assert variant.name == "baseline"
    assert variant.model == "openai-chat:gpt-4.1-nano"
    assert variant.instructions == BASELINE_INSTRUCTIONS


@pytest.mark.parametrize("mode,exit_code", [("low", 0), ("task", 1), ("evaluator", 1)])
async def test_main_exit_policy(
    mode: str, exit_code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def extract(_: str) -> list[str]:
        if mode == "task":
            raise RuntimeError("task failure")
        return ["Other"]

    dataset = ExtractionDataset(
        name="synthetic",
        cases=[Case(name="one", inputs="note", expected_output=["Parasite"])],
        evaluators=[BrokenEvaluator()] if mode == "evaluator" else [TitleRecall()],
    )
    report = await dataset.evaluate(extract, progress=False)
    run = AsyncMock(return_value=[report])
    monkeypatch.setattr(experiment, "run", run)
    assert await experiment.main() == exit_code
    run.assert_awaited_once_with(
        experiment.VARIANTS,
        datasets=["movie_title_text_extraction"],
        experiment="movie_title_text_extraction",
        repeat=1,
        max_concurrency=1,
        case_timeout=60.0,
    )


async def test_top_level_error_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        experiment, "run", AsyncMock(side_effect=ValueError("invalid config"))
    )
    with pytest.raises(ValueError, match="invalid config"):
        await experiment.main()
