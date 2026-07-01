# c2db — Validation (Dry Run) + Open-in-Editor Spec

> Status: draft. Assumes the apx layout: this module lives at
> `src/c2db/backend/validation/`.
>
> **Scope:** this document specs the **validation backend** — two routes that
> close the convert→validate→diagnose loop against a real SQL Warehouse:
>
> 1. `POST /api/validate` — **dry-run only**. Runs `EXPLAIN <converted_sql>` on the
>    warehouse and returns `{ ok, errors[], details }`. No data is read, nothing
>    is executed.
> 2. `POST /api/editor-link` — the "actually run it" escape hatch. Creates a
>    **draft query** in the user's workspace (via the SDK Queries API) seeded with
>    the converted SQL and the warehouse, and returns its Databricks **SQL editor**
>    URL. The user clicks through to run, tweak, and save the query with the full
>    editor — we deliberately do **not** execute arbitrary SQL inside the app.
>
> It does **not** change the conversion engine (`01-engine.md`) or the diagnose
> agent (`02-diagnose.md`); it produces the `validation_error` string the diagnose
> agent already consumes in its validation-failure mode.

## Why dry-run only (and an editor handoff instead of execute)

An earlier draft of this spec had validate run in two modes — dry-run (`EXPLAIN`)
**and** execute (run the query, row-capped). We've **dropped execute.** Reasons:

- **Executing arbitrary converted SQL in-app is a liability.** The converted
  query could be any statement; running it for real risks side effects (DML/DDL
  that slipped through), long scans, and surprising cost — none of which the app
  is the right place to own.
- **`EXPLAIN` already answers the question validation exists to answer:** *is this
  SQL valid against the warehouse?* It parses, analyzes, and plans the query —
  surfacing parse errors, unresolved tables/columns, and type mismatches — without
  reading a single row. That's the verdict the convert→diagnose loop needs.
- **When the user genuinely wants to run it, the SQL editor is the better home.**
  Rather than reimplement a result grid, row caps, cancellation, and cost guards,
  we hand the query off to Databricks' own SQL editor — where the user has full
  control, their own grants, result visualization, and a place to save it. That's
  the new "open in editor" option, and it cleanly replaces execute mode.

So: **validate is cheap, safe, and in-app; running for real is one click away in
the editor.**

## Purpose

After `/convert` produces Databricks SQL, the user needs to know whether that SQL
is actually valid against their warehouse before trusting it.

- **Validate** (`/validate`) compiles and analyzes the query via `EXPLAIN`,
  returning a pass/fail verdict plus any warehouse errors. A failed validation
  feeds straight into the diagnose agent (`validation_error` = the joined error
  messages).
- **Open in editor** (`/editor-link`) gives the user a one-click path to run and
  iterate on the query in the Databricks SQL editor, pre-loaded and pointed at the
  warehouse.

The current UI approximates validation with a client-side mock
(`ui/lib/migrate-api.ts` → `validate()`): regexes flag unqualified tables
(`TABLE_OR_VIEW_NOT_FOUND`) and leftover `(+)`/`ROWNUM`. This spec replaces those
heuristics with the warehouse's real verdict, keeping the `{ ok, errors[],
details }` contract so the `ValidationCard` UI barely changes.

## Scope decisions (resolved up front)

- **Validate is dry-run only.** `/validate` always submits `EXPLAIN
  <converted_sql>`. There is no `mode` field anymore — the request is just
  `{ sql }`. (This removes the `ValidateMode`/`row_limit`/execute-summary
  machinery from the earlier draft.)
- **Dry run = `EXPLAIN`.** The Statement Execution API has no "parse-only" flag,
  so dry run submits `EXPLAIN <converted_sql>`: the warehouse parses, analyzes,
  and plans the query (surfacing parse and binding errors) without scanning data.
- **Running for real = open in editor, not execute.** `/editor-link` creates a
  draft query via `WorkspaceClient.queries.create` and returns
  `{host}/sql/editor/{query_id}`. The app never runs non-`EXPLAIN` SQL itself.
- **Both routes auth on-behalf-of the user (OBO).** Validation runs through the
  existing `Dependencies.Sql` (bound to `Dependencies.UserClient`), so the
  `EXPLAIN` verdict respects the *user's* Unity Catalog grants. The editor-link
  route likewise uses `Dependencies.UserClient` so the draft query is created as —
  and owned by — the signed-in user, and lands in *their* editor. (This resolves
  the scaffold's open question on warehouse auth, and contrasts deliberately with
  diagnose, which bills FMAPI to the app SP — see `02-diagnose.md`.)
- **A failed query is a result, not an exception.** The central nuance: the
  warehouse *rejecting the SQL* is the expected, reportable outcome
  (`ok: false`), not an error to let bubble. Only failures of the *call itself*
  (auth, transport, a warehouse that won't start) bubble up to a 500. See
  "No exception handling — with one deliberate seam" below.
- **Quiet on success, only error messages on failure.** On a clean `EXPLAIN`,
  `details` is a short "valid" confirmation and `errors` is empty — no warehouse
  id / timing chatter. On failure, `details` is `None` and we surface *only* the
  warehouse's error message(s) in `errors`.
- **Single statement.** Validation assumes one statement (matching the engine,
  `01-engine.md`). Multi-statement scripts are out of scope.

## Design principles

- **Pure core, thin glue** — mirrors the engine and agent. The validation logic
  lives in two pure functions (`build_explain`, `parse_result`) that are
  unit-testable with no warehouse; one thin orchestrator (`validate`) makes the
  single SDK call between them. The editor-link glue is a few lines.
- **The contract is frozen to the mock.** `ValidateOut` is exactly
  `{ ok, errors[], details }` and `ValidateError` is `{ message, code }` — the
  shapes already in `migrate-api.ts` — so wiring the generated `useValidate` hook
  is mechanical and `ValidationCard`'s result rendering is untouched.
- **One warehouse round-trip per validate.** Submit `EXPLAIN` synchronously
  (`wait_timeout`), read the terminal response, map it. No async polling loop in
  Phase 1 (see open question #1).

## Module layout

```
src/c2db/backend/validation/
├── __init__.py        # public surface: validate, editor_link
├── warehouse.py       # build_explain (pure) → execute_statement → parse_result (pure)
└── editor.py          # editor_link(): queries.create → {host}/sql/editor/{id}
```

```python
# validation/__init__.py
from .warehouse import validate    # noqa: F401
from .editor import editor_link    # noqa: F401
```

## Configuration

None new. The warehouse is already configured via the `sql` addon's
`DATABRICKS_SQL_WAREHOUSE_ID` env var (`core/sql.py` → `SqlConfig`), set in `.env`
locally and `databricks.yml` (the app's `config.env`, from the `warehouse_id`
bundle variable) for deploy. `Dependencies.Sql` injects a `Sql` whose
`execute_statement` is the SDK call with `warehouse_id` already partially applied,
and whose `config.warehouse_id` the editor-link route reuses to point the draft
query at the same warehouse. The workspace host comes from the OBO client
(`user_ws.config.host`) — no extra config.

## Authentication

`Dependencies.Sql` is built on `Dependencies.UserClient` (`core/sql.py`:
`api=user_ws.statement_execution`), so validation requires the OBO token
(`X-Forwarded-Access-Token`) and runs as the signed-in user — the `EXPLAIN`
verdict reflects the user's own catalog/schema grants. `/editor-link` injects
`Dependencies.UserClient` directly so the draft query is created **as the user**
(it shows up in their editor, owned by them, subject to their permissions).
Locally the apx dev server supplies the dev user's token; deployed, Databricks
Apps forwards it.

**Required OBO scope — `sql`.** A deployed Databricks App downscopes its OBO
token to the scopes it declares; by default that's only `iam.*`. Both
`statement_execution.execute_statement` (validate) and `queries.create`
(editor-link) need the **`sql`** scope, so the app must declare it in
`databricks.yml`:

```yaml
resources:
  apps:
    c2db-app:
      user_api_scopes:
        - sql        # + the implicit iam.access-control:read / iam.current-user:read
```

Without it the warehouse call fails at runtime with
`PermissionDenied: Provided OAuth token does not have required scopes: sql` — a
500, not a validation verdict. (Locally this doesn't bite because the dev token
is a full-scope PAT.) Changing scopes triggers a one-time re-consent prompt for
the user on their next visit.

## API contract

Two routes in `src/c2db/backend/router.py`, each with `response_model` +
`operation_id` so apx generates the typed `useValidate` / `useEditorLink` hooks.

```python
@router.post("/validate", response_model=ValidateOut, operation_id="validate")
def validate_sql(body: ValidateIn, sql: Dependencies.Sql) -> ValidateOut:
    return ValidateOut(**validate(sql, body.sql))


@router.post("/editor-link", response_model=EditorLinkOut, operation_id="editorLink")
def editor_link_route(
    body: EditorLinkIn,
    user_ws: Dependencies.UserClient,
    sql: Dependencies.Sql,
) -> EditorLinkOut:
    return EditorLinkOut(url=editor_link(user_ws, sql.config.warehouse_id, body.sql))
```

### Models (`src/c2db/backend/models.py`)

Additive. The `Validate*` models mirror the mock's TS interfaces so the generated
client matches what the UI already renders.

```python
class ValidateIn(BaseModel):
    sql: str                                  # the converted Databricks SQL


class ValidateError(BaseModel):
    message: str
    code: str | None = None                   # warehouse error code, e.g. TABLE_OR_VIEW_NOT_FOUND


class ValidateOut(BaseModel):
    ok: bool
    errors: list[ValidateError] = []
    details: str | None = None                # human-readable summary (warehouse id, outcome)


class EditorLinkIn(BaseModel):
    sql: str                                  # the converted Databricks SQL to open


class EditorLinkOut(BaseModel):
    url: str                                  # {host}/sql/editor/{query_id}
```

> The mock's TS type is named `ValidationError`; the Python model is
> `ValidateError` (avoids the builtin, matches the `Validate*` family). The
> generated TS type will be `ValidateError` — update the one import in
> `index.tsx`. The `mode` field and `ValidateMode` type are **removed**.

## The validation glue (`validation/warehouse.py`)

`validate(sql_dep, converted_sql)` is the whole verdict: build the `EXPLAIN`, run
it, map the response. It returns a plain `dict` (the route wraps it in
`ValidateOut`), mirroring `convert()` and `diagnose()`.

```python
# validation/warehouse.py
from __future__ import annotations

import re

from databricks.sdk.service.sql import StatementState

from ..core.sql import Sql

WAIT_TIMEOUT = "50s"        # synchronous: wait up to 50s for a verdict

# A valid EXPLAIN returns the physical plan; an invalid one comes back SUCCEEDED
# with this marker as the first plan line, then the [CODE] error and the
# unresolved logical-plan tree (confirmed empirically — see below).
_PLAN_ERROR_MARKER = "Error occurred during query planning"

# Databricks error conditions: [TABLE_OR_VIEW_NOT_FOUND],
# [UNRESOLVED_COLUMN.WITH_SUGGESTION] — letters, digits, underscores, dots.
_ERROR_CODE = re.compile(r"\[([A-Z0-9_.]+)\]")


def build_explain(sql: str) -> str:
    """Wrap the converted SQL in EXPLAIN. Pure."""
    return f"EXPLAIN {sql.rstrip().rstrip(';')}"


def parse_result(resp) -> dict:
    """Map a terminal StatementResponse to {ok, errors, details}. Pure.

    On success we just say so; on failure we surface only the warehouse's
    error message(s) — no warehouse/timing chatter.

    Three outcomes:
      1. status FAILED                  -> ok:false, error from status.error
      2. SUCCEEDED but the plan text    -> ok:false, error parsed from the plan
         carries a planning error
      3. SUCCEEDED, clean physical plan -> ok:true
    """
    state = resp.status.state

    # (1) The statement itself failed (e.g. a parse error EXPLAIN can't plan).
    if state == StatementState.FAILED:
        err = resp.status.error
        message = err.message if err else "Statement failed."
        fallback = str(err.error_code) if err and err.error_code else None
        return {"ok": False, "errors": [_error(message, fallback)], "details": None}

    if state != StatementState.SUCCEEDED:
        # CANCELED/CLOSED — e.g. the wait timeout cancelled a slow EXPLAIN.
        return {
            "ok": False,
            "errors": [{"code": str(state), "message": f"Statement ended in state {state}."}],
            "details": None,
        }

    # (2) EXPLAIN succeeded — but a planning error (unresolved table/column, etc.)
    # is reported inside the plan text across multiple rows, not as FAILED.
    plan = _plan_text(resp)
    if _PLAN_ERROR_MARKER in plan:
        return {"ok": False, "errors": [_error(_planning_error(plan))], "details": None}

    # (3) Clean physical plan — just state success.
    return {"ok": True, "errors": [], "details": "The query is valid Databricks SQL."}


def validate(sql: Sql, converted_sql: str) -> dict:
    resp = sql.execute_statement(
        statement=build_explain(converted_sql),
        wait_timeout=WAIT_TIMEOUT,
        on_wait_timeout=ExecuteStatementRequestOnWaitTimeout.CANCEL,
    )
    return parse_result(resp)


def _plan_text(resp) -> str:
    """Join the EXPLAIN result's `plan` column across all rows."""
    rows = getattr(resp.result, "data_array", None) if resp.result else None
    return "\n".join((row[0] or "") for row in rows if row) if rows else ""


def _planning_error(plan: str) -> str:
    """Pull the human-readable error out, dropping the marker prefix and the
    logical-plan tree that follows it."""
    after = plan.split(_PLAN_ERROR_MARKER, 1)[1].lstrip(": \n")
    lines: list[str] = []
    for line in after.splitlines():
        if line.strip().startswith(("'", "+-", "+ ", ":-", ":+")):  # logical plan
            break
        lines.append(line)
    return "\n".join(lines).strip() or after.strip()


def _error(message: str, fallback_code: str | None = None) -> dict:
    match = _ERROR_CODE.search(message or "")
    return {"code": match.group(1) if match else fallback_code, "message": message}
```

Notes (the EXPLAIN error surface — **confirmed empirically** against the demo warehouse):

- **`wait_timeout="50s"`, `on_wait_timeout=CANCEL`** runs synchronously: the call
  returns a terminal `StatementResponse` within the window and cancels anything
  slower. `EXPLAIN` finishes well inside 50s; a cancel surfaces as the
  non-`SUCCEEDED` branch.
- **An invalid `EXPLAIN` succeeds — the error is in the plan text, not the
  status.** This warehouse does *not* return `FAILED` for a binding error under
  `EXPLAIN`. Instead the statement is `SUCCEEDED` and the single `plan` column,
  **spread across several rows**, reads:

  ```
  Error occurred during query planning:
  [TABLE_OR_VIEW_NOT_FOUND] The table or view `sales`.`customer` cannot be found. … SQLSTATE: 42P01; line 1 pos 22;
  'Project [*]
  +- 'UnresolvedRelation [sales, customer], [], false
  ```

  So `parse_result` joins **all** rows of the plan column, treats the
  `Error occurred during query planning` marker as the failure signal, extracts
  the `[CODE]` (codes can be dotted, e.g. `UNRESOLVED_COLUMN.WITH_SUGGESTION`),
  and trims off the logical-plan tree so only the readable message is surfaced. A
  valid query's plan instead starts with `== Physical Plan ==` → `ok: true`.
- The `FAILED` branch remains for statements `EXPLAIN` can't even plan (e.g. a
  syntax error) and for transport-level failures the SDK reports as a state.

## The editor-link glue (`validation/editor.py`)

`editor_link(user_ws, warehouse_id, converted_sql)` creates a draft query owned by
the user and returns its SQL-editor URL.

```python
# validation/editor.py
from __future__ import annotations

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import CreateQueryRequestQuery

DISPLAY_NAME = "c2db migration — converted query"
DESCRIPTION = "Draft created by the c2db SQL Migration Assistant. Edit and run freely."


def editor_link(user_ws: WorkspaceClient, warehouse_id: str, converted_sql: str) -> str:
    query = user_ws.queries.create(
        auto_resolve_display_name=True,  # append a suffix instead of failing on name clash
        query=CreateQueryRequestQuery(
            display_name=DISPLAY_NAME,
            warehouse_id=warehouse_id,
            description=DESCRIPTION,
            query_text=converted_sql,
        ),
    )
    host = user_ws.config.host.rstrip("/")
    return f"{host}/sql/editor/{query.id}"
```

Notes:

- **`queries.create` returns a `Query` with an `id`;** the SQL editor opens that
  saved query at `{host}/sql/editor/{id}`, pre-loaded and pointed at the
  warehouse. This is the supported deep-link — the new SQL editor has no reliable
  "prefill via URL param" for arbitrary text, so creating a query object is the
  right mechanism.
- **`auto_resolve_display_name=True`** lets the user open the editor repeatedly
  (each click makes a fresh draft) without name-collision failures.
- **These drafts persist in the user's workspace.** That's the cost of the
  one-click deep link — see open question #2 for whether/how to manage cleanup.

### No exception handling — with one deliberate seam

Per the project Python rule, the backend doesn't wrap calls to fabricate
fallbacks — SDK errors bubble, get logged, and surface as a 500 the frontend
error boundary catches. Validation honors this with one principled distinction:

- **Bubbles (→ 500):** the *call* failing — bad OBO token, warehouse won't start,
  network/transport error, an SDK exception (including a `queries.create`
  failure). Infrastructure faults, not validation verdicts.
- **Returned as `ok: false` (→ 200):** the *statement* failing — a `FAILED`
  status with `status.error`, or an `EXPLAIN` plan carrying an analysis error.
  This is the whole point of validation; it is data, not an exception.

The seam is that the SDK's `execute_statement` **returns** a `FAILED`
`StatementResponse` for SQL errors (it does not raise), so reading `resp.status`
is reading a result — no try/except involved. We add none. `editor_link` has no
such seam: any failure there is a real call failure and bubbles.

## UI integration

The contract is frozen, so validation is a client swap; the editor button is the
one genuinely new piece of UI. Concretely, in `ValidationCard`
(`routes/index.tsx`, ~lines 494–570) and the surrounding wiring:

1. **Swap the mock for the generated hook.** Replace the
   `useMutation(() => validate(convertedSql, mode))` (lines 99–106) with the
   generated `useValidate` hook (same pattern as `useConvert`/`useDiagnose`),
   sending `{ sql: convertedSql }`. Map `.data` into the existing `validation`
   state. The result `Alert`, the pass/fail rendering, and the
   `diagnoseValidation()` wiring (which reads
   `validation.errors.map(e => e.message)`) all work unchanged.
2. **Remove the dry-run/execute toggle.** Delete the `mode`/`setMode` state
   (line 67), the toggle button group and its helper copy (lines 516–537), and the
   `mode`/`setMode` props on `ValidationCard`. Validation is now a single
   **Validate** button with static "EXPLAIN only — no data read." copy.
3. **Add an "Open in SQL editor" action** to `ValidationCard`, alongside Validate.
   It calls a `useEditorLink` mutation with `{ sql: convertedSql }`, and on success
   opens the returned `url` in a new tab (`window.open(url, "_blank",
   "noopener")`) and toasts "Opened in the Databricks SQL editor." Available
   whenever there's a converted query — it's the "run it for real" path, so it
   does not depend on a passing validation.
   - **Show a general "working" indication while either action is in flight.**
     Both `useValidate` and `useEditorLink` expose `isPending`; render a spinner +
     "Validating…" / "Opening editor…" on the respective button (and disable it).
     The first validate may incur warehouse cold-start, but the indication is
     deliberately *generic* ("working"), not "warehouse starting" — the user just
     needs to see that something is happening.
4. **Delete the mock.** Remove `validate()`, `ValidateMode`, the
   `unqualifiedTables`/`delay` helpers, and the `ValidateOut`/`ValidationError`
   types from `migrate-api.ts`. Keep `SOURCE_DIALECTS`/`EXAMPLES` (still UI-owned).
   Update the type import in `index.tsx`: `ValidateOut` now comes from `@/lib/api`,
   and `ValidationError` → `ValidateError`.
5. **Update `EmptyState` copy** (line 303): the Validate step description
   "Dry-run or execute against a SQL Warehouse" → "Dry-run (EXPLAIN) against a SQL
   Warehouse — or open it in the Databricks SQL editor."

The diagnose-on-failure flow (`DiagnoseCard`, `diagnoseValidation`) is untouched.

## Testing

The two pure functions carry the validation weight; the SDK calls are mocked.

- **`build_explain`** — prepends `EXPLAIN ` and strips a trailing `;`.
- **`parse_result`** — table-driven over canned `StatementResponse`-shaped objects:
  - `FAILED` + `status.error{error_code, message}` → `ok:false`, code+message
    propagated.
  - `SUCCEEDED` with a plan cell containing `[TABLE_OR_VIEW_NOT_FOUND] …` →
    `ok:false` with that code; a clean plan cell → `ok:true`.
  - non-terminal/`CANCELED` state → `ok:false` with a "did not complete" detail.
- **`validate`** — monkeypatch a fake `Sql` whose `execute_statement` returns a
  canned response and whose `config.warehouse_id` is set; assert the dict and that
  `EXPLAIN`/`wait_timeout`/`on_wait_timeout` are passed. No live warehouse.
- **`editor_link`** — fake `WorkspaceClient` whose `queries.create` returns an
  object with `.id` and whose `config.host` is set; assert the URL is
  `{host}/sql/editor/{id}` (trailing slash on host handled) and that
  `query_text`/`warehouse_id` were passed to `create`.
- **One live smoke check (manual, during implementation, not CI):** run a
  known-bad query (`SELECT * FROM no.such.table`) through `/validate` against the
  real warehouse to confirm *which* branch fires — `FAILED` vs. error-in-plan —
  and pin `_PLAN_ERROR`/the branch logic to the observed behavior. Also click
  "Open in editor" once to confirm the deep link lands on the pre-loaded query.

Tests live under `tests/backend/validation/` (alongside `tests/backend/agent/`).

## Resolved decisions

These were open questions in earlier drafts; all are now settled for Phase 1.

1. **Long-running `EXPLAIN`** — not a concern. We run synchronously with a 50s cap
   and `on_wait_timeout=CANCEL`; `EXPLAIN` is fast, so no async polling.
2. **Draft-query lifecycle** — the user manages their own drafts. Each "Open in
   editor" click creates a persisted draft owned by the user; they trash what they
   don't want. No app-side cleanup or reuse logic.
3. **Quiet success, errors-only failure** — on a clean `EXPLAIN` we just state
   success; on failure we surface only the warehouse's error message(s). No
   warehouse-id/timing detail in the response.
4. **Single statement** — validation (and the editor seed) assume one statement,
   matching the engine. Multi-statement scripts are out of scope.
5. **Cold-start latency** — acceptable. The UI shows a generic "working"
   indication while a validate is in flight (not a warehouse-specific message); we
   don't pre-warm. The editor link does not start the warehouse — the editor
   handles that when the user runs.
6. **Warnings** — ignored for Phase 1. `EXPLAIN` advisory notes are not surfaced.

## Confirmed against the live warehouse

- **EXPLAIN error surface (resolved).** Confirmed against the demo warehouse:
  a binding error under `EXPLAIN` comes back as a
  **`SUCCEEDED`** statement whose `plan` column carries `Error occurred during
  query planning` + the `[CODE]` message + the logical-plan tree, across multiple
  rows — *not* as a `FAILED` state. `parse_result` is built around this
  (join-all-rows + marker detection). Verified end to end: the four happy-path
  examples return `ok:true`; the missing-table, bad-column, and Oracle
  `(+)`/`ROWNUM` examples return `ok:false` with codes `TABLE_OR_VIEW_NOT_FOUND`
  and `UNRESOLVED_COLUMN.WITH_SUGGESTION`.
</content>
