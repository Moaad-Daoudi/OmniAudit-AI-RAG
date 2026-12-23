"""Calculs de la mesure sur les vrais contrats, sur des résultats écrits à la main."""

import json

from evaluation.search_real_contracts import CONTRACTS, FROZEN, compute, shingles


def row(part, answered, before, after, language="fr", contract=1, answer=None):
    plain = {"right": before, "seconds": 0.1}
    modes = {mode: plain for mode in ("vector", "keyword", "hybrid")}
    done = {"answer": {"seconds": 5.0, **answer}} if answer else {}
    reranked = {"right": after, "seconds": 2.0}
    return {
        "part": part,
        "language": language,
        "contract": contract,
        "answered": answered,
        "reranked": reranked,
        **modes,
        **done,
    }


def test_scores_come_from_the_measured_part_only():
    good, bad = {"found": True, "cited_right": True}, {"found": True, "cited_right": False}
    rows = [
        row("reglage", True, [False], [False], answer=bad),
        row("mesure", True, [False, True], [True, False], answer=good),
        row("mesure", True, [True], [False, False, True], contract=2, answer=bad),
        row("mesure", False, [False], [False], answer={"found": False, "cited_right": False}),
        row("mesure", True, [True], [True], language="en"),
    ]
    groups = compute(rows)["groups"]
    group = groups["vrais_contrats_fr"]
    assert (group["questions"], group["answered"], group["contracts"]) == (3, 2, 2)
    assert (group["reranking_fixes"], group["reranking_breaks"]) == (1, 1)
    assert group["modes"]["hybrid"]["top_1_pct"] == 50 and group["modes"]["reranked"]["top_3_pct"] == 100
    answers = group["answers"]
    assert (answers["right_passage_cited_pct"], answers["other_passage_cited_pct"]) == (50, 50)
    assert (answers["wrongly_refused_pct"], answers["rightly_refused_pct"], answers["failed"]) == (0, 100, 0)
    assert groups["vrais_contrats_en"]["answers"] is None and group["answers_before_anchoring"] is None


def test_eight_words_in_a_row_are_needed():
    assert not shingles("one two three four five six seven")
    assert shingles("One, two three four five six seven EIGHT.") == {
        ("one", "two", "three", "four", "five", "six", "seven", "eight")
    }


def test_frozen_questions_never_share_a_contract_between_the_two_parts():
    questions = json.loads(FROZEN.read_text(encoding="utf-8"))["questions"]
    parts = {part: {q["contract"] for q in questions if q["part"] == part} for part in CONTRACTS}
    assert {part: len(found) for part, found in parts.items()} == CONTRACTS
    assert not parts["reglage"] & parts["mesure"]
