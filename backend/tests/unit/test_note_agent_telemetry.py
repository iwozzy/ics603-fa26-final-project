import base64
import json
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import httpx2
import logfire
import pytest
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

import lumiere.observability as telemetry
from lumiere.adapters.outbound.clients.llm_titles import build_movie_title_extractor
from lumiere.application.use_cases.search_movie_extract import SearchMovieExtract
from lumiere.domain.access import GuestContext
from lumiere.domain.errors import SearchFailed
from lumiere.domain.movie_photo import MoviePhoto
from tests.fakes.gate import AdmittingGate
from tests.fakes.movie_search import FakeMovieCatalog, FakeMoviesQueue
from tests.fakes.search import FakeAdmission, FakeClock


@pytest.fixture
def exporter(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Iterator[InMemorySpanExporter]:
    exported = InMemorySpanExporter()
    logfire.configure(
        send_to_logfire=False,
        console=False,
        inspect_arguments=False,
        add_baggage_to_attributes=False,
        config_dir=tmp_path,
        data_dir=tmp_path,
        additional_span_processors=[SimpleSpanProcessor(exported)],
    )
    monkeypatch.setattr(telemetry, "_configure_export", lambda: True)
    yield exported
    telemetry.configure_observability(False)


@pytest.mark.parametrize("outcome", ["success", "malformed", "provider_error"])
async def test_native_agent_and_model_spans_are_nested_and_content_free(
    outcome: str, exporter: InMemorySpanExporter
) -> None:
    telemetry.configure_observability(True)

    def handler(request: httpx2.Request) -> httpx2.Response:
        if outcome == "provider_error":
            return httpx2.Response(
                503, json={"error": {"message": "SENTINEL_PROVIDER_BODY"}}
            )
        content = (
            '{"response": ["SENTINEL_EXTRACTED_TITLE"]}'
            if outcome == "success"
            else "SENTINEL_INVALID_OUTPUT"
        )
        return httpx2.Response(
            200,
            json={
                "id": "synthetic",
                "object": "chat.completion",
                "created": 0,
                "model": "test-model",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": content},
                    }
                ],
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 7,
                    "total_tokens": 18,
                },
            },
        )

    extractor = build_movie_title_extractor(
        "openai-chat:test-model",
        "openai-chat:test-photo-model",
        "http://gateway.test/v1",
        "synthetic",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    admission = FakeAdmission()
    search = telemetry.ObservedMovieExtractSearch(
        SearchMovieExtract(
            extractor,
            admission,
            FakeClock(),
            FakeMovieCatalog(),
            AdmittingGate(admission),
            FakeMoviesQueue(),
        )
    )
    try:
        if outcome == "success":
            result = await search.execute(
                "SENTINEL_PRIVATE_NOTE", GuestContext(uuid4(), "synthetic")
            )
            assert result.extracted_titles == ("SENTINEL_EXTRACTED_TITLE",)
        else:
            with pytest.raises(SearchFailed):
                await search.execute(
                    "SENTINEL_PRIVATE_NOTE", GuestContext(uuid4(), "synthetic")
                )
    finally:
        await extractor.aclose()
    spans = exporter.get_finished_spans()
    [boundary] = [s for s in spans if s.name == "movies.search_note"]
    native = [
        s
        for s in spans
        if s.instrumentation_scope and s.instrumentation_scope.name == "pydantic-ai"
    ]
    [agent] = [
        s
        for s in native
        if (s.attributes or {}).get("gen_ai.operation.name") == "invoke_agent"
    ]
    [model] = [
        s for s in native if (s.attributes or {}).get("gen_ai.operation.name") == "chat"
    ]
    assert boundary.context is not None and agent.context is not None
    assert agent.parent == boundary.context
    assert model.parent == agent.context
    if outcome == "success":
        assert (model.attributes or {}).get("gen_ai.usage.input_tokens") == 11
        assert (model.attributes or {}).get("gen_ai.usage.output_tokens") == 7
    else:
        assert agent.status.status_code is StatusCode.ERROR
    serialized = json.dumps(
        [
            {
                "attributes": dict(s.attributes or {}),
                "status": s.status.description,
                "events": [dict(e.attributes or {}) for e in s.events],
            }
            for s in spans
        ]
    )
    assert "SENTINEL" not in serialized
    assert all("model_request_parameters" not in (s.attributes or {}) for s in native)


async def test_photo_agent_spans_are_content_free(
    exporter: InMemorySpanExporter,
) -> None:
    telemetry.configure_observability(True)
    image = b"\xff\xd8\xff\xe0SENTINEL_IMAGE_BYTES" + bytes(range(64))
    encoded = base64.b64encode(image).decode()

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert encoded in request.content.decode()
        return httpx2.Response(
            200,
            json={
                "id": "synthetic",
                "object": "chat.completion",
                "created": 0,
                "model": "test-photo-model",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "stop",
                        "message": {
                            "role": "assistant",
                            "content": '{"response": ["SENTINEL_PHOTO_TITLE"]}',
                        },
                    }
                ],
                "usage": {
                    "prompt_tokens": 1,
                    "completion_tokens": 1,
                    "total_tokens": 2,
                },
            },
        )

    extractor = build_movie_title_extractor(
        "openai-chat:test-model",
        "openai-chat:test-photo-model",
        "http://gateway.test/v1",
        "synthetic",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    try:
        with telemetry.safe_span("movies.search_photo"):
            assert await extractor.extract_titles_from_photo(
                MoviePhoto(image, "image/jpeg")
            ) == ("SENTINEL_PHOTO_TITLE",)
    finally:
        await extractor.aclose()
    spans = exporter.get_finished_spans()
    native = [
        s
        for s in spans
        if s.instrumentation_scope and s.instrumentation_scope.name == "pydantic-ai"
    ]
    assert native, "photo agent spans were not exported"
    serialized = json.dumps(
        [
            {
                "attributes": {k: str(v) for k, v in (s.attributes or {}).items()},
                "status": s.status.description,
                "events": [
                    {k: str(v) for k, v in (e.attributes or {}).items()}
                    for e in s.events
                ],
            }
            for s in spans
        ]
    )
    assert "SENTINEL" not in serialized
    assert encoded[:40] not in serialized


@pytest.mark.parametrize("mode", ["disabled", "no_export", "instrumentation_error"])
async def test_native_tracing_is_disabled_without_active_runtime_telemetry(
    mode: str, exporter: InMemorySpanExporter, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pydantic_ai import Agent
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    agent = Agent(FunctionModel(lambda *_: ModelResponse(parts=[TextPart("ok")])))
    telemetry.configure_observability(True)
    if mode == "no_export":
        monkeypatch.setattr(telemetry, "_configure_export", lambda: False)
    elif mode == "instrumentation_error":
        monkeypatch.setattr(
            logfire,
            "instrument_pydantic_ai",
            Mock(side_effect=RuntimeError("synthetic instrumentation outage")),
        )
    telemetry.configure_observability(mode != "disabled")
    exporter.clear()
    with telemetry.safe_span("boundary"):
        assert (await agent.run("SENTINEL_NOTE")).output == "ok"
    assert [s.name for s in exporter.get_finished_spans()] == (
        ["boundary"] if mode == "instrumentation_error" else []
    )


async def test_runtime_configuration_exports_each_native_span_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from pydantic_ai import Agent
    from pydantic_ai.messages import ModelResponse, TextPart
    from pydantic_ai.models.function import FunctionModel

    exported = InMemorySpanExporter()
    # Exercise actual runtime processor setup without exporter initialization,
    # network traffic, or discovery of credentials in local SDK config files.
    monkeypatch.setattr(OTLPSpanExporter, "__init__", Mock(return_value=None))
    monkeypatch.setattr(OTLPSpanExporter, "export", Mock(side_effect=exported.export))
    monkeypatch.setattr(OTLPSpanExporter, "shutdown", Mock(return_value=None))
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://collector.invalid")
    monkeypatch.setenv("OTEL_TRACES_EXPORTER", "otlp")
    monkeypatch.setenv("OTEL_LOGS_EXPORTER", "none")
    agent = Agent(FunctionModel(lambda *_: ModelResponse(parts=[TextPart("ok")])))
    telemetry.configure_observability(True)
    try:
        with telemetry.safe_span("movies.search_note"):
            assert (await agent.run("SENTINEL_NOTE")).output == "ok"
        assert logfire.force_flush()
        spans = exported.get_finished_spans()
        assert (
            len(
                [
                    s
                    for s in spans
                    if (s.attributes or {}).get("gen_ai.operation.name")
                    == "invoke_agent"
                ]
            )
            == 1
        )
        assert (
            len(
                [
                    s
                    for s in spans
                    if (s.attributes or {}).get("gen_ai.operation.name") == "chat"
                ]
            )
            == 1
        )
        assert len([s for s in spans if s.name == "movies.search_note"]) == 1
    finally:
        telemetry.configure_observability(False)
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT")
        logfire.configure(
            send_to_logfire=False,
            console=False,
            config_dir=tmp_path,
            data_dir=tmp_path,
        )
