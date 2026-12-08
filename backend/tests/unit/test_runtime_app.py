from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI

import lumiere.bootstrap
import lumiere.main
from lumiere.config import Settings


@pytest.mark.usefixtures("configured_environment")
def test_runtime_app_hides_docs_and_passes_static_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "index.html").write_text("x")
    monkeypatch.setenv("LUMIERE_STATIC_DIR", str(tmp_path))
    services = object()
    calls: list[tuple[object, dict[str, object]]] = []

    def build_container(settings: Settings) -> SimpleNamespace:
        return SimpleNamespace(services=services)

    def create_app(given: object, **kwargs: object) -> FastAPI:
        calls.append((given, kwargs))
        return FastAPI()

    monkeypatch.setattr(lumiere.bootstrap, "build_container", build_container)
    monkeypatch.setattr(lumiere.main, "create_app", create_app)

    lumiere.main.create_runtime_app()

    assert calls == [(services, {"static_dir": tmp_path, "expose_docs": False})]
