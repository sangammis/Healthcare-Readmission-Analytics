"""LangGraph NL-to-SQL workflow with deterministic validation and read-only execution."""
from __future__ import annotations
from typing import TypedDict, Any
import requests
import psycopg
import sqlglot
from sqlglot import exp
from fastapi.encoders import jsonable_encoder
from langgraph.graph import StateGraph, END
from app.config import get_settings

ALLOWED_FUNCTIONS = {"COUNT", "SUM", "AVG", "MIN", "MAX", "ROUND", "COALESCE", "DATE_TRUNC", "LOWER", "UPPER", "ABS"}

class QueryState(TypedDict, total=False):
    question: str
    schema: str
    sql: str
    validation_error: str
    retry_count: int
    rows: list[dict[str, Any]]
    columns: list[str]
    error: str

def validate_sql(sql: str, allowed_tables: set[str], row_limit: int = 500) -> str:
    statements = sqlglot.parse(sql, read="postgres")
    if len(statements) != 1 or statements[0] is None:
        raise ValueError("Exactly one SQL statement is required")
    tree = statements[0]
    if not isinstance(tree, exp.Select):
        raise ValueError("Only read-only SELECT statements are permitted")
    tables = {table.name.lower() for table in tree.find_all(exp.Table)}
    if not tables or not tables.issubset({name.lower() for name in allowed_tables}):
        raise ValueError("Query references a table outside the approved analytics allowlist")
    for function in tree.find_all(exp.Func):
        name = (function.name if isinstance(function, exp.Anonymous) else function.sql_name()).upper()
        if name not in ALLOWED_FUNCTIONS:
            raise ValueError(f"SQL function is not approved: {name}")
    if tree.args.get("limit") is None:
        tree = tree.limit(row_limit)
    return tree.sql(dialect="postgres")

def _allowed_tables() -> set[str]:
    raw = get_settings().nl2sql_allowed_tables
    return {name.strip().lower() for name in raw.split(",") if name.strip()}

def _schema_node(state: QueryState) -> QueryState:
    allowed = _allowed_tables()
    if not allowed:
        return {"error": "No NL2SQL tables are configured."}
    with psycopg.connect(**get_settings().database_connection_kwargs()) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT table_name, column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = current_schema() AND table_name = ANY(%s) "
                "ORDER BY table_name, ordinal_position", (list(allowed),)
            )
            rows = cursor.fetchall()
    if not rows:
        return {"error": "No approved analytics tables are present in the current schema."}
    schema = "\n".join(f"{table}.{column} ({dtype})" for table, column, dtype in rows)
    return {"schema": schema, "retry_count": state.get("retry_count", 0)}

def _generate_node(state: QueryState) -> QueryState:
    settings = get_settings()
    prompt = (
        "Generate one PostgreSQL SELECT query only. Use only the supplied schema. "
        "Never use DDL, DML, system catalogs, comments, or unlisted tables. "
        "Return SQL only, without markdown. The query will be independently validated.\n"
        f"SCHEMA:\n{state.get('schema', '')}\nQUESTION:\n{state['question']}\n"
        f"PREVIOUS VALIDATION ERROR:\n{state.get('validation_error', 'none')}\nSQL:"
    )
    response = requests.post(
        f"{settings.ollama_base_url.rstrip('/')}/api/generate",
        json={"model": settings.model_name, "prompt": prompt, "stream": False}, timeout=90,
    )
    response.raise_for_status()
    return {"sql": response.json().get("response", "").strip()}

def _validate_node(state: QueryState) -> QueryState:
    try:
        safe_sql = validate_sql(state.get("sql", ""), _allowed_tables())
        return {"sql": safe_sql, "validation_error": ""}
    except Exception as exc:
        return {"validation_error": str(exc), "retry_count": state.get("retry_count", 0) + 1}

def _route_validation(state: QueryState) -> str:
    if not state.get("validation_error"):
        return "execute"
    if state.get("retry_count", 0) <= 1:
        return "generate"
    return "failed"

def _execute_node(state: QueryState) -> QueryState:
    settings = get_settings()
    with psycopg.connect(**settings.database_connection_kwargs()) as connection:
        connection.execute("SET TRANSACTION READ ONLY")
        connection.execute("SET LOCAL statement_timeout = '5000ms'")
        with connection.cursor() as cursor:
            cursor.execute(state["sql"])
            columns = [item.name for item in cursor.description]
            rows = cursor.fetchmany(501)
    safe_rows = [jsonable_encoder(dict(zip(columns, row))) for row in rows[:500]]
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
    graph.add_conditional_edges("schema", lambda state: "failed" if state.get("error") else "generate",
                                {"generate": "generate", "failed": "failed"})
    graph.add_edge("generate", "validate")
    graph.add_conditional_edges("validate", _route_validation,
                                {"generate": "generate", "execute": "execute", "failed": "failed"})
    graph.add_edge("execute", END)
    graph.add_edge("failed", END)
    return graph.compile()

def run_nl2sql(question: str) -> dict[str, Any]:
    if not question.strip() or len(question) > 1500:
        raise ValueError("Question must contain between 1 and 1500 characters")
    result = build_query_graph().invoke({"question": question, "retry_count": 0})
    return {"sql": result.get("sql"), "columns": result.get("columns", []),
            "rows": result.get("rows", []), "error": result.get("error")}
