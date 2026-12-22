"""Page boundaries, offline retrieval and citation checks shared by both modes."""
import re
from collections import Counter
from io import BytesIO
from pathlib import Path


def pages(name, data):
    suffix = Path(name).suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader
        try:
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted or len(reader.pages) > 100:
                raise ValueError()
            parts = [page.extract_text() or "" for page in reader.pages]
        except Exception as exc:
            raise ValueError("Use an unlocked text PDF with at most 100 pages.") from exc
    elif suffix in {".txt", ".md"}:
        parts = data.decode("utf-8-sig").split("\f")
    else:
        raise ValueError("Expected .pdf, .md or .txt")
    if len(parts) > 100 or sum(map(len, parts)) > 300_000:
        raise ValueError("Maximum 100 pages and 300,000 characters.")
    if any("\x00" in part for part in parts):
        raise ValueError("Binary text is unsupported.")
    result = [(i, s.strip()) for i, s in enumerate(parts, 1) if s.strip()]
    if not result:
        raise ValueError("No selectable text. Run OCR before uploading.")
    return result


def lexical(question, rows, k=4):
    ignored = set("a an the what how is to are in on of do does for and when which".split())
    terms = set(re.findall(r"\w+", question.lower())) - ignored

    def score(row):
        counts = Counter(re.findall(r"\w+", row["text"].lower()))
        return sum(min(counts[t], 2) for t in terms)

    return [r for r in sorted(rows, key=score, reverse=True) if score(r)][:k]


def validate(claims, rows):
    """Only emit claims with real evidence. Never trust model-supplied page numbers."""
    checked = []
    for claim in claims:
        citations = []
        for ref in claim["evidence"]:
            index = ref["source"] - 1
            quote = ref["quote"].strip()
            if not 0 <= index < len(rows) or len(quote) < 8 or quote not in rows[index]["text"]:
                return []
            row = rows[index]
            citations.append({key: row[key] for key in ("document_id", "name", "page")}
                             | {"quote": quote})
        if not citations or not claim["statement"].strip():
            return []
        checked.append({"statement": claim["statement"], "citations": citations})
    return checked
