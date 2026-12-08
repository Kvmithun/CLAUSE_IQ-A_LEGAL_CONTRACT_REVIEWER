"""Safe document validation and the V11 subprocess adapter."""
import hashlib, subprocess, sys
from pathlib import Path
import pymupdf
from docx import Document

MAX_PAGES=10; MAX_WORDS=5000

def validate_document(path: Path, filename: str):
    ext=Path(filename).suffix.lower()
    if ext not in {".pdf", ".docx"}: raise ValueError("Upload a PDF or DOCX file.")
    if ext==".pdf":
        try:
            with pymupdf.open(path) as doc:
                pages = len(doc)
                if pages > MAX_PAGES:
                    raise ValueError("PDFs are limited to 10 pages.")
                if doc.needs_pass:
                    raise ValueError("Upload an unlocked PDF.")
                page_text = [page.get_text() for page in doc]
        except ValueError:
            raise
        except Exception as exc: raise ValueError("The PDF could not be opened.") from exc
        text = "\n".join(page_text)
        needs_ocr = any(len(page.strip()) < 40 for page in page_text)
    else:
        try:
            document = Document(path)
            paragraphs = [paragraph.text for paragraph in document.paragraphs]
            table_rows = [" | ".join(cell.text for cell in row.cells)
                          for table in document.tables for row in table.rows]
            text = "\n".join(paragraphs + table_rows)
            pages = 1 + len(document.element.body.xpath(".//w:br[@w:type='page']"))
        except Exception as exc: raise ValueError("The DOCX file could not be opened.") from exc
        if pages > MAX_PAGES:
            raise ValueError("Documents are limited to 10 pages.")
        needs_ocr = False
    words = len(text.split())
    if words>MAX_WORDS: raise ValueError("Contracts are limited to 5,000 words.")
    if words < 20 and not needs_ocr:
        raise ValueError("The document contains too little readable contract text.")
    return {"page_count":pages,"word_count":words,"document_hash":hashlib.sha256(path.read_bytes()).hexdigest()}

def run_engine(document: Path, output_dir: Path, resume=False):
    cmd=[sys.executable, "-u", "legal_contract.py", str(document), "--output-dir", str(output_dir), "--analysis-seconds", "190"]
    if resume: cmd.append("--resume")
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1, cwd=Path(__file__).parent)
