"""Printed text to typed values: amounts, rates, dates, currencies (French and English).

Every parser returns a ``Parsed``: the value (``None`` if the text cannot be read) and a flag
when reading it needed an interpretation, so that the field is reported ``uncertain`` with an
issue instead of being guessed silently:

- ``ambiguous``: two readings are possible (``1,250``: 1.25 or 1250); the documented one is
  kept;
- ``ocr_corrected``: OCR letters were read as digits (``1O`` -> ``10``); OCR text only.
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Generic, Literal, TypeVar

from doc_service.app.classification.rules import normalise

T = TypeVar("T")
Flag = Literal["ambiguous", "ocr_corrected"]


@dataclass(frozen=True)
class Parsed(Generic[T]):
    value: T | None
    flag: Flag | None = None
    note: str | None = None
    """Explanation of the flag, for the issue message."""


_THOUSANDS = " '’  "
_CURRENCY_MARKS = re.compile(
    r"^(?:[A-Z]{3}|DHS?|Dhs?|dhs?|[€$£])\s*|\s*(?:[A-Z]{3}|DHS?|Dhs?|dhs?|[€$£])$"
)
_OCR_DIGITS = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1", "|": "1"})
"""Letters that OCR confuses with digits and that are drawn almost identically. ``B``/``8``
and ``S``/``5`` are not repaired: the shapes differ enough that the reading stays doubtful."""


def _ocr_repair(text: str) -> str | None:
    """Text with look-alike letters replaced by digits, if it changes and has a real digit."""
    repaired = text.translate(_OCR_DIGITS)
    if repaired == text or not any(char.isdigit() for char in text):
        return None
    return repaired


def parse_amount(text: str, *, ocr: bool = False, percent: bool = False) -> Parsed[Decimal]:
    """``6 190,00``, ``6.190,00``, ``6,190.00``, ``45``, ``7,5``, ``-12,00``, ``1 200,00 MAD``.

    With ``percent``, a trailing ``%`` is allowed and the value keeps at least 2 decimals
    (``20 %`` -> ``20.00``, the contract convention for rates).
    """
    result = _amount(text, percent)
    if result.value is None and ocr and (repaired := _ocr_repair(text)) is not None:
        fixed = _amount(repaired, percent)
        if fixed.value is not None and fixed.flag is None:
            return Parsed(
                fixed.value,
                "ocr_corrected",
                f"read as '{text}' by OCR, interpreted as {fixed.value}",
            )
    return result


def _amount(text: str, percent: bool) -> Parsed[Decimal]:
    body = text.strip()
    if percent:
        body = body.removesuffix("%").strip()
    body = _CURRENCY_MARKS.sub("", body).strip()
    sign = ""
    if body.startswith("-"):
        sign, body = "-", body[1:].strip()
    if not body or not re.fullmatch(r"\d[\d .,'’  ]*", body) or not body[-1].isdigit():
        return Parsed(None)

    commas, dots = body.count(","), body.count(".")
    flag, note = None, None
    if commas and dots:
        decimal_mark = "," if body.rfind(",") > body.rfind(".") else "."
    elif commas > 1 or dots > 1:
        decimal_mark = None  # several marks: thousands separators ("1.234.567")
    elif commas or dots:
        # One mark: decimal. With exactly 3 digits after it and 1 to 3 before (no leading
        # zero), it may also be a thousands separator ("1,250", "1.250"): kept as decimal,
        # flagged.
        decimal_mark = "," if commas else "."
        integer, fraction = body.split(decimal_mark)
        if len(fraction) == 3 and re.fullmatch(r"[1-9]\d{0,2}", integer):
            flag = "ambiguous"
            note = (
                f"printed '{text.strip()}' could be {integer}.{fraction} or "
                f"{integer}{fraction}; read as {integer}.{fraction}"
            )
    else:
        decimal_mark = None

    if decimal_mark is None:
        integer, fraction = body, ""
    else:
        integer, fraction = body.rsplit(decimal_mark, 1)
        if not fraction.isdigit():
            return Parsed(None)
    other = {",", "."} - {decimal_mark}
    groups = re.split("[" + re.escape(_THOUSANDS + "".join(other)) + "]+", integer)
    if not all(g.isdigit() for g in groups):
        return Parsed(None)
    if len(groups) > 1 and (len(groups[0]) > 3 or any(len(g) != 3 for g in groups[1:])):
        return Parsed(None)  # "6 19,00": not a valid grouping, probably misread
    digits = "".join(groups) + ("." + fraction if fraction else "")
    try:
        value = Decimal(sign + digits)
    except InvalidOperation:
        return Parsed(None)
    if percent and value.as_tuple().exponent > -2:
        value = value.quantize(Decimal("0.01"))
    return Parsed(value, flag, note)


_MONTHS = {
    1: ("janvier", "janv", "jan", "january"),
    2: ("fevrier", "fevr", "fev", "february", "feb"),
    3: ("mars", "mar", "march"),
    4: ("avril", "avr", "april", "apr"),
    5: ("mai", "may"),
    6: ("juin", "june", "jun"),
    7: ("juillet", "juil", "july", "jul"),
    8: ("aout", "aou", "august", "aug"),
    9: ("septembre", "sept", "sep", "september"),
    10: ("octobre", "oct", "october"),
    11: ("novembre", "nov", "november"),
    12: ("decembre", "dec", "december"),
}
_MONTH = {name: number for number, names in _MONTHS.items() for name in names}
_WEEKDAYS = {
    "lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "le", "the", "of",
}  # fmt: skip
_NUMERIC_DATE = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})")
_ISO_DATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_ORDINAL = re.compile(r"^(\d{1,2})(?:er|st|nd|rd|th)$")


def parse_date(text: str, *, ocr: bool = False) -> Parsed[date]:
    """``20/11/2026``, ``20-11-26``, ``2026-11-20``, ``5 décembre 2026``, ``1er déc. 2026``,
    ``December 5, 2026``. Numeric dates are read day first (French convention)."""
    result = _date(text)
    if result.value is None and ocr and (repaired := _ocr_repair(text)) is not None:
        fixed = _date(repaired)
        if fixed.value is not None and fixed.flag is None:
            return Parsed(
                fixed.value,
                "ocr_corrected",
                f"read as '{text}' by OCR, interpreted as {fixed.value.isoformat()}",
            )
    return result


def _date(text: str) -> Parsed[date]:
    body = text.strip()
    if match := _ISO_DATE.fullmatch(body):
        return Parsed(_safe_date(*(int(g) for g in match.groups())))
    if match := _NUMERIC_DATE.fullmatch(body):
        first, second, year = (int(g) for g in match.groups())
        if len(match.group(3)) == 2:
            year += 2000
        day_first = _safe_date(year, second, first)
        if day_first is not None:
            return Parsed(day_first)
        month_first = _safe_date(year, first, second)
        if month_first is not None:
            return Parsed(
                month_first,
                "ambiguous",
                f"printed '{body}' is not a valid day-first date; read month first as "
                f"{month_first.isoformat()}",
            )
        return Parsed(None)
    tokens = [_ORDINAL.sub(r"\1", t) for t in normalise(body).split() if t not in _WEEKDAYS]
    if len(tokens) == 3:
        a, b, c = tokens
        if a.isdigit() and b in _MONTH and c.isdigit() and len(c) == 4:
            return Parsed(_safe_date(int(c), _MONTH[b], int(a)))
        if a in _MONTH and b.isdigit() and c.isdigit() and len(c) == 4:
            return Parsed(_safe_date(int(c), _MONTH[a], int(b)))
    return Parsed(None)


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


ISO_4217 = frozenset(
    """
    AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN
    BWP BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD
    FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY
    KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP
    MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR
    RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT
    TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND VUV WST XAF XCD XCG XOF XPF YER ZAR
    ZMW ZWG
    """.split()
)
"""Active ISO 4217 currency codes."""

_CURRENCY_ALIASES = {
    "DH": "MAD",
    "DHS": "MAD",
    "DIRHAM": "MAD",
    "DIRHAMS": "MAD",
    "€": "EUR",
    "EURO": "EUR",
    "EUROS": "EUR",
    "£": "GBP",
}
_AMBIGUOUS_CURRENCY = {"$": "USD"}


def parse_currency(text: str) -> Parsed[str]:
    """``MAD``, ``EUR``, ``DH``, ``Dhs``, ``€``, ``euros``; ``$`` is read as USD, flagged."""
    body = text.strip().upper().rstrip(".")
    if body in ISO_4217:
        return Parsed(body)
    if body in _CURRENCY_ALIASES:
        return Parsed(_CURRENCY_ALIASES[body])
    if body in _AMBIGUOUS_CURRENCY:
        code = _AMBIGUOUS_CURRENCY[body]
        return Parsed(
            code,
            "ambiguous",
            f"printed '{text.strip()}' is used by several currencies; read as {code}",
        )
    return Parsed(None)


def clean_text(text: str) -> str:
    """Text values: spaces collapsed, nothing else changed."""
    return " ".join(text.split())


_LEGAL_FORM = re.compile(r"(?<=\s)(?:E[Il1]|SC[Iil1])$")


def parse_company(text: str, *, ocr: bool = False) -> Parsed[str]:
    """Company name. The OCR reads the capital I of a final ``EI`` or ``SCI`` as ``l``, ``i`` or
    ``1`` (``El``, ``SCl``): the legal form is restored; ``raw_text`` keeps what was read."""
    name = clean_text(text)
    if ocr:
        name = _LEGAL_FORM.sub(lambda m: m.group()[:-1] + "I", name)
    return Parsed(name or None)
