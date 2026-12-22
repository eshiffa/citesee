import sys
import argparse
import csv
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
    text = re.sub(r'<[^>]+>.*?</[^>]+>', ' ', text, flags=re.DOTALL)
    text = re.sub(r'<[^>]+>', ' ', text)
    return text


def clean_title_text(text):
    text = strip_html_xml(text)
    text = text.lower()
    text = re.sub(r'[^\w\s]', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def partial_ratio(a, b):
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

    citation_no_doi = re.sub(
        r'10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+',
        ' ', citation, flags=re.IGNORECASE
    )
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


# --- CSV REPORT (US-5.1 – US-5.5) ---

CSV_HEADER = [
    "citation", "doi", "status", "note",
    "duplicate_count", "api_title", "api_year"
]


def sanitize_csv_cell(value):
    s = "" if value is None else str(value)
    if s and s[0] in ('=', '+', '-', '@'):
        return "'" + s
    return s


def write_csv_report(output_path, unique_dois, unsupported_citations, summary):
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")

        writer.writerow([sanitize_csv_cell(c) for c in CSV_HEADER])

        for doi, data in unique_dois.items():
            api = data["api_result"]
            row = [
                data["citation"],
                doi,
                data["status"],
                data["note"],
                data["duplicate_count"],
                api.get("title") if api.get("title") else "",
                api.get("year") if api.get("year") is not None else "",
            ]
            writer.writerow([sanitize_csv_cell(c) for c in row])

        for citation in unsupported_citations:
            row = [
                citation,
                "",
                "Unsupported",
                "no DOI in citation",
                1,
                "",
                "",
            ]
            writer.writerow([sanitize_csv_cell(c) for c in row])

        writer.writerow([""] * 7)

        summary_order = [
            ("citations_found", summary["citations_found"]),
            ("unique_dois", summary["unique_dois"]),
            ("unsupported", summary["unsupported"]),
            ("verified", summary["verified"]),
            ("flagged", summary["flagged"]),
            ("not_found", summary["not_found"]),
            ("errors", summary["errors"]),
        ]
        for metric_name, metric_value in summary_order:
            row = [
                "#SUMMARY",
                metric_name,
                "",
                metric_value,
                "",
                "",
                "",
            ]
            writer.writerow([sanitize_csv_cell(c) for c in row])


def write_fatal_csv(output_path):
    """US-6.3: fatal Stage 1 error — CSV contains only the summary block."""
    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        rows = [
            ("#SUMMARY", "citations_found", "", 0, "", "", ""),
            ("#SUMMARY", "unique_dois", "", 0, "", "", ""),
            ("#SUMMARY", "unsupported", "", 0, "", "", ""),
            ("#SUMMARY", "verified", "", 0, "", "", ""),
            ("#SUMMARY", "flagged", "", 0, "", "", ""),
            ("#SUMMARY", "not_found", "", 0, "", "", ""),
            ("#SUMMARY", "errors", "", 0, "", "", ""),
            ("#SUMMARY", "error_extraction", "", 1, "", "", ""),
        ]
        for row in rows:
            writer.writerow([sanitize_csv_cell(c) for c in row])


def fatal_exit(message, output_path):
    """Print fatal message + zero summary, write fatal CSV, exit(1)."""
    print(message)
    write_fatal_csv(output_path)
    print(f"Wrote CSV report: {output_path.name}")
    print("Citations found: 0")
    print("Unique DOIs: 0")
    print("Unsupported: 0")
    print("Verified: 0")
    print("Flagged: 0")
    print("Not Found: 0")
    print("Errors: 0")
    sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="CiteSee v1.0")
    parser.add_argument("pdf_path", type=str, help="Path to the PDF file to analyze.")
    args = parser.parse_args()

    pdf_file = Path(args.pdf_path)
    if not pdf_file.is_file():
        print(f"Error: Could not find file '{pdf_file}'")
        sys.exit(1)

    output_path = pdf_file.with_name(pdf_file.stem + "_report.csv")

    try:
        full_text = extract_text(pdf_file)
    except Exception as e:
        fatal_exit(f"Fatal error: Could not read PDF: {e}", output_path)

    heading_pattern = re.compile(r"^\s*(references|bibliography)\s*$",
                                 re.IGNORECASE | re.MULTILINE)
    matches = list(heading_pattern.finditer(full_text))
    if not matches:
        fatal_exit("Fatal error: Could not find a 'References' or 'Bibliography' section.", output_path)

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

    unique_dois = {}
    unsupported_citations = []
    for citation in citations:
        try:
            doi = extract_doi(citation)
        except Exception:
            doi = None
        if doi:
            if doi not in unique_dois:
                unique_dois[doi] = {"citation": citation, "duplicate_count": 1}
            else:
                unique_dois[doi]["duplicate_count"] += 1
        else:
            unsupported_citations.append(citation)

    print(f"Querying Crossref for {len(unique_dois)} unique DOIs...")
    counts = {"Verified": 0, "Flagged": 0, "Not Found": 0, "Error": 0}
    flagged_samples = []

    for doi in unique_dois:
        try:
            result = query_crossref(doi)
            status, note = classify(result, unique_dois[doi]["citation"])
        except Exception as e:
            result = {"status": "error", "title": None, "year": None,
                      "note": f"Unexpected error: {e}"}
            status, note = "Error", result["note"]

        unique_dois[doi]["api_result"] = result
        unique_dois[doi]["status"] = status
        unique_dois[doi]["note"] = note
        counts[status] = counts.get(status, 0) + 1

        if status == "Flagged" and len(flagged_samples) < 3:
            flagged_samples.append((doi, note))

        time.sleep(PAUSE_BETWEEN_REQUESTS)

    summary = {
        "citations_found": len(citations),
        "unique_dois": len(unique_dois),
        "unsupported": len(unsupported_citations),
        "verified": counts.get("Verified", 0),
        "flagged": counts.get("Flagged", 0),
        "not_found": counts.get("Not Found", 0),
        "errors": counts.get("Error", 0),
    }

    write_csv_report(output_path, unique_dois, unsupported_citations, summary)
    print(f"Wrote CSV report: {output_path.name}")

    if flagged_samples:
        print("Sample flagged rows (debug):")
        for doi, note in flagged_samples:
            print(f"  {doi}: {note}")

    print(f"Citations found: {summary['citations_found']}")
    print(f"Unique DOIs: {summary['unique_dois']}")
    print(f"Unsupported: {summary['unsupported']}")
    print(f"Verified: {summary['verified']}")
    print(f"Flagged: {summary['flagged']}")
    print(f"Not Found: {summary['not_found']}")
    print(f"Errors: {summary['errors']}")


if __name__ == "__main__":
    main()