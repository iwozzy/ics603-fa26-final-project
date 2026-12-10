import json
from pathlib import Path
from unittest.mock import Mock

import pytest

pytest.importorskip(
    "pydantic_ai", reason="Install optional dependencies with --group evals"
)
pytest.importorskip(
    "pydantic_evals", reason="Install optional dependencies with --group evals"
)

from evals import harness
from evals.evaluators import TitleRecall
from evals.inputs import ImageInput
from evals.movie_title_text_extraction import TASK as EXTRACTION_TASK
from evals.movie_title_text_extraction import ExtractionDataset


def test_native_fixture_matches_reference() -> None:
    dataset = EXTRACTION_TASK.load_dataset(
        "movie_search_notes_mix", dataset_dir=harness._DATASET_DIR
    )
    reference = (
        Path(__file__).resolve().parents[3]
        / "evals/datasets/movie-title-text-extraction"
    )
    cases_by_name = {case.name: case for case in dataset.cases}
    case = cases_by_name["search-note-1"]
    assert case.inputs == (reference / "search-note-1-input.md").read_text()
    assert case.expected_output == json.loads(
        (reference / "search-note-1-output.json").read_text()
    )
    assert case.expected_output is not None and len(case.expected_output) == 57
    assert len(dataset.evaluators) == 1
    assert isinstance(dataset.evaluators[0], TitleRecall)


@pytest.mark.parametrize(
    "name,first_case",
    [
        ("movie_search_notes_mix", "search-note-1"),
        ("movie_search_notes_2026", "summer"),
        ("movie_search_notes_misspelled", "search-note-1"),
        ("movies_search_photos_mix", "search-photo-1-dvd-synthetic"),
    ],
)
def test_dataset_loading_ignores_cwd(
    name: str, first_case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert (
        EXTRACTION_TASK.load_dataset(name, dataset_dir=harness._DATASET_DIR)
        .cases[0]
        .name
        == first_case
    )


@pytest.mark.parametrize(
    "cases",
    [
        [],
        [{"name": "same", "inputs": "x", "expected_output": ["A"]}] * 2,
        [{"name": " ", "inputs": "x", "expected_output": ["A"]}],
        [{"name": "x", "inputs": "x"}],
        [{"name": "x", "inputs": "x", "expected_output": []}],
        [{"name": "x", "inputs": "x", "expected_output": [1]}],
        [{"name": "x", "inputs": 42, "expected_output": ["A"]}],
    ],
)
def test_invalid_dataset_rejected(
    cases: list[dict[str, object]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harness, "_DATASET_DIR", tmp_path)
    (tmp_path / "invalid.yaml").write_text(
        json.dumps({"cases": cases, "evaluators": ["TitleRecall"]})
    )
    with pytest.raises(ValueError):
        EXTRACTION_TASK.load_dataset("invalid", dataset_dir=harness._DATASET_DIR)


@pytest.mark.parametrize(
    "name", ["../outside", "/tmp/outside", "movie_search_notes_mix.yaml"]
)
def test_invalid_name_never_reads(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    reader = Mock(side_effect=AssertionError("unexpected read"))
    monkeypatch.setattr(ExtractionDataset, "from_file", reader)
    with pytest.raises(ValueError):
        EXTRACTION_TASK.load_dataset(name, dataset_dir=harness._DATASET_DIR)
    reader.assert_not_called()


def test_unknown_name() -> None:
    with pytest.raises(FileNotFoundError):
        EXTRACTION_TASK.load_dataset("does_not_exist", dataset_dir=harness._DATASET_DIR)


def test_dataset_symlink_escape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "datasets"
    directory.mkdir()
    (directory / "escape.yaml").symlink_to(tmp_path / "outside.yaml")
    monkeypatch.setattr(harness, "_DATASET_DIR", directory)
    reader = Mock(side_effect=AssertionError("unexpected read"))
    monkeypatch.setattr(ExtractionDataset, "from_file", reader)
    with pytest.raises(ValueError):
        EXTRACTION_TASK.load_dataset("escape", dataset_dir=harness._DATASET_DIR)
    reader.assert_not_called()


@pytest.mark.parametrize(
    "dataset_evaluators,case_evaluators",
    [
        ([], []),
        (["TitleRecall", "TitleRecall"], []),
        (["TitleRecall"], ["TitleRecall"]),
        ([{"LLMJudge": {"rubric": "synthetic judge"}}], []),
        (["TitleRecall"], [{"LLMJudge": {"rubric": "synthetic judge"}}]),
        (["EqualsExpected"], []),
    ],
)
def test_dataset_requires_exactly_one_recall_per_case(
    dataset_evaluators: list[object],
    case_evaluators: list[object],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(harness, "_DATASET_DIR", tmp_path)
    (tmp_path / "unscored.yaml").write_text(
        json.dumps(
            {
                "name": "unscored",
                "cases": [
                    {
                        "name": "one",
                        "inputs": "note",
                        "expected_output": ["Parasite"],
                        "evaluators": case_evaluators,
                    }
                ],
                "evaluators": dataset_evaluators,
            }
        )
    )
    with pytest.raises(ValueError, match="TitleRecall"):
        EXTRACTION_TASK.load_dataset("unscored", dataset_dir=harness._DATASET_DIR)


def test_case_level_recall_is_valid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harness, "_DATASET_DIR", tmp_path)
    (tmp_path / "scored.yaml").write_text(
        json.dumps(
            {
                "name": "scored",
                "cases": [
                    {
                        "name": "one",
                        "inputs": "note",
                        "expected_output": ["Parasite"],
                        "evaluators": ["TitleRecall"],
                    }
                ],
            }
        )
    )
    dataset = EXTRACTION_TASK.load_dataset("scored", dataset_dir=harness._DATASET_DIR)
    assert isinstance(dataset.cases[0].evaluators[0], TitleRecall)


def test_image_dataset_loads_without_mutating_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "photo.png").write_bytes(b"synthetic image")
    (tmp_path / "mixed.yaml").write_text(
        json.dumps(
            {
                "cases": [
                    {
                        "name": "photo",
                        "inputs": {"image": "photo.png"},
                        "expected_output": ["Parasite"],
                    },
                    {
                        "name": "text",
                        "inputs": " Parasite\n",
                        "expected_output": ["Parasite"],
                    },
                ],
                "evaluators": ["TitleRecall"],
            }
        )
    )
    monkeypatch.setattr(harness, "_DATASET_DIR", tmp_path)
    monkeypatch.chdir(tmp_path.parent)
    dataset = EXTRACTION_TASK.load_dataset("mixed", dataset_dir=harness._DATASET_DIR)
    assert dataset.cases[0].inputs == ImageInput(image="photo.png")
    assert dataset.cases[1].inputs == " Parasite\n"


@pytest.mark.parametrize(
    "inputs",
    [{}, {"image": 1}, {"image": None}, {"image": "x.png", "other": True}, True, 7],
)
def test_native_dataset_rejects_malformed_image_inputs(
    inputs: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "x.png").write_bytes(b"synthetic image")
    (tmp_path / "invalid.yaml").write_text(
        json.dumps(
            {
                "cases": [
                    {"name": "photo", "inputs": inputs, "expected_output": ["Parasite"]}
                ],
                "evaluators": ["TitleRecall"],
            }
        )
    )
    monkeypatch.setattr(harness, "_DATASET_DIR", tmp_path)
    with pytest.raises(ValueError):
        EXTRACTION_TASK.load_dataset("invalid", dataset_dir=harness._DATASET_DIR)


def test_photo_fixture_matches_reference() -> None:
    dataset = EXTRACTION_TASK.load_dataset(
        "movies_search_photos_mix", dataset_dir=harness._DATASET_DIR
    )
    assert len(dataset.cases) == 10
    case = dataset.cases[0]
    assert case.name == "search-photo-1-dvd-synthetic"
    assert case.inputs == ImageInput(
        image="movie-title-photo-extraction/search-photo-1-input.png"
    )
    reference = (
        Path(__file__).resolve().parents[3]
        / "evals/datasets/movie-title-photo-extraction/search-photo-1-output.json"
    )
    assert case.expected_output == json.loads(reference.read_text())
    assert case.expected_output is not None and len(case.expected_output) == 20
    assert len(dataset.evaluators) == 1
    assert isinstance(dataset.evaluators[0], TitleRecall)
