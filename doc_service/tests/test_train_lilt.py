"""Training helpers; skipped where PyTorch is not installed (doc_service/training/.venv has it)."""

import random

import pytest

pytest.importorskip("torch")
pytest.importorskip("transformers")

from doc_service.app.layout.labels import LABEL_IDS
from doc_service.training import train_lilt as t


class Letters:
    def encode_batch(self, words, add_special_tokens):
        return [type("E", (), {"ids": [ord(c) for c in word]}) for word in words]


ROW = {
    "words": ["Facture", "F1"],
    "boxes": [[0, 0, 500, 10], [600, 990, 1000, 1000]],
    "labels": ["O", "B-invoice_number"],
    "lost": [],
    "printed": ["invoice_number"],
}


def test_only_the_first_piece_of_a_word_is_learned():
    (example,) = t.examples([ROW], Letters(), None)
    learned = [label for label in example["labels"] if label != t.IGNORED]
    assert learned == [0, LABEL_IDS["B-invoice_number"]]
    assert example["labels"][8] == LABEL_IDS["B-invoice_number"]


def test_a_moved_page_stays_a_page():
    rng = random.Random(1)
    for _ in range(50):
        for x0, y0, x1, y1 in t.jitter(ROW["boxes"], rng):
            assert 0 <= x0 <= x1 <= 1000 and 0 <= y0 <= y1 <= 1000


def test_padding_is_ignored_and_sizes_are_few():
    lot = t.collate(t.examples([ROW], Letters(), None), "cpu")
    assert lot["input_ids"].shape == (1, t.PAD_TO)
    assert lot["attention_mask"].sum() == 11
    assert (lot["labels"][0, 11:] == t.IGNORED).all()


def test_a_page_the_ocr_could_not_read_is_left_out():
    assert t.readable(ROW)
    assert not t.readable({**ROW, "lost": ["invoice_number"]})
