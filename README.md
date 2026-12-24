# CiteSee v1.0

A command-line tool that reads a PDF, extracts its references section, verifies DOIs against Crossref, and writes a structured CSV report plus a terminal summary.

## Status

Sprint 1 core pipeline implemented:
- CLI input validation (US-1.1)
- PDF text extraction and references heading detection (US-1.2)
- Citation splitting (US-1.3)
- DOI extraction, normalization, deduplication (US-2.1–2.3)
- Crossref lookup with timeout + single retry (US-3.1–3.3)
- Title/year signal classification (US-4.1–4.5)
- Two-block CSV report with formula-injection escaping (US-5.1–5.5)
- Terminal summary and fatal-error CSV path (US-6.1–6.3)

## Requirements

- Python 3.10+
- `pdfminer.six`
- `requests`

## Setup

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt