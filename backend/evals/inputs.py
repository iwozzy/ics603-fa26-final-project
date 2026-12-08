"""Native extraction inputs and local image prompt preparation."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict
from pydantic_ai import BinaryContent
from pydantic_ai.messages import UserContent


class ImageInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    image: str


ExtractionInput = str | ImageInput

_IMAGE_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".heic": "image/heic",
}


def prepare_prompt(
    inputs: ExtractionInput, *, dataset_dir: Path
) -> str | list[UserContent]:
    """Preserve text or send original image bytes, confined to the dataset root."""
    if isinstance(inputs, str):
        return inputs
    relative = Path(inputs.image)
    if not inputs.image.strip() or relative.is_absolute():
        raise ValueError("Image path must be nonempty and relative to datasets/")
    try:
        directory = dataset_dir.resolve()
        path = (directory / relative).resolve()
        if not path.is_relative_to(directory):
            raise ValueError(f"Image must resolve inside datasets/: {inputs.image}")
        media_type = _IMAGE_MEDIA_TYPES.get(relative.suffix.lower())
        if media_type is None:
            raise ValueError(f"Unsupported image format: {inputs.image}")
        if not path.is_file():
            raise ValueError(f"Image must be a readable file: {inputs.image}")
        data = path.read_bytes()
    except OSError as exc:
        raise ValueError(f"Unable to read image: {inputs.image}") from exc
    if not data:
        raise ValueError(f"Image must not be empty: {inputs.image}")
    return [BinaryContent(data=data, media_type=media_type)]
