"""Les exemples d'entraînement ne touchent à rien de ce qui sert à mesurer."""

import json
import random

import pytest

from evaluation import search_bilingual, search_real_contracts
from evaluation.search_real_contracts import shingles
from ia.training import pairs

ANSWER = "This agreement is governed by the laws of the State of New York"


def test_no_question_of_a_measure_is_learned():
    learned = {q for wordings in pairs.QUESTIONS.values() for q in wordings}
    asked = {q for pair in search_real_contracts.QUESTIONS.values() for q in pair}
    assert not learned & (asked | set(search_bilingual.WORDING.values()))
    assert all(len(set(wordings)) == 4 for wordings in pairs.QUESTIONS.values())


def test_five_topics_of_the_measure_are_never_learned():
    assert set(pairs.RESERVED) < set(search_real_contracts.QUESTIONS)
    assert not set(pairs.RESERVED) & set(pairs.QUESTIONS)
    assert set(pairs.RESERVED) == search_bilingual.RESERVED


def test_measured_contracts_and_their_companies_are_left_out(monkeypatch, tmp_path):
    for module, number in ((search_real_contracts, 0), (search_bilingual, 2)):
        frozen = tmp_path / f"{number}.json"
        frozen.write_text(json.dumps({"texts": {str(number): "x"}}))
        monkeypatch.setattr(module, "FROZEN", frozen)
    titles = ("ACME,INC_01_01_2020-EX-10-SUPPLY", "Acme Inc_2021-EX-10-LEASE", "Beta_2020-EX-1", "Gamma_2020-EX-1")
    assert pairs.allowed([{"title": title} for title in titles]) == [3]


def test_an_example_has_one_right_passage_first():
    parts = [(0, ANSWER + ", and nothing else applies."), (0, "Second piece of the same clause, left out on purpose.")]
    parts += [(n, f"Clause number {n} about deliveries, invoices and the storage of goods.") for n in range(1, 12)]
    row = pairs.group("Quel droit ?", "What law applies?", shingles(ANSWER), parts, random.Random(0))
    assert row["passages"][0].startswith(ANSWER) and len(row["passages"]) == 1 + pairs.NEGATIVES
    assert not any("same clause" in piece or ANSWER in piece for piece in row["passages"][1:])


@pytest.mark.parametrize("parts", [[(0, ANSWER)], [(n, "Nothing about the law here at all.") for n in range(12)]])
def test_without_a_right_passage_or_enough_others_there_is_no_example(parts):
    assert pairs.group("Q", "Q", shingles(ANSWER), parts, random.Random(0)) is None
