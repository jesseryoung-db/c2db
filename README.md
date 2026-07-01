# c2db: SQL Migration Assistant

c2db is an example [Databricks App](https://docs.databricks.com/dev-tools/databricks-apps/index.html)
that helps BI/SQL developers migrate their SQL queries onto Databricks.

You paste a query from a source system (e.g. Teradata, Oracle) that ran in a
source tool (e.g. Power BI, Tableau), and c2db:

1. Converts it by parsing the SQL with [sqlglot](https://github.com/tobymao/sqlglot)
nd applying a pipeline of rules: dialect translation, customer-specific
able/column renames, collation/trim semantics, and best-practice fixes such
s fully-qualified columns in subqueries.
2. Formats the result as a Databricks-SQL query.
3. Validates it by running it against a Databricks SQL Warehouse and reporting
ny errors.
4. Diagnoses failures with an AI agent (Databricks Foundation Model API) that  
explains the error and suggests a fix.

## Tech stack

Built on [`apx`](https://github.com/databricks-solutions/apx), Databricks
Solutions' toolkit for building Databricks Apps.

- Backend: Python + [FastAPI](https://fastapi.tiangolo.com/) + `databricks-sdk`
- SQL engine: [sqlglot](https://github.com/tobymao/sqlglot) with a custom rule framework
- Frontend: React + TypeScript + Vite + [shadcn/ui](https://ui.shadcn.com/)
- API client: auto-generated TypeScript client from the OpenAPI schema
- Package management: `uv` (Python), `bun` (frontend), both via apx

## Prerequisites

- [apx CLI](https://databricks-solutions.github.io/apx/): `curl -fsSL https://databricks-solutions.github.io/apx/install.sh | sh`
- [Databricks CLI](https://docs.databricks.com/dev-tools/cli/install.html) with a configured profile
- A Databricks workspace with a SQL Warehouse (note its ID)

### Environment

Local config lives in `.env` (gitignored):

```bash
DATABRICKS_CONFIG_PROFILE=<your-profile>
DATABRICKS_SQL_WAREHOUSE_ID=<your-warehouse-id>
```

## Local development

Start all dev servers (backend, frontend, OpenAPI watcher) in the background:

```bash
apx dev start          # serves at http://localhost:9000
apx dev logs -f        # stream logs
apx dev status         # check status
apx dev stop           # stop all servers
apx dev check          # type-check Python (ty) + TypeScript (tsc)
```

## Extending the rules engine

Conversion runs in two stages (`src/c2db/backend/engine/pipeline.py`):

1. **Dialect transpile** — sqlglot parses the source SQL and re-emits it as
 Databricks SQL. This handles most function/syntax translation for free.
2. **Rule pipeline** — each registered rule then rewrites the AST in turn, for
 the things sqlglot can't do on its own (identifier remaps, qualifying
 columns, flagging unsupported constructs).

Rules live in `src/c2db/backend/engine/rules/`. Each is a function decorated
with `@rule`; the package auto-discovers every module in that folder, so a new
rule just needs to be dropped in — **no registration or import wiring**.

### Anatomy of a rule

```python
# src/c2db/backend/engine/rules/my_rule.py
import sqlglot.expressions as exp

from .registry import rule


@rule(order=50)
def my_rule(tree: exp.Expression, source_dialect: str) -> tuple[exp.Expression, list[str], list[str]]:
    """One-line description shown in the UI's rule toggles and the changelog."""
    messages: list[str] = []   # human-readable changelog entries; a non-empty
                               # list marks the rule "applied" for this query
    warnings: list[str] = []   # advisory notes surfaced to the user, no edit made

    # ... walk / transform `tree` (a sqlglot AST) here ...

    return tree, messages, warnings
```

- **Signature:** `(tree, source_dialect) -> (tree, messages, warnings)`. `tree`
is the already-Databricks-dialect sqlglot AST; mutate it in place or return a
new one (e.g. via `tree.transform(...)`).
- **Docstring is the description** — it appears in `GET /rules`, the frontend's
optional-rule toggles, and each changelog entry.
- **`order`** (default `100`) controls run order, lowest first. The built-in
rules run at `remap_identifiers` (10) → `qualify_columns` (20) →
`lint_unsupported` (90), so pick an `order` that places yours correctly
relative to those (e.g. before column qualification vs. after).
- **`name`** defaults to the function name. It's the identifier the UI and
`convert(excluded_rules=[...])` use to skip the rule, so every rule is
toggleable for free.
- **`messages` vs `warnings`:** return `messages` when you changed the SQL
(each string is a changelog line); return `warnings` for things the user
should review but that you didn't rewrite (see `lint_unsupported.py`).

Look at the existing rules for patterns: `remap_identifiers.py` (scope-aware
table/column rewrites), `qualify_columns.py`, and `lint_unsupported.py`
(warning-only, no edits).

### Testing a rule

Conversion is covered by fixture tests (`tests/engine/`) — no Python needed to
add a case. Drop a `<name>.sql` with a `-- dialect:` header into
`tests/engine/fixtures/<group>/` alongside one expectation file
(`.expected.sql`, optionally a `.warning`, or `.error`). The harness
auto-discovers it. See `tests/engine/fixtures/README.md` for the file format.
Run the suite with `uv run pytest tests/engine`.

## Deploy to Databricks Apps

```bash
# 1. Configure your deploy target (workspace host + warehouse/catalog vars)
cp targets/dev.yml.example targets/dev.yml   # then edit targets/dev.yml

# 2. Build frontend assets and Python wheel into .build/
apx build

# 3. Create/update the app resource and upload code
databricks bundle deploy -p <your-profile>

# 4. Provision app compute and deploy the code (first run takes a few minutes)
databricks bundle run c2db-app -p <your-profile>
```

The app resource — including its command and environment variables
(`DATABRICKS_SQL_WAREHOUSE_ID`, `C2DB_DIAGNOSE_ENDPOINT`, `C2DB_DEMO_CATALOG`) — is
defined in [`databricks.yml`](./databricks.yml). The workspace host and the
`warehouse_id` / `catalog` bundle variables live in `targets/` (each `*.yml` is
gitignored); copy [`targets/dev.yml.example`](./targets/dev.yml.example) to
`targets/dev.yml` and fill in your values. On success the CLI prints the app URL, for example
`https://<app>.<region>.databricksapps.com`.

Check status with:

```bash
databricks apps get c2db -p <your-profile>
```

