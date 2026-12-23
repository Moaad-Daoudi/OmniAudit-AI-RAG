from doc_service.training.prepare_fr import content, select


def invoice(ident: str, number: str, price: float = 10.0, layout: str = "boxes") -> dict:
    return {
        "id": ident,
        "kind": "invoice",
        "layout": layout,
        "target": {"invoice_number": number, "lines": [{"description": "Vis", "unit": price}]},
    }


def test_the_twin_of_a_test_invoice_is_never_learned():
    held_out = content(invoice("test-1", "F-1", 12.5)["target"])
    rows = [
        invoice("a", "F-1", 99.0),  # same number
        invoice("b", "F-2", 12.5, layout="dense"),  # same lines, printed otherwise
        invoice("c", "F-3"),
    ]
    assert [r["id"] for r in select(rows, 10, held_out)] == ["c"]


def test_a_larger_limit_contains_the_smaller_one():
    rows = [invoice(str(i), f"F-{i}") for i in range(20)]
    assert select(rows, 12)[:5] == select(rows, 5)


def test_hidden_layouts_and_other_documents_are_left_out():
    receipt = {**invoice("r", "R-1"), "kind": "receipt"}
    assert select([invoice("h", "F-1", layout="banner"), receipt], 10) == []
