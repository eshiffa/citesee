# Spec Question Tracker — CiteSee v1.0

Tracks ambiguities from the technical specification and how each was resolved during Sprint 0 / Sprint 1.

## Questions from the original breakdown (Q1–Q15)

| # | Question | Status | Owner | Resolution / default in use | Where |
|---|---|---|---|---|---|
| Q1 | Exact legal DOI character set for the suffix | ✅ Resolved | dev | Regex `10\.\d{4,9}/[-._;()/:A-Za-z0-9]+` (case-insensitive). Suffix chars: letters, digits, `. - _ ; ( ) / :` | `extract_doi()` in `src/citesee/main.py` |
| Q2 | Exact trailing punctuation set to strip from DOIs | ✅ Resolved (default) | dev | Strip `.,;:)]}"'` after the regex match. The spec's PDF list was corrupted; default tested against real DOIs | `extract_doi()` |
| Q3 | Approved `mailto` contact address for Crossref polite pool | ✅ Resolved | product / dev | `eshiffa@gatech.edu` | `MAILTO` constant in `main.py` |
| Q4 | Pause between requests + request timeout | ✅ Resolved (default) | dev | 0.1 s pause between requests; 10 s request timeout; 2 s wait before the single retry | `PAUSE_BETWEEN_REQUESTS`, `REQUEST_TIMEOUT`, `RETRY_WAIT` in `main.py` |
| Q5 | Status when both title and year signals are skipped | ✅ Resolved (default) | dev | `Verified` — literal reading of US-4.4 decision table ("all non-skipped signals pass") | `classify()` |
| Q6 | Which similarity algorithm / library, and ratio rounding | ✅ Resolved | dev | `difflib.SequenceMatcher` with a sliding-window `partial_ratio` (title compared against any title-sized window of the citation); threshold 0.70; ratio formatted to 2 decimals in the note | `partial_ratio()`, `evaluate_title_signal()` |
| Q7 | Year extraction filtering (page ranges, DOI digits) | ✅ Resolved (default) | dev | Strip DOI substrings first, then only years matching `(18\|19\|20\|21)\d{2}`. Page-range years can still false-positive (literal reading of US-4.3) | `evaluate_year_signal()` |
| Q8 | Which references heading variants to recognise | ✅ Resolved | dev | Line-only match (case-insensitive): `References`, `Bibliography`; last occurrence in document used | Sprint 0 findings §3; `heading_pattern` in `main.py` |
| Q9 | Citation splitting heuristic | ✅ Resolved | dev | Split at newline before: `[N]`, `N.`, `N)`, `(N)` (numbered), OR `CapitalisedWord,` / `CapitalisedWord.` (author-year) | Sprint 0 findings §4; `split_pattern` in `main.py` |
| Q10 | Is a CSV header row written for Block 1? | ✅ Resolved | dev | Yes — header at top: `citation,doi,status,note,duplicate_count,api_title,api_year`. Block 2 has no header (per spec) | `write_csv_report()` |
| Q11 | Missing Crossref fields on HTTP 200 (no title / no year) | ✅ Resolved (default) | dev | Missing title → title signal skipped; missing year → year signal skipped; if no signals fire → `Verified` | `evaluate_title_signal()`, `evaluate_year_signal()` |
| Q12 | Unexpected exception during classification | ✅ Resolved | dev | Recorded as `Error` with note `Unexpected error: <msg>`; run continues (US-6.2) | per-DOI `try/except` in `main()` |
| Q13 | Invalid CLI args → exit non-zero or fatal CSV? | 🟡 Open (default in use) | product | `argparse` prints usage and exits 2; no CSV written. Fatal CSV is reserved for Stage 1 ("no references section") | `argparse` in `main()` |
| Q14 | Separator row written raw or via CSV writer? | ✅ Resolved | dev | Written via CSV writer as 7 empty cells → produces the literal `,,,,,,` line | `write_csv_report()` |
| Q15 | Fatal-run CSV path / overwrite policy | ✅ Resolved (default) | dev | Written to `<pdf_stem>_report.csv` next to the input PDF; overwrites on rerun | `fatal_exit()`, `write_fatal_csv()` |

## New questions discovered during Sprint 1

| # | Question | Status | Owner | Default in use | Why it matters |
|---|---|---|---|---|---|
| Q16 | Reference styles with no article titles (e.g. astronomy AASTeX: Author, Year, Journal, Vol, Page, DOI) — should the title signal be skipped when the citation contains no title? | 🟡 Open | product / spec author | Title signal is **not** skipped → it fires → `Flagged`. Spec-compliant per US-4.2 but yields `Verified: 0` on all no-title papers | Would let no-title citations be verified on year alone |
| Q17 | Fatal CSV `error_extraction` row alignment: spec text shows 4 fields (`#SUMMARY, error_extraction, 1,`) but the US-5.2 column table says `status` is empty and the value belongs in `note` | 🟡 Open (default in use) | spec author | 7-field form consistent with the table: `#SUMMARY,error_extraction,,1,,,` | Downstream parser contract |

## Observed results during Sprint 1 testing

| Sample | Citations | Unique DOIs | Unsupported | Verified | Flagged | Not Found | Errors | Notes |
|---|---|---|---|---|---|---|---|---|
| `test1.pdf` (astronomy) | 44 | 34 | 10 | 0 | 32 | 2 | 0 | No titles in references → title signal fires (Q16) |
| `test2.pdf` (medicine) | 14 | 5 | 8 | 3 | 2 | 0 | 0 | Titles present → classification behaves as expected |
| `test3.pdf` (astronomy) | 70 | 52 | 18 | 0 | 51 | 1 | 0 | No titles in references → title signal fires (Q16) |
| `norefs.pdf` (no references section) | — | — | — | — | — | — | — | Fatal path: summary-only CSV with 7 zeros + `error_extraction = 1`; exit 1 |

## Epic 7 — Scope verification (US-7.1 – US-7.5)

Verified against `src/citesee/main.py`:

- [x] **US-7.1 Crossref only, DOI-based lookup only** — the only URL in the code is `https://api.crossref.org/works/{doi}?mailto=...`. No title-based lookup, no other metadata source.
- [x] **US-7.2 CLI only** — only stdlib + `pdfminer.six` + `requests` imported; no GUI or web framework.
- [x] **US-7.3 No LLM claim verification** — no LLM library or API call; verdicts come only from Crossref metadata comparison (title + year signals).
- [x] **US-7.4 No full-text extraction / paywall bypass** — the tool reads only the PDF the user supplies and queries Crossref metadata; it never downloads papers or bypasses paywalls.
- [x] **US-7.5 No manuscript date / embedded link extraction** — the only date extraction is the ±1-year check against Crossref's publication year (US-4.3); no link extraction.
