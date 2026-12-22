"""Run with Python alone. No network calls or persistent state."""
import sys
from pathlib import Path
from core import pages, lexical

if __name__ == "__main__":
    rows = []
    for path in sorted(Path(__file__).with_name("examples").glob("*")):
        for page, text in pages(path.name, path.read_bytes()):
            rows.append(dict(name=path.name, page=page, text=text))
    query = " ".join(sys.argv[1:]) or "How many times can I retry a failed read?"
    print("Keyword search:", query)
    results = lexical(query, rows, 2)
    for hit in results:
        print(f"\n[{hit['name']} p.{hit['page']}]\n{hit['text']}")
    if not results:
        print("No match.")
