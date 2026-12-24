"""Transaction and loader tests with a simulated PostgreSQL connection."""
import csv
import hashlib
import io
import json
from contextlib import contextmanager
from copy import deepcopy
from types import SimpleNamespace

import pytest

from scripts import load_raw_to_postgres as loader


class FakeDatabase:
    """Models transaction rollback and lock acquisition, not PostgreSQL SQL semantics."""
    def __init__(self):
        self.rows = []
        self.columns = ["encounter_id", "patient_nbr"]
        self.lock_available = True
        self.fail_insert = False
        self.statements = []

    def __enter__(self):
        self.snapshot = deepcopy(self.rows)
        return self

    def __exit__(self, kind, value, traceback):
        if kind:
            self.rows = self.snapshot

    @contextmanager
    def cursor(self):
        yield self

    def execute(self, statement, params=None):
        text = (statement if isinstance(statement, str) else statement.as_string()).strip()
        self.statements.append(text)
        if "pg_try_advisory_xact_lock" in text:
            self.result = (self.lock_available,)
        elif text.startswith("SELECT COUNT(*),"):
            self.result = (len(self.candidate), len({r["encounter_id"] for r in self.candidate}),
                           sum(not r["patient_nbr"] for r in self.candidate))
        elif "information_schema.columns" in text:
            self.results = [(c, "text") for c in self.columns]
        elif text.startswith("SELECT COUNT(*)"):
            self.result = (len(self.rows),)
        elif text.startswith("TRUNCATE"):
            self.rows = []
        elif text.startswith("INSERT INTO"):
            if self.fail_insert:
                raise RuntimeError("simulated insert failure")
            self.rows.extend(self.candidate)

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.results

    @contextmanager
    def copy(self, statement):
        buffer = io.BytesIO()
        yield SimpleNamespace(write=buffer.write)
        self.candidate = list(csv.DictReader(io.StringIO(buffer.getvalue().decode("utf-8-sig"))))


@pytest.fixture
def setup_loader(tmp_path, monkeypatch):
    source = tmp_path / "source.csv"
    source.write_text("encounter_id,patient_nbr\n1,10\n2,20\n")
    manifest = tmp_path / "validation.json"
    def refresh():
        manifest.write_text(json.dumps({
            "validation_status": "passed", "row_count": 2,
            "source_file_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        }))
    refresh()
    db = FakeDatabase()
    monkeypatch.setattr(loader, "EXPECTED_COLUMNS", {"encounter_id", "patient_nbr"})
    monkeypatch.setattr(loader.psycopg, "connect", lambda **kwargs: db)
    monkeypatch.setattr(loader, "get_settings", lambda: SimpleNamespace(
        database_connection_kwargs=lambda: {}
    ))
    return SimpleNamespace(source=source, manifest=manifest, db=db, refresh=refresh,
                           publish=lambda **kw: loader.publish(source, "raw", "raw_diabetes_encounters", manifest, **kw))


@pytest.mark.parametrize("header", [
    "encounter_id,encounter_id", "encounter_id,unexpected", "encounter_id",
])
def test_rejects_original_duplicate_or_unexpected_headers(setup_loader, header):
    setup_loader.source.write_text(header + "\n1,2\n")
    with pytest.raises(ValueError, match="header|columns"):
        setup_loader.publish()
    assert not setup_loader.db.statements


@pytest.mark.parametrize("field,value", [
    ("row_count", 3), ("source_file_sha256", "wrong"), ("validation_status", "failed"),
])
def test_manifest_mismatch_precedes_connection(setup_loader, field, value):
    report = json.loads(setup_loader.manifest.read_text())
    report[field] = value
    setup_loader.manifest.write_text(json.dumps(report))
    with pytest.raises(ValueError):
        setup_loader.publish()
    assert not setup_loader.db.statements


def test_replacement_preserves_table_identity_and_is_repeatable(setup_loader):
    setup_loader.publish()
    original = deepcopy(setup_loader.db.rows)
    with pytest.raises(RuntimeError, match="--replace"):
        setup_loader.publish()
    setup_loader.publish(replace=True)
    assert setup_loader.db.rows == original
    statements = setup_loader.db.statements
    assert any(s.startswith('TRUNCATE TABLE "raw"."raw_diabetes_encounters"') for s in statements)
    assert not any(s.startswith("DROP ") or " RENAME " in s or "CASCADE" in s for s in statements)
    assert any("CREATE TEMP TABLE" in s for s in statements)


def test_failure_after_truncate_rolls_back(setup_loader):
    setup_loader.publish()
    original = deepcopy(setup_loader.db.rows)
    setup_loader.db.fail_insert = True
    with pytest.raises(RuntimeError, match="insert failure"):
        setup_loader.publish(replace=True)
    assert setup_loader.db.rows == original


def test_source_change_during_copy_rolls_back(setup_loader, monkeypatch):
    setup_loader.publish()
    original = deepcopy(setup_loader.db.rows)
    copy = setup_loader.db.copy

    @contextmanager
    def changing_copy(statement):
        with copy(statement) as writer:
            setup_loader.source.write_text("encounter_id,patient_nbr\n1,10\n3,30\n")
            yield writer

    monkeypatch.setattr(setup_loader.db, "copy", changing_copy)
    with pytest.raises(ValueError, match="changed during COPY"):
        setup_loader.publish(replace=True)
    assert setup_loader.db.rows == original


def test_lock_contention_stops_before_candidate(setup_loader):
    setup_loader.db.lock_available = False
    with pytest.raises(RuntimeError, match="Another ingestion"):
        setup_loader.publish(replace=True)
    assert len(setup_loader.db.statements) == 1


def test_duplicate_encounters_rejected_before_publication(setup_loader):
    setup_loader.source.write_text("encounter_id,patient_nbr\n1,10\n1,20\n")
    setup_loader.refresh()
    with pytest.raises(ValueError, match="uniqueness"):
        setup_loader.publish(replace=True)
    assert not setup_loader.db.rows


@pytest.mark.parametrize("schema,table", [
    ("public", "raw_diabetes_encounters"),
    ("raw", "raw_diabetes_encounters_backup_20261218"),
    ("pg_catalog", "anything"),
])
def test_legacy_and_backup_destinations_protected(schema, table):
    with pytest.raises(ValueError):
        loader.validate_destination(schema, table)
