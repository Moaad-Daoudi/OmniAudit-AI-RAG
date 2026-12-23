# Document classification (step 5)

`classify` (`app/classification/classifier.py`) takes the output of the reading layer
(`read_document`, native text or OCR) and returns the document type with a confidence, a
short reason and its evidence (text, page and box of the title and of the labels found).

```python
from doc_service.app.classification.classifier import classify
from doc_service.app.extraction.document import read_document

result = classify(read_document(pdf_bytes))
result.document_type  # "invoice" | "purchase_order" | "goods_received_note" | "contract" | "unknown"
result.confidence  # 0.95, 0.85, 0.65, 0.60, or 0 for unknown
result.reason  # "Title 'FACTURE', confirmed by 3 label(s)."
result.title  # Cue(kind="title", text="FACTURE", page=1, bbox=...) or None
result.labels  # Cue list: "total ttc", "date de reception", ...
```

`document_type` and `confidence` become `document_type` and `type_confidence` of the
document JSON at step 8.

## Why not "find the word anywhere"

Business documents cite each other. On the samples, an invoice prints `Réf. commande` and
`selon contrat`, a goods received note prints `Réf. commande`, and rag_service's contracts
print `Invoices are payable`, `order number` and `échéance`. A word found somewhere in the text
proves nothing; the **title** names the type, and labels confirm it.

## Rules

Matching ignores case, accents and punctuation (`Bon de Réception` = `BON DE RECEPTION`).
The phrases are in `app/classification/rules.py`.

1. **Title.** A line of 8 words or fewer, in the top 40 % of page 1, containing a type phrase:

   | Type | Phrases (French and English) |
   |---|---|
   | `invoice` | facture, invoice, tax invoice |
   | `purchase_order` | bon de commande, commande fournisseur, ordre d'achat, purchase order |
   | `goods_received_note` | bon de réception, bon de livraison, procès-verbal de réception, goods received note, goods receipt (note), delivery note, receiving report |
   | `contract` | contrat, convention, accord-cadre, contract, agreement |

   If several lines qualify, the most prominent wins: the tallest line, then the highest. An
   invoice that prints `Bon de commande n° : BC-001` above its large `FACTURE` title is an
   invoice.

   A line of normal text size (under 1.3 times the median line height of the page) that reads
   as a label is never a title: it starts with `Réf.`, `Votre`, `Notre`, `N°`, `Date`,
   `Monnaie`, `Your`, `Number`, `Currency` ... (`LABEL_STARTS`), or has a value after a colon
   (`Monnaie de la facture : DH`, `Réf. bon de commande`). A large title with a colon
   (`FACTURE N° : F-2026-001`) is still a title.

   A one-word title that the OCR cut in two because its large letters are far apart (`FA CTURE`)
   is put back together first.

   **Title words.** When no line holds a title phrase, a **prominent** line (at least 1.3 times
   the median height) in the same zone may name its type by one word (`TITLE_WORDS`):

   | Type | Words |
   |---|---|
   | `invoice` | facture, facturation, invoice, bill, billing |
   | `purchase_order` | commande, achat, approvisionnement, order, purchase, procurement |
   | `goods_received_note` | réception, arrivage, livraison, receipt, receiving, received |

   (`PV DE RÉCEPTION`, `Supply Order`.) A phrase title always wins over a word title; the
   word is shown in the reason (`Title 'Supply Order' (word 'order')`). Every word comes from
   the titles of the development samples and sets 1 to 5, or from a title phrase (a test
   checks it).
2. **Excluded titles.** Credit notes (avoir, facture d'avoir, note de crédit, credit note),
   quotations (devis, quotation, quote) and pro forma invoices are outside the three-way
   matching: `unknown`, with the reason.
3. **Labels.** Typical labels anywhere in the document, each counted once (for example
   `total TTC`, `échéance` for invoices; `commande n°`, `livraison prévue` for orders;
   `date de réception`, `quantité reçue`, `réceptionné par` for receipts; `article 1`,
   `le présent contrat`, `résiliation` for contracts).

| Situation | Type | Confidence |
|---|---|---|
| Title confirmed by at least one label of its type | title type | 0.95 |
| Title, no label of its type, not contradicted | title type | 0.85 |
| Title found by a word, confirmed by at least one label of its type | title type | 0.85 |
| Title found by a word, no label of its type | title type | 0.75 (flagged for review) |
| Title, but another type is named as prominently (e.g. `Facture / Bon de livraison`) | title type | 0.60 |
| Title, but at least 3 more labels of another type than of the title type | title type | 0.60 |
| No title; one type has 2 labels or more and 2 more than any other | that type | 0.65 |
| Excluded title, no title and no clear majority, or no text at all | `unknown` | 0 |

The confidence values are provisional rule constants, not measured probabilities: they rank
the situations and must be calibrated on real documents (step 9). With the threshold used
for fields (0.80), 0.95 and 0.85 would be accepted and 0.65 and 0.60 sent to human review;
this is wired at steps 7 and 8, not yet.

## Measured result

```powershell
doc_service\.venv\Scripts\python.exe -m doc_service.tools.evaluate_classification
```

| Set | Documents | Correct | Note |
|---|---|---|---|
| doc_service samples | 6 (4 native, 2 scans) | 6 / 6, all at 0.95 | seen while writing the rules: not an independent test |
| rag_service contracts | 5 (FR, EN, noisy OCR text, prompt injection, no answer) | 5 / 5, all at 0.95 | written by Engineer 2, read only; text without font sizes, so titles were not taller |

Every rule is also checked by the tests on built cases (`tests/test_classification.py`):
referenced documents, excluded titles, combined titles, contradicting labels, no title, no
text, title outside the top zone or on page 2, title words, label lines that are not titles.
Disabling the title zone, the prominence order, the rival check, the contradiction check, the
title words, the label filter or the prominence needed by a word title each makes at least one
test fail.

## Limits

- 11 synthetic documents in total, no real supplier document yet: the accuracy on real
  documents is unknown.
- French and English only. Arabic titles (`فاتورة`, ...) are not recognised, and the OCR model
  does not read Arabic.
- A document whose only title is a logo or image, or whose title is below the top 40 % of the
  first page, is decided by its labels only (0.65) or `unknown`.
- A combined "Facture / Bon de livraison" is flagged as ambiguous (0.60) and classified as
  an invoice; splitting it into two documents is not done.
- A multi-document PDF (an invoice followed by its delivery note) is classified from its first
  page only.
