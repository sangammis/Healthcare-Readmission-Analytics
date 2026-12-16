"""Load the repository CSV into a raw PostgreSQL table without coercing source fields."""
import argparse
from pathlib import Path
import pandas as pd
import psycopg
from app.config import get_settings

parser = argparse.ArgumentParser()
parser.add_argument("--input", default="data/raw/diabetes_130_raw.csv")
parser.add_argument("--table", default="raw_diabetes_encounters")
args = parser.parse_args()
if not args.table.replace("_", "").isalnum():
    raise ValueError("Table name must be a simple SQL identifier")
path = Path(args.input)
columns = list(pd.read_csv(path, nrows=0).columns)
quoted_columns = ", ".join('"' + col.replace('"', '""') + '" TEXT' for col in columns)
quoted_names = ", ".join('"' + col.replace('"', '""') + '"' for col in columns)
with psycopg.connect(**get_settings().database_connection_kwargs()) as connection:
    with connection.cursor() as cursor:
        cursor.execute(f'CREATE TABLE IF NOT EXISTS "{args.table}" ({quoted_columns})')
        cursor.execute(f'TRUNCATE TABLE "{args.table}"')
        with cursor.copy(f'COPY "{args.table}" ({quoted_names}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)') as copy:
            with path.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    copy.write(chunk)
        cursor.execute("SELECT COUNT(*) FROM " + '"' + args.table + '"')
        row_count = cursor.fetchone()[0]
print(f"Loaded {row_count:,} rows into {args.table}")
