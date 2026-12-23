"""Mesures de la comparaison règles / modèle : chaque nombre est vérifiable à la main."""

from collections import Counter

import pytest

from doc_service.tools.compare_readings import interval, precision_recall_f1, quality, whole


def row(**fields: str) -> dict:
    return {"found": {"both": fields}}


def test_a_wrong_value_counts_against_precision_and_recall():
    counts = Counter(correct=6, correct_flagged=2, wrong_silent=1, invented=1, missed=1, absent=9)
    precision, recall, f1 = precision_recall_f1(counts)
    assert precision == pytest.approx(8 / 10)  # 8 justes sur 10 données
    assert recall == pytest.approx(8 / 10)  # 8 justes sur 10 imprimées
    assert f1 == pytest.approx(0.8)
    assert precision_recall_f1(Counter()) == (0.0, 0.0, 0.0)


def test_an_invoice_is_whole_only_when_every_field_is_right():
    rows = [
        row(number="correct", total="correct_flagged", due="absent"),
        row(number="correct", total="missed", due="absent"),
        row(number="correct", total="correct", due="invented"),
        row(number="wrong_silent", total="correct", due="absent"),
    ]
    assert whole(rows, "both") == 0.25
    result = quality(rows, "both")
    assert (result["invented"], result["wrong"], result["flagged"]) == (1, 2, 1)


def test_the_interval_is_repeatable_and_surrounds_the_score():
    rows = [row(number="correct")] * 80 + [row(number="missed")] * 20
    low, high = interval(rows, lambda r: whole(r, "both"))
    assert low < 80 < high
    assert [low, high] == interval(rows, lambda r: whole(r, "both"))
