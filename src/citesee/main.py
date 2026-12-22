import sys
import argparse
import re
import time
import requests
from pathlib import Path
from urllib.parse import quote
from difflib import SequenceMatcher
from pdfminer.high_level import extract_text

# --- CONFIG ---
MAILTO = "eshiffa@gatech.edu"
REQUEST_TIMEOUT = 10
PAUSE_BETWEEN_REQUESTS = 0.1
RETRY_WAIT = 2.0
# --------------


def clean_citation(text):
    lines = text.split('\n')
    cleaned_lines = [line for line in lines if not line.strip().isdigit()]
    joined_text = " ".join(cleaned_lines)
    joined_text = re.sub(r'\s+', ' ', joined_text)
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


# --- CLASSIFICATION (US-4.1 – US-4.5) ---

def strip_html_xml(text):
    if not text:
        return ""
    # Remove paired tags and their contents (US-4.2: "tags and their contents")
    text = re.sub(r'<[^>]+>.*?</[^>]+>', ' ', text, flags=re.DOTALL)
    # Remove any remaining stray/self-closing tags
    text = re.sub(r'<[^>]+>', ' ', text)
    return text


def clean_title_text(text):
    text = strip_html_xml(text)
    text = text.lower()
    text = re.sub(r'[^\w\s]', ' ', text)   # remove punctuation
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def partial_ratio(a, b):
    """Best SequenceMatcher ratio of `a` against any len(a)-sized window of `b`."""
    if not a or not b:
        return 0.0
    if len(a) >= len(b):
        return SequenceMatcher(None, a, b).ratio()
    best = 0.0
    la = len(a)
    for i in range(len(b) - la + 1):
        r = SequenceMatcher(None, a, b[i:i + la]).ratio()
        if r > best:
            best = r
    return best

def evaluate_title_signal(citation, api_title):
    if not api_title:
        return {"passed": True, "skipped": True, "ratio": None, "note": ""}

    cleaned_api = clean_title_text(api_title)
    if not cleaned_api:
        return {"passed": True, "skipped": True, "ratio": None, "note": ""}

    cleaned_cit = clean_title_text(citation)

    first60 = cleaned_api[:60]
    if first60 and first60 in cleaned_cit:
        return {"passed": True, "skipped": False, "ratio": None, "note": ""}

    ratio = partial_ratio(cleaned_api, cleaned_cit)
    if ratio >= 0.70:
        return {"passed": True, "skipped": False, "ratio": ratio, "note": ""}

    return {"passed": False, "skipped": False, "ratio": ratio,
            "note": f"Title mismatch (ratio={ratio:.2f})"}


def evaluate_year_signal(citation, api_year):
    if api_year is None:
        return {"passed": True, "skipped": True, "note": ""}

    # Strip DOIs so digits like 1088 in 10.1088/... aren't treated as years
    citation_no_doi = re.sub(
        r'10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+',
        ' ', citation, flags=re.IGNORECASE
    )

    # Only plausible publication years
    years = re.findall(r'\b(?:18|19|20|21)\d{2}\b', citation_no_doi)
    if not years:
        return {"passed": True, "skipped": True, "note": ""}

    years_int = [int(y) for y in years]
    for y in years_int:
        if abs(y - api_year) <= 1:
            return {"passed": True, "skipped": False, "note": ""}

    first_year = years_int[0]
    return {"passed": False, "skipped": False,
            "note": f"Year mismatch (citation={first_year} record={api_year})"}


def classify(api_result, citation):
    status = api_result["status"]

    if status == "not_found":
        return "Not Found", "not indexed in Crossref"
    if status == "error":
        return "Error", api_result.get("note", "")

    # status == "record"
    title_sig = evaluate_title_signal(citation, api_result.get("title"))
    year_sig = evaluate_year_signal(citation, api_result.get("year"))

    fired = []
    if not title_sig["skipped"] and not title_sig["passed"]:
        fired.append(title_sig["note"])
    if not year_sig["skipped"] and not year_sig["passed"]:
        fired.append(year_sig["note"])

    if fired:
        return "Flagged", "; ".join(fired)
    return "Verified", ""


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

    # Crossref lookup + classification
    print(f"Querying Crossref for {len(unique_dois)} unique DOIs...")
    counts = {"Verified": 0, "Flagged": 0, "Not Found": 0, "Error": 0}
    flagged_samples = []

    for doi in unique_dois:
        result = query_crossref(doi)
        unique_dois[doi]["api_result"] = result

        status, note = classify(result, unique_dois[doi]["citation"])
        unique_dois[doi]["status"] = status
        unique_dois[doi]["note"] = note
        counts[status] = counts.get(status, 0) + 1

        if status == "Flagged" and len(flagged_samples) < 3:
            flagged_samples.append((doi, note))

        time.sleep(PAUSE_BETWEEN_REQUESTS)

    # Debug: show up to 3 flagged notes so we can sanity-check
    if flagged_samples:
        print("Sample flagged rows (debug):")
        for doi, note in flagged_samples:
            print(f"  {doi}: {note}")

    # Terminal summary (spec US-6.1)
    print(f"Citations found: {len(citations)}")
    print(f"Unique DOIs: {len(unique_dois)}")
    print(f"Unsupported: {unsupported_count}")
    print(f"Verified: {counts.get('Verified', 0)}")
    print(f"Flagged: {counts.get('Flagged', 0)}")
    print(f"Not Found: {counts.get('Not Found', 0)}")
    print(f"Errors: {counts.get('Error', 0)}")


if __name__ == "__main__":
    main()