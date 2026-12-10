"""Run photo extraction variants only when invoked as a module."""

import asyncio

from evals.harness import Variant, reports_failed, run
from evals.movie_title_text_extraction import TASK

BASELINE_INSTRUCTIONS = """Extract only movie titles visible in the supplied photo.
Remove commentary and use conventional title spelling. Return one title per
movie, in first-occurrence reading order (left to right, top to bottom).
Do not guess titles from unreadable fragments. Do not use catalog lookups
or external tools.
"""

VARIANTS = [
    Variant(
        name="gpt-4.1-nano",
        model="openai-chat:gpt-4.1-nano",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
    Variant(
        name="claude-haiku-5.5",
        model="openai-chat:claude-haiku-5.5",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
    Variant(
        name="gpt-oss-120b",
        model="openai-chat:gpt-oss-120b",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
    Variant(
        name="qwen-3.8-27b",
        model="openai-chat:qwen-3.8-27b",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
    Variant(
        name="gemma-4-31B-it-jetstream",
        model="openai-chat:gemma-4-31B-it-jetstream",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
    Variant(
        name="muse-glimmer",
        model="openai-chat:muse-glimmer",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
    Variant(
        name="gpt-6-luna",
        model="openai-chat:gpt-6-luna",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
    Variant(
        name="gemma-4-12B-it",
        model="openai-chat:gemma-4-12B-it",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
    Variant(
        name="gemma-4-26B-A4B-it",
        model="openai-chat:gemma-4-26B-A4B-it",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
    Variant(
        name="gemma-4-31B-it",
        model="openai-chat:gemma-4-31B-it",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
]


async def main() -> int:
    reports = await run(
        VARIANTS,
        datasets=["movies_search_photos_model_support"],
        experiment="movie_title_photo_extraction_model_support",
        repeat=1,
        max_concurrency=10,
        case_timeout=60.0,
        task=TASK,
    )
    return int(reports_failed(reports))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
