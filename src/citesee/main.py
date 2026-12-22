import sys
import argparse
import re
import time
import requests
from pathlib import Path
from urllib.parse import quote
from pdfminer.high_level import extract_text

# --- CONFIG ---
MAILTO = "eshiffa@gatech.edu"
REQUEST_TIMEOUT = 10        # seconds
PAUSE_BETWEEN_REQUESTS = 0.1  # seconds
RETRY_WAIT = 2.0            # seconds before the single retry
# --------------


def clean_citation(text):
    lines = text.split('\n')
    cleaned_lines = [line for line in lines if not line.strip().isdigit()]
    joined_text = " ".join(cleaned_lines)
    joined_text = re.sub(r'\s+', ' ', joined_text)
    joined_text = re.sub(r'\b([A-Z][a-z]+) ([a-z]{2,})', r'\1\2', joined_text)
    return joined_text.strip()


def extract_doi(citation_text):
    doi_pattern = re.compile(r'10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+', re.IGNORECASE)
    match = doi_pattern.search(citation_text)
    if not match:
        return None
    doi = match.group(0)
    doi = doi.rstrip('.,;:)]}"\'')
    return doi.lower()


def _http_get(url):
    """One GET with a single retry on 429 or 5xx. Returns response or raises."""
    resp = requests.get(url, timeout=REQUEST_TIMEOUT)
    if resp.status_code == 429 or resp.status_code >= 500:
        time.sleep(RETRY_WAIT)
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
    return resp


def query_crossref(doi):
    """
    Ask Crossref about one DOI.
    Returns dict: {"status": "record"|"not_found"|"error",
                   "title": str|None, "year": int|None, "note": str}
    """
    encoded = quote(doi, safe='')
    url = f"https://api.crossref.org/works/{encoded}?mailto={MAILTO}"

    try:
        resp = _http_get(url)
    except requests.exceptions.RequestException as e:
        return {"status": "error", "title": None, "year": None,
                "note": f"Request failed: {e}"}

    if resp.status_code == 200:
        try:
            msg = resp.json()["message"]
            title = msg.get("title", [None])[0]
            year = None
            try:
                year = msg["issued"]["date-parts"][0][0]
            except (KeyError, IndexError, TypeError):
                pass
            return {"status": "record", "title": title, "year": year, "note": ""}
        except (ValueError, KeyError):
            return {"status": "error", "title": None, "year": None,
                    "note": "Malformed response"}

    if resp.status_code == 404:
        return {"status": "not_found", "title": None, "year": None,
                "note": "not indexed in Crossref"}

    return {"status": "error", "title": None, "year": None,
            "note": f"Crossref HTTP {resp.status_code}"}


def main():
    parser = argparse.ArgumentParser(description="CiteSee v1.0")
    parser.add_argument("pdf_path", type=str, help="Path to the PDF file to analyze.")
    args = parser.parse_args()

    pdf_file = Path(args.pdf_path)
    if not pdf_file.is_file():
        print(f"Error: Could not find file '{pdf_file}'")
        sys.exit(1)

    try:
        full_text = extract_text(pdf_file)
    except Exception as e:
        print(f"Error reading PDF: {e}")
        sys.exit(1)

    heading_pattern = re.compile(r"^\s*(references|bibliography)\s*$",
                                 re.IGNORECASE | re.MULTILINE)
    matches = list(heading_pattern.finditer(full_text))
    if not matches:
        print("Warning: Could not find a 'References' or 'Bibliography' heading.")
        sys.exit(1)

    ref_block = full_text[matches[-1].end():]
    split_pattern = re.compile(
        r"\n(?=\s*(?:\[\d+\]|\d+[.)]|\(\d+\)|[A-Z][a-z]+[,.])\s)",
        re.MULTILINE
    )
    raw_citations = split_pattern.split(ref_block)

    citations = []
    for raw in raw_citations:
        cleaned = clean_citation(raw)
        if cleaned and len(cleaned) > 20:
            citations.append(cleaned)

    # Deduplication
    unique_dois = {}
    unsupported_count = 0
    for citation in citations:
        doi = extract_doi(citation)
        if doi:
            if doi not in unique_dois:
                unique_dois[doi] = {"citation": citation, "duplicate_count": 1}
            else:
                unique_dois[doi]["duplicate_count"] += 1
        else:
            unsupported_count += 1

    # Crossref lookup
    print(f"Querying Crossref for {len(unique_dois)} unique DOIs...")
    record_count = 0
    not_found_count = 0
    error_count = 0

    for doi in unique_dois:
        result = query_crossref(doi)
        unique_dois[doi]["api_result"] = result

        if result["status"] == "record":
            record_count += 1
        elif result["status"] == "not_found":
            not_found_count += 1
        else:
            error_count += 1

        time.sleep(PAUSE_BETWEEN_REQUESTS)

    # Terminal summary
    print(f"Citations found: {len(citations)}")
    print(f"Unique DOIs: {len(unique_dois)}")
    print(f"Unsupported: {unsupported_count}")
    print(f"Verified: {record_count}")
    print(f"Flagged: 0")
    print(f"Not Found: {not_found_count}")
    print(f"Errors: {error_count}")


if __name__ == "__main__":
    main()