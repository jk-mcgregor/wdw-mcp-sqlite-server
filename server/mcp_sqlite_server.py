"""
Safe Read-Only SQLite Model Context Protocol (MCP) Server.

Communicates over standard input/output (stdio) using JSON-RPC 2.0.
Opens the target SQLite database in strict read-only URI mode (file:...?mode=ro)
and enforces SQL safety rules on every query.

Exposed MCP Tools:
  1. list_tables        - Lists all user tables and views in the SQLite database.
  2. describe_schema    - Returns column names, data types, and foreign keys for a table.
  3. run_read_only_query - Validates and executes a single read-only SELECT/WITH query,
                          automatically capping results to LIMIT 100 if not specified.

Uses ONLY the Python 3 standard library.
"""

import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "wdw_sample.db"

# Keywords that indicate data modification, schema change, or administrative actions
FORBIDDEN_SQL_KEYWORDS = {
    "INSERT",
    "UPDATE",
    "DELETE",
    "DROP",
    "ALTER",
    "ATTACH",
    "DETACH",
    "CREATE",
    "REPLACE",
    "TRUNCATE",
    "VACUUM",
    "REINDEX",
    "PRAGMA",
    "BEGIN",
    "COMMIT",
    "ROLLBACK",
    "SAVEPOINT",
    "RELEASE",
}

MAX_AUTO_LIMIT = 100


def get_database_path() -> Path:
    """Resolves the SQLite database file path from WDW_MCP_DB_PATH or default."""
    env_path = os.environ.get("WDW_MCP_DB_PATH", "").strip()
    if env_path:
        return Path(env_path).expanduser().resolve()
    return DEFAULT_DB_PATH.resolve()


def open_readonly_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """
    Opens a SQLite connection in strict read-only URI mode: file:<path>?mode=ro.
    Raises FileNotFoundError if the database file does not exist.
    """
    target_path = (db_path or get_database_path()).resolve()
    if not target_path.exists():
        raise FileNotFoundError(f"SQLite database file not found: {target_path}")

    # Convert path to POSIX slashes for valid SQLite URI format
    posix_path = target_path.as_posix()
    # Handle Windows drive paths (e.g., C:/path/to/db.sqlite -> file:///C:/path/to/db.sqlite?mode=ro)
    if len(posix_path) >= 2 and posix_path[1] == ":":
        uri = f"file:///{posix_path}?mode=ro"
    else:
        uri = f"file://{posix_path}?mode=ro"

    conn = sqlite3.connect(uri, uri=True, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def strip_sql_comments(sql: str) -> str:
    """Removes single-line (--) and block (/* ... */) SQL comments cleanly."""
    # Remove block comments first
    no_block = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    # Remove line comments
    no_line = re.sub(r"--[^\r\n]*", " ", no_block)
    return no_line.strip()


def validate_and_prepare_read_only_sql(raw_sql: str) -> Tuple[bool, str, str]:
    """
    Validates that a SQL query is safe and read-only, and enforces a row limit.

    Returns:
      (is_valid, prepared_sql_or_error_message, guardrail_note)
    """
    if not isinstance(raw_sql, str) or not raw_sql.strip():
        return False, "Query must be a non-empty SQL string.", ""

    cleaned = strip_sql_comments(raw_sql)
    if not cleaned:
        return False, "Query contains only comments or whitespace.", ""

    # Block multiple SQL statements (any semicolon, even trailing, is disallowed
    # so chained statements like 'SELECT 1; DROP TABLE parks;' cannot pass)
    if ";" in cleaned:
        return (
            False,
            "Blocked: Semicolons (;) and multi-statement SQL queries are not permitted.",
            "",
        )

    # Check first keyword
    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", cleaned)
    if not tokens:
        return False, "Query does not contain valid SQL keywords.", ""

    first_keyword = tokens[0].upper()
    if first_keyword not in {"SELECT", "WITH"}:
        return (
            False,
            f"Blocked: Only read-only SELECT or WITH queries are allowed (found '{first_keyword}').",
            "",
        )

    # Scan all SQL words/identifiers against forbidden write/admin keywords
    upper_tokens = {tok.upper() for tok in tokens}
    blocked_found = sorted(upper_tokens.intersection(FORBIDDEN_SQL_KEYWORDS))
    if blocked_found:
        return (
            False,
            f"Blocked: Forbidden SQL keyword(s) detected: {', '.join(blocked_found)}.",
            "",
        )

    # Check if an outer LIMIT clause already exists
    has_limit = re.search(r"\bLIMIT\b\s+\d+", cleaned, flags=re.IGNORECASE) is not None
    if has_limit:
        return True, cleaned, "Existing LIMIT clause preserved."

    limited_sql = f"{cleaned} LIMIT {MAX_AUTO_LIMIT}"
    return True, limited_sql, f"Automatically appended LIMIT {MAX_AUTO_LIMIT} for safety."


# ---------------------------------------------------------------------------
# MCP Tool Implementations
# ---------------------------------------------------------------------------

def tool_list_tables(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Lists all tables and views in the SQLite database."""
    conn = open_readonly_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT name, type
            FROM sqlite_master
            WHERE type IN ('table', 'view')
              AND name NOT LIKE 'sqlite_%'
            ORDER BY type ASC, name ASC;
        """)
        rows = [dict(row) for row in cursor.fetchall()]
        return {
            "table_count": len(rows),
            "tables": rows,
        }
    finally:
        conn.close()


def tool_describe_schema(table_name: str, db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Returns column definitions and foreign keys for a given table."""
    if not isinstance(table_name, str) or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", table_name.strip()):
        raise ValueError("Invalid table_name. Use letters, numbers, and underscores only.")

    clean_table = table_name.strip()
    conn = open_readonly_connection(db_path)
    try:
        cursor = conn.cursor()

        # Verify table exists first
        cursor.execute(
            """
            SELECT name, sql
            FROM sqlite_master
            WHERE type IN ('table', 'view') AND name = ?;
            """,
            (clean_table,),
        )
        table_row = cursor.fetchone()
        if not table_row:
            raise ValueError(f"Table or view '{clean_table}' does not exist.")

        # Safe identifier quoting via double quotes after strict regex check
        cursor.execute(f'PRAGMA table_info("{clean_table}");')
        columns = [
            {
                "cid": col["cid"],
                "name": col["name"],
                "type": col["type"],
                "not_null": bool(col["notnull"]),
                "default_value": col["dflt_value"],
                "primary_key": bool(col["pk"]),
            }
            for col in cursor.fetchall()
        ]

        cursor.execute(f'PRAGMA foreign_key_list("{clean_table}");')
        foreign_keys = [
            {
                "from_column": fk["from"],
                "to_table": fk["table"],
                "to_column": fk["to"],
            }
            for fk in cursor.fetchall()
        ]

        return {
            "table_name": clean_table,
            "columns": columns,
            "foreign_keys": foreign_keys,
            "create_sql": table_row["sql"],
        }
    finally:
        conn.close()


def tool_run_read_only_query(sql: str, db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Validates and executes a read-only SQL query and returns rows."""
    is_valid, prepared_or_err, guardrail_note = validate_and_prepare_read_only_sql(sql)
    if not is_valid:
        raise PermissionError(prepared_or_err)

    conn = open_readonly_connection(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute(prepared_or_err)
        fetched = cursor.fetchall()

        columns = [desc[0] for desc in cursor.description] if cursor.description else []
        rows = [dict(row) for row in fetched]

        return {
            "executed_sql": prepared_or_err,
            "guardrail_note": guardrail_note,
            "row_count": len(rows),
            "columns": columns,
            "rows": rows,
        }
    except sqlite3.Error as exc:
        raise RuntimeError(f"SQLite execution error: {exc}") from exc
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# MCP Tool Definitions & JSON-RPC 2.0 Protocol Handler
# ---------------------------------------------------------------------------

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_tables",
        "description": "List all tables and views available in the read-only Walt Disney World SQLite database.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "describe_schema",
        "description": "Describe columns, types, primary keys, and foreign keys for a specific database table.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "table_name": {
                    "type": "string",
                    "description": "Name of the table to inspect (e.g., parks, attractions, wait_snapshots).",
                }
            },
            "required": ["table_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_read_only_query",
        "description": (
            "Execute a single read-only SQL SELECT or WITH query against the SQLite database. "
            "Write operations, semicolons, and multi-statement queries are blocked. "
            "Queries without an explicit LIMIT are automatically capped at 100 rows."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "sql": {
                    "type": "string",
                    "description": "A single read-only SQL SELECT or WITH query.",
                }
            },
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
]


def make_jsonrpc_response(msg_id: Any, result: Any) -> Dict[str, Any]:
    """Builds a standard JSON-RPC 2.0 success response."""
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "result": result,
    }


def make_jsonrpc_error(msg_id: Any, code: int, message: str, data: Optional[Any] = None) -> Dict[str, Any]:
    """Builds a standard JSON-RPC 2.0 error response."""
    err_obj: Dict[str, Any] = {
        "code": code,
        "message": message,
    }
    if data is not None:
        err_obj["data"] = data
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": err_obj,
    }


def handle_jsonrpc_message(message: Dict[str, Any], db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """
    Processes a single parsed JSON-RPC 2.0 message dictionary.
    Returns a response dict for requests, or None for notifications (messages without 'id').
    """
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return make_jsonrpc_error(message.get("id") if isinstance(message, dict) else None, -32600, "Invalid Request: expected JSON-RPC 2.0 object")

    method = message.get("method")
    msg_id = message.get("id")
    params = message.get("params") or {}

    if not isinstance(method, str):
        return make_jsonrpc_error(msg_id, -32600, "Invalid Request: 'method' must be a string")

    # Notifications have no 'id' field and expect no JSON-RPC response
    is_notification = "id" not in message

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {
                "tools": {},
            },
            "serverInfo": {
                "name": "wdw-readonly-sqlite-mcp",
                "version": "1.0.0",
            },
        }
        return None if is_notification else make_jsonrpc_response(msg_id, result)

    if method == "ping":
        return None if is_notification else make_jsonrpc_response(msg_id, {})

    if method == "tools/list":
        return None if is_notification else make_jsonrpc_response(msg_id, {"tools": MCP_TOOLS})

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}

        if not isinstance(arguments, dict):
            return make_jsonrpc_error(msg_id, -32602, "Invalid params: 'arguments' must be an object")

        try:
            if tool_name == "list_tables":
                payload = tool_list_tables(db_path=db_path)
            elif tool_name == "describe_schema":
                payload = tool_describe_schema(table_name=arguments.get("table_name", ""), db_path=db_path)
            elif tool_name == "run_read_only_query":
                payload = tool_run_read_only_query(sql=arguments.get("sql", ""), db_path=db_path)
            else:
                return make_jsonrpc_error(msg_id, -32601, f"Unknown tool: '{tool_name}'")

            return make_jsonrpc_response(
                msg_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(payload, indent=2),
                        }
                    ],
                    "isError": False,
                },
            )
        except Exception as exc:
            # Return MCP tool execution error payload so AI agents receive clear feedback
            return make_jsonrpc_response(
                msg_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": f"Tool execution blocked/failed: {exc}",
                        }
                    ],
                    "isError": True,
                },
            )

    return None if is_notification else make_jsonrpc_error(msg_id, -32601, f"Method not found: '{method}'")


def run_stdio_server(db_path: Optional[Path] = None) -> None:
    """Reads line-delimited JSON-RPC 2.0 messages from stdin and writes responses to stdout."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue

        try:
            parsed = json.loads(line)
        except json.JSONDecodeError as exc:
            err_resp = make_jsonrpc_error(None, -32700, f"Parse error: {exc}")
            sys.stdout.write(json.dumps(err_resp) + "\n")
            sys.stdout.flush()
            continue

        response = handle_jsonrpc_message(parsed, db_path=db_path)
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    run_stdio_server()
