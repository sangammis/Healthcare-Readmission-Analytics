"""Load the source CSV into a raw PostgreSQL table without coercing values.

Existing non-empty tables are never truncated unless --replace is explicitly
provided. The load runs in one transaction so a failed COPY is rolled back.
"""
import argparse
import re
from pathlib import Path
import sys

import pandas as pd
import psycopg
from psycopg import sql

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--input", default="data/raw/diabetes_130_raw.csv")
parser.add_argument("--table", default="raw_diabetes_encounters")
parser.add_argument(
    "--replace",
    action="store_true",
    help="Explicitly truncate an existing raw table before loading",
)
args = parser.parse_args()

if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", args.table):
    raise ValueError("Table name must be a simple SQL identifier")

path = Path(args.input)
if not path.is_file():
    raise FileNotFoundError(path)
columns = list(pd.read_csv(path, nrows=0).columns)
if not columns or len(columns) != len(set(columns)):
    raise ValueError("CSV must contain unique column names")

table_identifier = sql.Identifier(args.table)
column_identifiers = sql.SQL(", ").join(sql.Identifier(column) for column in columns)
column_definitions = sql.SQL(", ").join(
    sql.SQL("{} TEXT").format(sql.Identifier(column))
    for column in columns
)

with psycopg.connect(**get_settings().database_connection_kwargs()) as connection:
    with connection.cursor() as cursor:
        cursor.execute(
            sql.SQL("CREATE TABLE IF NOT EXISTS {} ({})").format(
                table_identifier, column_definitions
            )
        )
        cursor.execute(
            sql.SQL("SELECT COUNT(*) FROM {}").format(table_identifier)
        )
        existing_rows = cursor.fetchone()[0]
        if existing_rows and not args.replace:
            raise RuntimeError(
                f"Table {args.table!r} already contains {existing_rows:,} rows. "
                "Use --replace only when you intentionally want to replace them."
            )
        if args.replace:
            cursor.execute(
                sql.SQL("TRUNCATE TABLE {}").format(table_identifier)
            )

        copy_statement = sql.SQL(
            "COPY {} ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)"
        ).format(table_identifier, column_identifiers)
        with cursor.copy(copy_statement) as copy:
            with path.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    copy.write(chunk)

        cursor.execute(
            sql.SQL("SELECT COUNT(*) FROM {}").format(table_identifier)
        )
        row_count = cursor.fetchone()[0]

print(f"Loaded {row_count:,} rows into {args.table}")
