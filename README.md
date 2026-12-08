# Safe Read-Only SQLite MCP Server & Browser Protocol Simulator

A zero-cost ($0/month), zero-backend **Model Context Protocol (MCP)** server in Python (`JSON-RPC 2.0` over `stdio`) for safe, read-only SQLite access, paired with an interactive browser-based **MCP Protocol Simulator** hosted on GitHub Pages using WebAssembly (`sql.js`).

This repository connects to the Walt Disney World attraction wait-time database schema (`parks`, `attractions`, `wait_snapshots`) and includes sample database generation and testing so queries and security guardrails can be verified immediately.

> **Disclaimer:** This is an independent educational and portfolio data engineering project. It is not affiliated with, endorsed by, or connected to The Walt Disney Company or any of its subsidiaries.

---

## Problem -> Approach -> Engineering Trade-offs

### The Problem
AI agents that can run raw SQL against a database create serious risks:
* A buggy or prompt-injected agent could run `DROP TABLE`, `DELETE`, `UPDATE`, or `INSERT` and destroy data.
* Multi-statement SQL strings (such as `SELECT 1; DROP TABLE attractions;`) can sneak dangerous commands past weak checks.
* Exposing a live cloud database directly to public website visitors creates security and hosting cost problems.

### The Approach
1. **Strict Read-Only SQLite Connection:** `server/mcp_sqlite_server.py` opens the database using SQLite URI read-only mode (`file:/path/to/db.sqlite?mode=ro` with `uri=True`). Even if a write statement somehow bypassed text checks, the SQLite engine rejects writes at the file-system/connection layer.
2. **SQL Guardrails + Auto-Limit:** The `run_read_only_query` tool rejects multi-statement queries containing semicolons (`;`), blocks write or administrative keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `ATTACH`, `DETACH`, `CREATE`, `REPLACE`, `TRUNCATE`, `VACUUM`, `REINDEX`, `PRAGMA`, transaction controls), requires queries to start with `SELECT` or `WITH` (after stripping comments), and automatically appends `LIMIT 100` if no `LIMIT` is present.
3. **Browser WebAssembly Simulator:** `docs/mcp_sandbox.js` loads `sql.js` (SQLite compiled to WebAssembly) in the visitor's browser with a sample WDW dataset so visitors can click sample agent prompts, see JSON-RPC 2.0 tool calls, and test SQL injection blocks for free.

### Engineering Trade-offs
* **Read-Only URI + Guardrails vs. Read-Write SQL Agent:** A read-write agent can modify records, which is useful for transactional apps but dangerous for analytics or untrusted prompts. Read-only mode + query guardrails makes data exploration safe by default at the cost of not supporting writes through MCP.
* **WebAssembly (`sql.js`) Browser Sandbox vs. Live Cloud Server:** Running `sql.js` in the browser costs **$0/month** and requires zero backend servers, though the browser sandbox uses an in-memory sample dataset rather than live external file commits. The local Python server (`server/mcp_sqlite_server.py`) connects to a SQLite file on disk.
* **JSON-RPC 2.0 over `stdio` vs. Remote HTTP Server:** `stdio` works locally with standard MCP clients with zero port configuration or authentication overhead, while HTTP hosting would require a running server process.

---

## Architecture & JSON-RPC MCP Tool Boundary

```mermaid
flowchart LR
    AGENT[AI Agent / Host] -->|Natural Language Request| CLIENT[MCP Client]
    CLIENT -->|JSON-RPC 2.0 over stdio\ntools/list & tools/call| SERVER[mcp_sqlite_server.py\nGuardrails + LIMIT 100]
    SERVER -->|sqlite3 URI mode=ro| DB[(SQLite DB\nRead-Only)]
    DB -->|Rows / Schema| SERVER
    SERVER -->|JSON-RPC 2.0 Result or Error| CLIENT
    CLIENT -->|Structured Tool Output| AGENT
```

### Exposed MCP Tools
* `list_tables`: Lists user tables and views in the SQLite database.
* `describe_schema`: Inspects column definitions, primary keys, and foreign keys for a specified table.
* `run_read_only_query`: Validates read-only SQL (`SELECT` or `WITH`), enforces `LIMIT 100` when omitted, and returns query rows.

---

## Quick Start & Verification

### 1. Build Sample DB & Run Unit Tests
```bash
python3 data/build_sample_db.py
pytest
```

### 2. Example MCP Client Configuration (`stdio`)
Set `WDW_MCP_DB_PATH` if pointing to a custom SQLite file path (otherwise it defaults to `data/wdw_sample.db`):

```json
{
  "mcpServers": {
    "wdw-readonly-sqlite": {
      "command": "python",
      "args": ["server/mcp_sqlite_server.py"],
      "env": {
        "WDW_MCP_DB_PATH": "/absolute/path/to/your/database.db"
      }
    }
  }
}
```
