"""Run movie suggestion variants only when invoked as a module."""

import asyncio

from evals.harness import Variant, reports_failed, run
from evals.movie_suggestions import TASK

BASELINE_INSTRUCTIONS = """Help the user discover new movies to watch.
Take into account the cast & crew they are following, the movies they've seen,
and the movies they've saved to their watchlist, supplied as JSON.
Suggest exactly 3 distinct movies that fit their interests while allowing for
discovery. Look for themes in the movies they're seen, and in their watchlist.
Exclude every movie in their seen and watchlist lists.
Return only the movie titles in the required output schema, without commentary.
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
        name="gpt-6-luna",
        model="openai-chat:gpt-6-luna",
        instructions=BASELINE_INSTRUCTIONS,
        output_mode="prompted",
    ),
]


async def main() -> int:
    reports = await run(
        VARIANTS,
        datasets=["movie_suggestions_mix"],
        experiment="movie_suggestions_themes",
        repeat=1,
        max_concurrency=10,
        case_timeout=60.0,
        task=TASK,
    )
    return int(reports_failed(reports))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
