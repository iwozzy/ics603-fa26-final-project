"""Run the declared extraction variants only when invoked as a module."""

import asyncio

from evals.harness import Variant, reports_failed, run
from evals.movie_title_text_extraction import BASELINE_INSTRUCTIONS, TASK

VARIANTS = [
    Variant(
        name="gpt-4.1-nano/prompted",
        model="openai-chat:gpt-4.1-nano",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
    Variant(
        name="claude-haiku-5.5/tool",
        model="openai-chat:claude-haiku-5.5",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="tool",
    ),
    Variant(
        name="gemma-4-31B-it-jetstream/tool",
        model="openai-chat:gemma-4-31B-it-jetstream",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="tool",
    ),
    Variant(
        name="gpt-oss-120b",
        model="openai-chat:gpt-oss-120b",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="tool",
    ),
]


async def main() -> int:
    reports = await run(
        VARIANTS,
        datasets=[
            "movie_search_notes_full",
        ],
        experiment="movie_title_text_extraction_candidates",
        repeat=3,
        max_concurrency=10,
        case_timeout=30.0,
        task=TASK,
    )
    return int(reports_failed(reports))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
