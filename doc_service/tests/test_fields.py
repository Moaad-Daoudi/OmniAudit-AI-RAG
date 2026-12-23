"""Field extraction: samples (development set) and built edge cases."""

import pytest

from doc_service.app.classification.classifier import Classification, classify
from doc_service.app.evaluation.field_accuracy import field_accuracy
from doc_service.app.evaluation.ground_truth import GroundTruth, TruthValue
from doc_service.app.extraction.document import read_document
from doc_service.app.extraction.models import DocumentContent, PageContent, TextLine, Word
from doc_service.app.fields.extract import extract_fields
from doc_service.app.fields.layout import Segment, match_label
from doc_service.app.fields.models import FieldCandidate, FieldExtraction, field_paths
from doc_service.tools.make_samples import SAMPLES_DIR

CHAR = 6.0


def cell(text, x, top, height=12.0, confidence=1.0) -> TextLine:
    """One text line starting at x; words 6 pt per character, 3 pt apart."""
    words, cursor = [], x
    for token in text.split():
        right = cursor + CHAR * len(token)
        words.append(
            Word(text=token, bbox=(cursor, top, right, top + height), confidence=confidence)
        )
        cursor = right + 3
    return TextLine(words=words, bbox=(x, top, cursor - 3, top + height))


def content(*pages) -> DocumentContent:
    built = []
    for number, cells in enumerate(pages, start=1):
        lines = [cell(*c) for c in cells]
        built.append(
            PageContent(
                number=number,
                width=595,
                height=842,
                kind="native" if lines else "blank",
                text_source="native_text",
                lines=lines,
                image_coverage=0,
            )
        )
    return DocumentContent(pages=built)


def typed(kind: str) -> Classification:
    return Classification(document_type=kind, confidence=0.95, reason="test", title=None, labels=[])


def run(kind, *pages):
    result = extract_fields(content(*pages), typed(kind))
    return {path: found.raw_text for path, found in result.fields.items()}, result


def segment(text) -> Segment:
    return Segment(1, tuple(cell(text, 40, 100).words), "native_text")


HEADER = [
    ("Réf.", 40, 300),
    ("Désignation", 110, 300),
    ("Qté", 315, 300),
    ("Unité", 340, 300),
    ("P.U. HT", 410, 300),
    ("TVA", 470, 300),
    ("Total HT", 510, 300),
]


def item(
    top,
    ref="A-1",
    desc="Stylo bleu",
    qty="10",
    unit="unité",
    price="2,50",
    rate="20 %",
    total="25,00",
):
    return [
        (ref, 40, top),
        (desc, 110, top),
        (qty, 330 - CHAR * len(qty), top),
        (unit, 340, top),
        (price, 458 - CHAR * len(price) - 3, top),
        (rate, 470, top),
        (total, 560 - CHAR * len(total) - 3, top),
    ]


# --------------------------------------------------------------------------- samples


SAMPLE_NAMES = sorted(p.name.removesuffix(".truth.json") for p in SAMPLES_DIR.glob("*.truth.json"))
# Recorded when the rules were written (docs/fields.md). The samples are a development set: this
# guards against regressions, it does not measure accuracy on unseen documents. The two VAT
# rate boxes of invoice_001_scan were misplaced until scans were straightened before OCR.
EXPECTED_ERRORS: dict[str, list[tuple[str, str]]] = {}


@pytest.mark.parametrize(
    "name",
    [
        pytest.param(n, marks=pytest.mark.integration) if n.endswith("_scan") else n
        for n in SAMPLE_NAMES
    ],
)
def test_samples(name):
    truth = GroundTruth.model_validate_json(
        (SAMPLES_DIR / f"{name}.truth.json").read_text(encoding="utf-8")
    )
    document = read_document((SAMPLES_DIR / truth.file).read_bytes())
    result = field_accuracy(extract_fields(document, classify(document)), truth)

    assert [(e.path, e.outcome) for e in result.errors()] == EXPECTED_ERRORS.get(name, [])


# --------------------------------------------------------------------------- labels


@pytest.mark.parametrize(
    ("text", "phrase", "rest"),
    [
        ("Facture N°", "facture n", None),
        ("Facture n° : FAC/2026/001", "facture n", "FAC/2026/001"),
        ("Invoice No. 4711", "invoice no", "4711"),
        ("ICE:001234567000089", "ice", "001234567000089"),
        ("BonN° BR-12", "bon n", "BR-12"),
        ("Date d'échéance : 19 janvier 2027", "date d echeance", "19 janvier 2027"),
    ],
)
def test_match_label(text, phrase, rest):
    phrases = ("facture n", "invoice no", "ice", "bon n", "date", "date d echeance", "bonne")
    found, value = match_label(segment(text), phrases)

    assert found == phrase
    assert (value.text if value else None) == rest


def test_label_must_end_on_a_word_boundary():
    assert match_label(segment("Bonne réception"), ("bon n",)) is None
    assert match_label(segment("Datei 12"), ("date",)) is None


def test_glued_value_gets_a_box_cut_by_characters():
    _, value = match_label(segment("ICE:0012"), ("ice",))

    # "ICE:0012" is 8 characters over 48 pt; the value starts at character 4.
    assert value.bbox[0] == pytest.approx(40 + 4 * CHAR)


def test_value_on_the_right_below_and_inline():
    fields, _ = run(
        "invoice",
        [
            ("Facture N°", 330, 80),
            ("F-1", 440, 80),
            ("Date d'émission : 05/12/2026", 40, 120),
            ("Échéance", 330, 150),
            ("19/01/2027", 330, 164),
        ],
    )

    assert fields["document.invoice_number"] == "F-1"
    assert fields["document.invoice_date"] == "05/12/2026"
    assert fields["document.due_date"] == "19/01/2027"


def test_a_longer_label_is_not_read_as_a_value():
    fields, _ = run(
        "invoice",
        [
            ("Date de livraison 12/11/2026", 40, 80),
            ("Date de livraison", 40, 100),
            ("12/11", 200, 100),
        ],
    )

    assert "document.invoice_date" not in fields


def test_value_of_the_wrong_kind_is_refused():
    fields, _ = run("invoice", [("Facture N°", 330, 80), ("voir annexe", 440, 80)])

    assert "document.invoice_number" not in fields


def test_labels_depend_on_the_document_type():
    page = [("Commande N°", 330, 80), ("PO-7", 440, 80)]

    assert run("purchase_order", page)[0]["document.po_number"] == "PO-7"
    assert run("invoice", page)[0]["document.po_reference"] == "PO-7"


# --------------------------------------------------------------------------- parties


def test_parties_from_headings_and_letterhead():
    fields, _ = run(
        "invoice",
        [
            ("Atlas SARL", 40, 50),
            ("FACTURE", 450, 50, 24),
            ("12 rue des Orangers", 40, 64),
            ("ICE :", 40, 78),
            ("001234567000089", 80, 78),
            ("Client : Nordia SA", 40, 160),
            ("45 avenue Hassan II", 40, 174),
            ("Tél : 05 39 00 00 00", 40, 188),
        ],
    )

    assert fields["document.supplier.name"] == "Atlas SARL"
    assert fields["document.supplier.address"] == "12 rue des Orangers"
    assert fields["document.supplier.tax_id"] == "001234567000089"
    assert fields["document.buyer.name"] == "Nordia SA"
    assert fields["document.buyer.address"] == "45 avenue Hassan II"
    assert "document.buyer.tax_id" not in fields  # the phone line is not a tax id


def test_supplier_heading_wins_over_the_letterhead():
    fields, result = run(
        "invoice",
        [
            ("Nordia SA", 40, 50),
            ("Fournisseur :", 300, 150),
            ("Atlas SARL", 300, 164),
        ],
    )

    assert fields["document.supplier.name"] == "Atlas SARL"
    assert result.fields["document.supplier.name"].method == "party_block"


def test_a_contact_line_does_not_hide_the_tax_id():
    fields, _ = run(
        "invoice",
        [
            ("Atlas SARL", 40, 50),
            ("12 rue des Orangers", 40, 64),
            ("Tél : 05 39 00 00 00", 40, 78),
            ("ICE N° 001234567000089", 40, 92),
        ],
    )

    assert fields["document.supplier.address"] == "12 rue des Orangers"
    assert fields["document.supplier.tax_id"] == "001234567000089"  # without "N°"


@pytest.mark.parametrize(
    "lines",
    [
        [("ICE ent. : 001234567000089", 40, 64)],  # the label goes on before its colon
        [("ICE soc. :", 40, 64), ("001234567000089", 120, 64)],  # value on the right
    ],
)
def test_a_tax_label_with_more_words_gives_the_value_after_its_colon(lines):
    fields, _ = run("invoice", [("Atlas SARL", 40, 50), *lines])

    assert fields["document.supplier.tax_id"] == "001234567000089"  # never "ent. : 00…"


def test_order_letterhead_is_the_buyer_when_the_supplier_has_a_heading():
    lines = [
        ("Nordia SA", 40, 50),
        ("Zone industrielle, lot 12", 40, 64),
        ("Fournisseur", 300, 150),
        ("Atlas SARL", 300, 164),
    ]
    fields, _ = run("purchase_order", lines)
    assert fields["document.buyer.name"] == "Nordia SA"
    assert fields["document.buyer.address"] == "Zone industrielle, lot 12"
    assert fields["document.supplier.name"] == "Atlas SARL"

    fields, _ = run("invoice", lines)  # an invoice is issued by its supplier
    assert "document.buyer.name" not in fields


def test_a_customer_po_line_is_not_the_customer_heading():
    fields, _ = run(
        "invoice",
        [
            ("Customer PO: CMD-00190", 40, 120),
            ("Customer", 300, 150),
            ("Rif Textile SARL", 300, 164),
        ],
    )

    assert fields["document.po_reference"] == "CMD-00190"
    assert fields["document.buyer.name"] == "Rif Textile SARL"

    # Even when the order reference is not readable, the line is not the customer heading.
    fields, _ = run(
        "invoice",
        [
            ("Customer PO: n/a", 40, 120),
            ("Customer", 300, 150),
            ("Rif Textile SARL", 300, 164),
        ],
    )
    assert fields["document.buyer.name"] == "Rif Textile SARL"


def test_hash_sign_means_number():
    fields, _ = run("purchase_order", [("PO # : PO/26/0042", 40, 80)])

    assert fields["document.po_number"] == "PO/26/0042"


@pytest.mark.parametrize(
    ("printed", "tax_id"),
    [
        ("001234567000089 - RC : 48213", "001234567000089"),
        ("001234567000089-RC:48213", "001234567000089"),  # OCR lost the spaces
        ("001234567000089 / Patente 2510", "001234567000089"),
        ("MA-001234567", "MA-001234567"),  # a dash inside the id is kept
        ("FR 12 345678901", "FR 12 345678901"),
    ],
)
def test_another_identifier_after_the_tax_id_is_left_out(printed, tax_id):
    fields, result = run("invoice", [("Atlas SARL", 40, 50), (f"ICE : {printed}", 40, 64)])

    assert fields["document.supplier.tax_id"] == tax_id
    cut = tax_id != printed  # the box is then cut by characters: lower confidence
    expected = 0.85 * (0.9 if cut else 1.0)
    assert result.fields["document.supplier.tax_id"].confidence == pytest.approx(expected)


@pytest.mark.parametrize(
    "top",
    [
        [("Référence interne N°", 40, 60)],  # ends like a label
        [("Dossier", 40, 60), ("D-2026-17", 120, 60)],  # a value on its right
    ],
)
def test_an_unknown_label_at_the_top_is_not_the_letterhead(top):
    fields, result = run("invoice", top)

    assert "document.supplier.name" not in fields
    assert any("No heading and no letterhead" in n.message for n in result.notes)


def test_the_letterhead_is_above_the_document_header():
    fields, _ = run(
        "invoice",
        [
            ("Facture N° : F-1", 40, 120),
            ("Partenaire", 40, 200),  # a heading the rules do not know
            ("Atlas SARL", 40, 214),
        ],
    )

    assert fields["document.invoice_number"] == "F-1"
    assert "document.supplier.name" not in fields  # missing, not "Partenaire"


def test_order_letterhead_is_not_the_supplier_when_another_company_block_is_unnamed():
    letterhead = [("Nordia SA", 40, 50), ("Zone industrielle, lot 12", 40, 64)]
    other = [
        ("Partenaire", 300, 150),  # a heading the rules do not know
        ("Atlas SARL", 300, 164),
        ("ICE : 001234567000089", 300, 178),
    ]
    for kind in ("purchase_order", "goods_received_note"):
        fields, result = run(kind, letterhead + other)
        assert "document.supplier.name" not in fields
        assert "document.supplier.tax_id" not in fields
        assert any("may not be the supplier" in n.message for n in result.notes)

    # Without another company block, the letterhead is the supplier (as in the samples).
    fields, _ = run("purchase_order", [*letterhead, ("ICE : 009876543000021", 40, 78)])
    assert fields["document.supplier.name"] == "Nordia SA"
    assert fields["document.supplier.tax_id"] == "009876543000021"


def test_address_lines_are_joined_and_stop_at_a_label():
    fields, _ = run(
        "purchase_order",
        [
            ("Acheteur", 40, 160),
            ("Nordia SA", 40, 174),
            ("Zone industrielle, lot 12", 40, 188),
            ("90000 Tanger", 40, 202),
            ("Email : achats@example.test", 40, 216),
        ],
    )

    assert fields["document.buyer.address"] == "Zone industrielle, lot 12 90000 Tanger"


# --------------------------------------------------------------------------- table


def test_table_rows_until_totals_and_page_number():
    fields, result = run(
        "invoice",
        [
            *HEADER,
            *item(320, ref="A-1"),
            *item(338, ref="A-2", desc="Gomme", qty="3", total="7,50"),
            ("Total HT", 380, 370),
            ("32,50", 525, 370),
            ("Page 1/1", 520, 800),
        ],
    )

    assert result.line_count == 2
    assert fields["document.lines[1].reference"] == "A-2"
    assert fields["document.lines[1].description"] == "Gomme"
    assert fields["document.lines[1].quantity"] == "3"
    assert fields["document.totals.total_excl_tax"] == "32,50"


def test_text_after_a_gap_is_not_a_line():
    # A footer number in the amount column, far below the table: only the gap ends the table.
    _, result = run(
        "invoice", [*HEADER, *item(320), ("Réf. dossier", 380, 790), ("4711", 530, 790)]
    )

    assert result.line_count == 1


def test_page_number_right_after_the_last_line_is_not_a_line():
    _, result = run("invoice", [*HEADER, *item(320), ("Page 1/2", 512, 336)])

    assert result.line_count == 1


def test_tax_id_without_digits_is_not_taken():
    fields, _ = run("invoice", [("Atlas SARL", 40, 50), ("ICE : en cours", 40, 64)])

    assert fields["document.supplier.name"] == "Atlas SARL"
    assert "document.supplier.tax_id" not in fields


def test_wrapped_description_is_joined():
    fields, result = run(
        "invoice", [*HEADER, *item(320, desc="Classeur à levier"), ("75 mm dos large", 110, 333)]
    )

    assert result.line_count == 1
    assert fields["document.lines[0].description"] == "Classeur à levier 75 mm dos large"


def test_description_below_an_item_without_one_does_not_fail():
    # An item row with no cell under the description column, then a text in that column just
    # below it: this raised KeyError (found by the FATURA run, docs/fatura.md).
    row = [c for c in item(320) if c[0] != "Stylo bleu"]
    fields, result = run("invoice", [*HEADER, *row, ("Stylo bleu", 110, 333)])

    assert result.line_count == 1
    assert fields["document.lines[0].description"] == "Stylo bleu"
    assert fields["document.lines[0].quantity"] == "10"


def test_table_continues_on_the_next_page_after_a_repeated_header():
    _, result = run("invoice", [*HEADER, *item(320, ref="A-1")], [*HEADER, *item(320, ref="A-2")])

    assert result.line_count == 2
    assert result.fields["document.lines[1].reference"].page == 2


def test_grn_columns():
    fields, result = run(
        "goods_received_note",
        [
            ("Réf.", 40, 300),
            ("Désignation", 110, 300),
            ("Qté reçue", 378, 300),
            ("Unité", 435, 300),
            ("A-1", 40, 320),
            ("Stylo", 110, 320),
            ("50", 408, 320),
            ("boîte", 435, 320),
        ],
    )

    assert result.line_count == 1
    assert fields["document.lines[0].quantity_received"] == "50"
    assert fields["document.lines[0].unit"] == "boîte"


def test_an_amount_alone_below_the_lines_is_a_totals_row_not_a_line():
    fields, result = run(
        "invoice",
        [
            *HEADER,
            *item(320),
            ("Base imposable", 110, 350),  # totals labels the rules do not know
            ("25,00", 525, 350),
            ("Net dû", 110, 365),
            ("30,00", 525, 365),
        ],
    )

    assert result.line_count == 1
    assert "document.lines[1].line_total_excl_tax" not in fields


def test_a_line_whose_quantity_was_not_read_is_still_a_line():
    fields, result = run(
        "invoice",
        [*HEADER, *[c for c in item(320) if c[0] != "10"], *item(338, ref="A-2")],
    )

    assert result.line_count == 2
    assert "document.lines[0].quantity" not in fields
    assert fields["document.lines[0].line_total_excl_tax"] == "25,00"
    assert fields["document.lines[1].reference"] == "A-2"


def test_a_line_number_column_read_with_its_neighbour_is_split_and_left_out():
    # OCR reads "# Réf." and "1 A-1" as one line each.
    header = [cell(*c) for c in HEADER[1:]]
    row = [cell(*c) for c in item(320)[1:]]
    fields, result = run_lines(
        "invoice",
        [
            words_line(300, ("#", 22), ("Réf.", 40)),
            *header,
            words_line(320, ("1", 22), ("A-1", 40)),
            *row,
        ],
    )

    assert result.line_count == 1
    assert fields["document.lines[0].reference"] == "A-1"
    assert not any(path.endswith("line_number") for path in fields)


def test_column_labels_ignore_spaces_and_dots():
    header = [("U.M.", c[1], c[2]) if c[0] == "Unité" else c for c in HEADER]
    fields, _ = run("invoice", [*header, *item(320)])

    assert fields["document.lines[0].unit"] == "unité"


def words_line(top, *words, height=12.0) -> TextLine:
    """One text line made of (text, left) words placed freely (6 pt per character)."""
    built = [
        Word(text=text, bbox=(x, top, x + CHAR * len(text), top + height)) for text, x in words
    ]
    return TextLine(words=built, bbox=(built[0].bbox[0], top, built[-1].bbox[2], top + height))


def run_lines(kind, lines):
    page = PageContent(
        number=1,
        width=595,
        height=842,
        kind="native",
        text_source="native_text",
        lines=lines,
        image_coverage=0,
    )
    result = extract_fields(DocumentContent(pages=[page]), typed(kind))
    return {path: found.raw_text for path, found in result.fields.items()}, result


def test_unknown_column_is_left_out_not_merged_into_its_neighbours():
    fields, result = run(
        "invoice",
        [
            ("Réf.", 40, 300),
            ("Désignation", 110, 300),
            ("Qté", 300, 300),
            ("Cdt", 325, 300),  # a narrow column the rules do not know, next to "Qté"
            ("Unité", 380, 300),
            ("Total HT", 500, 300),
            ("A-1", 40, 320),
            ("Stylo", 110, 320),
            ("10", 306, 320),
            ("lot", 325, 320),  # nearest to "Qté" if its own column were ignored
            ("boîte", 380, 320),
            ("25,00", 515, 320),
        ],
    )

    assert result.line_count == 1
    assert (fields["document.lines[0].quantity"], fields["document.lines[0].unit"]) == (
        "10",
        "boîte",
    )
    assert "lot" not in fields.values()


@pytest.mark.parametrize("received", ["Qté reçue", "Reçu"])
def test_ordered_quantity_is_never_read_as_received(received):
    fields, result = run(
        "goods_received_note",
        [
            ("Réf.", 40, 300),
            ("Désignation", 110, 300),
            ("Qté commandée", 250, 300),
            (received, 340, 300),
            ("Unité", 420, 300),
            ("A-1", 40, 320),
            ("Stylo", 110, 320),
            ("50", 313, 320),
            ("45", 340 + CHAR * len(received) - 12, 320),
            ("boîte", 420, 320),
        ],
    )

    assert result.line_count == 1
    assert fields["document.lines[0].quantity_received"] == "45"
    assert "50" not in fields.values()


def test_ordered_column_counts_for_finding_a_three_column_receipt_table():
    fields, result = run(
        "goods_received_note",
        [
            ("Désignation", 110, 300),
            ("Qté commandée", 250, 300),
            ("Qté reçue", 340, 300),
            ("Stylo", 110, 320),
            ("50", 313, 320),
            ("45", 379, 320),
        ],
    )

    assert result.line_count == 1
    assert fields["document.lines[0].quantity_received"] == "45"


def test_table_goes_on_next_page_without_a_repeated_header():
    fields, result = run(
        "invoice",
        [*HEADER, *item(320, ref="A-1"), ("Page 1/2", 512, 800)],
        [*item(60, ref="A-2", total="7,50"), ("Total HT", 380, 100), ("32,50", 525, 100)],
    )

    assert result.line_count == 2
    assert result.fields["document.lines[1].reference"].page == 2
    assert fields["document.totals.total_excl_tax"] == "32,50"


def test_a_page_starting_with_totals_does_not_continue_the_table():
    fields, result = run(
        "invoice",
        [*HEADER, *item(320), ("Page 1/2", 512, 800)],
        [("Total HT", 380, 60), ("25,00", 525, 60)],
    )

    assert result.line_count == 1
    assert fields["document.totals.total_excl_tax"] == "25,00"


def test_a_table_closed_by_totals_is_not_continued_on_the_next_page():
    _, result = run(
        "invoice",
        [*HEADER, *item(320), ("Total HT", 380, 360), ("25,00", 525, 360)],
        [*item(60, ref="Z-9")],
    )

    assert result.line_count == 1


def test_merged_header_labels_are_split_into_known_labels():
    fields, result = run_lines(
        "goods_received_note",
        [
            words_line(300, ("Réf.", 40)),
            words_line(300, ("Désignation", 110)),
            words_line(300, ("Qté", 340), ("reçue", 361), ("Unité", 394)),  # one OCR line
            words_line(320, ("A-1", 40)),
            words_line(320, ("Stylo", 110)),
            words_line(320, ("45", 379)),
            words_line(320, ("boîte", 394)),
        ],
    )

    assert result.line_count == 1
    assert fields["document.lines[0].quantity_received"] == "45"
    assert fields["document.lines[0].unit"] == "boîte"


def test_a_known_label_of_several_words_is_not_split():
    fields, _ = run(
        "invoice",
        [
            ("Désignation", 110, 300),
            ("Qté", 300, 300),
            ("Prix U.", 380, 300),
            ("Total HT", 500, 300),
            ("Stylo", 110, 320),
            ("10", 306, 320),
            ("2,50", 400, 320),
            ("25,00", 515, 320),
        ],
    )

    assert fields["document.lines[0].unit_price"] == "2,50"


def test_quantity_and_unit_read_as_one_line_are_split():
    header = [
        words_line(300, ("Désignation", 110)),
        words_line(300, ("Qté", 300)),
        words_line(300, ("Unité", 330)),
        words_line(300, ("Total", 500), ("HT", 533)),
    ]
    fields, _ = run_lines(
        "invoice",
        [
            *header,
            words_line(320, ("Papier", 110), ("A3", 149), ("90", 164), ("g", 179)),
            # 5 pt apart: wider than a space (3 pt), narrower than CELL_GAP; after a number.
            words_line(320, ("2,5", 300), ("rouleau", 323)),
            words_line(320, ("25,00", 515)),
        ],
    )

    assert fields["document.lines[0].description"] == "Papier A3 90 g"
    assert fields["document.lines[0].quantity"] == "2,5"
    assert fields["document.lines[0].unit"] == "rouleau"


def test_no_table_header_gives_no_lines_and_a_note():
    _, result = run("invoice", [("Stylo bleu 10 2,50", 40, 300)])

    assert result.line_count == 0
    assert ("document.lines", "No table header row found.") in [
        (n.field_path, n.message) for n in result.notes
    ]


UNKNOWN_TITLES = [  # only "Code" is a title the rules know
    ("Code", 40, 300),
    ("Nature", 110, 300),
    ("Cpt", 315, 300),
    ("Emb.", 340, 300),
    ("Px", 440, 300),
    ("Imp.", 470, 300),
    ("Somme", 510, 300),
]


def test_a_header_of_unknown_titles_is_found_by_the_lines_that_multiply():
    rows = item(320) + item(340, "B-2", "Cahier", "4", "lot", "12,00", "10 %", "48,00")
    fields, result = run("invoice", UNKNOWN_TITLES + rows)

    assert result.line_count == 2
    line = {k.split(".", 2)[2]: v for k, v in fields.items() if ".lines[1]." in k}
    assert line == {
        "reference": "B-2",
        "description": "Cahier",
        "quantity": "4",
        "unit": "lot",
        "unit_price": "12,00",
        "tax_rate_percent": "10 %",
        "line_total_excl_tax": "48,00",
    }
    methods = {k.split(".", 2)[2]: v.method for k, v in result.fields.items() if "[0]" in k}
    assert methods["reference"] == "table"
    assert {methods[n] for n in methods if n != "reference"} == {"table_content"}


def test_cells_under_an_unknown_title_are_named_by_their_content():
    titles = [t if t[0] != "Désignation" else ("Nature", 110, 300) for t in HEADER]
    fields, result = run("invoice", titles + item(320))

    assert result.line_count == 1
    assert fields["document.lines[0].description"] == "Stylo bleu"
    assert result.fields["document.lines[0].description"].method == "table_content"


@pytest.mark.parametrize("long_code_x", [None, 70])
def test_a_title_made_of_two_known_labels_stays_whole_when_its_parts_never_share_a_row(
    long_code_x,
):
    """``Article code`` is one column of codes, not a description and a reference: a code
    falls under one part or the other, never under both on the same row."""
    titles = [("Article code", 40, 300)] + [t for t in UNKNOWN_TITLES if t[0] != "Code"]
    second = item(340, "BCDE-23456", "Cahier", "4", "lot", "12,00", "10 %", "48,00")
    if long_code_x is not None:  # under "code" rather than "Article"
        second[0] = ("BCDE-23456", long_code_x, 340)
    fields, result = run("invoice", titles + item(320, "A-100") + second)

    assert result.line_count == 2
    assert fields["document.lines[0].reference"] == "A-100"
    assert fields["document.lines[1].reference"] == "BCDE-23456"
    assert fields["document.lines[0].description"] == "Stylo bleu"
    assert fields["document.lines[1].description"] == "Cahier"


def test_a_column_titled_like_a_totals_label_does_not_hide_the_header():
    """``Total HT`` is a column title here, not the totals row."""
    titles = [t if t[0] != "Somme" else ("Total HT", 510, 300) for t in UNKNOWN_TITLES]
    fields, result = run("invoice", titles + item(320))

    assert result.line_count == 1
    assert fields["document.lines[0].quantity"] == "10"
    assert fields["document.lines[0].line_total_excl_tax"] == "25,00"


def test_a_totals_row_with_an_unknown_label_does_not_spoil_the_column_naming():
    """``Base imposable`` falls under the unit-price column, right below the lines."""
    titles = [t if t[0] != "Total HT" else ("Somme", 510, 300) for t in HEADER]
    fields, result = run(
        "invoice", titles + item(320) + [("Base imposable", 400, 340), ("25,00", 527, 340)]
    )

    assert result.line_count == 1
    assert fields["document.lines[0].line_total_excl_tax"] == "25,00"
    assert result.fields["document.lines[0].line_total_excl_tax"].method == "table_content"


def test_a_line_number_glued_to_the_description_is_left_out():
    """OCR read ``Ord.`` and ``Nature`` as one title, and each number with its description."""
    titles = [("Ord. Nature", 40, 300)] + [
        t for t in UNKNOWN_TITLES if t[0] not in ("Code", "Nature")
    ]
    first = [("1", 40, 320), ("Stylo bleu", 52, 320)] + item(320)[2:]  # or a segment of its own
    second = [("2 Cahier", 40, 340)] + item(
        340, "B-2", "Cahier", "4", "lot", "12,00", "10 %", "48,00"
    )[2:]
    wrapped = [("300 feuilles", 52, 354)]  # a continuation keeps its leading number
    fields, result = run("invoice", titles + first + second + wrapped)

    assert result.line_count == 2
    assert fields["document.lines[0].description"] == "Stylo bleu"
    assert fields["document.lines[1].description"] == "Cahier 300 feuilles"


def test_unknown_titles_over_numbers_that_do_not_multiply_are_not_a_table():
    fields, result = run(
        "invoice",
        [
            ("Nature", 40, 300),
            ("Cpt", 150, 300),
            ("Somme", 300, 300),
            ("Imp.", 400, 300),
            ("Stylo", 40, 320),
            ("3", 150, 320),
            ("7,00", 300, 320),
            ("20 %", 400, 320),
        ],
    )

    assert result.line_count == 0
    assert not any(".lines[" in path for path in fields)


@pytest.mark.parametrize(
    ("titles", "lines"),
    [
        (["Code", "Nature", "Attendu", "Pièces"], 1),
        (["Réf. int.", "Nature", "Attendu", "Pièces"], 0),
    ],
)
def test_a_receipt_header_of_unknown_titles_needs_one_known_title(titles, lines):
    fields, result = run(
        "goods_received_note",
        [(t, x, 300) for t, x in zip(titles, (40, 110, 250, 340), strict=True)]
        + [("A-1", 40, 320), ("Stylo bleu", 110, 320), ("50", 280, 320), ("45", 370, 320)],
    )

    assert result.line_count == lines
    if lines:
        assert fields["document.lines[0].quantity_received"] == "45"
        assert result.fields["document.lines[0].quantity_received"].method == "table_guessed"
        assert "50" not in fields.values()


# --------------------------------------------------------------------------- totals


def test_several_vat_amounts_are_never_added_up():
    fields, result = run(
        "invoice",
        [("TVA 10 %", 380, 400), ("10,00", 525, 400), ("TVA 20 %", 380, 415), ("40,00", 525, 415)],
    )

    assert "document.totals.total_tax" not in fields
    assert any(
        n.field_path == "document.totals.total_tax" and "not added up" in n.message
        for n in result.notes
    )


def test_explicit_vat_total_is_used_among_rate_lines():
    fields, _ = run(
        "invoice",
        [
            ("TVA 10 %", 380, 400),
            ("10,00", 525, 400),
            ("TVA 20 %", 380, 415),
            ("40,00", 525, 415),
            ("Total TVA", 380, 430),
            ("50,00", 525, 430),
        ],
    )

    assert fields["document.totals.total_tax"] == "50,00"


def test_inline_total_and_absent_totals_stay_absent():
    fields, _ = run("invoice", [("Total TTC : 1 200,00", 380, 400)])

    assert fields["document.totals.total_incl_tax"] == "1 200,00"
    assert "document.totals.total_excl_tax" not in fields
    assert "document.totals.total_tax" not in fields


def test_grn_has_no_totals_and_no_buyer():
    fields, _ = run(
        "goods_received_note", [("Client : Nordia SA", 40, 160), ("Total TTC : 9,00", 380, 400)]
    )

    assert not any(p.startswith(("document.totals", "document.buyer")) for p in fields)


# --------------------------------------------------------------------------- general


def test_contract_and_unknown_have_no_fields():
    for kind in ("contract", "unknown"):
        _, result = run(kind, [("Facture N° : F-1", 40, 80)])
        assert result.fields == {} and result.line_count == 0


def test_ocr_confidence_and_method_factor():
    page = [("Facture N°", 330, 80, 12, 0.9), ("F-1", 440, 80, 12, 0.8)]
    found = extract_fields(content(page), typed("invoice")).fields["document.invoice_number"]

    assert (found.confidence, found.method) == (0.8, "label_right")


def test_every_found_path_belongs_to_the_contract():
    document = read_document((SAMPLES_DIR / "invoice_002.pdf").read_bytes())
    result = extract_fields(document, classify(document))

    assert set(result.fields) <= set(field_paths("invoice", result.line_count))


# --------------------------------------------------------------------------- measure


def test_field_accuracy_outcomes():
    truth = GroundTruth(
        document_id="T-1",
        file="t.pdf",
        document_type="invoice",
        text_source="native_text",
        page_count=1,
        bbox_tolerance=0,
        values=[
            TruthValue(path=p, value=None, raw_text=None, page=None, bbox=None)
            for p in field_paths("invoice", 0)
            if p not in ("document.invoice_number", "document.currency", "document.due_date")
        ]
        + [
            TruthValue(
                path="document.invoice_number",
                value="F-1",
                raw_text="F-1",
                page=1,
                bbox=(10, 10, 30, 20),
            ),
            TruthValue(
                path="document.currency", value="MAD", raw_text="MAD", page=1, bbox=(10, 30, 30, 40)
            ),
            TruthValue(
                path="document.due_date",
                value="2027-01-19",
                raw_text="19/01/2027",
                page=1,
                bbox=(10, 50, 70, 60),
            ),
        ],
    )

    def found(text, box):
        return FieldCandidate(
            raw_text=text,
            page=1,
            bbox=box,
            source="native_text",
            confidence=1.0,
            method="label_right",
        )

    extraction = FieldExtraction(
        document_type="invoice",
        fields={
            "document.invoice_number": found("F-1", (10, 10, 30, 20)),
            "document.currency": found("MAD", (200, 30, 220, 40)),
            "document.buyer.tax_id": found("123", (10, 70, 30, 80)),
            "document.lines[0].reference": found("A-1", (10, 90, 30, 100)),
        },
        line_count=1,
        notes=[],
    )
    result = field_accuracy(extraction, truth)
    outcomes = {item.path: item.outcome for item in result.outcomes}

    assert outcomes["document.invoice_number"] == "correct"
    assert outcomes["document.currency"] == "wrong_box"
    assert outcomes["document.due_date"] == "missed"
    assert outcomes["document.buyer.tax_id"] == "invented"
    assert outcomes["document.lines[0].reference"] == "invented"
    assert outcomes["document.supplier.name"] == "correct"  # absent and not found


# --------------------------------------------------------------------------- guessed labels


def guessed(result):
    return {
        path: found.raw_text
        for path, found in result.fields.items()
        if found.method == "label_guessed"
    }


def test_unknown_labels_name_header_fields_by_their_words_and_values():
    fields, result = run(
        "invoice",
        [
            ("Atlas SARL", 40, 50),
            ("Pièce comptable : PC-0042", 330, 100),  # no topic word: the invoice number
            ("Émise en date du : 12/11/2026", 330, 114),  # no topic word: the invoice date
            ("À solder avant le : 12/12/2026", 330, 128),  # due
            ("Selon commande : BC-118", 330, 142),  # order: the order reference
            ("Monnaie de la facture : MAD", 330, 156),  # currency word and a currency code
        ],
    )

    assert guessed(result) == {
        "document.invoice_number": "PC-0042",
        "document.invoice_date": "12/11/2026",
        "document.due_date": "12/12/2026",
        "document.po_reference": "BC-118",
        "document.currency": "MAD",
    }
    assert result.fields["document.invoice_date"].confidence == pytest.approx(0.8)


def test_unknown_label_with_its_value_on_the_right_or_below():
    _, result = run(
        "purchase_order",
        [
            ("Nordia SA", 40, 50),
            ("Placed on", 40, 100),
            ("12/11/2026", 160, 100),
            ("Buying ref", 40, 130),  # a row of labels, values below (grid)
            ("Delivery wanted", 200, 130),
            ("PR-77", 40, 144),
            ("20/11/2026", 200, 144),
        ],
    )

    assert guessed(result) == {
        "document.po_date": "12/11/2026",  # no topic word
        "document.po_number": "PR-77",  # no topic word
        "document.expected_delivery_date": "20/11/2026",
    }


def test_a_column_of_values_under_unknown_titles_is_a_table_not_a_header():
    _, result = run(
        "goods_received_note",
        [
            ("Nordia SA", 40, 50),
            ("Numéro d'arrivage", 40, 100),  # unknown, beside a known label: still a grid
            ("Date de réception", 200, 100),
            ("AR/26/4089", 40, 114),
            ("19/11/2026", 200, 114),
            ("Code article", 40, 200),  # titles of a table the rules did not recognise
            ("Désignation libre", 150, 200),
            ("SAV-1", 40, 214),
            ("Savon liquide", 150, 214),
            ("STY-2", 40, 228),
            ("Stylos bleus", 150, 228),
        ],
    )

    assert guessed(result) == {"document.grn_number": "AR/26/4089"}  # never "SAV-1"


def test_a_pair_above_the_letterhead_is_still_read():
    fields, result = run(
        "purchase_order",
        [
            ("Émis à Tanger le", 330, 40),  # set aside by the letterhead, not a company name
            ("12/11/2026", 450, 40),
            ("Nordia SA", 40, 60),
        ],
    )

    assert guessed(result) == {"document.po_date": "12/11/2026"}
    assert fields["document.supplier.name"] == "Nordia SA"


def test_two_values_for_one_field_none_is_taken():
    fields, result = run(
        "invoice",
        [("Pièce : PC-0042", 330, 100), ("Dossier : DS-7", 330, 114)],
    )

    assert "document.invoice_number" not in fields
    assert "document.supplier.name" not in fields  # a label and its value, not a company
    assert any("none is taken" in n.message for n in result.notes)


def test_a_topic_the_type_does_not_have_names_nothing():
    fields, _ = run(
        "invoice",
        [
            ("Date de livraison : 14/11/2026", 330, 100),  # an invoice has no delivery date
            ("Date de la commande : 02/11/2026", 330, 114),  # nor an order date
            ("Bon de livraison : BL-9", 330, 128),
        ],
    )

    assert "document.invoice_date" not in fields
    assert "document.invoice_number" not in fields
    assert "document.po_reference" not in fields


def test_ignored_words_amounts_and_currency_codes_without_currency_word_are_not_taken():
    fields, _ = run(
        "invoice",
        [
            ("RC : 48213", 330, 100),  # registry, not the invoice number
            ("Escompte : 1 234,50", 330, 114),  # an amount, not a number
            ("Origine : EUR", 330, 128),  # a code, but the label says nothing of a currency
            ("Page : 1", 330, 142),
        ],
    )

    assert "document.invoice_number" not in fields
    assert "document.currency" not in fields


def test_a_known_label_wins_and_the_table_zone_is_left_out():
    fields, result = run(
        "invoice",
        [
            ("Facture N° : F-1", 330, 100),
            ("Pièce : PC-0042", 330, 114),  # unknown label, field already found
            *HEADER,
            *item(320),
            ("À solder avant le : 12/12/2026", 40, 360),  # below the table header
        ],
    )

    assert fields["document.invoice_number"] == "F-1"
    assert result.fields["document.invoice_number"].method == "label_inline"
    assert "document.due_date" not in fields


def test_guessed_label_words_come_from_the_development_data():
    """Leak guard: each word is in a label, heading or title of sets 1 to 5 (development data)
    or in a phrase the rules already had; none was taken from the frozen set 6."""
    from doc_service.app.classification.rules import normalise
    from doc_service.app.fields import labels
    from doc_service.tools import make_eval_set as sets

    def strings(value) -> list[str]:
        if isinstance(value, str):
            return [value]
        if isinstance(value, dict):
            value = list(value.values())
        if isinstance(value, (list, tuple, set, frozenset)):
            return [s for item in value for s in strings(item)]
        return []

    base = (
        sets.TITLES,
        sets.HEADER_LABELS,
        sets.SUPPLIER_HEADINGS,
        sets.BUYER_HEADINGS,
        sets.PO_BUYER_HEADINGS,
        sets.TAX_LABELS,
        sets.TOTAL_LABELS,
        sets.CURRENCY_PRINTS,
        sets.REGISTRY_TEXT,
    )
    development = [s for pool in base for s in strings(pool)]
    for spec in (sets.SET_2, sets.SET_3, sets.SET_4, sets.SET_5):
        development += strings(spec.variants.labels) + strings(spec.variants.registry_text)
    dictionaries = [
        s
        for name in dir(labels)
        if name.isupper() and not name.startswith(("GUESS", "MAX_GUESS"))
        for s in strings(getattr(labels, name))
    ]
    dictionaries.append("page")  # extract._PAGE_NUMBER: "Page 1/2" is never a line item
    seen = {word for text in development + dictionaries for word in normalise(text).split()}
    vocabulary = [w for _, words in labels.GUESS_TOPICS for w in words]
    vocabulary += [*labels.GUESS_CURRENCY_WORDS, *labels.GUESS_IGNORED_WORDS]
    assert [word for word in vocabulary if word not in seen] == []


@pytest.mark.parametrize(
    ("excl", "incl", "currency"),
    [
        ("1 000,00 €", "1 200,00 €", "€"),
        ("1 000,00 EUR", "1 200,00 €", "€"),  # two ways to print the same currency
        ("1 000,00 $", "1 200,00 $", None),  # shared by several currencies
        ("1 000,00 €", "1 200,00 MAD", None),
        ("1 000,00", "1 200,00", None),
    ],
)
def test_the_currency_mark_of_the_totals_names_the_currency(excl, incl, currency):
    fields, _ = run(
        "invoice",
        [("Total HT", 330, 400), (excl, 480, 400), ("Total TTC", 330, 430), (incl, 480, 430)],
    )

    assert fields.get("document.currency") == currency


@pytest.mark.parametrize(
    ("printed", "number"),
    [
        ("Réf. FAC002558", "FAC002558"),
        ("N° de facture F04605", "F04605"),
        ("Numéro N°2380", "N°2380"),
        ("N°FA-202301-3666", "FA-202301-3666"),
        ("F-2026-001", "F-2026-001"),
    ],
)
def test_a_number_below_the_title_loses_the_label_it_repeats(printed, number):
    _, result = run("invoice", [("FACTURE N°", 40, 40), (printed, 40, 56)])
    found = result.fields["document.invoice_number"]
    assert (found.raw_text, found.method) == (number, "label_below")


def test_a_bare_number_alone_above_the_lines_is_the_invoice_number_to_check():
    _, result = run("invoice", [("FACTURE", 40, 40), ("Réf. FA-202501-8871", 330, 90)])
    found = result.fields["document.invoice_number"]
    assert (found.raw_text, found.method) == ("FA-202501-8871", "label_guessed")


@pytest.mark.parametrize(
    "others",
    [
        [("Réf. BC-94429", 330, 90)],
        [("N° TVA:FR30597588391", 330, 90)],
        [("N° 12", 330, 90), ("Réf. FA-1", 330, 120)],
    ],
)
def test_a_bare_number_that_could_be_something_else_is_not_taken(others):
    fields, _ = run("invoice", [("FACTURE", 40, 40), *others])
    assert "document.invoice_number" not in fields


def test_a_date_below_the_title_is_not_the_invoice_number():
    cells = [("FACTURE N°", 40, 40), ("Le : 11 décembre 2023", 40, 56), ("N° F-12", 330, 90)]
    fields, _ = run("invoice", cells)
    assert fields["document.invoice_number"] == "F-12"
