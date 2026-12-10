"""Run the declared extraction variants only when invoked as a module."""

import asyncio

from evals.harness import Variant, reports_failed, run
from evals.movie_title_text_extraction import BASELINE_INSTRUCTIONS, TASK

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
        name="qwen-3.8-27b",
        model="openai-chat:qwen-3.8-27b",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
]


async def main() -> int:
    reports = await run(
        VARIANTS,
        datasets=[
            "movie_search_notes_mix",
            "movie_search_notes_2026",
            "movie_search_notes_misspelled",
        ],
        experiment="movie_title_text_extraction",
        repeat=3,
        max_concurrency=10,
        case_timeout=60.0,
        task=TASK,
    )
    return int(reports_failed(reports))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
