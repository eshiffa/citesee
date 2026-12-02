print("STARTING THE SCRIPT")
import sys
from pathlib import Path

def dump_pymupdf(path):
    import fitz
    doc = fitz.open(path)
    return "\n".join(page.get_text() for page in doc)

def dump_pdfplumber(path):
    import pdfplumber
    with pdfplumber.open(path) as pdf:
        return "\n".join((p.extract_text() or "") for p in pdf.pages)

def dump_pdfminer(path):
    from pdfminer.high_level import extract_text
    return extract_text(path)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python spike/spike_dump.py <path_to_pdf>")
        sys.exit(1)

    pdf_path = sys.argv[1]
    pdf_name = Path(pdf_path).stem
    
    # Make sure the dumps folder exists
    Path("dumps").mkdir(exist_ok=True)

    libraries = [
        ("pymupdf", dump_pymupdf),
        ("pdfplumber", dump_pdfplumber),
        ("pdfminer", dump_pdfminer)
    ]

    for lib_name, func in libraries:
        try:
            print(f"Running {lib_name}...")
            text = func(pdf_path)
            
            out_path = Path("dumps") / f"{pdf_name}__{lib_name}.txt"
            out_path.write_text(text, encoding="utf-8")
            
            print(f"  OK: {out_path} ({len(text)} characters)")
            
        except Exception as e:
            print(f"  FAIL {lib_name}: {e}")