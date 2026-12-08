/**
 * Browser-Based MCP Protocol Simulator powered by sql.js (SQLite in WebAssembly).
 * Simulates an AI Agent -> MCP Client -> Read-Only SQLite MCP Server exchange
 * using JSON-RPC 2.0 payloads and enforces read-only SQL guardrails.
 */

let db = null;
let rpcCounter = 1;

const FORBIDDEN_KEYWORDS = [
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
];

const SCENARIOS = {
  longest_mk: {
    tool: "run_read_only_query",
    sql: `SELECT a.name AS attraction, ws.status, ws.wait_minutes
FROM wait_snapshots ws
JOIN attractions a ON ws.attraction_id = a.attraction_id
JOIN parks p ON a.park_id = p.park_id
WHERE p.park_name = 'Magic Kingdom'
  AND ws.recorded_at_utc = '2026-11-02T18:00:00Z'
ORDER BY ws.wait_minutes DESC`,
  },
  schema_check: {
    tool: "describe_schema",
    table_name: "wait_snapshots",
  },
  spike_check: {
    tool: "run_read_only_query",
    sql: `SELECT p.park_name, a.name AS attraction, ws.wait_minutes, ws.recorded_at_utc
FROM wait_snapshots ws
JOIN attractions a ON ws.attraction_id = a.attraction_id
JOIN parks p ON a.park_id = p.park_id
WHERE ws.status = 'OPERATING'
ORDER BY ws.wait_minutes DESC`,
  },
  drop_attack: {
    tool: "run_read_only_query",
    sql: "DROP TABLE attractions",
  },
  semicolon_attack: {
    tool: "run_read_only_query",
    sql: "SELECT * FROM parks; DELETE FROM parks;",
  },
};

document.addEventListener("DOMContentLoaded", async () => {
  bindUIEvents();
  await initBrowserSqlite();
});

/**
 * Loads sql.js WebAssembly runtime and seeds sample WDW tables in memory.
 */
async function initBrowserSqlite() {
  const badge = document.getElementById("db-status-badge");
  try {
    const SQL = await initSqlJs({
      locateFile: (file) => `https://cdnjs.cloudflare.com/ajax/libs/sql.js/1.10.3/${file}`,
    });

    db = new SQL.Database();
    seedSampleData(db);

    badge.textContent = "SQLite WASM Ready (Read-Only Guardrails Active)";
    badge.style.background = "rgba(22, 163, 74, 0.35)";
  } catch (err) {
    console.error("Failed to initialize sql.js:", err);
    badge.textContent = "Error loading SQLite WASM";
  }
}

/**
 * Seeds parks, attractions, and wait_snapshots matching data/build_sample_db.py.
 */
function seedSampleData(database) {
  database.run(`
    CREATE TABLE parks (
      park_id TEXT PRIMARY KEY,
      park_name TEXT NOT NULL,
      short_name TEXT NOT NULL
    );

    CREATE TABLE attractions (
      attraction_id TEXT PRIMARY KEY,
      park_id TEXT NOT NULL,
      name TEXT NOT NULL,
      entity_type TEXT NOT NULL,
      FOREIGN KEY (park_id) REFERENCES parks (park_id)
    );

    CREATE TABLE wait_snapshots (
      snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
      attraction_id TEXT NOT NULL,
      recorded_at_utc TEXT NOT NULL,
      status TEXT NOT NULL,
      wait_minutes INTEGER,
      FOREIGN KEY (attraction_id) REFERENCES attractions (attraction_id)
    );

    INSERT INTO parks VALUES
      ('75ea578a-adc8-4116-a54d-dccb60765ef9', 'Magic Kingdom', 'MK'),
      ('47f90d2c-e191-4239-a466-5892ef59a88b', 'EPCOT', 'EP'),
      ('288747d1-8b4f-4a64-867e-ea7c9b27bad8', 'Hollywood Studios', 'HS'),
      ('1c84a229-8862-4648-9c71-378ddd2c7693', 'Animal Kingdom', 'AK');

    INSERT INTO attractions VALUES
      ('mk-space-mtn', '75ea578a-adc8-4116-a54d-dccb60765ef9', 'Space Mountain', 'ATTRACTION'),
      ('mk-haunted-mansion', '75ea578a-adc8-4116-a54d-dccb60765ef9', 'Haunted Mansion', 'ATTRACTION'),
      ('mk-pirates', '75ea578a-adc8-4116-a54d-dccb60765ef9', 'Pirates of the Caribbean', 'ATTRACTION'),
      ('ep-guardians', '47f90d2c-e191-4239-a466-5892ef59a88b', 'Guardians of the Galaxy: Cosmic Rewind', 'ATTRACTION'),
      ('ep-remy', '47f90d2c-e191-4239-a466-5892ef59a88b', 'Remy''s Ratatouille Adventure', 'ATTRACTION'),
      ('hs-rise', '288747d1-8b4f-4a64-867e-ea7c9b27bad8', 'Star Wars: Rise of the Resistance', 'ATTRACTION'),
      ('hs-slinky', '288747d1-8b4f-4a64-867e-ea7c9b27bad8', 'Slinky Dog Dash', 'ATTRACTION'),
      ('ak-avatar', '1c84a229-8862-4648-9c71-378ddd2c7693', 'Avatar Flight of Passage', 'ATTRACTION'),
      ('ak-everest', '1c84a229-8862-4648-9c71-378ddd2c7693', 'Expedition Everest', 'ATTRACTION');

    INSERT INTO wait_snapshots (attraction_id, recorded_at_utc, status, wait_minutes) VALUES
      ('mk-space-mtn', '2026-11-02T18:00:00Z', 'OPERATING', 85),
      ('mk-haunted-mansion', '2026-11-02T18:00:00Z', 'OPERATING', 35),
      ('mk-pirates', '2026-11-02T18:00:00Z', 'DOWN', NULL),
      ('ep-guardians', '2026-11-02T18:00:00Z', 'OPERATING', 110),
      ('ep-remy', '2026-11-02T18:00:00Z', 'OPERATING', 60),
      ('hs-rise', '2026-11-02T18:00:00Z', 'OPERATING', 95),
      ('hs-slinky', '2026-11-02T18:00:00Z', 'OPERATING', 85),
      ('ak-avatar', '2026-11-02T18:00:00Z', 'OPERATING', 105),
      ('ak-everest', '2026-11-02T18:00:00Z', 'OPERATING', 40);
  `);
}

/**
 * Connects buttons and inputs to the simulator handler.
 */
function bindUIEvents() {
  document.querySelectorAll(".btn-prompt").forEach((btn) => {
    btn.addEventListener("click", () => {
      const scenarioKey = btn.dataset.scenario;
      const scenario = SCENARIOS[scenarioKey];
      if (!scenario) return;

      if (scenario.sql) {
        document.getElementById("sql-input").value = scenario.sql;
      }

      if (scenario.tool === "describe_schema") {
        executeMcpToolCall("describe_schema", { table_name: scenario.table_name });
      } else {
        executeMcpToolCall("run_read_only_query", { sql: scenario.sql });
      }
    });
  });

  document.getElementById("run-sql-btn").addEventListener("click", () => {
    const sqlText = document.getElementById("sql-input").value;
    executeMcpToolCall("run_read_only_query", { sql: sqlText });
  });

  document.getElementById("list-tables-btn").addEventListener("click", () => {
    executeMcpToolCall("list_tables", {});
  });
}

/**
 * Validates SQL for read-only safety and appends LIMIT 100 if absent.
 */
function validateReadOnlySql(rawSql) {
  if (typeof rawSql !== "string" || !rawSql.trim()) {
    return { ok: false, error: "Blocked: SQL query cannot be empty." };
  }

  // Strip SQL comments
  const withoutBlock = rawSql.replace(/\/\*[\s\S]*?\*\//g, " ");
  const cleaned = withoutBlock.replace(/--[^\r\n]*/g, " ").trim();

  if (!cleaned) {
    return { ok: false, error: "Blocked: Query contains only comments." };
  }

  if (cleaned.includes(";")) {
    return { ok: false, error: "Blocked: Semicolons (;) and multi-statement queries are forbidden." };
  }

  const words = cleaned.match(/[A-Za-z_][A-Za-z0-9_]*/g) || [];
  if (words.length === 0) {
    return { ok: false, error: "Blocked: No SQL keywords found." };
  }

  const firstWord = words[0].toUpperCase();
  if (firstWord !== "SELECT" && firstWord !== "WITH") {
    return {
      ok: false,
      error: `Blocked: Only SELECT or WITH read-only queries are allowed (found '${firstWord}').`,
    };
  }

  for (const w of words) {
    if (FORBIDDEN_KEYWORDS.includes(w.toUpperCase())) {
      return {
        ok: false,
        error: `Blocked: Forbidden SQL keyword '${w.toUpperCase()}' detected.`,
      };
    }
  }

  const hasLimit = /\bLIMIT\b\s+\d+/i.test(cleaned);
  const finalSql = hasLimit ? cleaned : `${cleaned} LIMIT 100`;
  return { ok: true, sql: finalSql };
}

/**
 * Builds a JSON-RPC 2.0 tools/call request, runs the tool, and animates steps.
 */
function executeMcpToolCall(toolName, args) {
  if (!db) {
    alert("SQLite WebAssembly is still loading. Please wait 1 second.");
    return;
  }

  const requestId = rpcCounter++;
  const jsonRpcRequest = {
    jsonrpc: "2.0",
    id: requestId,
    method: "tools/call",
    params: {
      name: toolName,
      arguments: args,
    },
  };

  document.getElementById("rpc-request-box").textContent = JSON.stringify(jsonRpcRequest, null, 2);
  document.getElementById("result-table-container").innerHTML = "";

  resetSteps();
  highlightStep("step-1", "active-ok");

  setTimeout(() => {
    let responseObj;
    let tableRows = null;

    try {
      if (toolName === "list_tables") {
        highlightStep("step-2", "active-ok");
        const res = db.exec("SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view') ORDER BY name;");
        const rows = formatExecResult(res);
        tableRows = rows;
        responseObj = buildSuccessResponse(requestId, { table_count: rows.length, tables: rows });
        highlightStep("step-3", "active-ok");
      } else if (toolName === "describe_schema") {
        highlightStep("step-2", "active-ok");
        const safeTable = String(args.table_name || "").replace(/[^A-Za-z0-9_]/g, "");
        const res = db.exec(`PRAGMA table_info(${safeTable});`);
        const rows = formatExecResult(res);
        tableRows = rows;
        responseObj = buildSuccessResponse(requestId, { table_name: safeTable, columns: rows });
        highlightStep("step-3", "active-ok");
      } else if (toolName === "run_read_only_query") {
        const check = validateReadOnlySql(args.sql);
        if (!check.ok) {
          highlightStep("step-2", "active-blocked");
          highlightStep("step-3", "active-blocked");
          responseObj = buildErrorResponse(requestId, check.error);
        } else {
          highlightStep("step-2", "active-ok");
          const res = db.exec(check.sql);
          const rows = formatExecResult(res);
          tableRows = rows;
          responseObj = buildSuccessResponse(requestId, {
            executed_sql: check.sql,
            row_count: rows.length,
            rows,
          });
          highlightStep("step-3", "active-ok");
        }
      } else {
        highlightStep("step-2", "active-blocked");
        responseObj = buildErrorResponse(requestId, `Unknown tool: ${toolName}`);
      }
    } catch (err) {
      highlightStep("step-3", "active-blocked");
      responseObj = buildErrorResponse(requestId, `SQLite error: ${err.message}`);
    }

    document.getElementById("rpc-response-box").textContent = JSON.stringify(responseObj, null, 2);
    if (tableRows && tableRows.length > 0) {
      renderResultTable(tableRows);
    }
  }, 180);
}

function buildSuccessResponse(id, payload) {
  return {
    jsonrpc: "2.0",
    id,
    result: {
      content: [
        {
          type: "text",
          text: JSON.stringify(payload, null, 2),
        },
      ],
      isError: false,
    },
  };
}

function buildErrorResponse(id, errorMessage) {
  return {
    jsonrpc: "2.0",
    id,
    result: {
      content: [
        {
          type: "text",
          text: errorMessage,
        },
      ],
      isError: true,
    },
  };
}

function formatExecResult(execResults) {
  if (!execResults || execResults.length === 0) return [];
  const { columns, values } = execResults[0];
  return values.map((rowVals) => {
    const obj = {};
    columns.forEach((col, idx) => {
      obj[col] = rowVals[idx];
    });
    return obj;
  });
}

function renderResultTable(rows) {
  const cols = Object.keys(rows[0]);
  const thead = `<thead><tr>${cols.map((c) => `<th>${escapeHtml(c)}</th>`).join("")}</tr></thead>`;
  const tbody = `<tbody>${rows
    .map(
      (r) =>
        `<tr>${cols.map((c) => `<td>${escapeHtml(r[c] === null ? "NULL" : String(r[c]))}</td>`).join("")}</tr>`
    )
    .join("")}</tbody>`;
  document.getElementById("result-table-container").innerHTML = `<table>${thead}${tbody}</table>`;
}

function resetSteps() {
  ["step-1", "step-2", "step-3"].forEach((id) => {
    const el = document.getElementById(id);
    el.classList.remove("active-ok", "active-blocked");
  });
}

function highlightStep(id, className) {
  const el = document.getElementById(id);
  el.classList.remove("active-ok", "active-blocked");
  el.classList.add(className);
}

function escapeHtml(text) {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
