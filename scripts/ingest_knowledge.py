"""Ingest approved text, Markdown and PDF knowledge documents into pgvector."""
import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.rag.service import ingest_document

parser = argparse.ArgumentParser()
parser.add_argument("files", nargs="+", help="Approved .txt, .md or .pdf documents")
args = parser.parse_args()
for filename in args.files:
    count = ingest_document(filename)
    print(f"Ingested {count} chunks from {filename}")
