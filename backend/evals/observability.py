"""Evaluation-only standard instrumentation; no application bootstrap."""
import asyncio
import os
from tempfile import TemporaryDirectory

import logfire
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.trace.export import BatchSpanProcessor


def configure_observability() -> bool:
    remote = bool(os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT") or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"))
    with TemporaryDirectory(prefix="lumiere-evals-") as directory:
        logfire.configure(
            service_name="lumiere-evals", send_to_logfire=False, console=False,
            config_dir=directory, data_dir=directory, inspect_arguments=False,
            add_baggage_to_attributes=False, metrics=False, distributed_tracing=False,
            additional_span_processors=[BatchSpanProcessor(OTLPSpanExporter())] if remote else [],
        )
    logfire.instrument_pydantic_ai()
    return remote


async def flush_observability() -> None:
    try:
        await asyncio.to_thread(lambda: logfire.force_flush(timeout_millis=5000))
    except Exception:  # noqa: BLE001, S110 — telemetry must not replace evaluation failures
        pass
