import json
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest

pytest.importorskip(
    "pydantic_ai", reason="Install optional dependencies with --group evals"
)
pytest.importorskip(
    "pydantic_evals", reason="Install optional dependencies with --group evals"
)

import logfire
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai import Agent
from pydantic_evals import Case

from evals import harness, observability
from evals.evaluators import TitleRecall
from evals.inputs import ExtractionInput, prepare_prompt
from evals.models import build_agent
from evals.movie_title_text_extraction import TASK as EXTRACTION_TASK
from evals.movie_title_text_extraction import ExtractionDataset
from tests.unit.evals.test_agent import completion, mock_client


@pytest.mark.parametrize("enabled", [True, False])
def test_otlp_configuration_uses_standard_instrumentation(
    enabled: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OTEL_TRACES_EXPORTER", "otlp")
    if enabled:
        monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://collector.invalid")
    else:
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
        monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    instrument = Mock()

    def configure(**kwargs: object) -> None:
        assert kwargs["service_name"] == "lumiere-evals"
        assert kwargs["send_to_logfire"] is False
        assert kwargs["console"] is False
        assert kwargs["inspect_arguments"] is False
        for key in ("config_dir", "data_dir"):
            directory = kwargs[key]
            assert isinstance(directory, str)
            assert list(Path(directory).iterdir()) == []
        assert not kwargs.get("additional_span_processors")

    monkeypatch.setattr(logfire, "configure", configure)
    monkeypatch.setattr(logfire, "instrument_pydantic_ai", instrument)
    assert observability.configure_observability() is enabled
    instrument.assert_called_once_with(include_binary_content=False)


async def test_flush_does_not_block_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    main_thread = threading.get_ident()
    completed = False

    def flush(*, timeout_millis: int) -> bool:
        nonlocal completed
        assert threading.get_ident() != main_thread
        assert 0 < timeout_millis <= 5000
        completed = True
        return True

    monkeypatch.setattr(logfire, "force_flush", flush)
    await observability.flush_observability()
    assert completed


async def test_flush_failure_is_contained(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        logfire, "force_flush", Mock(side_effect=RuntimeError("export unavailable"))
    )
    await observability.flush_observability()


@pytest.mark.parametrize("photo", [False, True], ids=["text", "photo"])
async def test_native_spans_capture_evaluation_content(
    photo: bool,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    exporter = InMemorySpanExporter()
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    original_configure = logfire.configure

    def configure(**kwargs: object) -> None:
        kwargs["additional_span_processors"] = [SimpleSpanProcessor(exporter)]
        original_configure(**kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(logfire, "configure", configure)
    try:
        observability.configure_observability()
        if photo:
            (tmp_path / "photo.png").write_bytes(b"synthetic image")
            (tmp_path / "photos.yaml").write_text(
                json.dumps(
                    {
                        "cases": [
                            {
                                "name": "search-photo-1",
                                "inputs": {"image": "photo.png"},
                                "expected_output": ["Parasite"],
                            }
                        ],
                        "evaluators": ["TitleRecall"],
                    }
                )
            )
            monkeypatch.setattr(harness, "_DATASET_DIR", tmp_path)
        dataset = EXTRACTION_TASK.load_dataset(
            "photos" if photo else "movie_search_notes_mix",
            dataset_dir=harness._DATASET_DIR,
        )
        assert isinstance(dataset, ExtractionDataset)
        async with mock_client(lambda _: completion()) as client:
            agent = build_agent(
                model="openai-chat:test-model",
                instructions="extract",
                model_settings={},
                client=client,
            )

            async def extract(note: ExtractionInput) -> list[str]:
                return (
                    await agent.run(
                        prepare_prompt(note, dataset_dir=harness._DATASET_DIR)
                    )
                ).output

            report = await dataset.evaluate(extract, progress=False)
        await observability.flush_observability()
        spans = exporter.get_finished_spans()
        text = json.dumps([dict(span.attributes or {}) for span in spans], default=str)
        assert ("search-photo-1" if photo else "search-note-1") in text
        assert ("photo.png" if photo else "The Truman Show") in text
        if photo:
            # Base64 for the fixture's b"synthetic image" must stay out of spans.
            assert "c3ludGhldGljIGltYWdl" not in text
        assert "PARASITE" in text
        assert "TitleRecall" in text
        assert "synthetic-test-value" not in text
        assert "authorization" not in text.lower()
        assert "OPENAI_API_KEY" not in text
        assert report.cases[0].scores["TitleRecall"].value > 0
        assert any("chat" in span.name for span in spans)
        # Native Evals owns one experiment root, without a custom duplicate.
        roots = [span for span in spans if span.parent is None]
        assert len(roots) == 1
    finally:
        Agent.instrument_all(False)
        exporter.clear()


async def test_otlp_exports_each_completed_span_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import logfire._internal.config as sdk_config

    exporters: list[InMemorySpanExporter] = []

    def exporter() -> InMemorySpanExporter:
        instance = InMemorySpanExporter()
        exporters.append(instance)
        return instance

    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.setenv(
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "https://collector.invalid/v1/traces"
    )
    monkeypatch.setenv("OTEL_TRACES_EXPORTER", "otlp")
    monkeypatch.setattr(sdk_config, "OTLPSpanExporter", exporter)
    monkeypatch.setattr(observability, "OTLPSpanExporter", exporter, raising=False)
    try:
        assert observability.configure_observability()
        with logfire.span("synthetic-export-probe"):
            pass
        await observability.flush_observability()
        spans = [
            span
            for instance in exporters
            for span in instance.get_finished_spans()
            if span.name == "synthetic-export-probe"
            and (span.attributes or {}).get("logfire.span_type") == "span"
        ]
        assert len(spans) == 1
        assert len(exporters) == 1
    finally:
        Agent.instrument_all(False)
        for instance in exporters:
            instance.clear()


async def test_evaluation_content_is_not_scrubbed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    title = "Secret Window"
    exporter = InMemorySpanExporter()
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    original_configure = logfire.configure

    def configure(**kwargs: object) -> None:
        kwargs["additional_span_processors"] = [SimpleSpanProcessor(exporter)]
        original_configure(**kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(logfire, "configure", configure)
    try:
        observability.configure_observability()
        dataset = ExtractionDataset(
            name="public-movie-title",
            cases=[Case(name="public-title", inputs=title, expected_output=[title])],
            evaluators=[TitleRecall()],
        )
        async with mock_client(
            lambda _: completion(json.dumps({"response": [title]}))
        ) as client:
            agent = build_agent(
                model="openai-chat:test-model",
                instructions="extract",
                model_settings={},
                client=client,
            )

            async def extract(note: ExtractionInput) -> list[str]:
                assert isinstance(note, str)
                return (await agent.run(note)).output

            await dataset.evaluate(extract, progress=False)
        with logfire.span(
            "scrubbing-probe",
            reason=f"Missing: {title}, Parasite",
            secret_field=title,
        ):
            pass
        await observability.flush_observability()
        spans = exporter.get_finished_spans()
        attributes = [dict(span.attributes or {}) for span in spans]
        text = json.dumps(attributes)
        assert "[Scrubbed" not in text
        assert title in text
        probe = next(
            attrs
            for span, attrs in zip(spans, attributes)
            if span.name == "scrubbing-probe"
        )
        assert probe["reason"] == f"Missing: {title}, Parasite"
        assert probe["secret_field"] == title
    finally:
        Agent.instrument_all(False)
        exporter.clear()
