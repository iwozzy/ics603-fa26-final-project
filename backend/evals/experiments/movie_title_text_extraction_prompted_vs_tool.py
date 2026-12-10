"""Run the declared extraction variants only when invoked as a module."""

import asyncio

from evals.harness import Variant, reports_failed, run
from evals.movie_title_text_extraction import BASELINE_INSTRUCTIONS, TASK

VARIANTS = [
    Variant(
        name="prompted/claude-haiku-5.5",
        model="openai-chat:claude-haiku-5.5",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
    Variant(
        name="tool/claude-haiku-5.5",
        model="openai-chat:claude-haiku-5.5",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="tool",
    ),
]


async def main() -> int:
    reports = await run(
        VARIANTS,
        datasets=["movie_search_notes_mix"],
        experiment="movie_title_text_extraction",
        repeat=10,
        max_concurrency=10,
        case_timeout=60.0,
        task=TASK,
    )
    return int(reports_failed(reports))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
