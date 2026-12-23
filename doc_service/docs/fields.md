# Field extraction (step 6)

The values, statuses and checks built from this output (step 7) are in
[validation.md](validation.md).

`extract_fields` (`app/fields/extract.py`) takes the reading layer's output (native text or
OCR) and the document type (step 5), and returns, for every field it finds, the **printed
text**, its page and box, the text source, a confidence and the method used.

```python
from doc_service.app.classification.classifier import classify
from doc_service.app.extraction.document import read_document
from doc_service.app.fields.extract import extract_fields

content = read_document(pdf_bytes)
result = extract_fields(content, classify(content))
result.fields["document.totals.total_incl_tax"]
# FieldCandidate(raw_text="7 428,00", page=1, bbox=(519.97, 382.37, 555.0, 394.76),
#                source="native_text", confidence=1.0, method="totals")
result.line_count  # 3
result.notes  # why something was left out, e.g. several VAT amounts without a total
```

Paths follow the contract (`document.lines[1].quantity`) and are derived from the Pydantic
models, so the extractor and the contract cannot drift apart. Step 7
([validation.md](validation.md)) turns the printed text into typed values (`Decimal`, dates,
ISO currency), sets the statuses and checks consistency.

**Nothing is computed or guessed.** A field without a printed value is absent from `fields`
(it becomes `missing` at step 7, never zero); totals are never recomputed from the lines; two
VAT amounts are never added up to make a VAT total.

## How fields are found

The reading layer's lines are first regrouped into **visual rows** (same vertical position,
read left to right). OCR does not return lines in reading order, and on a skewed scan a value
sits a few points above or below its label; rows are rebuilt from geometry for both.

| Part | Rule | Method |
|---|---|---|
| Numbers, dates, PO reference, currency | Label at the start of a segment (e.g. `Facture N°`, `Date d'échéance`, `Votre commande`, `Devise`); the value follows on the same segment (`Facture n° : FAC/1`), else is the next segment to its right, else the aligned segment just below | `label_inline`, `label_right`, `label_below` |
| Invoice number near its title | The line below a large `FACTURE N°` loses the label it repeats (`Réf. FAC002558`, `N° de facture F04605`); a date there is not the number. Failing that, the only `N° F-12` or `Réf. F-12` standing alone above the lines, always `uncertain` | `label_below`, `label_guessed` |
| Same, under a label the dictionaries do not know | Only for a field still missing: named by the kind of the value and the words of its label (see *Header labels the dictionaries do not know*); always `uncertain` | `label_guessed` |
| Buyer | Heading `Client`, `Facturé à`, `Acheteur`, `Bill to`, `Commandé par`, ... (or `Client : Name`); name below, then address lines and tax id while the block stays aligned | `party_block` |
| Supplier | Heading `Fournisseur`, `Vendeur`, `Prestataire`, `Supplier`, ... if present; otherwise the letterhead: first text in the top 30 % of page 1, above the document header (the first header-field label), that is not the title, a label, text ending like a label or followed by a value (`Facture No  FCT-1`), or a label and its value in one segment (`Invoice ID: 0042`). On a purchase order with a supplier heading and no buyer heading, the letterhead is the **buyer** (the company that issues the order). On an order or a receipt without a supplier heading, the letterhead is kept as the supplier only if no tax id line is left unclaimed on page 1 (otherwise another company block, under a heading the rules do not know, may be the supplier: the field is left missing, with a note) | `party_block`, `letterhead` |
| Line items | Header row naming at least 3 columns (`Réf.`, `Désignation`, `Qté`, `Unité`, `P.U. HT`, `TVA`, `Total HT`, `Qté reçue`, `Qté commandée`, ...), or, failing that, a header row of unknown titles recognised by the lines below it (see *Columns with unknown titles*); each cell goes to the column it overlaps most (else the nearest one within 30 pt); a row is an item if it has a quantity or a line total; a description-only row right under an item continues its description; on the next page the table goes on after a repeated header, or without one if it was not closed by its totals | `table`, `table_content`, `table_guessed` |
| Totals | Totals label (`Total HT`, `TVA`, `Total TTC`, `Net à payer`, `Subtotal`, ...) below the table; the value is the rightmost amount on its row | `totals` |

Labels are matched on normalised text (case, accents and punctuation ignored), longest label
first (`Date d'échéance` is a due date, not a `Date`), per document type (`Commande N°` is the
PO number on an order and the PO reference on an invoice). The dictionaries are in
`app/fields/labels.py` (French and English).

Rules that keep wrong values out:

- a value must fit its kind: ids and dates contain a digit, a currency is one short code;
- `#` reads as "number" (`PO #` is `PO N°`);
- a longer label wins over a heading that is its start: `Customer PO :` is a PO reference, not
  the `Customer` heading;
- without `:`, a value after its label in the same segment must start like a value, otherwise
  the label continues (`Date de livraison 12/11/2026` is not an invoice date);
- a label may have lost its spaces in OCR (`BonN°` for `Bon N°`) or be glued to its value
  (`ICE:001234567000089`), but must end on a word boundary (`Bonne` is not `Bon N°`); a glued
  value's box is cut in proportion to the characters, so its confidence is lowered by 10 %;
- the table is closed by a totals label or by a row that is neither an item nor a wrapped
  description; a page number (`Page 1/2`) or a vertical gap of more than 3 line heights ends
  it on this page but leaves it open for the next page, where it goes on from the first row
  with a digit in a quantity or line-total column; a page that starts with totals does not
  continue it;
- every header label becomes a column, known or not: a cell under an unknown column (`Cdt`,
  `Lot`) is left out instead of being merged into its neighbours; the ordered quantity of a
  goods received note is read as a column so that it is never taken for the received one,
  and is not reported (it is not in the contract);
- header labels that OCR read as one segment (`Qté. U. Prix U.`) are split into the fewest
  known labels; a known label of several words (`Prix unitaire HT`) is never split;
- a segment that spans two columns is split where its words change column, if the gap
  between them is wider than 0.6 line height (0.3 after a number: `2,5 rouleau`), so a
  wrapped description stays whole;
- a tax id stops before another identifier printed after it on its line, at a separator with
  a space before it or glued to a label (`001234567000089 - RC : 48213`,
  `...089-RC:48213`); the box is then cut by characters (confidence × 0.9); a dash inside the
  id (`MA-001234567`) is kept;
- a tax label that goes on with other words before its colon (`ICE ent. : 001234567000089`)
  gives the value after the colon, or the value on its right when the colon ends the segment
  (`ICE soc. :`), never `ent. : 001…`;
- in a priced table with a quantity column, a row without a quantity is a line only if it has
  at least two amounts (unit price, VAT rate, line total): a label with a single amount below
  the lines (`Base HT  26 608,40`) is a totals row, even when its label is not known, and
  closes the table; a line whose quantity OCR did not read keeps its other cells;
- a first column numbering the lines (`N°`, `#`, `Ligne`, `Line`) is recognised and left out;
- column labels are compared without spaces and dots, `#` read as `N°` (`U.M.` is `UM`);
- a party block skips contact lines (`Tél`, `Fax`, `GSM`, `Email`, `Web`) without stopping, so
  the tax id printed below them is still found; it stops at another label and takes at most 3
  address lines, joined with spaces;
- several VAT amounts without a single explicit VAT total (`Total TVA`) leave `total_tax`
  empty, with a note; repeated subtotals keep the last one, with a note.

## Columns with unknown titles

A column whose title the dictionaries do not know (`Nature`, `Cpt`, `Somme`) is
named from what its cells contain, over the item rows below the header
(`app/fields/columns.py`):

| Rule | Name | Method |
|---|---|---|
| Three numeric columns where quantity × unit price = line total, to the cent, on at least two thirds of the rows where all three are read; when every quantity is 1, the rightmost is the total; the unit price is the column printed with two decimals on more rows | quantity, unit price, line total | `table_content` |
| Same, when quantity and unit price print the same decimals: the quantity is taken as the left one | quantity, unit price | `table_guessed` |
| First column of whole numbers that follow each other (1, 2, 3 ...) | line number (left out) | |
| Numeric column printed with `%` on every row | VAT rate | `table_content` |
| Numeric column of values from 0 to 100, right of the unit price, without `%` | VAT rate | `table_guessed` |
| Goods received note: the only numeric column left, or the one beside a titled ordered quantity, if no other unnamed column has cells starting with a number (`1,5 bidon`, OCR) | received quantity | `table_content` |
| Goods received note: two numeric columns without titles | ordered (left), received (right) | `table_guessed` |
| Text column with the longest cells (6 characters or more on average) | description | `table_content` |
| Column of single tokens with a digit (`ECR-M8-100`) | reference | `table_content` |
| Column of single short words (`pièce`, `lot`) | unit | `table_content` |
| Description cells of two item rows or more that all start with 1, 2, 3 ... (OCR read the line-number column and the description as one line, `1 Toner noir`), without a line-number column | the number is left out of the description of item rows (a continuation line keeps it) | |

A column that no rule names keeps no name and its cells are left out, as before. A
`table_guessed` value is always `uncertain`, with the issue `column_guessed`
([validation.md](validation.md)): the content could not confirm the assumed position.

The rows used for naming are the rows below the header with two cells or more, at least two
of them with digits (one on a goods received note), until a totals label, a page number or a
gap: a totals row with an unknown label (`Base imposable  8 153,00`) is not one of them.

A header row where fewer than 3 titles are known is still a table header if it has at least 3
cells without digits and its columns, named this way, give a complete line: description,
quantity, unit price and line total that multiply (invoice, purchase order), or description
and received quantity with at least one known title (goods received note, where no product
confirms the columns). Its titles may be totals labels (`Total HT`, `Montant HT`) but have no
digits. Header-field rows (`N° facture  Date  Échéance`) and party headings are not tables:
their values do not multiply.

A title split into known labels (OCR: `Qté reçue Unité`) is kept whole when its parts never
have a cell on the same row below: `Article code` over a column of codes is one column, not a
description and a reference (a code falls under one part or the other depending on its width),
while two titles read as one segment have a cell each on the item rows.

## Header labels the dictionaries do not know

A header field that the dictionaries did not find may still be printed under a label they do
not know (`Facturé le`, `N° de pièce`, `Selon commande`). After every other rule, the
**header zone** (page 1, above the line table's header row; all of page 1 if no table header
was found there) is searched for free label-value pairs (`extract.py`, `guessed_header`; the
words in `labels.py`, `GUESSED_FIELDS`):

- a label without digits and its value: after its `:` in the same segment, else the segment on
  its right, else, in a row made only of labels, the one segment aligned below it, unless
  another value is aligned below that one (a column of values is a table, not a header);
- the value must be a **date**, a **number** (a digit, at most 3 words, not an amount with
  decimals) or a **currency code** (`MAD`, `EUR`, `DH` ...);
- the field is chosen by the kind of the value and the first **topic** that a word of the label
  shows, in this order:

  | Topic | Words (normalised) |
  |---|---|
  | receipt | `reception`, `receptionne`, `receipt`, `receiving`, `received`, `recu`, `entree`, `arrivage`, `arrival`, `intake` |
  | delivery | `livraison`, `livrer`, `livre`, `livrable`, `disposition`, `delivery`, `delivered`, `expected`, `required` |
  | due | `echeance`, `exigible`, `butoir`, `limite`, `paiement`, `payer`, `payable`, `reglement`, `solder`, `due`, `pay`, `payment`, `settle`, `settlement` |
  | order | `commande`, `bc`, `ordre`, `achat`, `passation`, `order`, `po`, `purchase` |
  | theirs | `votre`, `vos`, `your` |

  | Type | Date | Number |
  |---|---|---|
  | invoice | no topic: invoice date; due: due date | no topic: invoice number; order or theirs: PO reference |
  | purchase order | no topic or order: order date; delivery: expected delivery date | no topic or order: PO number |
  | goods received note | no topic, receipt or delivery: receipt date | no topic or receipt: GRN number; order or theirs: PO reference |

  A currency code is the currency only under a label with `devise`, `monnaie` or `currency`, or
  beside the totals when they all carry the same one (`1 200,00 €`; `$` names no currency). A
  topic the type does not have names nothing: `Date de livraison` on an invoice, `Bon de
  livraison N°` on a goods received note (the supplier's delivery note is not the receipt's
  number);
- a label with a word of a tax id, a registry, a contact, a page or a total (`ICE`, `RC`,
  `Tél`, `Page`, `Total`, `TVA` ...) names nothing;
- a field is filled only if **exactly one** pair names it; two or more leave it missing, with
  a note (`Code client : C-12` beside an unknown invoice-number label never becomes the
  number).

Such a value keeps its printed text and box but is always `uncertain`, with the issue
`label_guessed` ([validation.md](validation.md)): the rules found the value, not proof of what
its label means. Every word of these lists comes from labels of the development samples and
sets 1 to 5, or from the dictionaries (a test checks it); none comes from the frozen set 6.

## Confidence

`confidence` = reading confidence (lowest word score; 1.0 for native text) × method factor:
1.0 for labels on the same row, table cells (whatever names the column) and totals; 0.95 for a party block; 0.9 for a value
below its label; 0.85 for the letterhead; 0.8 for a value under an unknown label
(`label_guessed`, always `uncertain` anyway); × 0.9 again for a value glued to its label. These are
provisional constants that rank the methods, not measured probabilities; at step 7 a field below
0.80 is `uncertain` ([validation.md](validation.md)).

## Measured result

`app/evaluation/field_accuracy.py` judges every field of the contract model:

| Outcome | Meaning |
|---|---|
| `correct` | printed text exact and box within tolerance, or absent and not found |
| `wrong_text` | something found, but not the printed text |
| `wrong_box` | printed text exact, box elsewhere |
| `missed` | printed but not found |
| `invented` | not printed but found (including lines beyond the real ones): the worst error |

```powershell
doc_service\.venv\Scripts\python.exe -m doc_service.tools.evaluate_fields
```

| Sample | Fields | Correct | Errors |
|---|---|---|---|
| `DOC-INV-0001` | 35 | 35 | |
| `DOC-INV-0002` (2 pages, 26 lines, buyer tax id absent) | 196 | 196 | |
| `DOC-PO-0001` | 34 | 34 | |
| `DOC-GRN-0001` | 18 | 18 | |
| `DOC-INV-0001-SCAN` (OCR) | 35 | 35 | |
| `DOC-GRN-0001-SCAN` (OCR) | 18 | 18 | |
| **Native** | **283** | **283** | 0 invented |
| **OCR** | **53** | **53** | 0 invented |

The two `20 %` boxes that were 3.5 pt short before are now placed correctly: OCR now returns
one box per word, and a VAT-rate cell is cut from its neighbours at the column boundary.

The three `ICE:...` values that OCR glued to their label (step 4) are recovered here.

**These samples are a development set, not a test set.** They were generated by this project,
they share two layouts, and the rules were written and corrected while looking at them; the
result shows that the rules work on these layouts, not how they generalise. Two bugs were found
this way and fixed with general rules: a `Page 1/2` footer read as a table line (now: page
numbers and large gaps end the table) and `BonN°` not matched on a scan (now: labels may lose
their spaces). An independent annotated set (other layouts, real documents if available) is
needed to measure the specification's target (≥ 95 % of mandatory fields). On the first test
set of step 9 the rules first reached 72.2 %. They were then improved on that set, which is
therefore development data too. On the second set, frozen before the improvement and run
once, they reached **66.8 %, with 20 silent errors and 12 invented values**: labels the
dictionaries did not know were the main cause. They were improved again on set 2 (now
development data too); on the third set, frozen before that and run once, they reach
**46.2 %, with 21 silent errors and 9 invented values** (see [evaluation.md](evaluation.md)).
Sets 4 to 6 followed the same protocol; the latest, set 6, frozen before the header-label
fallback above, reaches **84.2 %** with it (70.9 % without), 6 silent errors and no invented
value; its 32 `label_guessed` values are all correct.

The rules are also checked on built cases (`tests/test_fields.py`): label variants, glued and
spaceless labels, longer labels mistaken for values, values of the wrong kind, parties with and
without headings, address stops, table ends (totals, page number, gap), wrapped descriptions,
tables over two pages (with and without a repeated header), goods received notes, ordered
and received quantities, unknown columns, merged header labels, cells read as one segment,
contact lines, purchase-order letterheads, `#`, identifiers after the tax id, totals rows
with unknown labels, line-number columns, labels at the top that are not a letterhead, VAT
never added up, absent totals. Disabling any of these rules makes at least one test fail
(checked by removing each of the 21 rules added at step 9, one at a time).

## Limits

- Tables need a header row on the page where they start, naming 3 known columns or
  recognised by lines that multiply (by a description and a quantity plus one known title on a
  goods received note); a table without a header row is not read (note
  `document.lines: No table header row found.`). Columns named by content rely on the
  arithmetic of the lines: a table whose printed amounts do not multiply (discounts on the
  line, totals including tax) keeps those columns unnamed.
- Cells are assigned by horizontal overlap with the header; strongly misaligned columns or
  merged cells can go to the wrong column. A digit that OCR does not read leaves its cell
  empty: the field is reported missing, not guessed.
- The letterhead rule assumes the issuing company is printed first at the top of page 1; a
  logo without text defeats it. On an order or a receipt without headings, whether the
  letterhead is the buyer or the supplier cannot be told from the layout: it is taken as the
  supplier (as in the development samples) unless another company block is on the page.
- A multi-line address is joined with spaces; a block without alignment is not followed.
- French and English labels only. A label spelled differently is not found by the
  dictionaries; the field is then named from the words of its label if it is in the header
  zone and alone for its field (`label_guessed`, always `uncertain`), and missed otherwise
  (never invented). Labels whose words the lists do not know (`Établie le`) fall back on the kind
  of the value: a single unknown date in the header of an invoice is taken as its date.
  Header text the synthetic sets never print (customer codes, registry numbers other than
  `RC`, references of other documents) can make a field ambiguous (then missed) or, alone,
  be taken for a field it is not: always flagged, never silently. The labels added at step 9 come from test sets 1 and 2 (after their
  single run) and the development samples, never from test set 3 (a test checks it). The
  header fields the rules miss can be proposed by a local model (Ollama), off by default and
  always reported `uncertain` ([assist.md](assist.md)).
- `raw_text` is the printed text; the values (`7 428,00` → `7428.00`, `5 décembre 2026` →
  `2026-12-05`) are parsed at step 7 ([validation.md](validation.md)).
