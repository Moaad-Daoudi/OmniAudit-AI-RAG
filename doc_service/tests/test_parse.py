"""Printed text to typed values: amounts, rates, dates, currencies."""

from datetime import date
from decimal import Decimal

import pytest

from doc_service.app.validation.parse import (
    clean_text,
    parse_amount,
    parse_company,
    parse_currency,
    parse_date,
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("6 190,00", "6190.00"),
        ("6 190,00", "6190.00"),  # narrow no-break space (French typography)
        ("6 190,00", "6190.00"),
        ("6.190,00", "6190.00"),
        ("6,190.00", "6190.00"),
        ("6'190.00", "6190.00"),
        ("1 234 567,89", "1234567.89"),
        ("1.234.567", "1234567"),
        ("45", "45"),
        ("45,00", "45.00"),  # printed decimals are kept
        ("7,5", "7.5"),
        ("0,500", "0.500"),  # leading zero: not a thousands group
        ("1 234,567", "1234.567"),
        ("-12,00", "-12.00"),
        ("1 200,00 MAD", "1200.00"),
        ("MAD 1 200,00", "1200.00"),
        ("1 200,00 DH", "1200.00"),
        ("12,50 €", "12.50"),
        ("€12,50", "12.50"),
    ],
)
def test_amounts(text, expected):
    parsed = parse_amount(text)
    assert parsed.value == Decimal(expected)
    assert str(parsed.value) == expected
    assert parsed.flag is None


@pytest.mark.parametrize(
    "text",
    ["", "abc", "12,", ",50", "6 19,00", "12 34,00", "1,2,3.4.5", "7 42B,00", "20 %", "1-2"],
)
def test_unreadable_amounts(text):
    assert parse_amount(text).value is None


@pytest.mark.parametrize("text", ["1,250", "1.250", "12,500", "999.999"])
def test_one_mark_before_three_digits_is_ambiguous(text):
    parsed = parse_amount(text)
    assert parsed.value == Decimal(text.replace(",", "."))
    assert parsed.flag == "ambiguous"
    assert "could be" in parsed.note


@pytest.mark.parametrize(
    ("text", "expected"),
    [("20 %", "20.00"), ("20%", "20.00"), ("20", "20.00"), ("5,5 %", "5.50"), ("7,125 %", "7.125")],
)
def test_rates_keep_at_least_two_decimals(text, expected):
    parsed = parse_amount(text, percent=True)
    assert str(parsed.value) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("1O", "10"), ("l 200,00", "1200.00"), ("45,0O", "45.00"), ("I5", "15"), ("|0", "10")],
)
def test_ocr_letters_read_as_digits_only_for_ocr_text(text, expected):
    assert parse_amount(text).value is None
    parsed = parse_amount(text, ocr=True)
    assert parsed.value == Decimal(expected)
    assert parsed.flag == "ocr_corrected"
    assert f"'{text}'" in parsed.note


@pytest.mark.parametrize("text", ["7 42B,00", "S0", "OO", "lO", "abc"])
def test_ocr_repair_is_limited(text):
    """B/8 and S/5 are not repaired, and a text without any real digit is not a number."""
    assert parse_amount(text, ocr=True).value is None


def test_text_readable_as_is_is_never_repaired():
    assert parse_amount("10", ocr=True).flag is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("20/11/2026", date(2026, 11, 20)),
        ("04/01/2027", date(2027, 1, 4)),  # day first
        ("4/1/2027", date(2027, 1, 4)),
        ("20.11.2026", date(2026, 11, 20)),
        ("20-11-2026", date(2026, 11, 20)),
        ("20/11/26", date(2026, 11, 20)),
        ("2026-11-20", date(2026, 11, 20)),
        ("5 décembre 2026", date(2026, 12, 5)),
        ("5 DÉCEMBRE 2026", date(2026, 12, 5)),
        ("1er déc. 2026", date(2026, 12, 1)),
        ("le 3 février 2027", date(2027, 2, 3)),
        ("lundi 5 janvier 2026", date(2026, 1, 5)),
        ("15 août 2026", date(2026, 8, 15)),
        ("December 5, 2026", date(2026, 12, 5)),
        ("5 August 2026", date(2026, 8, 5)),
        ("Nov 20th, 2026", date(2026, 11, 20)),
    ],
)
def test_dates(text, expected):
    parsed = parse_date(text)
    assert parsed.value == expected
    assert parsed.flag is None


@pytest.mark.parametrize(
    "text", ["", "31/02/2026", "32/01/2026", "20/13/2026", "2026", "5 truc 2026", "Nov 2026"]
)
def test_unreadable_dates(text):
    assert parse_date(text).value is None


def test_date_valid_only_month_first_is_ambiguous():
    parsed = parse_date("12/25/2026")
    assert parsed.value == date(2026, 12, 25)
    assert parsed.flag == "ambiguous"
    assert "month first" in parsed.note


def test_ocr_date_repair():
    assert parse_date("2O/11/2026").value is None
    parsed = parse_date("2O/11/2026", ocr=True)
    assert parsed.value == date(2026, 11, 20)
    assert parsed.flag == "ocr_corrected"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("MAD", "MAD"),
        ("mad", "MAD"),
        ("EUR", "EUR"),
        ("USD", "USD"),
        ("DH", "MAD"),
        ("Dhs", "MAD"),
        ("DHS.", "MAD"),
        ("dirhams", "MAD"),
        ("€", "EUR"),
        ("Euros", "EUR"),
        ("£", "GBP"),
    ],
)
def test_currencies(text, expected):
    parsed = parse_currency(text)
    assert (parsed.value, parsed.flag) == (expected, None)


def test_dollar_sign_is_ambiguous():
    parsed = parse_currency("$")
    assert (parsed.value, parsed.flag) == ("USD", "ambiguous")


@pytest.mark.parametrize("text", ["XYZ", "MA", "", "Dollars canadiens"])
def test_unknown_currencies(text):
    assert parse_currency(text).value is None


def test_text_values_only_collapse_spaces():
    assert clean_text("  Atlas   Fournitures\tSARL ") == "Atlas Fournitures SARL"


@pytest.mark.parametrize(
    ("read", "name"),
    [
        ("Théodore Roche El", "Théodore Roche EI"),
        ("Merle Hygiène SCl", "Merle Hygiène SCI"),
        ("Merle Hygiène SC1", "Merle Hygiène SCI"),
        ("Groupe Menard SA", "Groupe Menard SA"),
        ("Muriel", "Muriel"),
        ("El Mansouri Transport", "El Mansouri Transport"),
    ],
)
def test_the_legal_form_misread_by_the_ocr_is_restored(read, name):
    assert parse_company(read, ocr=True).value == name
    assert parse_company(read).value == read
