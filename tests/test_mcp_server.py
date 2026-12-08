"""
Unit tests for server/mcp_sqlite_server.py.
Verifies MCP tool listing, schema inspection, read-only queries, automatic LIMIT 100,
SQL injection / write blocking, and JSON-RPC 2.0 protocol responses.
"""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from data.build_sample_db import create_sample_database
from server.mcp_sqlite_server import (
    handle_jsonrpc_message,
    tool_describe_schema,
    tool_list_tables,
    tool_run_read_only_query,
    validate_and_prepare_read_only_sql,
)


class TestMcpSqliteServer(unittest.TestCase):
    """Test suite for read-only SQLite MCP server and guardrails."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_wdw.db"
        create_sample_database(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_list_tables_returns_wdw_tables(self) -> None:
        result = tool_list_tables(db_path=self.db_path)
        table_names = {item["name"] for item in result["tables"]}
        self.assertEqual(table_names, {"parks", "attractions", "wait_snapshots"})

    def test_describe_schema_returns_columns_and_foreign_keys(self) -> None:
        schema = tool_describe_schema("wait_snapshots", db_path=self.db_path)
        col_names = [c["name"] for c in schema["columns"]]
        self.assertIn("wait_minutes", col_names)
        self.assertIn("status", col_names)
        self.assertEqual(schema["foreign_keys"][0]["to_table"], "attractions")

    def test_select_query_auto_appends_limit_100(self) -> None:
        sql = "SELECT name FROM attractions WHERE entity_type = 'ATTRACTION'"
        res = tool_run_read_only_query(sql, db_path=self.db_path)
        self.assertIn("LIMIT 100", res["executed_sql"])
        self.assertGreater(res["row_count"], 0)

    def test_select_query_preserves_existing_limit(self) -> None:
        sql = "SELECT name FROM attractions LIMIT 3"
        res = tool_run_read_only_query(sql, db_path=self.db_path)
        self.assertEqual(res["executed_sql"], "SELECT name FROM attractions LIMIT 3")
        self.assertEqual(res["row_count"], 3)

    def test_blocks_write_and_ddl_statements(self) -> None:
        dangerous_queries = [
            "DROP TABLE attractions",
            "DELETE FROM wait_snapshots",
            "UPDATE attractions SET name = 'Hacked'",
            "INSERT INTO parks VALUES ('x', 'Fake Park', 'FP')",
            "ALTER TABLE parks ADD COLUMN extra TEXT",
            "ATTACH DATABASE '/tmp/other.db' AS other",
        ]
        for query in dangerous_queries:
            is_valid, msg, _ = validate_and_prepare_read_only_sql(query)
            self.assertFalse(is_valid, f"Expected query to be blocked: {query}")
            self.assertIn("Blocked", msg)

    def test_blocks_multi_statement_semicolon_injection(self) -> None:
        injected = "SELECT * FROM parks; DROP TABLE parks;"
        is_valid, msg, _ = validate_and_prepare_read_only_sql(injected)
        self.assertFalse(is_valid)
        self.assertIn("Semicolons", msg)

    def test_jsonrpc_initialize_and_tools_call(self) -> None:
        init_resp = handle_jsonrpc_message(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            db_path=self.db_path,
        )
        self.assertEqual(init_resp["id"], 1)
        self.assertIn("serverInfo", init_resp["result"])

        call_resp = handle_jsonrpc_message(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "run_read_only_query",
                    "arguments": {
                        "sql": "SELECT COUNT(*) AS total_parks FROM parks"
                    },
                },
            },
            db_path=self.db_path,
        )
        self.assertFalse(call_resp["result"]["isError"])
        payload = json.loads(call_resp["result"]["content"][0]["text"])
        self.assertEqual(payload["rows"][0]["total_parks"], 4)

    def test_database_remains_unmodified_after_blocked_attempt(self) -> None:
        resp = handle_jsonrpc_message(
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {
                    "name": "run_read_only_query",
                    "arguments": {"sql": "DELETE FROM parks"},
                },
            },
            db_path=self.db_path,
        )
        self.assertTrue(resp["result"]["isError"])

        conn = sqlite3.connect(self.db_path)
        count = conn.execute("SELECT COUNT(*) FROM parks").fetchone()[0]
        conn.close()
        self.assertEqual(count, 4)


if __name__ == "__main__":
    unittest.main()
