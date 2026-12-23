from collections import Counter

import pytest

from doc_service.tools.public_benchmark import (
    outcome,
    pt_amount,
    pt_date,
    same,
    share,
    truth_fr,
    truth_pt,
)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("2020-11-04", "2020-11-04"),
        ("04/11/2020", "2020-11-04"),
        ("04.11.2020", "2020-11-04"),
        ("04-11-20", None),
        ("31-02-2020", None),
        ("", None),
    ],
)
def test_ambiguous_dates_are_not_scored(text, expected):
    assert pt_date(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [("12,20", "12.20"), ("9.9", "9.90"), ("1.234", None), ("228", None), ("", None)],
)
def test_ambiguous_amounts_are_not_scored(text, expected):
    assert pt_amount(text) == expected


def test_an_empty_annotation_is_not_an_absent_field():
    note = {"invoice_number": " ", "date": "", "company": "loja", "iva_amount": "", "total": "3,50"}
    assert truth_pt(note) == {
        "document.supplier.name": "loja",
        "document.totals.total_incl_tax": "3.50",
    }


def test_values_compare_as_a_reader_would():
    assert same("document.totals.total_tax", "14.80", "14.8")
    assert same("document.supplier.name", "Roy & Fils SA", "ROY & FILS  SA")
    assert not same("document.supplier.name", "Roy & Fils SA", "Roy SA")


def test_a_wrong_value_reported_as_sure_is_silent():
    path = "document.invoice_number"
    assert outcome(path, "A1", "A2", "ok") == "wrong_silent"
    assert outcome(path, "A1", None, "missing") == "missed"
    assert outcome(path, None, "A2", "ok") == "invented"
    assert outcome(path, None, None, None) == "absent"


def test_absent_fields_do_not_raise_the_score():
    assert share(Counter(correct=1, missed=1, absent=50, invented=3)) == 50.0


def test_the_sum_of_several_vat_rates_is_not_scored():
    target = {
        "invoice_number": "F1",
        "issue_date": "2025-01-02",
        "due_date": None,
        "purchase_order": None,
        "currency": "EUR",
        "seller": {"name": "A"},
        "buyer": None,
        "total_net": 10.0,
        "total_vat": 2.0,
        "total_gross": 12.0,
        "vat_breakdown": [{"rate": 20.0}],
    }
    assert truth_fr(target)["document.totals.total_tax"] == "2.00"
    target["vat_breakdown"].append({"rate": 10.0})
    assert "document.totals.total_tax" not in truth_fr(target)
