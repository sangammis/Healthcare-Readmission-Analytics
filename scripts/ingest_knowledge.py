"""Ingest approved text, Markdown and PDF knowledge documents into pgvector."""
import argparse
from app.rag.service import ingest_document

parser = argparse.ArgumentParser()
parser.add_argument("files", nargs="+", help="Approved .txt, .md or .pdf documents")
args = parser.parse_args()
for filename in args.files:
    count = ingest_document(filename)
    print(f"Ingested {count} chunks from {filename}")
