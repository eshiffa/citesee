# ADR-0001: PDF text-extraction library

- **Status:** Accepted
- **Date:** 2026-12-02
- **Deciders:** Ekram Shiffa
- **Context:** US-1.2 needs to read PDF text. The spec doesn't name a library.
- **Options considered:** pymupdf, pdfplumber, pdfminer.six
- **Decision:** pdfminer.six
- **Rationale:** Manual visual inspection of 3 test PDFs showed pdfminer.six had the cleanest output, especially in the references section.
- **Consequences:** MIT License (permissive, good for distribution).
- **Evidence:** `docs/SPRINT0_FINDINGS.md §2`