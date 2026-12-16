"""LangGraph NL-to-SQL workflow with AST guardrails and read-only execution."""
from __future__ import annotations

from typing import TypedDict, Any

import psycopg
import requests
import sqlglot
from fastapi.encoders import jsonable_encoder
from langgraph.graph import END, StateGraph
from sqlglot import exp

from app.config import get_settings
from app.prompts import NL2SQL_PROMPT_VERSION, build_nl2sql_prompt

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
    return {name.strip().lower() for name in raw.split(",") if name.strip()}


def validate_sql(
    sql: str,
    allowed_tables: set[str],
    row_limit: int = 500,
    allowed_schema: str = "analytics",
) -> str:
    """Validate one SELECT against a strict table/schema/function allowlist."""
    if not sql or not sql.strip():
        raise ValueError("The generated SQL query is empty")
    statements = sqlglot.parse(sql, read="postgres")
    if len(statements) != 1 or statements[0] is None:
        raise ValueError("Exactly one SQL statement is required")

    tree = statements[0]
    if not isinstance(tree, exp.Select):
        raise ValueError("Only read-only SELECT statements are permitted")
    if tree.args.get("into") is not None:
        raise ValueError("SELECT INTO is not permitted")
    if tree.args.get("locks"):
        raise ValueError("Row-locking clauses are not permitted")

    approved = {name.lower() for name in allowed_tables}
    cte_names = {
        cte.alias_or_name.lower()
        for cte in tree.find_all(exp.CTE)
        if cte.alias_or_name
    }
    physical_tables = []
    for table in tree.find_all(exp.Table):
        if table.name.lower() in cte_names:
            continue
        if table.catalog:
            raise ValueError("Cross-database table references are not permitted")
        if table.db and table.db.lower() != allowed_schema.lower():
            raise ValueError("Query references a schema outside the approved analytics schema")
        if table.name.lower() not in approved:
            raise ValueError("Query references a table outside the approved analytics allowlist")
        physical_tables.append(table)

    if not physical_tables:
        raise ValueError("Query must read from an approved analytics table")

    for function in tree.find_all(exp.Func):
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


def _schema_node(state: QueryState) -> QueryState:
    settings = get_settings()
    allowed = _allowed_tables()
    schema_name = settings.nl2sql_schema
    if not allowed:
        return {"error": "No NL-to-SQL tables are configured."}
    with psycopg.connect(**settings.database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL ROLE healthcare_nl2sql_reader")
            cursor.execute(
                """
                SELECT table_name, column_name, data_type
                FROM information_schema.columns
                WHERE table_schema = %s AND table_name = ANY(%s)
                ORDER BY table_name, ordinal_position
                """,
                (schema_name, sorted(allowed)),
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
    response = requests.post(
        f"{settings.ollama_base_url.rstrip('/')}/api/generate",
        json={"model": settings.model_name, "prompt": prompt, "stream": False},
        timeout=90,
    )
    response.raise_for_status()
    payload = response.json()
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
    schema_name = settings.nl2sql_schema.replace('"', '""')
    with psycopg.connect(**settings.database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            # This must be the first statement in the transaction.
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SET LOCAL ROLE healthcare_nl2sql_reader")
            cursor.execute("SET LOCAL statement_timeout = '5000ms'")
            cursor.execute(f'SET LOCAL search_path TO "{schema_name}"')
            cursor.execute(state["sql"])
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
