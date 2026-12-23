"""Rule-based field extraction: labels, party blocks, line-item table and totals.

Works on the rows rebuilt by ``layout.py`` from native text or OCR, and on the document type
from step 5. Every value keeps its printed text, page and box. Nothing is computed: a field
without a printed value is left out (``missing`` at step 7). A header value under a label the
dictionaries do not know may be named from the words of its label (``label_guessed``, always
``uncertain`` at step 7). See docs/fields.md.
"""

import re
import statistics
from typing import Literal

from doc_service.app.classification.classifier import Classification
from doc_service.app.classification.rules import normalise
from doc_service.app.extraction.models import DocumentContent
from doc_service.app.fields import labels as L
from doc_service.app.fields.columns import Body, Column, How, name_columns
from doc_service.app.fields.layout import (
    Row,
    Segment,
    Value,
    after_colon,
    after_last_colon,
    has_digit,
    label_key,
    match_label,
    page_rows,
    union,
    whole,
)
from doc_service.app.fields.models import FieldCandidate, FieldExtraction, Method, Note
from doc_service.app.validation.parse import ISO_4217, parse_currency, parse_date

FACTORS: dict[Method, float] = {
    "label_inline": 1.0,
    "label_right": 1.0,
    "table": 1.0,
    "table_content": 1.0,
    "table_guessed": 1.0,
    "totals": 1.0,
    "party_block": 0.95,
    "label_below": 0.9,
    "label_guessed": 0.8,
    "letterhead": 0.85,
}
"""Confidence of the method itself, multiplied by the reading confidence (provisional)."""
SPLIT_WORD_FACTOR = 0.9
"""Value glued to its label in one OCR word: the box is cut by characters, so approximate."""

MAX_RIGHT_GAP = 300.0
"""Maximum horizontal gap between a label and its value on the same row, in points."""
BLOCK_GAP = 1.6
"""Maximum vertical gap between two lines of a block, in line heights."""
ALIGN = 6.0
"""Tolerance for left or right alignment, in points."""
LETTERHEAD_ZONE = 0.30
"""The supplier letterhead is looked for in the top 30 % of page 1."""
MAX_ADDRESS_LINES = 3
TABLE_GAP = 3.0
"""A vertical gap of more than this many line heights ends the line table."""
CELL_GAP = 0.6
"""In a table row, two words in different columns separated by more than this many text
heights are two cells, even if read as one line."""
NUMBER_GAP = 0.3
"""Same after a leading number (``120 lot``: quantity, then unit), with a smaller gap: still
wider than a normal space (about 0.2 text heights)."""
_NUMBER = re.compile(r"[\d.,' ]*\d[\d.,' ]*")
_PAGE_NUMBER = re.compile(r"page \d+( (sur|of) \d+| \d+)?")

_CURRENCY = re.compile(r"[A-Za-z]{2,4}|[€$£]")
_ANY_CURRENCY_MARK = re.compile(r"\b(?:MAD|EUR|USD|GBP|CHF|CAD|AUD|JPY|INR)\b|[€$£₹¥]")
_POSTAL_CITY_LINE = re.compile(r",\s*[A-Z]{2}\s+\d{5}\b")
_TABLE_METHODS: dict[How, Method] = {
    "title": "table",
    "content": "table_content",
    "guess": "table_guessed",
}
"""Method of a table cell, by how its column was named (``columns.py``)."""
_KEY_COLUMNS = frozenset({"quantity", "quantity_received", "line_total_excl_tax"})
"""A table row is a line item when it has a cell in one of these columns."""
_TAX_ID_END = re.compile(r"\s+[-–/|•;,]|[-–/|•;,]\s*(?=[^\W\d_])")
"""Where a tax id stops when another identifier follows on its line: a separator with a space
before it (``001234567000089 - RC : 48213``), or glued to a label (``...089-RC:48213``)."""
_LABEL_END = re.compile(r"(:|°|º|#|\bno\.?|\bn)\s*$", re.IGNORECASE)
"""Text ending like a label (``Facture No``, ``N° BC``, ``Total :``): never a company name."""
_AMOUNT = re.compile(r"\d{1,3}(?:[ .,'\u202f]\d{3})*[.,]\d{2}")
"""An amount with decimals (``1 234,50``): never taken as a header number."""
MAX_GUESS_ID_WORDS = 3
_EXPLICIT_TAX_TOTAL = (
    "total tva",
    "montant tva",
    "montant de la tva",
    "total vat",
    "total tax",
    "vat amount",
)


class _Builder:
    def __init__(self, content: DocumentContent, classification: Classification):
        self.kind = classification.document_type
        self.title = classification.title
        self.rows = page_rows(content)
        self.page_height = {page.number: page.height for page in content.pages}
        self.fields: dict[str, FieldCandidate] = {}
        self.notes: list[Note] = []
        self.used: set[int] = set()  # id() of segments already used as labels or values
        self.header_top: float | None = None  # top of the first header-field label, page 1
        self.table_top: tuple[int, float] | None = None  # (page, top) of the table header row
        self.label_values: set[int] = set()  # id() of values of unknown labels (letterhead)
        self.line_count = 0
        self.column_how: dict[str, How] = {}  # how each table column got its name
        header_phrases: dict[str, tuple[str, L.ValueKind]] = {}
        for path, kind, phrases in L.HEADER_FIELDS[self.kind]:
            for phrase in phrases:
                header_phrases[phrase] = (path, kind)
        self.header_phrases = header_phrases
        self.all_labels = (
            tuple(header_phrases)
            + L.SUPPLIER_HEADINGS
            + L.BUYER_HEADINGS
            + L.TAX_ID_LABELS
            + tuple(p for _, phrases in L.TOTALS for p in phrases)
        )

    def put(self, path: str, value: Value, method: Method, split: bool = False) -> None:
        """Record a field found under ``document.<path>``; the first value found is kept."""
        if self.has(path) or not value.text:
            return
        confidence = value.confidence * FACTORS[method] * (SPLIT_WORD_FACTOR if split else 1.0)
        self.fields[f"document.{path}"] = FieldCandidate(
            raw_text=value.text,
            page=value.page,
            bbox=value.bbox,
            source=value.source,
            confidence=round(confidence, 4),
            method=method,
        )

    def note(self, path: str, message: str) -> None:
        self.notes.append(Note(field_path=f"document.{path}", message=message))

    def has(self, path: str) -> bool:
        return f"document.{path}" in self.fields

    def is_label(self, segment: Segment) -> bool:
        found = match_label(segment, self.all_labels)
        if found is None:
            return False
        _, rest = found
        return rest is None or not has_digit(rest.text) or ":" in segment.text

    def segments(self):
        for rows in self.rows:
            for row in rows:
                for segment in row.segments:
                    yield row, segment

    def right_of(self, row: Row, segment: Segment) -> Segment | None:
        after = [s for s in row.segments if s.bbox[0] >= segment.bbox[2] - 1]
        if not after:
            return None
        nearest = min(after, key=lambda s: s.bbox[0])
        if nearest.bbox[0] - segment.bbox[2] > MAX_RIGHT_GAP or self.is_label(nearest):
            return None
        return nearest

    def below(self, segment: Segment, span: tuple[float, float] | None = None) -> list[Segment]:
        """Segments of the next row on the same page, aligned with ``span`` (left or right)."""
        x0, x1 = span or (segment.bbox[0], segment.bbox[2])
        rows = self.rows[segment.page - 1]
        for row in rows:
            gap = row.top - segment.bbox[3]
            if row.top <= segment.bbox[1] + 1 or gap < -segment.height / 2:
                continue
            if gap > BLOCK_GAP * segment.height:
                return []
            aligned = [
                s
                for s in row.segments
                if abs(s.bbox[0] - x0) <= ALIGN
                or abs(s.bbox[2] - x1) <= ALIGN
                or (s.bbox[0] >= x0 - ALIGN and s.bbox[2] <= x1 + ALIGN)
            ]
            if aligned:
                return aligned
        return []

    def header_fields(self) -> None:
        for row, segment in self.segments():
            if id(segment) in self.used:
                continue
            found = match_label(segment, tuple(self.header_phrases))
            if found is None:
                continue
            phrase, rest = found
            path, kind = self.header_phrases[phrase]
            if self.has(path):
                continue
            split = rest is not None and _starts_inside_word(segment, rest)
            if rest is not None:
                if not _valid_inline(kind, segment, rest):
                    continue  # another label sharing the start ("Date de livraison")
                self.used.add(id(segment))
                self.put(path, rest, "label_inline", split)
                self._header_label_at(segment)
                continue
            value = self.right_of(row, segment)
            method: Method = "label_right"
            if value is None or not _valid(kind, value.text):
                below = [s for s in self.below(segment) if not self.is_label(s)]
                value = below[0] if below else None
                method = "label_below"
            if path == "invoice_number" and value is not None and _is_dated(value):
                continue  # "FACTURE N°" above "Le : 11 décembre 2023"
            if value is not None and _valid(kind, value.text):
                self.used.update((id(segment), id(value)))
                self.put(path, self._own_number(path, value), method)
                self._header_label_at(segment)

    def _own_number(self, path: str, value: Segment) -> Value:
        """The value, without the label it repeats: a large ``FACTURE N°`` often stands above a
        full line ``Réf. FAC002558`` or ``N° de facture F04605``."""
        if path == "invoice_number":
            phrases = tuple(p for p, (field, _) in self.header_phrases.items() if field == path)
            _, rest = match_label(value, phrases + L.OWN_NUMBER_LABELS) or (None, None)
            if rest is not None and _valid("id", rest.text):
                return rest
        return whole(value)

    def bare_number(self) -> None:
        """An invoice number still missing, from the only ``N° F-12`` or ``Réf. F-12`` standing
        alone above the lines. The label is vague, so the value is always ``uncertain``."""
        if self.kind != "invoice" or self.has("invoice_number"):
            return
        end = self.table_top[1] if self.table_top and self.table_top[0] == 1 else None
        others = {word for _, words in L.GUESS_TOPICS for word in words}.union(
            L.GUESS_IGNORED_WORDS
        )
        found = []
        for row in self.rows[0] if self.rows else []:
            if end is not None and row.top >= end - 1:
                break
            for segment in filter(self._free, row.segments):
                _, rest = match_label(segment, L.OWN_NUMBER_LABELS) or (None, None)
                if rest is None or " " in rest.text or not _valid("id", rest.text):
                    continue
                if others.isdisjoint(normalise(rest.text).split()):  # "Réf. BC-118", "N° TVA:FR…"
                    found.append((segment, rest))
        if len(found) == 1:
            segment, rest = found[0]
            self.used.add(id(segment))
            self.put("invoice_number", rest, "label_guessed")

    def _header_label_at(self, segment: Segment) -> None:
        """Record where the document header starts on page 1 (see ``_letterhead``)."""
        if segment.page == 1 and (self.header_top is None or segment.bbox[1] < self.header_top):
            self.header_top = segment.bbox[1]

    def guessed_header(self) -> None:
        """Header fields still missing, from pairs whose label the dictionaries do not know.

        In the header zone of page 1 (above the line table), a label without digits and its
        value (after its ``:``, on its right, or below it in a row of labels) name a field by
        the kind of the value (date, number, currency code) and the words of the label
        (``labels.GUESSED_FIELDS``): ``Facturé le : 12/11/2026`` is the invoice date,
        ``Selon commande : BC-118`` the order reference. A field is filled only when exactly
        one pair names it; its value is always ``uncertain`` at step 7 (``label_guessed``).
        """
        fields = L.GUESSED_FIELDS.get(self.kind, ())
        if all(self.has(path) for path, *_ in fields):
            return
        claims: dict[str, list[tuple[Value, tuple[Segment, ...]]]] = {}
        for label, value, segments in self._unknown_pairs():
            path = _guessed_path(fields, label, value)
            if path is not None and not self.has(path):
                claims.setdefault(path, []).append((value, segments))
        for path, found in claims.items():
            if len(found) == 1:
                value, segments = found[0]
                self.used.update(id(s) for s in segments)
                self.put(path, value, "label_guessed")
            else:
                self.note(
                    path,
                    f"{len(found)} values under labels the rules do not know could be this "
                    "field; none is taken.",
                )

    def _unknown_pairs(self):
        """(label text, value, segments) of the free label-value pairs of the header zone."""
        rows = self.rows[0] if self.rows else []
        end = self.table_top[1] if self.table_top and self.table_top[0] == 1 else None
        for row in rows:
            if end is not None and row.top >= end - 1:
                break
            free = [s for s in row.segments if self._free(s)]
            labels_only = len(row.segments) >= 2 and not any(
                has_digit(s.text) for s in row.segments
            )
            for segment in free:
                head, colon, _ = segment.text.partition(":")
                if colon and not has_digit(head):
                    value = after_colon(segment)
                    if value is not None:
                        yield head, value, (segment,)
                        continue
                if has_digit(segment.text):
                    continue
                right = self.right_of(row, segment)
                if right is not None and self._free(right) and ":" not in right.text:
                    value = whole(right)
                    if _guessed_kind(value) is not None:  # not the next label of a row
                        yield segment.text, value, (segment, right)
                        continue
                if labels_only:  # a row of labels, values below (grid)
                    below = [
                        s
                        for s in self.below(segment)
                        if self._free(s) and abs(s.bbox[0] - segment.bbox[0]) <= ALIGN
                    ]
                    if len(below) == 1 and not self._heads_a_column(below[0]):
                        yield segment.text, whole(below[0]), (segment, below[0])

    def _heads_a_column(self, value: Segment) -> bool:
        """Another value right below, aligned on the left: a table column, not a header grid."""
        return any(
            abs(s.bbox[0] - value.bbox[0]) <= ALIGN and _guessed_kind(whole(s)) is not None
            for s in self.below(value)
        )

    def _free(self, segment: Segment) -> bool:
        """Not used, or only set aside by the letterhead as the value of an unknown label."""
        return id(segment) not in self.used or id(segment) in self.label_values

    def parties(self) -> None:
        """Parties under their headings; the letterhead is the supplier, except on a purchase
        order whose supplier is under a heading and whose buyer is not: the buyer issues the
        order, so its letterhead is the buyer.

        On a purchase order or a goods received note, the letterhead may be either company (the
        buyer issues an order, the receiver writes a receipt, but suppliers print them too). It
        is kept as the supplier only if no other company block remains on page 1, that is no
        tax id line left unclaimed: a block under a heading the rules do not know would mean the
        letterhead is the other party.
        """
        wanted = L.PARTIES[self.kind]
        buyer_heading = self._heading(L.BUYER_HEADINGS) if "buyer" in wanted else None
        if buyer_heading is not None:
            self._block("buyer", *buyer_heading)
        heading = self._heading(L.SUPPLIER_HEADINGS)
        if heading is not None:
            self._block("supplier", *heading)
            if self.kind == "purchase_order" and buyer_heading is None:
                self._letterhead("buyer")
            return
        self._letterhead("supplier")
        if self.kind != "invoice" and self._unclaimed_tax_id():
            for field in ("name", "address", "tax_id"):
                self.fields.pop(f"document.supplier.{field}", None)
            self.note(
                "supplier",
                "Another company block without a known heading is on page 1; the letterhead "
                "may not be the supplier, so it is not used.",
            )

    def _unclaimed_tax_id(self) -> bool:
        """A tax id line on page 1 that no party block has taken."""
        return any(
            id(segment) not in self.used and match_label(segment, L.TAX_ID_LABELS) is not None
            for row in (self.rows[0] if self.rows else [])
            for segment in row.segments
        )

    def _heading(self, phrases) -> tuple[Segment, Value | None] | None:
        for _, segment in self.segments():
            if id(segment) in self.used or segment.page != 1:
                continue
            found = match_label(segment, phrases)
            if found is None:
                continue
            phrase, rest = found
            label = match_label(segment, tuple(self.header_phrases))
            if label is not None and len(label[0]) > len(phrase):
                continue  # "Customer PO: ..." is an order reference, not the customer

            # "Client : X" or a bare heading "Client"; "Client fidèle depuis 2010" is not one.
            if rest is None or ":" in segment.text:
                return segment, rest
        return None

    def _block(self, party: str, heading: Segment, inline: Value | None) -> None:
        self.used.add(id(heading))
        if inline is not None:
            name, span, last = inline, (heading.bbox[0], heading.bbox[2]), heading
        else:
            below = [s for s in self.below(heading) if not self.is_label(s)]
            if not below:
                self.note(party, f"Heading '{heading.text}' without a name below it.")
                return
            first = below[0]
            self.used.add(id(first))
            name, span, last = whole(first), (first.bbox[0], first.bbox[2]), first
        self.put(f"{party}.name", name, "party_block")
        self._block_lines(party, last, span, "party_block")

    def _letterhead(self, party: str) -> None:
        if not self.rows or not self.rows[0]:
            return
        limit = LETTERHEAD_ZONE * self.page_height[1]
        if self.header_top is not None:
            limit = min(limit, self.header_top)  # the letterhead is above the document header
        title = self.title.bbox if self.title is not None and self.title.page == 1 else None
        for row in self.rows[0]:
            if row.top >= limit:
                break
            for segment in row.segments:
                if id(segment) in self.used or segment.page_bbox == title or self.is_label(segment):
                    continue
                if match_label(segment, L.CONTACT_LABELS) is not None:
                    continue
                if sum(ch.isalpha() for ch in segment.text) < 3 or _POSTAL_CITY_LINE.search(
                    segment.text
                ):
                    continue
                if _reads_as_pair(segment):
                    continue  # "Invoice ID: 0042": an unknown label and its value
                if _LABEL_END.search(segment.text) or self._has_value_right(row, segment):
                    # An unknown label ("Facture No : ..."), not a company name; its value
                    # on the right is not one either.
                    neighbour = self.right_of(row, segment)
                    if neighbour is not None:
                        self.used.add(id(neighbour))
                        self.label_values.add(id(neighbour))
                    continue
                self.used.add(id(segment))
                self.put(f"{party}.name", whole(segment), "letterhead")
                self._block_lines(party, segment, (segment.bbox[0], segment.bbox[2]), "letterhead")
                return
        self.note(party, "No heading and no letterhead found at the top of page 1.")

    def _has_value_right(self, row: Row, segment: Segment) -> bool:
        neighbour = self.right_of(row, segment)
        return neighbour is not None and has_digit(neighbour.text)

    def _block_lines(self, party: str, last: Segment, span, method: Method) -> None:
        """Address lines and tax id under a party name, while the block stays aligned.

        Contact lines (``Tél : ...``) are skipped: they end neither the block nor the address.
        """
        address: list[Segment] = []
        for _ in range(MAX_ADDRESS_LINES + 3):
            below = [s for s in self.below(last, span) if id(s) not in self.used]
            if not below:
                break
            first = below[0]
            if match_label(first, L.CONTACT_LABELS) is not None:
                self.used.add(id(first))
                last = first
                continue
            tax = match_label(first, L.TAX_ID_LABELS)
            if tax is not None:
                _, rest = tax
                if rest is not None and not has_digit(rest.text.split(":")[0]):
                    # The label goes on ("ICE ent. : 001…"): the value is after its colon, or
                    # on the right when the label ends the segment ("ICE ent. :").
                    rest = after_colon(first) if ":" in rest.text else None
                row = self._row_of(first)
                value, split = rest, rest is not None and _starts_inside_word(first, rest)
                if value is None:
                    neighbour = self.right_of(row, first)
                    value = whole(neighbour) if neighbour is not None else None
                    if neighbour is not None:
                        self.used.add(id(neighbour))
                if value is not None and has_digit(value.text):
                    value, cut = _tax_id_only(value)
                    self.used.add(id(first))
                    self.put(f"{party}.tax_id", value, method, split or cut)
                break
            if self.is_label(first) or ":" in first.text or len(address) == MAX_ADDRESS_LINES:
                break
            self.used.add(id(first))
            address.append(first)
            last = first
            span = (min(span[0], first.bbox[0]), max(span[1], first.bbox[2]))
        if address:
            text = " ".join(segment.text for segment in address)
            value = Value(
                text,
                union(s.page_bbox for s in address),
                address[0].page,
                address[0].source,
                min(s.confidence for s in address),
            )
            self.put(f"{party}.address", value, method)

    def _row_of(self, segment: Segment) -> Row:
        return next(r for r in self.rows[segment.page - 1] if segment in r.segments)

    def table(self) -> tuple[int, float] | None:
        """Fill the line items; return where the table ends (page, bottom) or None.

        A page without a header row continues the table of the previous page when that table
        was not closed by a totals row (header not repeated after a page break): its rows are
        read with the previous page's columns.
        """
        index, end = 0, None
        header: list[Column] = []
        pitch = 0.0
        table_open = False
        for rows in self.rows:
            start, top = None, None
            found = self._titled_header(rows) or (
                None if table_open else self._untitled_header(rows)
            )
            if found is not None:
                position, header, pitch = found
                row = rows[position]
                start, top = position + 1, row.bottom
                if self.table_top is None:
                    self.table_top = (row.page, row.top)
                self.column_how = {c.name: c.how for c in header if c.name is not None}
                for segment in row.segments:
                    self.used.add(id(segment))
                end = (row.page, row.bottom)
            if start is None and table_open:
                start = _continuation(rows, header)
            if start is None:
                table_open = False
                continue
            index, read_end, table_open = self._read_rows(rows[start:], header, pitch, top, index)
            end = read_end or end
        self.line_count = index
        if end is None:
            self.note("lines", "No table header row found.")
        return end

    def _titled_header(self, rows: list[Row]) -> tuple[int, list[Column], float] | None:
        """The first row naming at least ``MIN_HEADER_COLUMNS`` columns by titles the rules
        know: (position, columns, text height). Its other columns are named by their content
        when it allows (``columns.py``)."""
        for position, row in enumerate(rows):
            columns = _header_columns(row, L.COLUMNS[self.kind])
            if sum(c.name is not None for c in columns) >= L.MIN_HEADER_COLUMNS:
                return position, *self._columns(row, rows[position + 1 :])
        return None

    def _columns(self, row: Row, below: list[Row]) -> tuple[list[Column], float]:
        """Columns of a header row, named by title, then by content (``columns.py``), and the
        text height.

        A title split into known labels (``_split_labels``) is kept whole when its parts never
        have a cell on the same row below: ``Product code`` over a column of codes is one
        column, not a description and a reference (a code falls under one part or the other
        depending on its width). Two titles that OCR read as one segment (``Qté reçue Unité``)
        have a cell each on the item rows.
        """
        pitch = statistics.median(s.height for s in row.segments)
        known = L.COLUMNS[self.kind]
        columns, sources = _header_parts(row, known)
        numbers = 2 if self.kind in L.TOTALS_TYPES else 1
        body = _body(below, columns, pitch, row.bottom, numbers)
        split = {source for source in sources if sources.count(source) > 1}
        shared = {
            source
            for row_cells in body
            for source in split
            if sum(sources[i] == source for i in row_cells) > 1
        }
        filled = {sources[i] for row_cells in body for i in row_cells}
        whole_titles = (split & filled) - shared
        if whole_titles:
            columns, _ = _header_parts(row, known, keep=frozenset(whole_titles))
            body = _body(below, columns, pitch, row.bottom, numbers)
        return name_columns(self.kind, columns, body), pitch

    def _untitled_header(self, rows: list[Row]) -> tuple[int, list[Column], float] | None:
        """A header row whose titles the rules mostly do not know, recognised by the item rows
        below it: the first row of ``MIN_HEADER_COLUMNS`` text cells or more, without digits,
        whose columns, named by their content, give a complete line (description, quantity,
        unit price and line total that multiply; on a goods received note, description and
        received quantity, with at least one title the rules know)."""
        needed = (
            {"description", "quantity", "unit_price", "line_total_excl_tax"}
            if self.kind in L.TOTALS_TYPES
            else {"description", "quantity_received"}
        )
        for position, row in enumerate(rows):
            if any(has_digit(s.text) for s in row.segments):
                continue  # titles have no digits; a title may be a totals label (Total HT)
            columns = _header_columns(row, L.COLUMNS[self.kind])
            if len(columns) < L.MIN_HEADER_COLUMNS:
                continue
            named, pitch = self._columns(row, rows[position + 1 :])
            titled = any(c.name is not None and c.how == "title" for c in named)
            if self.kind not in L.TOTALS_TYPES and not titled:
                continue
            if needed <= {c.name for c in named}:
                return position, named, pitch
        return None

    def _read_rows(
        self, rows: list[Row], header: list[Column], pitch: float, top: float | None, index: int
    ) -> tuple[int, tuple[int, float] | None, bool]:
        """Read item rows until the table ends; return (next line index, end, still open).

        ``top`` is the bottom of the header row (None when the table goes on from the previous
        page). The table stays open, so that it may go on next page, unless a totals row or a
        row that is not an item closes it.
        """
        previous_bottom = top
        end = None
        last_item: dict[str, list[Segment]] | None = None
        for row in rows:
            ending = _table_end(row)
            if ending == "totals":
                return index, (row.page, row.top), False
            gap = 0.0 if previous_bottom is None else row.top - previous_bottom
            if ending == "page_number" or gap > TABLE_GAP * pitch:
                return index, (row.page, row.top), True
            cells = _cells(row, header)
            if _is_item(cells, header):
                cells = _without_line_number(cells, header)
                last_item = cells
                self._put_item(index, cells)
                index += 1
            elif last_item is not None and set(cells) == {"description"} and gap <= pitch:
                last_item.setdefault("description", []).extend(cells["description"])
                self._put_item(index - 1, last_item, replace=("description",))
            else:
                return index, (row.page, row.top), False
            for segment in row.segments:
                self.used.add(id(segment))
            previous_bottom = row.bottom
            end = (row.page, row.bottom)
        return index, end, True

    def _put_item(self, index: int, cells: dict[str, list[Segment]], replace=()) -> None:
        for name, segments in cells.items():
            if name in L.IGNORED_COLUMNS:
                continue
            path = f"lines[{index}].{name}"
            if name in replace:
                self.fields.pop(f"document.{path}", None)
            value = Value(
                " ".join(s.text for s in segments),
                union(s.page_bbox for s in segments),
                segments[0].page,
                segments[0].source,
                min(s.confidence for s in segments),
            )
            self.put(path, value, _TABLE_METHODS[self.column_how.get(name, "title")])

    def totals(self, table_end: tuple[int, float] | None) -> None:
        if self.kind not in L.TOTALS_TYPES:
            return
        phrases = {p: name for name, group in L.TOTALS for p in group}
        found: dict[str, list[tuple[str, Value]]] = {}
        for rows in self.rows:
            for row in rows:
                if table_end is not None and (row.page, row.top + 1) < table_end:
                    continue
                for segment in row.segments:
                    if id(segment) in self.used:
                        continue
                    match = match_label(segment, tuple(phrases))
                    if match is None:
                        continue
                    phrase, rest = match
                    amounts = [
                        s
                        for s in row.segments
                        if s.bbox[0] >= segment.bbox[2] - 1 and has_digit(s.text)
                    ]
                    if amounts:
                        value = whole(max(amounts, key=lambda s: s.bbox[2]))
                    elif rest is not None and has_digit(rest.text) and ":" in segment.text:
                        tail = after_last_colon(segment) if ":" in rest.text else rest
                        value = tail if tail is not None and has_digit(tail.text) else rest
                    else:
                        continue
                    found.setdefault(phrases[phrase], []).append((phrase, value))
        for name, hits in found.items():
            if len(hits) == 1:
                self.put(f"totals.{name}", hits[0][1], "totals")
            elif name == "total_tax":
                explicit = [h for h in hits if h[0] in _EXPLICIT_TAX_TOTAL]
                if len(explicit) == 1:
                    self.put(f"totals.{name}", explicit[0][1], "totals")
                else:
                    self.note(
                        "totals.total_tax",
                        f"{len(hits)} VAT amounts and no single VAT total; they are not added up.",
                    )
            else:
                self.put(f"totals.{name}", hits[-1][1], "totals")
                self.note(f"totals.{name}", f"{len(hits)} occurrences; the last one is kept.")
        self._currency_from_totals()

    def _currency_from_totals(self) -> None:
        """Déduire la devise des totaux en l’absence de libellé explicite."""
        if self.has("currency"):
            return
        hits: list[tuple[str, FieldCandidate]] = []
        codes: set[str] = set()
        for key in (
            "document.totals.total_incl_tax",
            "document.totals.total_excl_tax",
            "document.totals.total_tax",
        ):
            cand = self.fields.get(key)
            if cand is None:
                continue
            for mark in _ANY_CURRENCY_MARK.findall(cand.raw_text):
                read = parse_currency(mark)
                # ``$`` is shared by several currencies: it proves none.
                codes.add(read.value if read.value and read.flag is None else mark)
                hits.append((mark, cand))
        if len(codes) == 1 and codes <= ISO_4217:
            mark, ref = hits[0]
            self.put(
                "currency",
                Value(mark, ref.bbox, ref.page, ref.source, ref.confidence),
                "totals",
            )


def extract_fields(content: DocumentContent, classification: Classification) -> FieldExtraction:
    """Printed values of every field the rules can find, for a classified document."""
    kind = classification.document_type
    if kind not in L.HEADER_FIELDS:
        return FieldExtraction(
            document_type=kind,
            fields={},
            line_count=0,
            notes=[
                Note(field_path=None, message=f"No fields are extracted for a {kind} document.")
            ],
        )
    builder = _Builder(content, classification)
    table_end = builder.table()
    builder.header_fields()
    builder.bare_number()
    builder.parties()
    builder.totals(table_end)
    builder.guessed_header()
    return FieldExtraction(
        document_type=kind,
        fields=builder.fields,
        line_count=builder.line_count,
        notes=builder.notes,
    )


def _valid(kind: L.ValueKind, text: str) -> bool:
    if kind in ("id", "date"):
        return has_digit(text)
    if kind == "currency":
        return len(text.split()) == 1 and _CURRENCY.fullmatch(text) is not None
    return bool(text.strip())


def _is_dated(segment: Segment) -> bool:
    """A date, alone or after its label: never the number of a document."""
    printed = after_last_colon(segment) or whole(segment)
    return parse_date(printed.text, ocr=segment.source == "ocr").value is not None


def _valid_inline(kind: L.ValueKind, segment: Segment, rest: Value) -> bool:
    """A value printed after its label in the same segment.

    After a ``:`` the value only has to fit its kind. Without ``:``, the text must start like a
    value (a digit for ids and dates, a currency code alone); otherwise the label continues
    ("Date de livraison 12/11/2026" is not an invoice date).
    """
    label_part = segment.text[: len(segment.text) - len(rest.text)]
    if ":" in label_part:
        return _valid(kind, rest.text)
    first = rest.text.split()[0]
    if kind in ("id", "date"):
        return has_digit(first)
    if kind == "currency":
        return _valid(kind, rest.text)
    return False


def _reads_as_pair(segment: Segment) -> bool:
    """``label : value`` in one segment: a label without digits, a value with one."""
    head, colon, tail = segment.text.partition(":")
    return bool(colon) and bool(head.strip()) and not has_digit(head) and has_digit(tail)


def _guessed_path(fields: tuple[L.GuessedField, ...], label: str, value: Value) -> str | None:
    """Field named by an unknown label and its value (``Builder.guessed_header``), or None."""
    words = normalise(label).split()
    if not words or len(words) > L.MAX_GUESS_LABEL_WORDS:
        return None
    if any(word in L.GUESS_IGNORED_WORDS for word in words):
        return None
    kind = _guessed_kind(value)
    if kind == "currency":
        if not any(word in L.GUESS_CURRENCY_WORDS for word in words):
            return None
        return next((path for path, k, _, _ in fields if k == "currency"), None)
    topic = next(
        (t for t, vocabulary in L.GUESS_TOPICS if any(w in vocabulary for w in words)), None
    )
    named = [
        path
        for path, k, topics, default in fields
        if k == kind and (topic in topics if topic is not None else default)
    ]
    return named[0] if len(named) == 1 else None


def _guessed_kind(value: Value) -> L.ValueKind | None:
    """What a value under an unknown label is: a currency code, a date, a number, or None."""
    text = value.text.strip()
    tokens = text.split()
    if len(tokens) == 1 and parse_currency(text).value is not None:
        return "currency"
    if not has_digit(text):
        return None
    if parse_date(text, ocr=value.source == "ocr").value is not None:
        return "date"
    if len(tokens) > 1 and parse_currency(tokens[-1]).value is not None:
        tokens = tokens[:-1]  # "1 234,50 MAD"
    if len(tokens) > MAX_GUESS_ID_WORDS or _AMOUNT.fullmatch(" ".join(tokens)) is not None:
        return None
    return "id"


def _starts_inside_word(segment: Segment, value: Value) -> bool:
    return not any(
        value.text.startswith(word.text) and value.bbox[0] == word.bbox[0] for word in segment.words
    )


def _header_columns(row: Row, columns: dict[str, tuple[str, ...]]) -> list[Column]:
    """Every segment of a header row is a column. A label the rules do not know gives a column
    without name, named later by its content if it allows (``columns.py``); otherwise its cells
    are left out instead of being merged into a neighbouring column. Two labels read as one
    segment (OCR: ``Quantity Unit``) are split, see ``_split_labels``."""
    return _header_parts(row, columns)[0]


def _header_parts(
    row: Row, columns: dict[str, tuple[str, ...]], keep: frozenset[int] = frozenset()
) -> tuple[list[Column], list[int]]:
    """The columns of ``_header_columns`` and, for each, the position of its segment in the
    row; the segments at the positions in ``keep`` are not split."""
    keys = {name: {label_key(p) for p in phrases} for name, phrases in columns.items()}
    known = set().union(*keys.values())
    found: list[tuple[Column, int]] = []
    named: set[str] = set()
    for source, whole_segment in enumerate(row.segments):
        parts = [whole_segment] if source in keep else _split_labels(whole_segment, known)
        for segment in parts:
            key = label_key(segment.text)
            name = next((n for n in columns if n not in named and key in keys[n]), None)
            if name is not None:
                named.add(name)
            found.append((Column(name, segment.bbox[0], segment.bbox[2]), source))
    found.sort(key=lambda item: item[0].x0)
    return [column for column, _ in found], [source for _, source in found]


def _cells(row: Row, columns: list[Column]) -> dict[str, list[Segment]]:
    """Segments of a row by column name; segments under a column without name are left out.

    A segment that covers two cells (OCR reads ``2 unit`` as one line when the quantity and
    the unit are close) is first split between columns, see ``_split_at_columns``.
    """
    cells: dict[str, list[Segment]] = {}
    for position, segments in _cells_at(row, columns).items():
        name = columns[position].name
        if name is not None:
            cells.setdefault(name, []).extend(segments)
    return cells


def _cells_at(row: Row, columns: list[Column]) -> dict[int, list[Segment]]:
    """Segments of a row by column position, named or not (see ``_cells``)."""
    cells: dict[int, list[Segment]] = {}
    for segment in row.segments:
        for part in _split_at_columns(segment, columns):
            column = _column_of(part.bbox, columns)
            if column is not None:
                cells.setdefault(columns.index(column), []).append(part)
    return cells


def _body(rows: list[Row], columns: list[Column], pitch: float, top: float, numbers: int) -> Body:
    """Cell texts of the rows below a header that have two cells or more, at least ``numbers``
    of them with a digit, until a totals row, a page number or a gap of more than
    ``TABLE_GAP`` line heights: what ``columns.py`` names unknown columns from. Other rows are
    skipped: a description on two lines, or a totals row whose label is not known
    (``Base imposable  8 153,00``: one amount on a priced table)."""
    body: Body = []
    previous = top
    for row in rows:
        if _table_end(row) is not None or row.top - previous > TABLE_GAP * pitch:
            break
        cells = _cells_at(row, columns)
        with_digits = sum(any(has_digit(s.text) for s in parts) for parts in cells.values())
        if len(cells) >= 2 and with_digits >= numbers:
            body.append({i: " ".join(s.text for s in parts) for i, parts in cells.items()})
        previous = row.bottom
    return body


def _column_of(box, columns: list[Column]) -> Column | None:
    """The column a box overlaps most, else the nearest one within 30 points, else None."""
    x0, x1 = box[0], box[2]
    overlap, column = max(
        ((min(x1, c.x1 + 2) - max(x0, c.x0 - 2), c) for c in columns),
        key=lambda item: item[0],
    )
    if overlap > 0:
        return column
    centre = (x0 + x1) / 2
    distance, column = min(
        ((abs(centre - (c.x0 + c.x1) / 2), c) for c in columns), key=lambda item: item[0]
    )
    return column if distance <= 30 else None


def _split_at_columns(segment: Segment, columns: list[Column]) -> list[Segment]:
    """The segment cut where two consecutive words fall in different columns and are separated
    by a gap wider than ``CELL_GAP`` text heights, or ``NUMBER_GAP`` when the part before the
    gap is a number; otherwise the segment itself."""
    if len(segment.words) < 2:
        return [segment]
    parts: list[list] = [[segment.words[0]]]
    for previous, word in zip(segment.words, segment.words[1:], strict=False):
        gap = word.layout_box[0] - previous.layout_box[2]
        number = _NUMBER.fullmatch(" ".join(w.text for w in parts[-1])) is not None
        wide = gap > (NUMBER_GAP if number else CELL_GAP) * segment.height
        if wide and _column_of(previous.layout_box, columns) != _column_of(
            word.layout_box, columns
        ):
            parts.append([word])
        else:
            parts[-1].append(word)
    if len(parts) == 1:
        return [segment]
    return [Segment(segment.page, tuple(words), segment.source) for words in parts]


def _split_labels(segment: Segment, known: set[str]) -> list[Segment]:
    """A header segment that is not a known label but is made of known labels only, split into
    them (fewest parts): OCR reads ``Qté reçue Unité`` as one line. Otherwise unchanged."""
    words = segment.words
    if label_key(segment.text) in known or len(words) < 2:
        return [segment]
    # best[j]: fewest known labels spelling words[:j], with the start of the last one.
    best: list[tuple[int, int] | None] = [(0, 0)] + [None] * len(words)
    for end in range(1, len(words) + 1):
        for start in range(end):
            previous = best[start]
            if previous is None:
                continue
            if label_key(" ".join(w.text for w in words[start:end])) not in known:
                continue
            if best[end] is None or previous[0] + 1 < best[end][0]:
                best[end] = (previous[0] + 1, start)
    if best[-1] is None:
        return [segment]
    cuts, end = [], len(words)
    while end > 0:
        start = best[end][1]
        cuts.append(words[start:end])
        end = start
    return [Segment(segment.page, tuple(part), segment.source) for part in reversed(cuts)]


def _is_item(cells: dict[str, list[Segment]], header: list[Column]) -> bool:
    """A table row is a line item when it has a cell in a quantity or line-total column.

    In a priced table with a quantity column, a row without a quantity must also have at least
    two amounts (unit price, VAT rate, line total): a label with one amount below the lines is
    a totals row (``Base HT 26 608,40``) even when its label is not known.
    """
    if not _KEY_COLUMNS & cells.keys():
        return False
    names = {column.name for column in header}
    if not (L.QUANTITY_COLUMNS & names and L.PRICE_COLUMNS & names):
        return True
    if any(has_digit(s.text) for name in L.QUANTITY_COLUMNS & cells.keys() for s in cells[name]):
        return True
    amounts = [name for name in L.PRICE_COLUMNS & cells.keys() if has_digit(cells[name][0].text)]
    return len(amounts) >= 2


def _without_line_number(
    cells: dict[str, list[Segment]], header: list[Column]
) -> dict[str, list[Segment]]:
    """The cells of an item row without the line number at the start of its description, when
    the description column is ``numbered`` (``columns.py``): glued to the text (``1 Toner``)
    or read as a segment of its own in the same cell."""
    numbered = any(c.name == "description" and c.numbered for c in header)
    segments = cells.get("description", [])
    words = [word for segment in segments for word in segment.words]
    if not numbered or len(words) < 2 or not words[0].text.isdigit():
        return cells
    first = segments[0]
    rest = [Segment(first.page, first.words[1:], first.source)] if len(first.words) > 1 else []
    return cells | {"description": rest + segments[1:]}


def _tax_id_only(value: Value) -> tuple[Value, bool]:
    """The tax id without another identifier printed after it on the same line; True if cut.

    The box is cut in proportion to the characters, like a value glued to its label.
    """
    match = _TAX_ID_END.search(value.text)
    if match is None or match.start() == 0:
        return value, False
    text = value.text[: match.start()].rstrip()
    x0, y0, x1, y1 = value.bbox
    right = round(x0 + (x1 - x0) * len(text) / len(value.text), 2)
    return Value(text, (x0, y0, right, y1), value.page, value.source, value.confidence), True


def _continuation(rows: list[Row], header: list[Column]) -> int | None:
    """Position of the first item row at the top of a page that continues a table, or None if
    a totals row or a page number comes first. An item row has a digit in a key column."""
    for position, row in enumerate(rows):
        if _table_end(row) is not None:
            return None
        cells = _cells(row, header)
        if any(has_digit(s.text) for name in _KEY_COLUMNS & cells.keys() for s in cells[name]):
            return position
    return None


def _table_end(row: Row) -> Literal["totals", "page_number"] | None:
    """A totals label (without digits in its cell) or a page number such as ``Page 1/2``."""
    ends = L.TABLE_END_WORDS + tuple(p for _, group in L.TOTALS for p in group)
    for segment in row.segments:
        text = segment.norm
        if _PAGE_NUMBER.fullmatch(text):
            return "page_number"
        if has_digit(text):
            continue
        if any(text == phrase or text.startswith(phrase + " ") for phrase in ends):
            return "totals"
    return None
