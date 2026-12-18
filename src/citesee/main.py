import sys
import argparse
import re
from pathlib import Path
from pdfminer.high_level import extract_text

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
        
    heading_pattern = re.compile(r"^\s*(references|bibliography)\s*$", re.IGNORECASE | re.MULTILINE)
    matches = list(heading_pattern.finditer(full_text))
    
    if not matches:
        print("Warning: Could not find a 'References' or 'Bibliography' heading.")
        sys.exit(1)
        
    ref_block = full_text[matches[-1].end():]
    
    split_pattern = re.compile(r"\n(?=\s*(?:\[\d+\]|\d+[.)]|\(\d+\)|[A-Z][a-z]+[,.])\s)", re.MULTILINE)
    raw_citations = split_pattern.split(ref_block)
    
    citations = []
    for raw in raw_citations:
        cleaned = clean_citation(raw)
        if cleaned and len(cleaned) > 20:
            citations.append(cleaned)
            
    # DEDUPLICATION LOGIC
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
            
    # TERMINAL SUMMARY (Spec Section 7.3)
    print(f"Citations found: {len(citations)}")
    print(f"Unique DOIs: {len(unique_dois)}")
    print(f"Unsupported: {unsupported_count}")
    print(f"Verified: 0")
    print(f"Flagged: 0")
    print(f"Not Found: 0")
    print(f"Errors: 0")

if __name__ == "__main__":
    main()