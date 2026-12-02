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
    
    # Fix split words: if a lowercase letter is followed by a space and a lowercase letter, and it looks like a name split
    # (This is a naive heuristic, but it helps with things like "Mand el" -> "Mandel")
    joined_text = re.sub(r'\b([A-Z][a-z]+) ([a-z]{2,})', r'\1\2', joined_text)
    
    return joined_text.strip()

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
    
    # 2. THE NEW SPLITTER
    # We split if the next line starts with:
    # - A number [1] or 1.
    # - OR a Capital letter followed by lowercase letters (like "Peterson, E.")
    # We require that the line starts with these after a newline.
    split_pattern = re.compile(r"\n(?=\s*(?:\[\d+\]|\d+[.)]|\(\d+\)|[A-Z][a-z]+[,.])\s)", re.MULTILINE)
    
    raw_citations = split_pattern.split(ref_block)
    
    citations = []
    for raw in raw_citations:
        cleaned = clean_citation(raw)
        if cleaned and len(cleaned) > 20: # Ignore tiny fragments
            citations.append(cleaned)
            
    print(f"Found {len(citations)} potential citations.")
    
    print("\n--- FIRST 5 CITATIONS ---")
    for i, citation in enumerate(citations[:5]):
        print(f"\nCitation {i+1}:")
        print(citation) 
    print("\n-------------------------")

if __name__ == "__main__":
    main()