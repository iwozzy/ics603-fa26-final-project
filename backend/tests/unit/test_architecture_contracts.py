import importlib
import inspect
import pkgutil
import subprocess
import sys
import typing
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    ("layer", "statement"),
    [
        ("domain", "import fastapi"),
        ("application", "import lumiere.adapters.outbound.persistence.models"),
        ("application", "import pydantic_ai"),
        ("domain", "import openai"),
    ],
)
def test_real_import_linter_rejects_forbidden_edges(layer: str, statement: str) -> None:
    probe = ROOT / "src/lumiere" / layer / "_architecture_probe.py"
    probe.write_text(statement + "\n")
    try:
        result = subprocess.run(
            [str(Path(sys.executable).with_name("lint-imports")), "--no-cache"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 1, result.stdout + result.stderr
        assert "BROKEN" in result.stdout
    finally:
        probe.unlink()


def test_real_tree_passes_import_linter() -> None:
    subprocess.run(
        [str(Path(sys.executable).with_name("lint-imports")), "--no-cache"],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )


def test_tmdb_use_cases_depend_on_the_gate() -> None:
    from lumiere.application import use_cases
    from lumiere.application.ports.catalog import MovieCatalog, PeopleCatalog
    from lumiere.application.ports.filmography import FilmographyCatalog
    from lumiere.application.ports.provider_gate import ProviderGate
    from lumiere.application.provider_dispatch import ProviderDispatch

    catalogs = {PeopleCatalog, MovieCatalog, FilmographyCatalog}
    gates = {ProviderGate, ProviderDispatch}
    checked: list[str] = []
    for module_info in pkgutil.iter_modules(use_cases.__path__):
        module = importlib.import_module(f"{use_cases.__name__}.{module_info.name}")
        for name, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ != module.__name__:
                continue
            hints = set(typing.get_type_hints(cls.__init__).values())
            if hints & catalogs:
                checked.append(name)
                assert hints & gates, f"{name} reaches TMDB without the shared gate"
    assert {"SearchPeople", "SearchMovies", "HydrateFilmography"} <= set(checked)
