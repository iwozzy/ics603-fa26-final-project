import pytest

pytest.importorskip(
    "pydantic_ai", reason="Install optional dependencies with --group evals"
)
pytest.importorskip(
    "pydantic_evals", reason="Install optional dependencies with --group evals"
)

from pydantic_evals import Case, Dataset

from evals.evaluators import TitleRecall


@pytest.mark.parametrize(
    "expected,actual,score,reason",
    [
        (["Parasite", "Whiplash"], ["WHIPLASH", "parasite"], 1.0, ""),
        (
            ["Parasite", "Whiplash"],
            ["PARASITE", "parasite", "Extra"],
            0.5,
            "Missing: Whiplash",
        ),
        (["Straße"], ["STRASSE"], 1.0, ""),
        (["Parasite", "PARASITE"], ["parasite"], 1.0, ""),
        (["Parasite"], [], 0.0, "Missing: Parasite"),
        (["Parasite"], ["Other"], 0.0, "Missing: Parasite"),
        (["Parasite"], [" Parasite "], 0.0, "Missing: Parasite"),
        (["Punch-Drunk Love"], ["Punch Drunk Love"], 0.0, "Missing: Punch-Drunk Love"),
        (["Whiplash", "Parasite"], [], 0.0, "Missing: Whiplash, Parasite"),
        (["Parasite", "Parasite"], [], 0.0, "Missing: Parasite"),
    ],
)
async def test_title_recall(
    expected: list[str], actual: list[str], score: float, reason: str
) -> None:
    dataset = Dataset[str, list[str], None](
        name="recall",
        cases=[Case(inputs="note", expected_output=expected)],
        evaluators=[TitleRecall()],
    )
    report = await dataset.evaluate(lambda _: actual, progress=False)
    assert report.cases[0].scores["TitleRecall"].value == score
    assert report.cases[0].scores["TitleRecall"].reason == reason


@pytest.mark.parametrize("expected", [None, []])
async def test_recall_rejects_missing_reference(expected: list[str] | None) -> None:
    report = await Dataset[str, list[str], None](
        name="recall",
        cases=[Case(inputs="note", expected_output=expected)],
        evaluators=[TitleRecall()],
    ).evaluate(lambda _: [], progress=False)
    assert report.cases[0].evaluator_failures
