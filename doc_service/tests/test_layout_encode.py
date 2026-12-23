import numpy as np

from doc_service.app.layout import encode
from doc_service.app.layout.encode import best_spans, merge, windows
from doc_service.app.layout.labels import LABEL_IDS
from doc_service.app.layout.words import scale_box


class Letters:
    """A tokenizer that makes one piece per letter."""

    def encode_batch(self, words, add_special_tokens):
        assert add_special_tokens is False
        return [type("E", (), {"ids": [ord(c) for c in word]}) for word in words]


def scores(*labels: str, sure: float = 0.9) -> np.ndarray:
    table = np.full((len(labels), len(LABEL_IDS)), (1 - sure) / (len(LABEL_IDS) - 1))
    for row, label in enumerate(labels):
        table[row, LABEL_IDS[label]] = sure
    return table


def test_a_short_page_is_one_window():
    (part,) = windows(Letters(), ["ab", "c"], [[1, 1, 2, 2], [3, 3, 4, 4]])
    assert part.pieces == [encode.START, 97, 98, 99, encode.END]
    assert part.boxes == [[0] * 4, [1, 1, 2, 2], [1, 1, 2, 2], [3, 3, 4, 4], [0] * 4]
    assert part.first_piece == {0: 1, 1: 3}


def test_a_long_page_is_cut_between_words_and_nothing_is_lost():
    words = ["abcdefg"] * 400
    parts = windows(Letters(), words, [[0] * 4] * 400)
    assert len(parts) > 1
    assert all(len(p.pieces) <= encode.MAX_PIECES for p in parts)
    assert {w for p in parts for w in p.first_piece} == set(range(400))
    for left, right in zip(parts, parts[1:], strict=False):
        assert set(left.first_piece) & set(right.first_piece)


def test_one_endless_word_does_not_loop():
    parts = windows(Letters(), ["x" * 5000, "y"], [[0] * 4] * 2)
    assert {w for p in parts for w in p.first_piece} == {0, 1}


def test_a_word_seen_twice_is_read_far_from_the_edge():
    words = ["abcdefg"] * 100
    parts = windows(Letters(), words, [[0] * 4] * 100)
    first, second = parts[0], parts[1]
    shared = max(set(first.first_piece) & set(second.first_piece))
    low = np.zeros((len(first.pieces), len(LABEL_IDS)))
    high = np.ones((len(second.pieces), len(LABEL_IDS)))
    rest = [np.zeros((len(p.pieces), len(LABEL_IDS))) for p in parts[2:]]
    merged = merge(parts, [low, high, *rest], 100)
    assert merged[shared][0] == 1.0  # at the very end of the first window


def test_the_surest_group_wins_and_stays_on_its_line():
    table = np.vstack(
        [
            scores("B-supplier_name", "I-supplier_name", "O", sure=0.7),
            scores("B-supplier_name", "I-supplier_name", "I-supplier_name", sure=0.95),
        ]
    )
    span = best_spans(table, [0, 0, 0, 1, 1, 2])["supplier_name"]
    assert (span.start, span.end) == (3, 5)
    assert best_spans(scores("O", "O"), [0, 0]) == {}


def test_boxes_are_scaled_and_kept_on_the_page():
    assert scale_box((0, 10, 300, 900), 600, 800) == [0, 12, 500, 1000]
