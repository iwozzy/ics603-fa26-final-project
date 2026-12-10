import importlib
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

pytest.importorskip(
    "pydantic_ai", reason="Install optional dependencies with --group evals"
)
pytest.importorskip(
    "pydantic_evals", reason="Install optional dependencies with --group evals"
)

import httpx2 as httpx
from openai import AsyncOpenAI
from pydantic_evals.reporting import EvaluationReport

from evals import harness, models, movie_suggestions
from evals.costs import capture_gateway_cost
from evals.evaluators import LLMJudge
from evals.experiments import movie_suggestions as experiment
from evals.harness import Variant
from tests.unit.evals.test_agent import completion, tool_completion


def test_preferences_load_independently_of_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    dataset = movie_suggestions.TASK.load_dataset(
        "movie_suggestions_mix", dataset_dir=harness._DATASET_DIR
    )
    assert len(dataset.cases) == 3
    assert dataset.cases[0].inputs.following == [
        "Matthew McConaughey",
        "Ryan Gosling",
        "Matt Damon",
    ]
    assert dataset.cases[0].expected_output is None


@pytest.mark.parametrize(
    "bad_input", ["note", {}, {"following": [7], "watchlist": [], "seen": []}]
)
def test_invalid_preferences_fail_preflight(
    bad_input: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "invalid.yaml"
    path.write_text(json.dumps({"cases": [{"name": "one", "inputs": bad_input}]}))
    with pytest.raises(ValueError):
        movie_suggestions.TASK.load_dataset("invalid", dataset_dir=tmp_path)


@pytest.mark.parametrize("mode", ["pass", "fail", "generation_error", "judge_error"])
@pytest.mark.parametrize("judge_output_mode", ["prompted", "tool", "default"])
async def test_generation_and_judging_share_endpoint_and_preserve_preferences(
    mode: str, judge_output_mode: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_suggestion_fixture(tmp_path, judge_output_mode)
    expected_judge_mode = "prompted" if judge_output_mode == "prompted" else "tool"
    if judge_output_mode == "default":
        path = tmp_path / "synthetic_suggestions.yaml"
        fixture = json.loads(path.read_text())
        del fixture["evaluators"][0]["LLMJudge"]["output_mode"]
        path.write_text(json.dumps(fixture))
    monkeypatch.setattr(harness, "_DATASET_DIR", tmp_path)
    bodies: list[dict[str, Any]] = []
    reports: list[Any] = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "provider.invalid"
        body = json.loads(request.content)
        bodies.append(body)
        return suggestion_response(body, mode=mode, output_mode=expected_judge_mode)

    client = AsyncOpenAI(
        api_key="synthetic-test-value",
        base_url="https://provider.invalid/v1",
        max_retries=0,
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(respond),
            event_hooks={"response": [capture_gateway_cost]},
        ),
    )
    monkeypatch.setattr(harness, "create_client", lambda: client)
    monkeypatch.setattr(harness, "configure_observability", lambda: False)
    monkeypatch.setattr(harness, "flush_observability", AsyncMock())

    def capture(self: Any, **kwargs: Any) -> None:
        reports.append(self)

    monkeypatch.setattr(EvaluationReport, "print", capture)
    # Quality assertions are reported; generation and evaluator errors fail the run.
    result = await harness.run(
        [Variant("test", "openai-chat:test-generator", "Recommend movies")],
        datasets=["synthetic_suggestions"],
        experiment="movie_suggestions",
        task=movie_suggestions.TASK,
        max_concurrency=10,
    )
    assert harness.reports_failed(result) is mode.endswith("error")
    assert client.is_closed()
    assert len(bodies) == (1 if mode == "generation_error" else 2)
    generations = [body for body in bodies if body["model"] == "test-generator"]
    judges = [body for body in bodies if body["model"] == "test-judge"]
    assert len(generations) == 1
    assert len(judges) == (0 if mode == "generation_error" else 1)
    assert all(body["model"] == "test-generator" for body in generations)
    for body in judges:
        assert bool(body.get("tools")) is (expected_judge_mode == "tool")
        assert "response_format" not in body
    prompts = [
        json.loads(next(m["content"] for m in body["messages"] if m["role"] == "user"))
        for body in generations
    ]
    space_prompt = next(
        prompt for prompt in prompts if prompt["watchlist"] == ["Gravity"]
    )
    assert space_prompt["seen"] == ["Project Hail Mary", "The Martian", "Interstellar"]
    if judges:
        assert all("Arrival" in json.dumps(body["messages"]) for body in judges)
        assert any("Gravity" in json.dumps(body["messages"]) for body in judges)
    assert len(reports) == 1
    assert reports[0].experiment_metadata["judge_output_mode"] == expected_judge_mode
    if mode == "generation_error":
        assert len(reports[0].failures) == 1
        return
    assert not reports[0].failures
    for case in reports[0].cases:
        if mode == "judge_error":
            assert case.evaluator_failures
        else:
            assert case.assertions["suggestion_alignment"].value is (mode == "pass")
        assert case.metrics["generation_cost"] == 0.01


def suggestion_response(
    body: dict[str, Any], *, mode: str, output_mode: str
) -> httpx.Response:
    if body["model"] == "test-judge":
        if mode == "judge_error":
            return httpx.Response(
                429, json={"error": {"message": "Synthetic judge failure"}}
            )
        verdict = json.dumps(
            {
                "reason": "Synthetic alignment verdict",
                "pass": mode == "pass",
                "score": float(mode == "pass"),
            }
        )
        result = (
            tool_completion(verdict) if output_mode == "tool" else completion(verdict)
        )
        result.headers["x-litellm-response-cost"] = "0.02"
        return result
    if mode == "generation_error":
        return httpx.Response(
            400, json={"error": {"message": "Synthetic generation failure"}}
        )
    result = completion('{"response": ["Arrival", "Moon", "Ad Astra"]}')
    result.headers["x-litellm-response-cost"] = "0.01"
    return result


def write_suggestion_fixture(directory: Path, output_mode: object = "tool") -> None:
    (directory / "synthetic_suggestions.yaml").write_text(
        json.dumps(
            {
                "cases": [
                    {
                        "name": "space",
                        "inputs": {
                            "following": ["Matt Damon"],
                            "watchlist": ["Gravity"],
                            "seen": [
                                "Project Hail Mary",
                                "The Martian",
                                "Interstellar",
                            ],
                        },
                    }
                ],
                "evaluators": [
                    {
                        "LLMJudge": {
                            "model": "openai-chat:test-judge",
                            "output_mode": output_mode,
                            "rubric": "Require three distinct, unseen recommendations.",
                            "include_input": True,
                            "assertion": {
                                "evaluation_name": "suggestion_alignment",
                                "include_reason": True,
                            },
                        }
                    }
                ],
            }
        )
    )


@pytest.mark.parametrize("output_mode", ["native", "", None, ["tool"]])
def test_invalid_judge_output_mode_fails_preflight(
    output_mode: object, tmp_path: Path
) -> None:
    write_suggestion_fixture(tmp_path, output_mode)
    with pytest.RaisesGroup(pytest.RaisesExc(ValueError, match="output mode")):
        movie_suggestions.TASK.load_dataset(
            "synthetic_suggestions", dataset_dir=tmp_path
        )


@pytest.mark.parametrize("output_mode", ["prompted", "tool"])
def test_judge_output_mode_survives_dataset_roundtrip(
    output_mode: str, tmp_path: Path
) -> None:
    write_suggestion_fixture(tmp_path, output_mode)
    dataset = movie_suggestions.TASK.load_dataset(
        "synthetic_suggestions", dataset_dir=tmp_path
    )
    dataset.to_file(tmp_path / "roundtrip.yaml")
    restored = movie_suggestions.TASK.load_dataset("roundtrip", dataset_dir=tmp_path)
    judge = restored.evaluators[0]
    assert isinstance(judge, LLMJudge)
    assert judge.output_mode == output_mode


def test_import_does_not_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked() -> None:
        raise AssertionError("import caused a side effect")

    monkeypatch.setattr(models, "create_client", blocked)
    importlib.reload(experiment)


async def test_experiment_delegates_to_shared_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = AsyncMock(return_value=[])
    monkeypatch.setattr(experiment, "run", runner, raising=False)

    def blocked() -> None:
        raise AssertionError("experiment bypassed the shared runner")

    monkeypatch.setattr(experiment, "create_client", blocked, raising=False)
    assert await experiment.main() == 0
    runner.assert_awaited_once_with(
        experiment.VARIANTS,
        datasets=["movie_suggestions_mix"],
        experiment="movie_suggestions",
        task=movie_suggestions.TASK,
        repeat=1,
        max_concurrency=10,
        case_timeout=60.0,
    )
