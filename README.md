# Safe Read-Only SQLite MCP Server & Browser Protocol Simulator

A zero-cost ($0/month), zero-backend **Model Context Protocol (MCP)** server in Python (`JSON-RPC 2.0` over `stdio`) for safe, read-only SQLite access, paired with an interactive browser-based **MCP Protocol Simulator** hosted on GitHub Pages using WebAssembly (`sql.js`).

This repository connects directly to the Walt Disney World attraction wait-time database schema (`parks`, `attractions`, `wait_snapshots`) and ships with `data/wdw_sample.db` so you can test queries and security guardrails immediately.

---

## Problem -> Approach -> Engineering Trade-offs

### The Problem
AI agents that can run raw SQL against a database create serious risks:
* A buggy or prompt-injected agent could run `DROP TABLE`, `DELETE`, `UPDATE`, or `INSERT` and destroy data.
* Multi-statement SQL strings (such as `SELECT 1; DROP TABLE attractions;`) can sneak dangerous commands past weak checks.
* Exposing a live cloud database directly to public website visitors creates security and hosting cost problems.

### The Approach
1. **Strict Read-Only SQLite Connection:** `server/mcp_sqlite_server.py` opens the database using SQLite URI read-only mode (`file:/path/to/db.sqlite?mode=ro` with `uri=True`). Even if a write statement somehow bypassed text checks, the SQLite engine rejects writes at the file-system/connection layer.
2. **SQL Guardrails + Auto-Limit:** The `run_read_only_query` tool rejects multi-statement queries containing semicolons (`;`), blocks write or administrative keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `ATTACH`, `DETACH`, `CREATE`, `REPLACE`, `VACUUM`, `REINDEX`, `PRAGMA`), requires queries to start with `SELECT` or `WITH` (after stripping comments), and automatically appends `LIMIT 100` if no `LIMIT` is present.
3. **Browser WebAssembly Simulator:** `docs/mcp_sandbox.js` loads `sql.js` (SQLite compiled to WebAssembly) in the visitor's browser with a sample WDW dataset so visitors can click sample agent prompts, see JSON-RPC 2.0 tool calls, and test SQL injection blocks for free.

### Engineering Trade-offs
* **Read-Only URI + Guardrails vs. Read-Write SQL Agent:** A read-write agent can modify records, which is useful for transactional apps but dangerous for analytics or untrusted prompts. Read-only mode + query guardrails makes data exploration safe by default at the cost of not supporting writes through MCP.
* **WebAssembly (`sql.js`) Browser Sandbox vs. Live Cloud Server:** Running `sql.js` in the browser costs **$0/month** and requires zero backend servers, though the browser sandbox uses an in-memory sample dataset rather than live external file commits. Your local Python server (`server/mcp_sqlite_server.py`) connects to the real SQLite file on disk.
* **JSON-RPC 2.0 over `stdio` vs. Remote HTTP Server:** `stdio` works locally with standard MCP clients with zero port configuration or authentication overhead, while HTTP hosting would require a running server process.

---

## Architecture & JSON-RPC MCP Tool Boundary

### Mermaid Diagram
```mermaid
flowchart LR
    AGENT[AI Agent / Host] -->|Natural Language Request| CLIENT[MCP Client]
    CLIENT -->|JSON-RPC 2.0 over stdio\ntools/list & tools/call| SERVER[mcp_sqlite_server.py\nGuardrails + LIMIT 100]
    SERVER -->|sqlite3 URI mode=ro| DB[(data/wdw_sample.db\nRead-Only SQLite)]
    DB -->|Rows / Schema| SERVER
    SERVER -->|JSON-RPC 2.0 Result or Error| CLIENT
    CLIENT -->|Structured Tool Output| AGENT
```

+-------------------+      JSON-RPC 2.0 (stdio)      +-----------------------------+
| AI Agent / Client | --------------------------------> | server/mcp_sqlite_server.py |
| (Prompts & Tools) |                                 |  - list_tables              |
+-------------------+                                 |  - describe_schema          |
          ^                                           |  - run_read_only_query      |
          |                                           |    (Blocks writes & ';',    |
          | Structured JSON Response                  |     adds LIMIT 100)         |
          +-------------------------------------------+--------------+--------------+
                                                                   |
                                                       sqlite3 (?mode=ro, uri=True)
                                                                   v
                                                        +---------------------+
                                                        | data/wdw_sample.db  |
                                                        | (Read-Only SQLite3) |
                                                        +---------------------+
