import asyncio
import base64
import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, override
from unittest.mock import AsyncMock, Mock

import pytest

pytest.importorskip(
    "pydantic_ai", reason="Install optional dependencies with --group evals"
)
pytest.importorskip(
    "pydantic_evals", reason="Install optional dependencies with --group evals"
)

import httpx2 as httpx
from openai import AsyncOpenAI
from pydantic_ai.settings import ModelSettings
from pydantic_evals import Dataset
from pydantic_evals.evaluators import Evaluator, EvaluatorContext
from pydantic_evals.reporting import EvaluationReport, EvaluatorFailure

from evals import harness
from evals.costs import capture_gateway_cost
from evals.harness import Variant
from evals.inputs import ExtractionInput, ImageInput
from evals.models import OutputMode
from evals.movie_title_text_extraction import TASK as EXTRACTION_TASK
from evals.movie_title_text_extraction import ExtractionReport
from tests.unit.evals.test_agent import completion, tool_completion


class TrackedClient(AsyncOpenAI):
    close_count = 0

    @override
    async def close(self) -> None:
        self.close_count += 1
        await super().close()


async def test_runs_another_typed_task_without_task_specific_runner_support(
    environment: tuple[Any, Any, Any], tmp_path: Path
) -> None:
    from evals.tasks import EvaluationTask

    requests, install, _ = environment
    client = install()
    (tmp_path / "numbers.yaml").write_text(
        json.dumps({"cases": [{"name": "seven", "inputs": 7}]})
    )

    def prompt(value: int, directory: Path) -> str:
        return f"Catalog number {value}"

    task = EvaluationTask(
        dataset_type=Dataset[int, list[str], None], prepare_prompt=prompt
    )
    reports = await harness.run(
        [Variant("numbers", "openai-chat:test-model", "Find titles")],
        datasets=["numbers"],
        experiment="numbers",
        task=task,
    )
    assert requests[0]["messages"][-1] == {
        "role": "user",
        "content": "Catalog number 7",
    }
    assert reports[0].cases[0].inputs == 7
    assert reports[0].cases[0].output == ["Parasite", "PARASITE"]
    assert reports[0].cases[0].metrics["cost"] == 0.0
    assert not harness.reports_failed(reports)
    assert client.is_closed()


@pytest.fixture
def environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[list[dict[str, Any]], Callable[..., TrackedClient], AsyncMock]:
    for name in ("first", "second"):
        (tmp_path / f"{name}.yaml").write_text(
            json.dumps(
                {
                    "name": name,
                    "cases": [
                        {
                            "name": f"{name}-{i}",
                            "inputs": f"{name}-note-{i}",
                            "expected_output": ["Parasite"],
                        }
                        for i in range(2)
                    ],
                    "evaluators": ["TitleRecall"],
                }
            )
        )
    monkeypatch.setattr(harness, "_DATASET_DIR", tmp_path)
    monkeypatch.setattr(harness, "configure_observability", Mock(return_value=False))
    flush = AsyncMock()
    monkeypatch.setattr(harness, "flush_observability", flush)
    requests: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return completion()

    def install(handler: Any = respond) -> TrackedClient:
        client = TrackedClient(
            api_key="synthetic-test-value",
            base_url="https://provider.invalid/v1",
            max_retries=0,
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(handler),
                event_hooks={"response": [capture_gateway_cost]},
            ),
        )
        monkeypatch.setattr(harness, "create_client", lambda: client)
        return client

    return requests, install, flush


async def test_runs_all_variants_repeats_and_dataset_baselines(
    environment: tuple[Any, Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    requests, install, flush = environment
    client = install()
    printed: list[tuple[ExtractionReport, ExtractionReport | None]] = []

    def capture(self: ExtractionReport, **kwargs: Any) -> None:
        printed.append((self, kwargs.get("baseline")))

    monkeypatch.setattr(EvaluationReport, "print", capture)
    variants = [
        Variant(
            "base", "openai-chat:first-model", "first instructions", {"temperature": 0}
        ),
        Variant(
            "other",
            "openai-chat:second-model",
            "second instructions",
            {"temperature": 1},
        ),
    ]
    reports = await harness.run(
        variants,
        datasets=["first", "second"],
        experiment="trial",
        repeat=2,
        task=EXTRACTION_TASK,
    )
    assert len(requests) == 16
    assert [r.name for r in reports] == [
        "trial/first/base",
        "trial/first/other",
        "trial/second/base",
        "trial/second/other",
    ]
    assert [base for _, base in printed] == [None, reports[0], None, reports[2]]
    for index, report in enumerate(reports):
        variant = variants[index % 2]
        assert len(report.cases) == 4
        metadata = report.experiment_metadata
        assert metadata is not None
        assert metadata["model"] == variant.model
        assert metadata["instructions"] == variant.instructions
        assert metadata["model_settings"] == variant.model_settings
        assert metadata["repeat"] == 2
        assert metadata["max_concurrency"] == 1
        assert metadata["case_timeout"] == 60.0
        assert metadata["output_mode"] == "prompted"
        assert (
            metadata["sdk_retries"]
            == metadata["output_retries"]
            == metadata["task_retries"]
            == metadata["evaluator_retries"]
            == 0
        )
        for body in requests[index * 4 : (index + 1) * 4]:
            assert body["model"] == variant.model.split(":", 1)[1]
            assert body["temperature"] == variant.model_settings["temperature"]
            assert variant.instructions in json.dumps(body["messages"])
            assert len([m for m in body["messages"] if m["role"] == "user"]) == 1
            assert all(m["role"] != "assistant" for m in body["messages"])
    assert client.close_count == 1 and client.is_closed()
    flush.assert_awaited_once()


async def test_concurrency_bound(environment: tuple[Any, Any, Any]) -> None:
    _, install, _ = environment
    active = peak = 0
    full = asyncio.Event()
    release = asyncio.Event()
    models: list[str] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal active, peak
        models.append(json.loads(request.content)["model"])
        active += 1
        peak = max(peak, active)
        if active == 2:
            full.set()
        try:
            await release.wait()
            return completion()
        finally:
            active -= 1

    client = install(respond)
    variants = [
        Variant("one", "openai-chat:one", "extract"),
        Variant("two", "openai-chat:two", "extract"),
    ]
    task = asyncio.create_task(
        harness.run(
            variants,
            datasets=["first"],
            repeat=2,
            max_concurrency=2,
            task=EXTRACTION_TASK,
        )
    )
    await asyncio.wait_for(full.wait(), 5)
    assert active == 2
    assert models == ["one", "one"]
    release.set()
    await task
    assert peak == 2
    assert models == ["one"] * 4 + ["two"] * 4
    assert active == 0 and client.is_closed()


async def test_mixed_output_modes_reach_requests_and_report_metadata(
    environment: tuple[Any, Any, Any],
) -> None:
    _, install, _ = environment
    bodies: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        return tool_completion() if body.get("tools") else completion()

    install(respond)
    reports = await harness.run(
        [
            Variant("prompted", "openai-chat:test-model", "extract"),
            Variant("tool", "openai-chat:test-model", "extract", output_mode="tool"),
        ],
        datasets=["first"],
        task=EXTRACTION_TASK,
    )
    assert not harness.reports_failed(reports)
    assert len(bodies) == 4
    assert [bool(body.get("tools")) for body in bodies] == [False, False, True, True]
    for report, mode in zip(reports, ["prompted", "tool"], strict=True):
        assert report.experiment_metadata is not None
        assert report.experiment_metadata["output_mode"] == mode
        assert len(report.cases) == 2
        for case in report.cases:
            assert case.output == ["Parasite", "PARASITE"]
            assert case.scores["TitleRecall"].value == 1.0
            assert case.metrics["cost"] == 0.0


@pytest.mark.parametrize(
    "kwargs",
    [
        *(
            {key: value}
            for key in ("repeat", "max_concurrency")
            for value in (0, -1, 1.5, True)
        ),
        *(
            {"case_timeout": value}
            for value in (0, -1, float("nan"), float("inf"), True)
        ),
        {"experiment": " "},
        {"variants": []},
        {"datasets": []},
        {"variants": [Variant("same", "openai-chat:a", "extract")] * 2},
        {"datasets": ["first", "missing"]},
    ],
)
async def test_preflight_checks_all_inputs(
    kwargs: dict[str, Any],
    environment: tuple[Any, Any, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = Mock(side_effect=AssertionError("client created before validation"))
    config = Mock(side_effect=AssertionError("configured before validation"))
    monkeypatch.setattr(harness, "create_client", client)
    monkeypatch.setattr(harness, "configure_observability", config)
    arguments: dict[str, Any] = {
        "variants": [Variant("base", "openai-chat:test-model", "extract")],
        "datasets": ["first"],
    } | kwargs
    with pytest.raises((ValueError, FileNotFoundError)):
        await harness.run(**arguments, task=EXTRACTION_TASK)
    client.assert_not_called()
    config.assert_not_called()


async def test_settings_metadata_uses_variant_snapshot(
    environment: tuple[Any, Any, Any],
) -> None:
    requests, install, _ = environment
    install()
    settings: ModelSettings = {"temperature": 0}
    variant = Variant("base", "openai-chat:test-model", "extract", settings)
    settings["temperature"] = 1
    reports = await harness.run([variant], datasets=["first"], task=EXTRACTION_TASK)
    assert requests[0]["temperature"] == 0
    assert reports[0].experiment_metadata is not None
    assert reports[0].experiment_metadata["model_settings"] == {"temperature": 0}


@pytest.mark.parametrize("mode", ["low", "malformed", "400", "429", "deadline"])
async def test_failure_and_low_score_are_distinct(
    mode: str, environment: tuple[Any, Any, Any]
) -> None:
    _, install, flush = environment
    calls = 0

    async def respond(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if mode == "deadline":
            await asyncio.Event().wait()
        if mode in ("400", "429"):
            return httpx.Response(
                int(mode), json={"error": {"message": "test failure"}}
            )
        return completion('{"response":["Other"]}' if mode == "low" else "not JSON")

    client = install(respond)
    reports = await harness.run(
        [Variant("base", "openai-chat:test-model", "extract")],
        datasets=["first"],
        case_timeout=0.05 if mode == "deadline" else 5,
        task=EXTRACTION_TASK,
    )
    assert calls == 2
    assert harness.reports_failed(reports) is (mode != "low")
    if mode == "low":
        assert reports[0].cases[0].scores["TitleRecall"].value == 0.0
    else:
        assert len(reports[0].failures) == 2
    assert client.close_count == 1 and client.is_closed()
    flush.assert_awaited_once()


@dataclass
class BrokenEvaluator(Evaluator[ExtractionInput, list[str], None]):
    def evaluate(
        self, ctx: EvaluatorContext[ExtractionInput, list[str], None]
    ) -> float:
        raise RuntimeError("evaluator failure")


async def test_evaluator_failure_affects_exit(
    environment: tuple[Any, Any, Any], tmp_path: Path
) -> None:
    _, install, _ = environment
    install()
    (tmp_path / "broken.yaml").write_text(
        json.dumps(
            {
                "cases": [{"name": "one", "inputs": "note"}],
                "evaluators": ["BrokenEvaluator"],
            }
        )
    )
    task = replace(
        EXTRACTION_TASK,
        validate_dataset=None,
        custom_evaluator_types=(BrokenEvaluator,),
    )
    reports = await harness.run(
        [Variant("base", "openai-chat:test-model", "extract")],
        datasets=["broken"],
        task=task,
    )
    assert not reports[0].failures
    assert reports[0].cases[0].evaluator_failures
    assert harness.reports_failed(reports)
    report = ExtractionReport(
        name="report-level",
        cases=[],
        report_evaluator_failures=[
            EvaluatorFailure(
                name="broken",
                source=BrokenEvaluator().as_spec(),
                error_message="failure",
                error_stacktrace="",
            )
        ],
    )
    assert harness.reports_failed([report])


@pytest.mark.parametrize("cancel", [True, False])
async def test_cancel_closes_client_and_flushes(
    cancel: bool, environment: tuple[Any, Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, install, flush = environment
    started = asyncio.Event()
    active = 0

    async def respond(_: httpx.Request) -> httpx.Response:
        nonlocal active
        active += 1
        started.set()
        try:
            await asyncio.Event().wait()
            return completion()
        finally:
            active -= 1

    client = install(respond)
    if not cancel:

        async def fail(*args: Any, **kwargs: Any) -> ExtractionReport:
            raise RuntimeError("evaluation itself failed")

        monkeypatch.setattr(Dataset, "evaluate", fail)
    task = asyncio.create_task(
        harness.run(
            [Variant("base", "openai-chat:test-model", "extract")],
            datasets=["first"],
            max_concurrency=2,
            task=EXTRACTION_TASK,
        )
    )
    if cancel:
        await asyncio.wait_for(started.wait(), 5)
        task.cancel()
    with pytest.raises(asyncio.CancelledError if cancel else RuntimeError):
        await task
    assert active == 0
    assert client.close_count == 1 and client.is_closed()
    flush.assert_awaited_once()


@pytest.mark.parametrize(
    "settings",
    [
        {"max_retries": 1},
        {"top_k": 2},
        {"extra_headers": {"X-Synthetic-Tag": "probe"}},
        *(
            {"extra_body": {key: "override"}}
            for key in (
                "model",
                "messages",
                "tools",
                "tool_choice",
                "response_format",
                "stream",
                "n",
                "temperature",
            )
        ),
    ],
)
async def test_variant_settings_rejected_before_dispatch(
    settings: Any, environment: tuple[Any, Any, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    blocked = Mock(side_effect=AssertionError("side effect before settings validation"))
    monkeypatch.setattr(harness, "create_client", blocked)
    monkeypatch.setattr(harness, "configure_observability", blocked)
    variants = [
        Variant("baseline", "openai-chat:test-model", "extract"),
        Variant("invalid", "openai-chat:other", "extract", settings),
    ]
    with pytest.raises(ValueError):
        await harness.run(variants, datasets=["first"], task=EXTRACTION_TASK)
    blocked.assert_not_called()


def write_photo_dataset(directory: Path, filenames: list[str]) -> None:
    for filename in filenames:
        (directory / filename).write_bytes(b"synthetic image\x00\xff")
    (directory / "photos.yaml").write_text(
        json.dumps(
            {
                "cases": [
                    {
                        "name": filename,
                        "inputs": {"image": filename},
                        "expected_output": ["Parasite"],
                    }
                    for filename in filenames
                ],
                "evaluators": ["TitleRecall"],
            }
        )
    )


@pytest.mark.parametrize(
    "suffix,media_type",
    [
        (".png", "image/png"),
        (".jpg", "image/jpeg"),
        (".jpeg", "image/jpeg"),
        (".HEIC", "image/heic"),
    ],
)
@pytest.mark.parametrize("output_mode", ["prompted", "tool"])
async def test_photo_requests_preserve_format_bytes_and_output(
    suffix: str,
    media_type: str,
    output_mode: OutputMode,
    environment: tuple[Any, Any, Any],
    tmp_path: Path,
) -> None:
    _, install, _ = environment
    filename = f"photo{suffix}"
    write_photo_dataset(tmp_path, [filename])
    bodies: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        bodies.append(body)
        response = tool_completion() if body.get("tools") else completion()
        response.headers["x-litellm-response-cost"] = "0.25"
        return response

    install(respond)
    reports = await harness.run(
        [
            Variant(
                "photo",
                "openai-chat:arbitrary-model",
                "extract photos",
                output_mode=output_mode,
            )
        ],
        datasets=["photos"],
        task=EXTRACTION_TASK,
    )
    assert len(bodies) == 1
    users = [message for message in bodies[0]["messages"] if message["role"] == "user"]
    assert len(users) == 1
    assert len(users[0]["content"]) == 1
    part = users[0]["content"][0]
    assert part["type"] == "image_url"
    header, encoded = part["image_url"]["url"].split(",", 1)
    assert header == f"data:{media_type};base64"
    assert base64.b64decode(encoded) == b"synthetic image\x00\xff"
    assert not harness.reports_failed(reports)
    case = reports[0].cases[0]
    assert case.inputs == ImageInput(image=filename)
    assert case.output == ["Parasite", "PARASITE"]
    assert case.scores["TitleRecall"].value == 1.0
    assert case.metrics["cost"] == 0.25
    assert reports[0].experiment_metadata is not None
    assert reports[0].experiment_metadata["output_mode"] == output_mode


async def test_image_rejection_does_not_filter_or_retry_variants(
    environment: tuple[Any, Any, Any],
    tmp_path: Path,
) -> None:
    _, install, flush = environment
    write_photo_dataset(tmp_path, ["photo.heic", "photo.png"])
    requests: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        requests.append(body)
        user = next(
            message for message in body["messages"] if message["role"] == "user"
        )
        uri = user["content"][0]["image_url"]["url"]
        if body["model"] == "rejects-heic" and uri.startswith("data:image/heic;"):
            return httpx.Response(
                400, json={"error": {"message": "unsupported image format"}}
            )
        return completion()

    client = install(respond)
    reports = await harness.run(
        [
            Variant("first", "openai-chat:rejects-heic", "extract"),
            Variant("second", "openai-chat:accepts-all", "extract"),
        ],
        datasets=["photos"],
        max_concurrency=1,
        repeat=1,
        task=EXTRACTION_TASK,
    )
    assert len(requests) == 4
    assert [body["model"] for body in requests] == ["rejects-heic"] * 2 + [
        "accepts-all"
    ] * 2
    heic_users = [
        next(message for message in body["messages"] if message["role"] == "user")
        for body in requests[::2]
    ]
    assert heic_users[0]["content"] == heic_users[1]["content"]
    assert len(reports[0].failures) == 1 and len(reports[0].cases) == 1
    assert len(reports[1].cases) == 2 and not reports[1].failures
    assert harness.reports_failed(reports)
    assert client.is_closed()
    flush.assert_awaited_once()


async def test_image_removed_after_preflight_is_case_failure(
    environment: tuple[Any, Any, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests, install, flush = environment
    write_photo_dataset(tmp_path, ["removed.png", "valid.png"])
    client = install()

    def create_client() -> TrackedClient:
        (tmp_path / "removed.png").unlink()
        return client

    monkeypatch.setattr(harness, "create_client", create_client)
    reports = await harness.run(
        [Variant("photo", "openai-chat:test-model", "extract")],
        datasets=["photos"],
        task=EXTRACTION_TASK,
    )
    assert len(requests) == 1
    assert len(reports[0].failures) == 1 and len(reports[0].cases) == 1
    assert harness.reports_failed(reports)
    assert client.close_count == 1 and client.is_closed()
    flush.assert_awaited_once()


async def test_missing_image_in_later_dataset_prevents_dispatch(
    environment: tuple[Any, Any, Any],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    write_photo_dataset(tmp_path, ["missing.png"])
    (tmp_path / "missing.png").unlink()
    blocked = Mock(side_effect=AssertionError("side effect before image validation"))
    monkeypatch.setattr(harness, "create_client", blocked)
    monkeypatch.setattr(harness, "configure_observability", blocked)
    with pytest.raises(ValueError):
        await harness.run(
            [Variant("photo", "openai-chat:test-model", "extract")],
            datasets=["first", "photos"],
            task=EXTRACTION_TASK,
        )
    blocked.assert_not_called()


async def test_scoring_validation_precedes_dispatch(
    environment: tuple[Any, Any, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "unscored.yaml").write_text(
        json.dumps(
            {
                "name": "unscored",
                "cases": [
                    {"name": "one", "inputs": "note", "expected_output": ["Parasite"]}
                ],
            }
        )
    )
    blocked = Mock(side_effect=AssertionError("side effect before scoring validation"))
    monkeypatch.setattr(harness, "create_client", blocked)
    monkeypatch.setattr(harness, "configure_observability", blocked)
    with pytest.raises(ValueError, match="TitleRecall"):
        await harness.run(
            [Variant("baseline", "openai-chat:test-model", "extract")],
            datasets=["first", "unscored"],
            task=EXTRACTION_TASK,
        )
    blocked.assert_not_called()
