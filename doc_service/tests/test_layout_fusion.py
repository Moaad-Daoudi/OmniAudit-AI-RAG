"""Double reading: every way the rules and the layout model can agree, or not."""

import hashlib
import json

import numpy as np
import pytest

from doc_service.app.classification.classifier import Classification
from doc_service.app.extraction.models import DocumentContent, PageContent, TextLine, Word
from doc_service.app.fields.models import FieldCandidate, FieldExtraction
from doc_service.app.layout import reader as reader_module
from doc_service.app.layout.fusion import combine, second_reading
from doc_service.app.layout.labels import LABEL_IDS, LABELS
from doc_service.app.layout.reader import LayoutModelError, LayoutReader
from doc_service.app.pipeline import run_pipeline
from doc_service.app.validation.build import build_result

TOTAL = "document.totals.total_incl_tax"
NUMBER = "document.invoice_number"
DATE = "document.invoice_date"


def candidate(text: str, method: str = "label_inline", confidence: float = 0.9) -> FieldCandidate:
    return FieldCandidate(
        raw_text=text,
        page=1,
        bbox=(10, 10, 60, 20),
        source="ocr",
        confidence=confidence,
        method=method,
    )


def extraction() -> FieldExtraction:
    return FieldExtraction(document_type="invoice", fields={}, line_count=0, notes=[])


def with_rules(fields: dict[str, FieldCandidate]) -> FieldExtraction:
    return extraction().model_copy(update={"fields": fields})


def model(text: str, confidence: float = 0.95) -> FieldCandidate:
    return candidate(text, "layout_model", confidence)


def test_the_same_amount_written_differently_is_an_agreement():
    rules = with_rules({TOTAL: candidate("1 200,00", confidence=0.7)})
    merged, report = combine("invoice", rules, {TOTAL: model("1200.00 €")})
    assert merged.fields[TOTAL].raw_text == "1 200,00"
    assert merged.fields[TOTAL].confidence == 0.95
    assert report.agreed == [TOTAL]


def test_a_value_the_rules_missed_is_added():
    merged, report = combine("invoice", extraction(), {NUMBER: model("FAC-12")})
    assert merged.fields[NUMBER].method == "layout_model"
    assert report.added == [NUMBER]


def test_a_reading_of_the_wrong_kind_is_dropped():
    rules = with_rules({DATE: candidate("10/09/2025")})
    merged, report = combine("invoice", rules, {DATE: model("Total"), TOTAL: model("SARL")})
    assert merged.fields == rules.fields
    assert sorted(report.unreadable) == sorted([DATE, TOTAL])


def test_a_disagreement_shows_the_model_and_is_always_flagged():
    rules = with_rules({NUMBER: candidate("N° FAC-12", confidence=1.0)})
    merged, report = combine("invoice", rules, {NUMBER: model("FAC-12", 1.0)})
    assert merged.fields[NUMBER].raw_text == "FAC-12"
    assert report.disagreed == [NUMBER]
    kind = Classification(
        document_type="invoice", confidence=1.0, reason="title", title=None, labels=[]
    )
    result = build_result("doc-1", page("FAC-12"), kind, merged)
    assert result.document.invoice_number.status == "uncertain"
    (issue,) = [i for i in result.issues if i.code == "readings_disagree"]
    # The interface shows both values: frontend/src/fields.ts reads them in this sentence.
    assert issue.field_path == NUMBER
    assert "read as 'FAC-12' by the layout model and as 'N° FAC-12' by the rules" in issue.message


class Reader:
    def __init__(self, readings=None, error=None):
        self.readings, self.error, self.asked = readings or {}, error, 0

    def read(self, _content):
        self.asked += 1
        if self.error:
            raise LayoutModelError(self.error)
        return self.readings


@pytest.mark.parametrize("kind", ["contract", "purchase_order", "goods_received_note", "unknown"])
def test_only_invoices_are_read_twice(kind):
    reader, rules = Reader({NUMBER: model("FAC-12")}), extraction()
    assert second_reading(reader, page("A"), kind, rules)[0] is rules
    assert reader.asked == 0


def test_without_its_model_the_service_keeps_the_rules_and_says_so():
    rules = with_rules({NUMBER: candidate("FAC-12")})
    kept, report = second_reading(Reader(error="folder missing"), page("A"), "invoice", rules)
    assert kept.fields == rules.fields
    assert report.error == "folder missing"
    assert "Layout model not used" in kept.notes[-1].message


def test_the_service_reads_twice_only_when_a_model_is_set(samples_dir):
    invoice_pdf = (samples_dir / "invoice_001.pdf").read_bytes()
    alone = run_pipeline(invoice_pdf, "doc-1")
    assert alone.layout is None
    printed = alone.result.document.invoice_number.raw_text
    reader = Reader({NUMBER: model(printed + "9")})
    twice = run_pipeline(invoice_pdf, "doc-1", layout=reader)
    assert twice.layout.disagreed == [NUMBER]
    assert twice.result.document.invoice_number.status == "uncertain"


def page(*texts: str) -> DocumentContent:
    words = [
        Word(text=t, bbox=(10 + 60 * i, 100, 60 + 60 * i, 112), confidence=0.5)
        for i, t in enumerate(texts)
    ]
    line = TextLine(words=words, bbox=(10, 100, 60 * len(texts), 112))
    return DocumentContent(
        pages=[
            PageContent(
                number=1,
                width=600,
                height=800,
                kind="scanned",
                text_source="ocr",
                lines=[line],
                image_coverage=1.0,
            )
        ]
    )


class Letters:
    def encode_batch(self, words, add_special_tokens):
        return [type("E", (), {"ids": [ord(c) for c in word]}) for word in words]


class Session:
    """Says that every piece of the second and third words is a supplier name."""

    def run(self, _outputs, feed):
        size = feed["input_ids"].shape[1]
        assert feed["bbox"].shape == (1, size, 4)
        logits = np.zeros((1, size, len(LABELS)), dtype=np.float32)
        logits[0, :, 0] = 20
        logits[0, 3, LABEL_IDS["B-supplier_name"]] = 40
        logits[0, 5, LABEL_IDS["I-supplier_name"]] = 40
        return [logits]


def test_the_reader_returns_the_printed_words_and_their_box(monkeypatch, tmp_path):
    monkeypatch.setattr(reader_module, "_open", lambda *_: (Session(), Letters()))
    found = LayoutReader(tmp_path).read(page("De", "Ab", "Sa", "Rue"))
    (path,) = found
    assert path == "document.supplier.name"
    read = found[path]
    assert (read.raw_text, read.page, read.bbox) == ("Ab Sa", 1, (70, 100, 180, 112))
    assert read.confidence == pytest.approx(0.5, abs=1e-3)  # the OCR was half sure


def test_a_missing_or_changed_model_is_refused(tmp_path):
    with pytest.raises(LayoutModelError, match="not readable"):
        LayoutReader(tmp_path).load()
    (tmp_path / "model.onnx").write_bytes(b"changed")
    card = {"labels": list(LABELS), "sha256": hashlib.sha256(b"original").hexdigest()}
    (tmp_path / "model.json").write_text(json.dumps(card), encoding="utf-8")
    with pytest.raises(LayoutModelError, match="differs"):
        LayoutReader(tmp_path).load()
    (tmp_path / "model.json").write_text(json.dumps({**card, "labels": ["O"]}), encoding="utf-8")
    with pytest.raises(LayoutModelError, match="other fields"):
        LayoutReader(tmp_path).load()


def test_the_state_says_whether_invoices_are_read_twice(monkeypatch, tmp_path):
    broken = LayoutReader(tmp_path)
    assert broken.state == "loading"
    for _ in range(2):  # a failure is not tried again on every invoice
        with pytest.raises(LayoutModelError):
            broken.load()
    assert broken.state == "failed"
    monkeypatch.setattr(reader_module, "_open", lambda *_: (Session(), Letters()))
    working = LayoutReader(tmp_path)
    working.load()
    assert working.state == "ready"


def test_a_vague_label_is_confirmed_by_the_second_reading():
    guessed = candidate("FAC-12", confidence=0.7).model_copy(update={"method": "label_guessed"})
    merged, report = combine("invoice", with_rules({NUMBER: guessed}), {NUMBER: model("FAC-12")})
    assert report.agreed == [NUMBER]
    assert merged.fields[NUMBER].method == "layout_model"


@pytest.mark.parametrize(("confidence", "status"), [(0.97, "ok"), (0.9, "uncertain")])
def test_the_model_alone_must_be_very_sure(confidence, status):
    merged, _ = combine("invoice", extraction(), {NUMBER: model("FAC-12", confidence)})
    kind = Classification(
        document_type="invoice", confidence=1.0, reason="title", title=None, labels=[]
    )
    result = build_result("doc-1", page("FAC-12"), kind, merged)
    assert result.document.invoice_number.status == status
