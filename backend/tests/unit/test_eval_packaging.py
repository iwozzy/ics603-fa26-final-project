"""Production isolation checks, usable without optional evaluation imports."""

import shlex
import tomllib
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2]


def test_eval_dependencies_are_optional() -> None:
    config = tomllib.loads((_BACKEND / "pyproject.toml").read_text())
    evals = config["dependency-groups"]["evals"]
    for name in ("pydantic-evals",):
        assert any(requirement.startswith(name) for requirement in evals)
        assert not any(
            requirement.startswith(name)
            for requirement in config["project"]["dependencies"]
        )
        for group, requirements in config["dependency-groups"].items():
            if group != "evals":
                assert not any(
                    isinstance(requirement, str) and requirement.startswith(name)
                    for requirement in requirements
                )
    assert "evals" not in config["tool"]["uv"].get("default-groups", ["dev"])


def test_pydantic_ai_is_a_runtime_dependency() -> None:
    # Movie note search runs a Pydantic AI agent in production (F007).
    config = tomllib.loads((_BACKEND / "pyproject.toml").read_text())
    runtime = config["project"]["dependencies"]
    assert "pydantic-ai-slim[openai]>=2.77.0" in runtime
    for requirements in config["dependency-groups"].values():
        assert not any(
            isinstance(requirement, str) and requirement.startswith("pydantic-ai-slim")
            for requirement in requirements
        )


def test_production_package_excludes_evals() -> None:
    config = tomllib.loads((_BACKEND / "pyproject.toml").read_text())
    assert config["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"] == [
        "src/lumiere"
    ]
    copies: list[str] = []
    installs: list[list[str]] = []
    for line in (_BACKEND / "Dockerfile").read_text().splitlines():
        words = shlex.split(line)
        if (
            words
            and words[0] == "COPY"
            and not any(word.startswith("--from=") for word in words)
        ):
            copies.extend(words[1:-1])
        if words[:3] == ["RUN", "uv", "sync"]:
            installs.append(words)
    assert copies
    assert all(source not in (".", "./", "evals", "./evals") for source in copies)
    assert installs and all("--no-dev" in install for install in installs)
