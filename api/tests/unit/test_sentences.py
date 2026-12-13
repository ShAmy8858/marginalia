from __future__ import annotations

import pytest

from marginalia.answer.sentences import SentenceStream
from marginalia.text import sentence_spans


def _split(text: str, piece: int | None = None) -> list[tuple[str, int]]:
    stream = SentenceStream()
    out = []
    pieces = [text] if piece is None else [text[i : i + piece] for i in range(0, len(text), piece)]
    for part in pieces:
        out += stream.feed(part)
    out += stream.close()
    return [(s.text, s.paragraph) for s in out]


def test_citations_stay_with_their_sentence() -> None:
    assert _split("One [1]. Two. [2] Three [3].") == [
        ("One [1].", 0),
        ("Two. [2]", 0),
        ("Three [3].", 0),
    ]


def test_a_sentence_is_held_until_the_next_one_starts() -> None:
    stream = SentenceStream()
    assert stream.feed("Leave is paid [1].") == []
    assert [s.text for s in stream.feed(" Next")] == ["Leave is paid [1]."]
    assert [s.text for s in stream.close()] == ["Next"]


@pytest.mark.parametrize(
    "text",
    [
        "Claims go to e.g. the insurer [1]. Then wait [2].",
        "Work in the U.S. differs [1]. Then wait [2].",
        "It takes 2.5 days [1]. Then wait [2].",
        "Ask Dr. Smith first [1]. Then wait [2].",
    ],
)
def test_abbreviations_and_decimals_do_not_split(text: str) -> None:
    assert len(_split(text)) == 2


def test_blank_lines_start_a_new_paragraph() -> None:
    assert _split("A [1].\n\nB [2].\nC [3].") == [("A [1].", 0), ("B [2].", 1), ("C [3].", 1)]


def test_list_items_without_full_stops_are_separate() -> None:
    assert [t for t, _ in _split("- first item [1]\n- second item [2]")] == [
        "- first item [1]",
        "- second item [2]",
    ]


@pytest.mark.parametrize("piece", [1, 2, 5, 13])
def test_piece_size_does_not_matter(piece: int) -> None:
    text = 'He said "yes." [1] Then e.g. this [2]!\n\nNew para [3]? Fine [1, 2].'
    assert _split(text, piece) == _split(text)


def test_passage_sentence_spans() -> None:
    text = "First one. Second, e.g. with an abbreviation.\nThird line"
    spans = list(sentence_spans(text))
    assert [text[s:e] for s, e in spans] == [
        "First one.",
        "Second, e.g. with an abbreviation.",
        "Third line",
    ]
