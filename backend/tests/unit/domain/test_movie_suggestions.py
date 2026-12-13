import json
from datetime import date

from pydantic import BaseModel

from lumiere.domain.movie_suggestions import MoviePreferences, preferences_from
from lumiere.domain.people import CatalogProvider
from lumiere.domain.watchlist import WatchlistMovie
from tests.fakes.search import sample_person


class EvalPreferences(BaseModel):
    """The eval's input model, whose ``model_dump_json()`` is the eval prompt."""

    following: list[str]
    watchlist: list[str]
    seen: list[str]


def movie(provider_id: int, title: str, *, seen: bool) -> WatchlistMovie:
    return WatchlistMovie(
        CatalogProvider.TMDB,
        provider_id,
        title,
        date(2013, 1, 1),
        None,
        None,
        seen,
        provider_id,
    )


def test_prompt_matches_eval_shape() -> None:
    prompt = MoviePreferences(
        ("Ryan Gosling",), ("Gravity",), ("The Martian",)
    ).to_prompt()
    assert prompt == (
        '{"following":["Ryan Gosling"],"watchlist":["Gravity"],"seen":["The Martian"]}'
    )


def test_prompt_escapes_like_the_eval() -> None:
    preferences = MoviePreferences(('Zoë "Z" 😀',), ("Amélie\\",), ("Line\nBreak",))
    prompt = preferences.to_prompt()
    assert json.loads(prompt)["following"] == ['Zoë "Z" 😀']
    assert "Zoë" in prompt
    assert (
        prompt
        == EvalPreferences(
            following=['Zoë "Z" 😀'], watchlist=["Amélie\\"], seen=["Line\nBreak"]
        ).model_dump_json()
    )


def test_empty_preferences() -> None:
    assert MoviePreferences((), (), ()).to_prompt() == (
        '{"following":[],"watchlist":[],"seen":[]}'
    )


def test_preferences_split_on_seen() -> None:
    people = (
        sample_person(1, name="Greta Gerwig"),
        sample_person(2, name="Bong Joon-ho"),
    )
    movies = (
        movie(1, "Unseen One", seen=False),
        movie(2, "Seen One", seen=True),
        movie(3, "Unseen Two", seen=False),
    )
    assert preferences_from(people, movies) == MoviePreferences(
        ("Greta Gerwig", "Bong Joon-ho"), ("Unseen One", "Unseen Two"), ("Seen One",)
    )
