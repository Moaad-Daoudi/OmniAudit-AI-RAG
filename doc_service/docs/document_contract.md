# Document JSON contract — version 0.1 (proposal)

What `doc_service` returns for each PDF (`POST /documents/extract`, see [api.md](api.md)).
Engineer 3 consumes it for reconciliation; it is a
**proposal to confirm in the joint schema meeting**. The three clean examples below are the
service's own output on the sample PDFs (a test fails if they differ); code against them.

| File | Content |
|---|---|
| [`examples/invoice.json`](examples/invoice.json) | Output for `data/samples/invoice_001.pdf`, every field read cleanly |
| [`examples/purchase_order.json`](examples/purchase_order.json) | Output for `purchase_order_001.pdf` |
| [`examples/goods_received_note.json`](examples/goods_received_note.json) | Output for `goods_received_note_001.pdf` |
| [`examples/invoice_scanned_with_issues.json`](examples/invoice_scanned_with_issues.json) | Illustrative OCR output for `invoice_001_scan.pdf` with typical failures: `uncertain`, `missing` and `invalid` fields and their issues (written by hand; a test checks the rules produce exactly these statuses and issues) |
| [`document_schema.json`](document_schema.json) | Generated JSON Schema (source of truth: `app/schemas/`) |

The three clean documents form one **nominal matching case** (same order `PO-2026-0042`,
same supplier, lines, prices and quantities; totals are arithmetically exact). Seeded
mismatches belong to the audit test cases. The values, printed texts and pages of the
examples match the sample PDFs exactly, the boxes within 0.5 pt (checked by the tests; see
[samples.md](samples.md)).

## Top level: `ExtractionResult`

| Key | Type | Meaning |
|---|---|---|
| `schema_version` | `"0.1"` | Contract version; any breaking change bumps it |
| `document_id` | string `^[A-Za-z0-9_-]{1,64}$` | Same format as `contract_id` in `rag_service` |
| `document_type` | `invoice` \| `purchase_order` \| `goods_received_note` \| `contract` \| `unknown` | Detected type |
| `type_confidence` | number 0–1 | Confidence of the detected type |
| `pages` | list of `{number, width, height, text_source}` | Pages 1..n, size in PDF points, `native_text` or `ocr` |
| `document` | object or `null` | Extracted fields; `null` for `contract` and `unknown` |
| `issues` | list of `{code, severity, message, field_path}` | Problems kept visible for the reviewer |

`document.document_type` always equals `document_type` (it selects the model:
`Invoice`, `PurchaseOrder` or `GoodsReceivedNote`).

## Every extracted value: `ExtractedField`

```json
{
  "value": "6190.00",
  "raw_text": "6 190,00",
  "confidence": 1.0,
  "status": "ok",
  "evidence": {"document_id": "DOC-INV-0001", "page": 1, "bbox": [519.97, 352.33, 555.0, 364.69], "source": "native_text"}
}
```

`raw_text` is the value exactly as printed, **without its label** (`6 190,00`, not `Total HT 6 190,00`).

| `status` | `value` | `raw_text` | `evidence` | `confidence` | What to do |
|---|---|---|---|---|---|
| `ok` | present | text read | **required** | ≥ 0.80 | Use it |
| `uncertain` | present | text read, or null if inferred | optional | any | Use with care; flag for human review |
| `missing` | `null` | `null` | `null` | 0 | Not found; **never treat as zero** |
| `invalid` | `null` | text that failed | required | any | Found but unreadable; needs review |

These rules are enforced by the models: a payload that breaks them is rejected. How the
service decides each status, and which fields are required, is in [validation.md](validation.md).

## Issues

Every non-`ok` field has at least one issue with its `field_path`. `severity` is `error` for a
value that could not be read, `warning` for something to review, `info` for what is only worth
knowing (an optional field absent).

| Code | Severity | Meaning |
|---|---|---|
| `missing_field` | `warning` (required field) / `info` | Field not found |
| `unparsable_amount`, `unparsable_date`, `unknown_currency` | `error` | Printed text found but not readable as its type (`invalid`) |
| `ocr_correction` | `warning` | OCR letters read as digits (`1O` → `10`) |
| `ambiguous_value` | `warning` | Two readings possible (`1,250`, `12/25/2026`, `$`); the documented one is kept |
| `low_confidence` | `warning` | Confidence below 0.80, or below 0.95 when only the trained layout model read the value ([layout_model.md](layout_model.md)) |
| `model_proposed_value` | `warning` | Value proposed by the local model (optional fallback, [assist.md](assist.md)), printed and labelled on the page but under a label the rules do not know; always `uncertain` |
| `readings_disagree` | `warning` | The rules and the trained layout model read two different values (optional, [layout_model.md](layout_model.md)); the model's one is kept and the message gives both; always `uncertain` |
| `column_guessed` | `warning` | Table cell under a column title the rules do not know, whose column was named by an assumed position (e.g. received quantity right of the ordered one, [fields.md](fields.md)); always `uncertain` |
| `label_guessed` | `warning` | Header value printed under a label the rules do not know, its field named from the words of that label and the kind of the value (e.g. `Établie le : 12/11/2026` as the invoice date, [fields.md](fields.md)); always `uncertain` |
| `line_total_mismatch`, `subtotal_mismatch`, `tax_mismatch`, `total_mismatch` | `warning` | Printed amounts do not add up; values are kept as printed, the fields involved are `uncertain` |
| `date_order` | `warning` | Due date before invoice date, or delivery before order |
| `unknown_document_type`, `low_type_confidence` | `warning` | Type not recognised, or recognised with confidence below 0.80 |
| `no_lines` | `warning` | No line item found |
| `extraction_note` | `info` | Why a field was left out (e.g. several VAT amounts without a total) |

New codes may be added; a consumer should treat an unknown code by its `severity`.

## Conventions

| Topic | Rule |
|---|---|
| Amounts, quantities, rates | Exact decimals sent as **strings** (`"1440.00"`); read them with `Decimal`, never `float` |
| Tax rate | Percent: `"20.00"` means 20 % |
| Dates | ISO 8601 (`"2026-11-20"`); `raw_text` keeps the printed form (`20/11/2026`) |
| Company names | On a scan, a final `El` or `SCl` is the legal form `EI` or `SCI`, whose capital I the OCR misreads; `raw_text` keeps what was read |
| Currency | ISO 4217 (`"MAD"`, `"EUR"`) |
| Pages | 1-based, same as PDF.js and `rag_service` |
| `bbox` | `[x0, y0, x1, y1]` in PDF points (1/72 inch), origin at the **top-left** of the page; `null` when unknown |
| `field_path` | Dotted path from the top level; list indexes are 0-based: `document.lines[1].quantity` is the line with `line_number` 2 |
| Totals | As printed on the document; `doc_service` never recomputes them into the values (checks are reported as issues) |
| Unknown keys | Rejected at every level |
| Errors | Same body as `rag_service`: `{"error_code", "message", "detail"}` |

## Points for the schema meeting

Decided on 4 December 2026 for `doc_service`, to be confirmed by the team:

- **`document_id`**: the caller's id, or `doc-` + the file's SHA-256 prefix by default
  ([decisions/integration_points.md](decisions/integration_points.md)). Linking a document to
  its case (dossier) is the backend's: the case is not printed on the document.
- **`bbox`**: one coordinate system only, PDF points with the origin at the top-left (as
  PyMuPDF gives them). The review screen converts for PDF.js (origin bottom-left) with the
  page height `H` from `pages`:
  `viewport.convertToViewportRectangle([x0, H - y1, x1, H - y0])`, for a page without
  rotation or offset crop box (to be checked on real documents). Two systems in one JSON would
  invite mixing them.
- **Purchase orders and receipts imported as CSV/JSON** (cahier §2.4): they need no reading, so
  they do not go through `doc_service`; the audit service reads them directly. If Engineer 3
  wants them in this same JSON, the change is an evidence `source` `structured_import` with
  `page` and `bbox` null: made when asked, as a new contract version, not before.

Still open, for Engineer 3:

1. Fields the audit needs that are not here yet (discounts, shipping costs, payment terms,
   delivery address).
