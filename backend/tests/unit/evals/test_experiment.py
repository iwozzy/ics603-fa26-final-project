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
from evals.inputs import ExtractionInput
from evals.movie_title_text_extraction import validate_model_settings
from tests.unit.evals.test_harness import BrokenEvaluator


def test_import_has_no_side_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    blocked = Mock(side_effect=AssertionError("import caused a side effect"))
    for name in ("create_client", "configure_observability", "run"):
        monkeypatch.setattr(harness, name, blocked)
    importlib.reload(experiment)
    blocked.assert_not_called()


def test_variant_declarations_are_valid() -> None:
    assert experiment.VARIANTS
    names = [variant.name for variant in experiment.VARIANTS]
    assert len(set(names)) == len(names)
    for variant in experiment.VARIANTS:
        validate_model_settings(variant.model_settings)


@pytest.mark.parametrize("mode,exit_code", [("low", 0), ("task", 1), ("evaluator", 1)])
async def test_main_exit_policy(
    mode: str, exit_code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def extract(_: ExtractionInput) -> list[str]:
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
    run.assert_awaited_once()
    assert run.await_args is not None
    assert run.await_args.args == (experiment.VARIANTS,)
    controls = run.await_args.kwargs
    assert controls["datasets"] == [
        "movie_search_notes_mix",
        "movie_search_notes_2026",
        "movie_search_notes_misspelled",
    ]
    assert controls["experiment"] == "movie_title_text_extraction"
    assert controls["repeat"] > 0
    assert controls["max_concurrency"] > 0
    assert controls["case_timeout"] > 0


async def test_top_level_error_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        experiment, "run", AsyncMock(side_effect=ValueError("invalid config"))
    )
    with pytest.raises(ValueError, match="invalid config"):
        await experiment.main()
