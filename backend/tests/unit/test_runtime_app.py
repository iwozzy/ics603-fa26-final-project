import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

import lumiere.bootstrap
import lumiere.main
from lumiere.config import Settings


def test_startup_timing_is_logged_once_under_production_uvicorn_logging() -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import asyncio
import logging
from datetime import UTC, datetime

from uvicorn import Config
from lumiere.main import configure_application_logging
from lumiere.application.use_cases.usage_admission import UsageAdmissionService
from lumiere.domain.access import UsagePolicy
from tests.fakes.access import MemoryAccess

Config('unused:app', access_log=False)
configure_application_logging()
configure_application_logging()
assert not logging.getLogger().isEnabledFor(logging.INFO)

async def main():
    service = UsageAdmissionService(MemoryAccess(), UsagePolicy(*(100 for _ in range(16))))
    try:
        await service.start(datetime.now(UTC))
    finally:
        await service.close()

asyncio.run(main())
""",
        ],
        cwd=Path(__file__).parents[2],
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    assert result.stderr.count("Usage counter startup completed") == 1
    assert "INFO" in result.stderr
    assert "seconds" in result.stderr
    assert result.stdout == ""


@pytest.mark.usefixtures("configured_environment")
def test_runtime_app_hides_docs_and_passes_static_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "index.html").write_text("x")
    monkeypatch.setenv("LUMIERE_STATIC_DIR", str(tmp_path))
    services = object()
    calls: list[tuple[object, dict[str, object]]] = []
    logging_calls: list[bool] = []

    def build_container(settings: Settings) -> SimpleNamespace:
        assert logging_calls == [True]
        return SimpleNamespace(services=services)

    def create_app(given: object, **kwargs: object) -> FastAPI:
        calls.append((given, kwargs))
        return FastAPI()

    monkeypatch.setattr(lumiere.bootstrap, "build_container", build_container)
    monkeypatch.setattr(lumiere.main, "create_app", create_app)
    monkeypatch.setattr(
        lumiere.main,
        "configure_application_logging",
        lambda: logging_calls.append(True),
    )

    lumiere.main.create_runtime_app()

    assert calls == [(services, {"static_dir": tmp_path, "expose_docs": False})]
