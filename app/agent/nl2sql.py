"""LangGraph NL-to-SQL workflow with AST guardrails and read-only execution."""
from __future__ import annotations

from typing import TypedDict, Any
from contextlib import contextmanager

import psycopg
import sqlglot
from fastapi.encoders import jsonable_encoder
from langgraph.graph import END, StateGraph
from sqlglot import exp
from sqlglot.optimizer.scope import Scope, traverse_scope

from app.config import get_settings
from app.ollama import generate
from app.prompts import NL2SQL_PROMPT_VERSION, build_nl2sql_prompt

APPROVED_TABLES = {
    "mart_readmission_kpis", "mart_readmission_by_age", "mart_readmission_by_gender",
    "mart_readmission_by_race", "mart_readmission_by_length_of_stay",
}

ALLOWED_FUNCTIONS = {
    "COUNT", "SUM", "AVG", "MIN", "MAX", "ROUND", "COALESCE",
    "DATE_TRUNC", "LOWER", "UPPER", "ABS", "NULLIF",
}


class QueryState(TypedDict, total=False):
    question: str
    schema: str
    sql: str
    validation_error: str
    retry_count: int
    rows: list[dict[str, Any]]
    columns: list[str]
    error: str
    llm_metrics: dict[str, Any]


def _allowed_tables() -> set[str]:
    raw = get_settings().nl2sql_allowed_tables
    return {name.strip().lower() for name in raw.split(",") if name.strip()} & APPROVED_TABLES


def validate_sql(
    sql: str,
    allowed_tables: set[str],
    row_limit: int = 500,
    allowed_schema: str = "analytics",
) -> str:
    """Validate one SELECT against a strict table/schema/function allowlist."""
    if not sql or not sql.strip() or len(sql) > 10000:
        raise ValueError("The generated SQL query is empty")
    try:
        statements = sqlglot.parse(sql, read="postgres")
    except sqlglot.errors.SqlglotError:
        raise ValueError("Invalid SQL syntax") from None
    if len(statements) != 1 or statements[0] is None:
        raise ValueError("Exactly one SQL statement is required")

    tree = statements[0]
    if not isinstance(tree, exp.Select):
        raise ValueError("Only read-only SELECT statements are permitted")
    if any(tree.find_all(exp.Into)):
        raise ValueError("SELECT INTO is not permitted")
    if any(tree.find_all(exp.Lock)):
        raise ValueError("Row-locking clauses are not permitted")
    if any(node.comments for node in tree.walk()):
        raise ValueError("SQL comments are not permitted")
    if any(with_node.args.get("recursive") for with_node in tree.find_all(exp.With)):
        raise ValueError("Recursive CTEs are not permitted")

    if any(isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Create, exp.Drop,
                             exp.Alter, exp.Merge, exp.Command)) for node in tree.walk()):
        raise ValueError("Data modification is not permitted")
    approved = {name.lower() for name in allowed_tables} & APPROVED_TABLES
    physical_tables = []
    seen_tables = set()
    try:
        scopes = traverse_scope(tree)
        sources = [pair for scope in scopes for pair in scope.selected_sources.values()]
    except sqlglot.errors.OptimizeError:
        raise ValueError("Invalid query scope") from None
    for table, source in sources:
        if not isinstance(table, exp.Table):
            continue
        seen_tables.add(id(table))
        if isinstance(source, Scope):
            if table.db or table.catalog:
                raise ValueError("Invalid CTE reference")
            continue
        if not isinstance(source, exp.Table) or not isinstance(table.this, exp.Identifier):
            raise ValueError("Only approved physical tables are permitted")
        if table.catalog:
            raise ValueError("Cross-database table references are not permitted")
        if not table.db or table.db != allowed_schema:
            raise ValueError("Query references a schema outside the approved analytics schema")
        if table.name not in approved:
            raise ValueError("Query references a table outside the approved analytics allowlist")
        physical_tables.append(table)
    if any(id(table) not in seen_tables for table in tree.find_all(exp.Table)):
        raise ValueError("Unresolved table reference")

    if not physical_tables:
        raise ValueError("Query must read from an approved analytics table")

    for function in tree.find_all(exp.Func):
        # SQLGlot represents the SQL EXISTS predicate as a Func.
        if isinstance(function, exp.Exists):
            continue
        if isinstance(function.parent, exp.Dot):
            raise ValueError("Schema-qualified functions are not permitted")
        name = (
            function.name if isinstance(function, exp.Anonymous)
            else function.sql_name()
        ).upper()
        if name not in ALLOWED_FUNCTIONS:
            raise ValueError(f"SQL function is not approved: {name}")

    if row_limit < 1 or row_limit > 500:
        raise ValueError("Row limit must be between 1 and 500")
    if tree.args.get("limit") is None:
        tree = tree.limit(row_limit)
    else:
        limit_expression = tree.args["limit"].expression
        if not isinstance(limit_expression, exp.Literal) or not limit_expression.is_int:
            raise ValueError("LIMIT must be a fixed integer")
        if int(limit_expression.this) > row_limit:
            tree = tree.limit(row_limit)
    return tree.sql(dialect="postgres")


@contextmanager
def query_cursor(settings):
    """Never reuse the API or operator connection for generated SQL."""
    if settings.nl2sql_schema != "analytics":
        raise ValueError("Invalid analytics schema")
    with psycopg.connect(**settings.query_database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SET LOCAL ROLE healthcare_nl2sql_reader")
            cursor.execute("SET LOCAL statement_timeout = '5000ms'")
            cursor.execute("SET LOCAL search_path TO analytics, pg_catalog")
            yield cursor


def _schema_node(state: QueryState) -> QueryState:
    settings = get_settings()
    allowed = _allowed_tables()
    schema_name = settings.nl2sql_schema
    if not allowed:
        return {"error": "No NL-to-SQL tables are configured."}
    with query_cursor(settings) as cursor:
        cursor.execute(
            """
            SELECT table_name, column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = ANY(%s)
            ORDER BY table_name, ordinal_position
            """, (schema_name, sorted(allowed)),
        )
        rows = cursor.fetchall()
    if not rows:
        return {
            "error": (
                f"No approved analytics tables were found in schema '{schema_name}'. "
                "Run the raw load and dbt models, then verify NL2SQL_SCHEMA and "
                "NL2SQL_ALLOWED_TABLES."
            )
        }
    schema = "\n".join(
        f"{schema_name}.{table}.{column} ({dtype})"
        for table, column, dtype in rows
    )
    return {"schema": schema, "retry_count": state.get("retry_count", 0)}


def _generate_node(state: QueryState) -> QueryState:
    settings = get_settings()
    prompt = build_nl2sql_prompt(
        state.get("schema", ""),
        state["question"],
        state.get("validation_error", "none"),
    )
    payload = generate(prompt, settings)
    return {
        "sql": payload.get("response", "").strip(),
        "llm_metrics": {
            "model": settings.model_name,
            "prompt_version": NL2SQL_PROMPT_VERSION,
            "prompt_tokens": payload.get("prompt_eval_count"),
            "completion_tokens": payload.get("eval_count"),
            "total_duration_ms": (
                round(payload["total_duration"] / 1_000_000, 2)
                if payload.get("total_duration") is not None else None
            ),
        },
    }


def _validate_node(state: QueryState) -> QueryState:
    settings = get_settings()
    try:
        safe_sql = validate_sql(
            state.get("sql", ""),
            _allowed_tables(),
            allowed_schema=settings.nl2sql_schema,
        )
        return {"sql": safe_sql, "validation_error": ""}
    except (ValueError, sqlglot.errors.ParseError) as exc:
        return {
            "validation_error": str(exc),
            "retry_count": state.get("retry_count", 0) + 1,
        }


def _route_validation(state: QueryState) -> str:
    if not state.get("validation_error"):
        return "execute"
    if state.get("retry_count", 0) <= 1:
        return "generate"
    return "failed"


def _execute_node(state: QueryState) -> QueryState:
    settings = get_settings()
    safe_sql = validate_sql(state["sql"], _allowed_tables(), allowed_schema=settings.nl2sql_schema)
    with query_cursor(settings) as cursor:
        cursor.execute(safe_sql)
        columns = [item.name for item in cursor.description]
        rows = cursor.fetchmany(501)
    safe_rows = [
        jsonable_encoder(dict(zip(columns, row)))
        for row in rows[:500]
    ]
    return {"columns": columns, "rows": safe_rows}


def _failed_node(state: QueryState) -> QueryState:
    return {"error": state.get("validation_error", "SQL validation failed")}


def build_query_graph():
    graph = StateGraph(QueryState)
    graph.add_node("schema", _schema_node)
    graph.add_node("generate", _generate_node)
    graph.add_node("validate", _validate_node)
    graph.add_node("execute", _execute_node)
    graph.add_node("failed", _failed_node)
    graph.set_entry_point("schema")
    graph.add_conditional_edges(
        "schema",
        lambda state: "failed" if state.get("error") else "generate",
        {"generate": "generate", "failed": "failed"},
    )
    graph.add_edge("generate", "validate")
    graph.add_conditional_edges(
        "validate",
        _route_validation,
        {"generate": "generate", "execute": "execute", "failed": "failed"},
    )
    graph.add_edge("execute", END)
    graph.add_edge("failed", END)
    return graph.compile()


def run_nl2sql(question: str) -> dict[str, Any]:
    if not get_settings().enable_nl2sql:
        raise RuntimeError("NL-to-SQL is disabled")
    if not question.strip() or len(question) > 1500:
        raise ValueError("Question must contain between 1 and 1500 characters")
    result = build_query_graph().invoke({"question": question, "retry_count": 0})
    return {
        "sql": result.get("sql"),
        "columns": result.get("columns", []),
        "rows": result.get("rows", []),
        "error": result.get("error"),
        "llm_metrics": result.get("llm_metrics", {}),
    }
