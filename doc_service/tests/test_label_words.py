from doc_service.app.layout.labels import LABELS
from doc_service.app.layout.words import PageWord, split_labels
from doc_service.training.label_words import find_spans, label_words


def page(*lines: str) -> list[PageWord]:
    """One token per word, 10 points high, 6 points per letter; two spaces make a wide gap."""
    tokens = []
    for row, line in enumerate(lines):
        x = 0.0
        for word in line.split(" "):
            if word:
                tokens.append(
                    PageWord(word, (x, row * 20.0, x + 6 * len(word), row * 20.0 + 10), row)
                )
            x += 6 * len(word) + 6
    return tokens


def read(tokens, labels) -> dict[str, str]:
    found: dict[str, list[str]] = {}
    for token, label in zip(tokens, labels, strict=True):
        if label != "O":
            found.setdefault(label[2:], []).append(token.text)
    return {field: " ".join(words) for field, words in found.items()}


def test_values_are_found_in_any_french_format():
    tokens = page(
        "Groupe Alves EURL",
        "Facture n° FAC003284 du 23 février 2025",
        "Échéance : 25/03/2025",
        "Total HT 1 234,50 €",
        "TVA 20 % 246,90 €",
        "Total TTC 1 481,40 EUR",
    )
    values = {
        "supplier_name": "Groupe Alves EURL",
        "invoice_number": "FAC003284",
        "invoice_date": "2025-02-23",
        "due_date": "2025-03-25",
        "total_excl_tax": "1234.50",
        "total_tax": "246.90",
        "total_incl_tax": "1481.40",
    }
    labels, lost = label_words(tokens, values)
    assert lost == []
    assert set(labels) <= set(LABELS)
    assert read(tokens, labels) == {
        "supplier_name": "Groupe Alves EURL",
        "invoice_number": "FAC003284",
        "invoice_date": "23 février 2025",
        "due_date": "25/03/2025",
        "total_excl_tax": "1 234,50",
        "total_tax": "246,90",
        "total_incl_tax": "1 481,40",
    }


def test_a_repeated_amount_is_taken_next_to_its_label():
    tokens = page("Article 100,00", "Base 100,00 Taux 20", "Total HT 100,00", "Autre 100,00")
    labels, _ = label_words(tokens, {"total_excl_tax": "100.00"})
    assert (
        labels.index("B-total_excl_tax")
        == next(i for i, t in enumerate(tokens) if t.text == "HT") + 1
    )


def test_without_vat_both_totals_get_their_own_words():
    tokens = page("Total HT 80,00", "Total TTC 80,00")
    labels, lost = label_words(tokens, {"total_excl_tax": "80.00", "total_incl_tax": "80.00"})
    assert lost == []
    assert labels == ["O", "O", "B-total_excl_tax", "O", "O", "B-total_incl_tax"]


def test_a_misread_value_is_reported_not_guessed():
    tokens = page("Facture FAC003234")
    assert label_words(tokens, {"invoice_number": "FAC003284"}) == (["O", "O"], ["invoice_number"])


def test_one_wrong_letter_is_accepted_in_a_name_only():
    assert find_spans("supplier_name", "Boulangerie Martin", page("Boulangerie Martln")) == [(0, 2)]
    assert find_spans("invoice_number", "FACTURE-2025-0012", page("FACTURE-2025-0O12")) == []


def test_a_name_keeps_its_two_letter_words():
    tokens = page("Théodore Roche El", "KZ Négoce SCI")
    assert find_spans("supplier_name", "Théodore Roche EI", tokens) == [(0, 3)]
    assert find_spans("buyer_name", "KZ Négoce SCI", tokens) == [(3, 6)]


def test_a_label_glued_to_its_value_is_split():
    tokens = split_labels(
        [PageWord("Le:09/09/2026", (0, 0, 130, 10), 0), PageWord("10:30", (0, 20, 50, 30), 1)]
    )
    assert [t.text for t in tokens] == ["Le:", "09/09/2026", "10:30"]
    assert tokens[0].box == (0, 0, 30, 10) and tokens[1].box == (30, 0, 130, 10)
    assert label_words(tokens, {"invoice_date": "2026-09-09"})[0] == ["O", "B-invoice_date", "O"]


def test_a_number_glued_to_its_sign_is_split():
    tokens = split_labels([PageWord("N°FA-12", (0, 0, 70, 10), 0)])
    assert [t.text for t in tokens] == ["N°", "FA-12"]
    assert label_words(tokens, {"invoice_number": "FA-12"})[0] == ["O", "B-invoice_number"]
    assert label_words(tokens, {"invoice_number": "N°FA-12"})[1] == []
