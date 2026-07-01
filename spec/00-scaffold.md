# c2db — Scaffold Spec

## Purpose

c2db is an example Databricks App that helps BI/SQL developers migrate SQL
queries onto Databricks. A user pastes a query from a source system (e.g.
Teradata, Oracle) and tool (e.g. Power BI, Tableau); the app applies
customer-specific conversion rules, emits a formatted Databricks-SQL query,
validates it against a real SQL Warehouse, and — on failure — uses an AI agent
to help diagnose.

This document specifies the **scaffold only**: how we stand the project up on
top of `apx`, the core technologies, the structure apx gives us, and where our
own code lives. Feature behavior (rule semantics, agent prompts, UI polish) is
specified in later spec docs.

## Foundation: apx

We scaffold and build c2db on top of **apx** — Databricks Solutions' toolkit for
building Databricks Apps (https://github.com/databricks-solutions/apx). apx
gives us a production-ready, AI-friendly full-stack template plus a CLI for the
dev/build/deploy lifecycle. We do **not** hand-roll the FastAPI/React wiring;
we use what apx generates and add our engine, validation, and agent on top.

### What apx provides

- **Backend:** FastAPI + Pydantic + `databricks-sdk`, served by uvicorn.
- **Frontend:** React + TypeScript + Vite + TanStack Router + Tailwind +
  shadcn/ui. The backend serves the built frontend at `/` and the API at
  `/api`. A typed API client is **auto-generated from the OpenAPI schema** —
  routes just need `response_model` and `operation_id`.
- **Package management:** `uv` for Python, `bun` for frontend (both driven via
  apx; never use pip).
- **Dependency injection:** typed FastAPI dependencies via a `Dependencies`
  class — `Dependencies.Client` (app service principal), `Dependencies.UserClient`
  (on-behalf-of user), `Dependencies.Config`, and (with the SQL addon)
  `Dependencies.Sql`.
- **SQL Warehouse addon (`sql`):** a `SqlDependency` wrapping the SDK's
  `StatementExecutionAPI`, bound to a warehouse via the `DATABRICKS_SQL_WAREHOUSE_ID`
  env var. This is the backbone of our validation layer.
- **Deployment:** a Databricks Asset Bundle (`databricks.yml`). `apx build`
  compiles frontend assets + a Python wheel into `.build`; `databricks bundle
  deploy -p <profile>` ships it to the workspace.
- **Claude Code integration (`claude` addon):** installs `CLAUDE.md`, apx skills
  under `.claude/skills/apx/`, and an apx MCP server (`.mcp.json`) exposing
  tools like `dev start`, `check`, `refresh_openapi`, `routes`, `add_component`,
  and Databricks SDK `docs` search.

### apx CLI commands we use

| Command            | Purpose                                              |
| ------------------ | ---------------------------------------------------- |
| `apx init`         | Scaffold the project (interactive or `--addons`)     |
| `apx dev start`    | Run backend + frontend + OpenAPI watcher (detached)  |
| `apx dev check`    | Type-check Python (ty) + TypeScript (tsc)            |
| `apx dev logs`     | View/follow dev server logs                          |
| `apx build`        | Build frontend + wheel into `.build` for deploy      |
| `apx components add`| Add a shadcn/ui component                           |
| `apx upgrade`      | Self-update apx                                       |

## Chosen apx configuration

- **App name / slug:** `c2db`.
- **Addons:** `ui`, `sql`, `claude`.
  - `ui` — the React frontend (required for our web UI).
  - `sql` — SQL Warehouse query API (our validation layer).
  - `claude` — Claude Code rules + MCP for our own dev workflow.
  - We skip `sidebar` (Phase 1 is a single paste→output page) and `lakebase`
    (no app database needed yet).
- **Init command:**
  ```bash
  apx init --name c2db --addons=ui,sql,claude .
  ```

## Stack summary

| Layer            | Choice                                                        |
| ---------------- | ------------------------------------------------------------ |
| Scaffold/CLI     | apx                                                          |
| Runtime / host   | Databricks App (deployed to an FEVM workspace via DAB)       |
| Backend          | Python 3.11+, FastAPI, Pydantic, databricks-sdk, uvicorn    |
| SQL analysis     | sqlglot (parse / transform / transpile) — **we add this**   |
| Conversion rules | Python rule classes over the sqlglot AST — **we add this**  |
| Warehouse access | apx `sql` addon (`StatementExecutionAPI` + warehouse id)    |
| AI diagnosis     | Databricks FMAPI via `databricks-sdk` serving endpoints     |
| Frontend         | React + TS + Vite + TanStack Router + shadcn/ui (apx `ui`)  |
| Pkg management   | uv (Python), bun (frontend) — via apx                        |
| Deployment       | Databricks Asset Bundle (`databricks.yml`) + `apx build`     |

## Project structure (apx layout + our additions)

apx generates `src/c2db/` with `backend/` and `ui/`. Our engine, validation
glue, and agent live inside the backend package:

```
c2db/
├── spec/                          # specs (this folder)
├── pyproject.toml                 # apx metadata, deps (we add: sqlglot)
├── databricks.yml                 # Asset Bundle for deploy: app command + env (apx)
├── targets/                       # deploy targets (included by databricks.yml)
│   └── dev.yml.example            # template for targets/dev.yml (gitignored): host + vars
├── .env                           # DATABRICKS_SQL_WAREHOUSE_ID, FMAPI endpoint
├── .mcp.json / CLAUDE.md          # apx claude addon
└── src/c2db/
    ├── backend/
    │   ├── app.py                 # create_app(routers=[router]) (apx)
    │   ├── router.py              # OUR routes: /convert /validate /diagnose
    │   ├── models.py              # Pydantic In/Out models (3-model pattern)
    │   ├── core/                  # apx DI, config, static serving, sql dep
    │   ├── engine/                # OUR conversion engine
    │   │   ├── pipeline.py        # parse → rules → transpile → format
    │   │   ├── formatter.py       # pretty-print Databricks SQL
    │   │   └── rules/
    │   │       ├── base.py        # Rule interface: apply(ast, ctx) -> ast
    │   │       └── registry.py    # rule discovery / ordering
    │   ├── validation/            # OUR validation glue over Dependencies.Sql
    │   │   └── warehouse.py       # dry-run (EXPLAIN) + execute (LIMIT) modes
    │   └── agent/                 # OUR diagnose agent
    │       └── diagnose.py        # FMAPI client behind a provider interface
    └── ui/                        # React app (apx): routes/, components/, lib/
        └── routes/index.tsx       # paste box → output → validate → diagnose
└── tests/
    └── engine/                    # rule unit tests (input SQL -> expected SQL)
```

## API surface (Phase 1)

Routes live in `src/c2db/backend/router.py`; each declares `response_model` and
`operation_id` so apx generates typed frontend hooks.

- `POST /api/convert` — `{ sql, source_dialect }` → `{ converted_sql, applied_rules[], warnings[] }`
- `POST /api/validate` — `{ sql, mode: "dry_run"|"execute" }` → `{ ok, errors[], details }`
  (uses `Dependencies.Sql`)
- `POST /api/diagnose` — `{ sql, error }` → `{ explanation, suggested_sql }`
  (uses FMAPI serving endpoint)

## Conversion engine contract

- A **Rule** is a class implementing `apply(ast, context) -> ast` plus metadata
  (id, description). Rules are ordered by the registry and run sequentially over
  the parsed AST.
- The **pipeline** is: `sqlglot.parse_one(sql, read=source_dialect)` →
  ordered rules → generate to Databricks dialect → format.
- Phase 1 ships a small built-in example set (rename mapping, collation/trim
  handling, qualify columns in subqueries). Rule *semantics* are a later spec.
- The engine is pure Python and has no apx/Databricks dependency, so it is unit
  tested in isolation under `tests/engine/`.

## How to proceed

1. **Install prerequisites** — apx CLI (install script), Databricks CLI with a
   configured profile, and a target FEVM workspace + SQL Warehouse (note its
   warehouse id) and an FMAPI serving endpoint name.
2. **Scaffold** — run `apx init --name c2db --addons=ui,sql,claude .` in the
   repo root. Confirm `apx dev start` runs the stock app locally.
3. **Add engine deps** — add `sqlglot` to `pyproject.toml` dependencies.
4. **Engine skeleton** — `Rule` base + registry + pipeline doing a pass-through
   sqlglot transpile (no real rules yet) + formatter; unit test the pass-through.
5. **Backend routes** — implement `/convert` (wired to the pipeline), then
   `/validate` (stub), `/diagnose` (stub) with proper models + operation ids.
6. **Frontend** — paste box on `routes/index.tsx` calling the generated
   `convert` hook; show formatted output; placeholder validate/diagnose panels.
7. **Validation** — implement `warehouse.py` dry-run (EXPLAIN) over
   `Dependencies.Sql`, then full execution (LIMIT-wrapped) behind the `mode` flag.
8. **Agent** — implement the FMAPI provider behind the diagnose interface.
9. **Deploy** — `apx build` then `databricks bundle deploy -p <profile>` to the
   FEVM workspace.

Each later spec doc (`01-...`, `02-...`) details one of these areas. Build the
scaffold (steps 1–6) before writing deep feature code.

## Open questions (resolve in later specs)

- Exact source dialects to support first (Teradata and Oracle assumed).
- Rule-set selection/config mechanism (per-customer packaging).
- Warehouse auth: app service principal (`Dependencies.Client`) vs. on-behalf-of
  user (`Dependencies.UserClient`) for running validation.
- FMAPI endpoint choice and the diagnose-agent prompt design (and whether to use
  apx's `@ai-elements` shadcn registry for the chat UI).
