"""Evaluation-only standard instrumentation; no application bootstrap."""

import asyncio
import os
from tempfile import TemporaryDirectory

import logfire


def configure_observability() -> bool:
    endpoint_configured = bool(
        os.environ.get("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT")
        or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    )
    remote = endpoint_configured and os.environ.get(
        "OTEL_TRACES_EXPORTER", ""
    ).lower() in ("", "otlp")
    with TemporaryDirectory(prefix="lumiere-evals-") as directory:
        logfire.configure(
            service_name="lumiere-evals",
            send_to_logfire=False,
            console=False,
            config_dir=directory,
            data_dir=directory,
            inspect_arguments=False,
            add_baggage_to_attributes=False,
            metrics=False,
            distributed_tracing=False,
            scrubbing=False,
            # Logfire installs the standard OTLP processor from OTEL_* itself.
            # Adding our own processor would export each span twice.
        )
    logfire.instrument_pydantic_ai(include_binary_content=False)
    return remote


async def flush_observability() -> None:
    try:
        await asyncio.to_thread(lambda: logfire.force_flush(timeout_millis=5000))
    except Exception:  # noqa: BLE001, S110 — telemetry must not replace evaluation failures
        pass
