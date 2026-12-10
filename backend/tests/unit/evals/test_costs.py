import asyncio
import json
from collections.abc import AsyncIterator, Callable, Coroutine
from decimal import Decimal
from pathlib import Path
from typing import Any, override

import pytest

pytest.importorskip(
    "pydantic_ai", reason="Install optional dependencies with --group evals"
)
pytest.importorskip(
    "pydantic_evals", reason="Install optional dependencies with --group evals"
)

import httpx2 as httpx
import logfire
import openai._base_client
from openai import AsyncOpenAI, DefaultAsyncHttpxClient
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai import Agent

from evals import harness, models
from evals.movie_title_text_extraction import TASK as EXTRACTION_TASK
from tests.unit.evals.test_agent import completion

Handler = (
    Callable[[httpx.Request], httpx.Response]
    | Callable[[httpx.Request], Coroutine[None, None, httpx.Response]]
)
Gateway = Callable[[Handler], AsyncOpenAI]


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> Gateway:
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-test-value")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://provider.invalid/v1")

    def client(handler: Handler) -> AsyncOpenAI:
        def http_client(**kwargs: Any) -> httpx.AsyncClient:
            return DefaultAsyncHttpxClient(
                transport=httpx.MockTransport(handler), **kwargs
            )

        # Cover both SDK defaults and the explicit HTTP client used by our factory.
        monkeypatch.setattr(openai._base_client, "AsyncHttpxClientWrapper", http_client)
        monkeypatch.setattr(
            models, "DefaultAsyncHttpxClient", http_client, raising=False
        )
        return models.create_client()

    return client


def response(header: str | None, model: str = "test-model") -> httpx.Response:
    original = completion()
    body = json.loads(original.content)
    body["model"] = model
    headers = {} if header is None else {"X-LiteLLM-Response-Cost": header}
    return httpx.Response(200, json=body, headers=headers)


def agent(client: AsyncOpenAI, model: str = "test-model") -> Agent[None, list[str]]:
    return models.build_agent(
        model=f"openai-chat:{model}",
        instructions="extract",
        model_settings={},
        client=client,
    )


@pytest.mark.parametrize("model", ["test-model", "gpt-5.6-luna"])
@pytest.mark.parametrize(
    "header,want",
    [
        ("0.123456789012345", "0.123456789012345"),
        ("2.85e-05", "0.0000285"),
        ("0", "0"),
        (None, "0"),
    ],
)
async def test_gateway_cost_overrides_catalog(
    gateway: Gateway, model: str, header: str | None, want: str
) -> None:
    async with gateway(lambda _: response(header, model)) as client:
        result = await agent(client, model).run("note")
    assert result.usage.cost == Decimal(want)
    assert result.response.usage.cost == Decimal(want)


@pytest.mark.parametrize(
    "header",
    ["", "invalid", "-0.01", "NaN", "Infinity", "-Infinity", "1e309", "1e-400", "1_.2"],
)
async def test_invalid_gateway_cost_fails_without_retry(
    gateway: Gateway, header: str
) -> None:
    requests = 0

    def respond(_: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return response(header)

    async with gateway(respond) as client:
        with pytest.raises(ValueError, match="Invalid gateway response cost"):
            await agent(client).run("note")
    assert requests == 1


async def test_cost_is_isolated_between_concurrent_and_sequential_requests(
    gateway: Gateway,
) -> None:
    both_started = asyncio.Event()
    started = 0

    class DelayedBody(httpx.AsyncByteStream):
        def __init__(self, content: bytes) -> None:
            self.content = content

        @override
        async def __aiter__(self) -> AsyncIterator[bytes]:
            # Yield after the HTTP response hook captures the header, so another
            # request can capture its own cost before this model response returns.
            await asyncio.sleep(0)
            yield self.content

    async def respond(request: httpx.Request) -> httpx.Response:
        nonlocal started
        model = json.loads(request.content)["model"]
        started += 1
        if started == 2:
            both_started.set()
        await asyncio.wait_for(both_started.wait(), timeout=2)
        raw = response("0.25" if model == "paid" else None, model)
        return httpx.Response(200, headers=raw.headers, stream=DelayedBody(raw.content))

    async with gateway(respond) as client:
        paid, free = agent(client, "paid"), agent(client, "free")
        results = await asyncio.gather(paid.run("note"), free.run("note"))
        assert [result.usage.cost for result in results] == [
            Decimal("0.25"),
            Decimal(0),
        ]
        assert (await paid.run("note")).usage.cost == Decimal("0.25")
        assert (await free.run("note")).usage.cost == Decimal(0)


async def test_cost_state_resets_after_invalid_response_and_cancellation(
    gateway: Gateway,
) -> None:
    responses = iter(["invalid", "0.75", None])

    async def respond(_: httpx.Request) -> httpx.Response:
        return response(next(responses))

    async with gateway(respond) as client:
        extractor = agent(client)
        with pytest.raises(ValueError):
            await extractor.run("invalid")
        assert (await extractor.run("paid")).usage.cost == Decimal("0.75")
        assert (await extractor.run("free")).usage.cost == Decimal(0)

    started = asyncio.Event()

    async def cancel(_: httpx.Request) -> httpx.Response:
        started.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    async with gateway(cancel) as client:
        task = asyncio.create_task(agent(client).run("cancelled"))
        await asyncio.wait_for(started.wait(), timeout=2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    async with gateway(lambda _: response(None)) as client:
        assert (await agent(client).run("free")).usage.cost == Decimal(0)


@pytest.mark.parametrize("sample_rate", ["0", "1"])
async def test_runner_reports_gateway_cost_in_spans_metrics_and_console(
    gateway: Gateway,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    sample_rate: str,
) -> None:
    exporter = InMemorySpanExporter()
    monkeypatch.setenv("LOGFIRE_TRACE_SAMPLE_RATE", sample_rate)
    for variable in (
        "OTEL_EXPORTER_OTLP_ENDPOINT",
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
    ):
        monkeypatch.delenv(variable, raising=False)
    original_configure = logfire.configure

    def configure(**kwargs: Any) -> None:
        kwargs["additional_span_processors"] = [SimpleSpanProcessor(exporter)]
        original_configure(**kwargs)

    monkeypatch.setattr(logfire, "configure", configure)
    (tmp_path / "synthetic.yaml").write_text(
        json.dumps(
            {
                "name": "synthetic",
                "cases": [
                    {"name": "note", "inputs": "note", "expected_output": ["Parasite"]}
                ],
                "evaluators": ["TitleRecall"],
            }
        )
    )
    monkeypatch.setattr(harness, "_DATASET_DIR", tmp_path)
    headers = iter(["0.25", "0.25", None, None])
    client = gateway(lambda _: response(next(headers), "gpt-5.6-luna"))
    monkeypatch.setattr(harness, "create_client", lambda: client)
    try:
        reports = await harness.run(
            [
                harness.Variant("paid", "openai-chat:gpt-5.6-luna", "extract"),
                harness.Variant("free", "openai-chat:gpt-5.6-luna", "extract"),
            ],
            datasets=["synthetic"],
            repeat=2,
            max_concurrency=2,
            task=EXTRACTION_TASK,
        )
        assert [
            [case.metrics.get("cost") for case in report.cases] for report in reports
        ] == [[0.25, 0.25], [0.0, 0.0]]
        spans = exporter.get_finished_spans()
        chat_costs: list[float] = []
        for span in spans:
            attributes = span.attributes or {}
            if attributes.get("gen_ai.operation.name") == "chat":
                cost = attributes.get("operation.cost")
                assert isinstance(cost, int | float)
                chat_costs.append(cost)
        assert sorted(chat_costs) == (
            [0.0, 0.0, 0.25, 0.25] if sample_rate == "1" else []
        )
        console = capsys.readouterr().out
        assert "<missing>" not in console
        assert "cost:" in console
        assert "0.250" in console
        assert "0.000" in console
        # Native evaluation spans must also carry the explicit zero metrics.
        case_costs: list[float] = []
        for span in spans:
            metrics = (span.attributes or {}).get("metrics")
            if isinstance(metrics, str):
                case_costs.append(json.loads(metrics)["cost"])
        assert sorted(case_costs) == (
            [0.0, 0.0, 0.25, 0.25] if sample_rate == "1" else []
        )
    finally:
        Agent.instrument_all(False)
        exporter.clear()
