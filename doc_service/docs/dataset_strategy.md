# Dataset Strategy — Development vs. Testing

This project separates **development** data from **testing** data to prevent overfitting extraction rules to the final test invoices.

## 1. Development Dataset — External FATURA (`10,000` invoices)

- **Local Path:** set with `DOC_SERVICE_FATURA_ROOT`, outside the repository
- **Splits:**
  - `strat1_train.csv` — 7,500 invoices across 50 templates
  - `strat1_dev.csv` — 1,250 invoices across 50 templates
  - `strat1_test.csv` — 1,250 invoices across 50 templates
- **Purpose:** Used during active development of OCR preprocessing, header/total extraction rules, and error analysis via `doc_service/tools/fatura_dev.py` and `doc_service/scripts/run-fatura-dev.ps1`.
- **Git Policy:** FATURA images and exported `doc_service/data/fatura_dev/` PDFs are ignored in `.gitignore` and never committed.

## 2. Testing & Evaluation Dataset — `doc_service/data/` (`237` PDFs)

- **Path:** `doc_service/data/` (`demo/`, `samples/`, `eval/` through `eval6/`)
- **Contents:** 109 synthetic Moroccan/FR/EN invoices + 62 Purchase Orders (POs) + 66 Goods Received Notes (GRNs), each paired with a `.truth.json` ground-truth file.
- **Purpose:** Reserved as the final testing & regression benchmark for `doc_service` (`evaluate_eval_set.py`, `evaluate_fields.py`, `evaluate_values.py`, `evaluate_pii.py`) and end-to-end 3-way matching tests with `rag_service` and `reconciliation_service`.

## Quick Commands

```powershell
# Inspect FATURA development dataset splits
powershell -ExecutionPolicy Bypass -File doc_service\scripts\run-fatura-dev.ps1 -Action info

# Export 20 FATURA dev invoices as PDFs + truth JSONs (git-ignored in doc_service/data/fatura_dev/)
powershell -ExecutionPolicy Bypass -File doc_service\scripts\run-fatura-dev.ps1 -Action export-pdfs -Split dev -Limit 20

# Run doc_service extraction pipeline on 25 FATURA dev invoices (requires doc_service dependencies)
powershell -ExecutionPolicy Bypass -File doc_service\scripts\run-fatura-dev.ps1 -Action run -Split dev -Limit 25
```
