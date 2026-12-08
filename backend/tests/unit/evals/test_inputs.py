from pathlib import Path
from unittest.mock import Mock

import pytest

pytest.importorskip(
    "pydantic_ai", reason="Install optional dependencies with --group evals"
)
pytest.importorskip(
    "pydantic_evals", reason="Install optional dependencies with --group evals"
)

from pydantic import ValidationError
from pydantic_ai import BinaryContent

from evals.inputs import ImageInput, prepare_prompt


def test_text_prompt_is_preserved(tmp_path: Path) -> None:
    assert prepare_prompt(" Parasite\n", dataset_dir=tmp_path) == " Parasite\n"


@pytest.mark.parametrize(
    "suffix,media_type",
    [
        (".png", "image/png"),
        (".PNG", "image/png"),
        (".jpg", "image/jpeg"),
        (".jpeg", "image/jpeg"),
        (".JPG", "image/jpeg"),
        (".JPEG", "image/jpeg"),
        (".heic", "image/heic"),
        (".HEIC", "image/heic"),
    ],
)
def test_image_prompt_preserves_bytes_and_media_type(
    suffix: str, media_type: str, tmp_path: Path
) -> None:
    payload = b"synthetic image transport payload\x00\xff"
    image = tmp_path / f"photo{suffix}"
    image.write_bytes(payload)
    prompt = prepare_prompt(ImageInput(image=image.name), dataset_dir=tmp_path)
    assert isinstance(prompt, list) and len(prompt) == 1
    content = prompt[0]
    assert isinstance(content, BinaryContent)
    assert content.data == payload
    assert content.media_type == media_type


@pytest.mark.parametrize(
    "value",
    [{}, {"image": 1}, {"image": None}, {"image": "x.png", "other": True}],
)
def test_image_schema_rejects_malformed_inputs(value: object) -> None:
    with pytest.raises(ValidationError):
        ImageInput.model_validate(value)


@pytest.mark.parametrize("kind", ["absolute", "traversal", "symlink"])
def test_image_path_rejected_before_read(
    kind: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "datasets"
    root.mkdir()
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"synthetic outside image")
    image = str(outside) if kind == "absolute" else "../outside.png"
    if kind == "symlink":
        (root / "link.png").symlink_to(outside)
        image = "link.png"
    reader = Mock(side_effect=AssertionError("read escaped image"))
    monkeypatch.setattr(Path, "read_bytes", reader)
    with pytest.raises(ValueError):
        prepare_prompt(ImageInput(image=image), dataset_dir=root)
    reader.assert_not_called()


@pytest.mark.parametrize(
    "image", ["", "   ", "directory.png", "missing.png", "x.gif", "empty.png"]
)
def test_image_fixture_errors(image: str, tmp_path: Path) -> None:
    (tmp_path / "directory.png").mkdir()
    (tmp_path / "x.gif").write_bytes(b"synthetic unsupported format")
    (tmp_path / "empty.png").touch()
    with pytest.raises(ValueError):
        prepare_prompt(ImageInput(image=image), dataset_dir=tmp_path)


def test_unreadable_image_preserves_io_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "photo.png").write_bytes(b"synthetic image")
    error = PermissionError("synthetic unreadable file")
    monkeypatch.setattr(Path, "read_bytes", Mock(side_effect=error))
    with pytest.raises(ValueError, match="photo.png") as caught:
        prepare_prompt(ImageInput(image="photo.png"), dataset_dir=tmp_path)
    assert caught.value.__cause__ is error


def test_image_prompt_ignores_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "datasets"
    root.mkdir()
    (root / "photo.png").write_bytes(b"synthetic image")
    monkeypatch.chdir(tmp_path)
    prompt = prepare_prompt(ImageInput(image="photo.png"), dataset_dir=root)
    assert isinstance(prompt, list)
    assert isinstance(prompt[0], BinaryContent)
    assert prompt[0].data == b"synthetic image"
