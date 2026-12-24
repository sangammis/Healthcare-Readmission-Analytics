"""Validate and transactionally publish a CSV into the raw landing table."""
import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import sys

import psycopg
from psycopg import sql

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings
from src.data_foundation import EXPECTED_COLUMNS


def inspect_source(path, expected_columns=None):
    """Read the original header and count CSV records without pandas coercion."""
    expected_columns = EXPECTED_COLUMNS if expected_columns is None else expected_columns
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if not header or len(header) != len(set(header)):
            raise ValueError("CSV header is empty or contains duplicate columns")
        if set(header) != set(expected_columns):
            raise ValueError("CSV columns do not match the expected source contract")
        count = 0
        for row in reader:
            if len(row) != len(header):
                raise ValueError("CSV contains a record with the wrong column count")
            count += 1
    if not count:
        raise ValueError("CSV contains no data records")
    return header, count, digest.hexdigest()


def validate_manifest(path, count, digest):
    report = json.loads(Path(path).read_text(encoding="utf-8"))
    if report.get("validation_status") != "passed":
        raise ValueError("Source validation did not pass")
    if report.get("row_count") != count:
        raise ValueError("Source row count differs from the validation report")
    if report.get("source_file_sha256") != digest:
        raise ValueError("Source checksum differs from the validation report")


def lock_key(schema, table):
    key = hashlib.sha256(f"raw-loader:{schema}.{table}".encode()).digest()[:8]
    return int.from_bytes(key, "big", signed=True)


def validate_destination(schema, table):
    for name in (schema, table):
        if len(name) > 63 or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            raise ValueError("Destination must use simple SQL identifiers")
    if schema.lower() in {"public", "information_schema"} or schema.lower().startswith("pg_"):
        raise ValueError("System and public schemas are not loader destinations")
    if "backup" in table.lower():
        raise ValueError("Backup tables are not loader destinations")


def publish(path, schema, table, manifest, replace=False):
    validate_destination(schema, table)
    columns, expected_count, expected_digest = inspect_source(path)
    validate_manifest(manifest, expected_count, expected_digest)
    target = sql.Identifier(schema, table)
    candidate = sql.Identifier("raw_ingestion_candidate")
    names = sql.SQL(", ").join(map(sql.Identifier, columns))
    definitions = sql.SQL(", ").join(
        sql.SQL("{} TEXT").format(sql.Identifier(column)) for column in columns
    )
    with psycopg.connect(**get_settings().database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", (lock_key(schema, table),))
            if not cursor.fetchone()[0]:
                raise RuntimeError("Another ingestion is active for this destination")
            cursor.execute(sql.SQL("CREATE TEMP TABLE {} ({}) ON COMMIT DROP").format(
                candidate, definitions
            ))
            copy_sql = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)").format(
                candidate, names
            )
            copied_digest = hashlib.sha256()
            with cursor.copy(copy_sql) as copy, Path(path).open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    copied_digest.update(block)
                    copy.write(block)
            if copied_digest.hexdigest() != expected_digest:
                raise ValueError("Source changed during COPY")
            cursor.execute(sql.SQL("""
                SELECT COUNT(*),
                  COUNT(DISTINCT CASE WHEN btrim(encounter_id) ~ '^[0-9]{{1,19}}$'
                    THEN CASE WHEN btrim(encounter_id)::numeric BETWEEN 1 AND 9223372036854775807
                      THEN btrim(encounter_id)::numeric END END),
                  COUNT(*) FILTER (WHERE NOT (
                    CASE WHEN btrim(patient_nbr) ~ '^[0-9]{{1,19}}$'
                      THEN btrim(patient_nbr)::numeric BETWEEN 1 AND 9223372036854775807
                      ELSE false END
                  ))
                FROM {}
            """).format(candidate))
            count, distinct, invalid_patients = cursor.fetchone()
            if count != expected_count or distinct != count or invalid_patients:
                raise ValueError("Candidate count or encounter uniqueness validation failed")
            cursor.execute(sql.SQL("CREATE TABLE IF NOT EXISTS {} ({})").format(target, definitions))
            cursor.execute(sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE").format(target))
            cursor.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = %s AND table_name = %s",
                (schema, table),
            )
            actual = dict(cursor.fetchall())
            if actual != dict.fromkeys(columns, "text"):
                raise ValueError("Existing destination columns do not match the text contract")
            cursor.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(target))
            existing = cursor.fetchone()[0]
            if existing and not replace:
                raise RuntimeError("Destination contains rows; use --replace explicitly")
            if replace:
                # Keep the table identity and its dependent views. Never use CASCADE.
                cursor.execute(sql.SQL("TRUNCATE TABLE {}").format(target))
            cursor.execute(sql.SQL("INSERT INTO {} ({}) SELECT {} FROM {}").format(
                target, names, names, candidate
            ))
            cursor.execute(sql.SQL("SELECT COUNT(*) FROM {}").format(target))
            if cursor.fetchone()[0] != expected_count:
                raise ValueError("Published row count differs from the validated source")
    return {"row_count": expected_count, "source_file_sha256": expected_digest,
            "published_at_utc": datetime.now(timezone.utc).isoformat(), "schema": schema, "table": table}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/raw/diabetes_130_raw.csv")
    parser.add_argument("--schema", default="raw")
    parser.add_argument("--table", default="raw_diabetes_encounters")
    parser.add_argument("--validation-report", required=True)
    parser.add_argument("--receipt", help="Optional new run-specific receipt path")
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    if args.receipt and Path(args.receipt).exists():
        raise FileExistsError("Receipt already exists; use a new run-specific path")
    receipt = publish(args.input, args.schema, args.table, args.validation_report, args.replace)
    if args.receipt:
        # Publication has committed. A receipt failure does not undo it.
        with Path(args.receipt).open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream, indent=2)
    print(f"Published {receipt['row_count']:,} rows to {args.schema}.{args.table}")


if __name__ == "__main__":
    main()
