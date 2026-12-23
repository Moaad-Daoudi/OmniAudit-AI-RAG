from pathlib import Path

import pytest

from doc_service.app.classification.classifier import (
    CONFIDENCE_CONFIRMED,
    CONFIDENCE_CONFLICT,
    CONFIDENCE_LABELS_ONLY,
    CONFIDENCE_TITLE_ONLY,
    CONFIDENCE_WORD_CONFIRMED,
    CONFIDENCE_WORD_ONLY,
    classify,
)
from doc_service.app.classification.rules import (
    EXCLUDED_TITLES,
    LABELS,
    TITLE_WORDS,
    TITLES,
    contains,
    normalise,
)
from doc_service.app.evaluation.ground_truth import GroundTruth
from doc_service.app.evaluation.text_pages import content_from_tagged_text, make_page
from doc_service.app.extraction.document import read_document
from doc_service.app.extraction.models import DocumentContent, PageContent
from doc_service.tools.make_samples import SAMPLES_DIR

RAG_CONTRACTS = Path(__file__).resolve().parents[2] / "rag_service" / "data" / "samples"
"""Synthetic contracts written by Engineer 2 for rag_service, read only: an independent check."""


def page(*lines, number=1, height=842.0) -> PageContent:
    """Lines given as (text, top, line height)."""
    return make_page(list(lines), number=number, height=height)


def document(*lines) -> DocumentContent:
    return DocumentContent(pages=[page(*lines)])


BODY = [("Adresse : 12 rue des Orangers", 200, 12), ("Merci de votre confiance", 700, 12)]


# --------------------------------------------------------------------------- samples


SAMPLE_NAMES = sorted(
    path.name.removesuffix(".truth.json") for path in SAMPLES_DIR.glob("*.truth.json")
)


@pytest.mark.parametrize(
    "name",
    [
        # Scanned samples need the real OCR engine: run with -m integration.
        pytest.param(name, marks=pytest.mark.integration) if name.endswith("_scan") else name
        for name in SAMPLE_NAMES
    ],
)
def test_samples_native_and_scanned(name):
    truth = GroundTruth.model_validate_json(
        (SAMPLES_DIR / f"{name}.truth.json").read_text(encoding="utf-8")
    )
    result = classify(read_document((SAMPLES_DIR / truth.file).read_bytes()))

    assert result.document_type == truth.document_type
    assert result.confidence == CONFIDENCE_CONFIRMED
    assert result.title.page == 1 and result.title.kind == "title"


@pytest.mark.parametrize(
    "name",
    [
        "contract_fr_001",
        "contract_en_001",
        "contract_ocr_noisy_001",
        "contract_injection_001",
        "contract_noanswer_001",
    ],
)
def test_independent_contracts_from_rag_service(name):
    path = RAG_CONTRACTS / f"{name}.txt"
    if not path.exists():
        pytest.skip("rag_service samples not present in this checkout")
    result = classify(content_from_tagged_text(path.read_text(encoding="utf-8")))

    # Their body mentions invoices, orders and due dates; the title and clauses must win.
    assert result.document_type == "contract"
    assert result.confidence == CONFIDENCE_CONFIRMED


# --------------------------------------------------------------------------- titles


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("FACTURE", "invoice"),
        ("Tax Invoice", "invoice"),
        ("BON DE COMMANDE", "purchase_order"),
        ("Purchase Order", "purchase_order"),
        ("Bon de Réception", "goods_received_note"),
        ("BON DE RECEPTION", "goods_received_note"),
        ("Bon de livraison", "goods_received_note"),
        ("Delivery Note", "goods_received_note"),
        ("CONTRAT DE FOURNITURE", "contract"),
        ("FA CTURE N°", "invoice"),  # large letters set apart, as the OCR reads them
        ("SUPPLY AGREEMENT", "contract"),
    ],
)
def test_title_alone_gives_the_type(title, expected):
    result = classify(document((title, 40, 24), *BODY))

    assert (result.document_type, result.confidence) == (expected, CONFIDENCE_TITLE_ONLY)
    assert result.title.text == title


def test_most_prominent_title_wins_over_a_referenced_document():
    result = classify(
        document(
            ("Bon de commande n° : BC-2026-001", 40, 12),  # reference, higher on the page
            ("FACTURE", 60, 24),
            ("Total TTC : 1 200,00", 500, 12),
        )
    )

    assert (result.document_type, result.confidence) == ("invoice", CONFIDENCE_CONFIRMED)
    assert result.title.text == "FACTURE"


@pytest.mark.parametrize(
    ("title", "excluded"),
    [
        ("AVOIR", "credit note"),
        ("Facture d'avoir", "credit note"),
        ("Credit Note", "credit note"),
        ("DEVIS", "quotation"),
        ("Facture pro forma", "pro forma invoice"),
        ("PROFORMA INVOICE", "pro forma invoice"),
    ],
)
def test_documents_outside_the_matching_are_unknown(title, excluded):
    result = classify(document((title, 40, 24), ("Total TTC : 100,00", 500, 12)))

    assert (result.document_type, result.confidence) == ("unknown", 0.0)
    assert result.title.kind == "excluded_title" and result.title.phrase == excluded


def test_combined_title_is_ambiguous():
    result = classify(document(("Facture / Bon de livraison", 40, 24), *BODY))

    assert (result.document_type, result.confidence) == ("invoice", CONFIDENCE_CONFLICT)
    assert "goods_received_note" in result.reason


def test_two_equally_prominent_titles_are_ambiguous():
    result = classify(document(("FACTURE", 40, 24), ("BON DE COMMANDE", 70, 24), *BODY))

    assert result.confidence == CONFIDENCE_CONFLICT


def test_title_contradicted_by_labels():
    result = classify(
        document(
            ("FACTURE", 40, 24),
            ("Date de réception : 14/11/2026", 100, 12),
            ("Quantité reçue", 300, 12),
            ("Reçu par : magasin", 600, 12),
        )
    )

    assert (result.document_type, result.confidence) == ("invoice", CONFIDENCE_CONFLICT)
    assert "3 labels of goods_received_note" in result.reason


def test_long_sentence_or_low_line_is_not_a_title():
    result = classify(
        document(
            ("Conformément au contrat signé entre les deux sociétés le mois dernier", 40, 12),
            ("FACTURE", 500, 24),  # below the title zone
        )
    )

    assert (result.document_type, result.title) == ("unknown", None)


# --------------------------------------------------------------------------- title words


@pytest.mark.parametrize(
    ("title", "expected", "word"),
    [
        ("PV DE RÉCEPTION", "goods_received_note", "reception"),
        ("CONSTAT D'ARRIVAGE", "goods_received_note", "arrivage"),
        ("Delivery Receipt", "goods_received_note", "receipt"),
        ("BON D'APPROVISIONNEMENT", "purchase_order", "approvisionnement"),
        ("Supply Order", "purchase_order", "order"),
        ("NOTE DE FACTURATION", "invoice", "facturation"),
        ("Customer Bill", "invoice", "bill"),
    ],
)
def test_a_prominent_title_worded_otherwise_is_read_by_its_words(title, expected, word):
    result = classify(document((title, 40, 24), *BODY))

    assert (result.document_type, result.confidence) == (expected, CONFIDENCE_WORD_ONLY)
    assert (result.title.kind, result.title.phrase, result.title.text) == (
        "title_word",
        word,
        title,
    )


def test_a_title_read_by_its_words_is_confirmed_by_a_label():
    result = classify(document(("PV DE RÉCEPTION", 40, 24), ("Reçu par : magasin", 600, 12)))

    assert (result.document_type, result.confidence) == (
        "goods_received_note",
        CONFIDENCE_WORD_CONFIRMED,
    )
    assert result.reason == "Title 'PV DE RÉCEPTION' (word 'reception'), confirmed by 1 label(s)."


def test_a_word_of_a_type_in_a_line_of_text_size_is_not_a_title():
    """A header label such as "Commande client" is printed at text size."""
    result = classify(document(("Commande client", 40, 12), *BODY))

    assert (result.document_type, result.title) == ("unknown", None)


def test_a_known_title_phrase_wins_over_title_words():
    result = classify(document(("Commande d'achat interne", 30, 30), ("FACTURE", 60, 24), *BODY))

    assert (result.document_type, result.title.kind) == ("invoice", "title")


@pytest.mark.parametrize(
    "label",
    ["Réf. bon de commande", "Monnaie de la facture : DH", "Votre bon de commande BC-12"],
)
def test_a_label_citing_a_document_is_not_a_title(label):
    """The real title, unknown to the rules, is above it; the label used to win."""
    result = classify(
        document(("CONSTAT D'ARRIVAGE", 40, 24), (label, 90, 12), ("Reçu par : magasin", 600, 12))
    )

    assert result.document_type == "goods_received_note"
    assert result.title.text == "CONSTAT D'ARRIVAGE"


def test_a_prominent_title_with_a_colon_is_still_a_title():
    result = classify(document(("FACTURE N° : F-2026-001", 40, 24), *BODY))

    assert (result.document_type, result.title.text) == ("invoice", "FACTURE N° : F-2026-001")


def test_title_words_come_from_the_development_data():
    """Leak guard: each word is in a title of sets 1 to 5 (development data) or in a title
    phrase the classifier already had; none was taken from a frozen set."""
    from doc_service.tools.make_eval_set import SET_2, SET_3, SET_4, SET_5
    from doc_service.tools.make_eval_set import TITLES as BASE_TITLES

    titles = [t for pool in BASE_TITLES.values() for t in pool]
    for spec in (SET_2, SET_3, SET_4, SET_5):
        titles += [t for pool in spec.variants.labels["titles"].values() for t in pool]
    seen = [normalise(t) for t in titles] + [p for phrases in TITLES.values() for p in phrases]
    for kind, words in TITLE_WORDS.items():
        for word in words:
            assert any(contains(title, word) for title in seen), (kind, word)


# --------------------------------------------------------------------------- no title


def test_labels_alone_decide_with_a_clear_margin():
    result = classify(
        document(
            ("Date de réception : 14/11/2026", 100, 12),
            ("Quantité reçue", 300, 12),
            ("Total TTC", 500, 12),
            ("Reçu par : magasin", 600, 12),
        )
    )

    assert (result.document_type, result.confidence) == (
        "goods_received_note",
        CONFIDENCE_LABELS_ONLY,
    )


def test_weak_or_balanced_labels_give_unknown():
    result = classify(document(("Total TTC", 300, 12), ("Date de réception", 400, 12)))

    assert (result.document_type, result.confidence) == ("unknown", 0.0)
    assert [cue.phrase for cue in result.labels] == ["total ttc", "date de reception"]


def test_document_without_text_is_unknown():
    empty = PageContent(
        number=1,
        width=595,
        height=842,
        kind="scanned",
        text_source="ocr",
        lines=[],
        image_coverage=1.0,
    )
    result = classify(DocumentContent(pages=[empty]))

    assert (result.document_type, result.confidence, result.reason) == (
        "unknown",
        0.0,
        "No readable text in the document.",
    )


def test_title_is_read_on_the_first_page_only():
    second = page(("FACTURE", 40, 24), number=2)
    result = classify(DocumentContent(pages=[page(*BODY), second]))

    assert result.document_type == "unknown"


# --------------------------------------------------------------------------- rules


@pytest.mark.parametrize(
    ("raw", "normalised"),
    [
        ("Facture N° : FAC/2026/001", "facture n fac 2026 001"),
        ("Date d'échéance", "date d echeance"),
        ("BON_DE  RÉCEPTION", "bon de reception"),
        ("Qté reçue", "qte recue"),
        ("  ", ""),
    ],
)
def test_normalise(raw, normalised):
    assert normalise(raw) == normalised


def test_rule_phrases_are_normalised_and_labels_do_not_overlap():
    for table in (TITLES, EXCLUDED_TITLES, LABELS):
        for phrases in table.values():
            assert all(normalise(phrase) == phrase for phrase in phrases)
    for phrases in LABELS.values():
        for a in phrases:
            assert not any(a != b and f" {a} " in f" {b} " for b in phrases), a


def test_tagged_text_loader():
    content = content_from_tagged_text("<<<PAGE 1>>>\nTitle\n\nBody line\n<<<PAGE 2>>>\n\n")

    assert [page.kind for page in content.pages] == ["native", "blank"]
    assert content.pages[0].text == "Title\nBody line"
    with pytest.raises(ValueError, match="separator"):
        content_from_tagged_text("no pages here")
