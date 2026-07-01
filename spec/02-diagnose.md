# c2db — Diagnose Agent Spec

> Status: draft. Assumes the apx layout: this module lives at
> `src/c2db/backend/agent/`.
>
> **Scope:** this document specs the **diagnose agent** — the
> `POST /api/diagnose` endpoint backed by a Databricks Foundation Model API
> (FMAPI) serving endpoint. It does *not* spec the warehouse `/validate` backend
> (still mocked client-side in `ui/lib/migrate-api.ts`); that is a separate
> upcoming spec. The agent here diagnoses a **failed migration** regardless of
> which step failed.

## Purpose

A migration can fail at two distinct points, and the agent diagnoses both:

1. **Conversion failure** — sqlglot can't transpile or parse the source query,
   so there is no Databricks SQL at all. `/convert` already surfaces these as a
   structured `ConversionError` (`engine/errors.py`) → **422 `ConvertErrorDetail`**,
   and its docstring states the detail is meant to "feed the specifics to an LLM."
   The UI's `ConvertErrorCard` already says the error is shown "so it can be
   diagnosed" — this spec wires the button behind that promise.
2. **Validation failure** — conversion succeeded, but the converted Databricks
   SQL was rejected by the SQL Warehouse. (The real `/validate` is still mocked;
   the agent simply consumes whatever error it's handed, so it works the moment
   real validation lands.)

In both cases diagnose produces the same two things via a single FMAPI
completion:

- A plain-language **explanation** of *why* it failed.
- A **suggested, corrected Databricks SQL query** the user can apply and re-run.

The agent is given rich, mode-appropriate context — the source dialect, the
original query, the structured error (with line/column locations for conversion
failures), and the conversion changelog when one exists — so it can reason about
what happened and where.

## Scope decisions (resolved up front)

- **Both failure modes, one endpoint.** A single `/diagnose` route handles
  conversion failures and validation failures, discriminated by a `failure`
  field on the request. Conversion-failure diagnosis is the path that's *real
  today* (validation is still mocked), so it's the primary near-term use.
- **One-shot completion.** A single FMAPI call per request — no tool use, no
  agentic re-validation loop, no streaming. Matches the one-shot UI (a button
  that renders one result). An iterating variant is a possible future (open
  question #2), explicitly out of scope.
- **Rich context.** Beyond the failing SQL and error, the agent gets the source
  dialect and original query; for conversion failures the structured
  `ConvertErrorDetail` (including `locations`); for validation failures the
  conversion `changes` + `warnings`. The engine spec (`01-engine.md` →
  "Reporting") intends the changelog to feed this agent, and `engine/errors.py`
  intends `ConvertErrorDetail` to.
- **Claude on Databricks, required + verified.** The endpoint name is a required
  config value (no default) and its existence is checked at startup.

## Design principles

- **The agent is a thin wrapper over one FMAPI call.** Build a prompt, call
  `ws.serving_endpoints.query`, parse the reply into `{explanation,
  suggested_sql}`. No orchestration framework, no agent loop, no chat-history
  state.
- **Prompt-building and parsing are pure; only the call touches the SDK.** The
  two pure halves (`build_messages`, `parse_reply`) are unit-testable without a
  workspace. Mirrors the engine's "pure core, thin glue" split.
- **No exception handling in the agent.** Per the project Python rules, FMAPI
  errors bubble up to be logged; the route returns 500 and the frontend's error
  boundary handles it. We do *not* wrap the call to fabricate a fallback.
- **The output contract is frozen to match the existing UI.** `DiagnoseOut` is
  exactly `{explanation, suggested_sql}` — the shape the mock already returns —
  so wiring the generated client hook is mechanical.
- **Reuse main's error model.** The conversion-failure branch carries the
  existing `ConvertErrorDetail` (already in `models.py` and already in the
  generated `lib/api.ts`), so the 422 body from `/convert` flows straight back
  into `/diagnose` with no reshaping.
- **Coarse, robust parsing over fragile structure.** This SDK's
  `serving_endpoints.query` exposes **no `response_format` parameter** (verified
  against `databricks-sdk`), so we don't rely on server-side JSON-schema output.
  The system prompt fixes a simple, parseable reply shape (prose + one fenced
  ```sql block) and we extract from that, with a safe fallback.

## Module layout

```
src/c2db/backend/agent/
├── __init__.py        # public surface: diagnose
└── diagnose.py        # build_messages (pure) → query FMAPI → parse_reply (pure)
```

One module. `diagnose.py` holds three functions: two pure helpers and the
orchestrator that calls the SDK between them.

```python
# agent/__init__.py
from .diagnose import diagnose  # noqa: F401
```

## Configuration

The serving-endpoint name is configuration, read by `AppConfig` (`core/_config.py`,
env prefix `C2DB_`). Add one **required** field — no default:

```python
# core/_config.py  (addition to AppConfig)
diagnose_endpoint: str = Field(
    description="FMAPI serving endpoint used by the diagnose agent.",
)
```

- Env var: `C2DB_DIAGNOSE_ENDPOINT` — **required**. Recommended value:
  `databricks-claude-sonnet-4-6` (a pay-per-token Databricks foundation-model
  endpoint), or any Claude endpoint a deployment provisions
  (e.g. `databricks-claude-opus-4-8`, or a provisioned-throughput endpoint).
- Set it in `.env` (local) and `databricks.yml` under the app's `config.env` (deployed).

Because the field has no default, a missing `C2DB_DIAGNOSE_ENDPOINT` makes
`AppConfig()` raise at startup (it's constructed in the config dependency's
lifespan) — the app fails fast and loud rather than 500-ing on the first
diagnose call.

### Startup availability check

A configured name that doesn't resolve to a real endpoint is also caught at
startup, not deferred to request time. The workspace-client dependency's
lifespan (`core/_defaults.py`) verifies the endpoint exists once the client is
up:

```python
# in the workspace-client lifespan, after the client is constructed
app.state.workspace_client.serving_endpoints.get(name=app.state.config.diagnose_endpoint)
```

`serving_endpoints.get(name)` raises if the endpoint is absent or the SP can't
see it, so a typo'd or unavailable model aborts startup with a clear error.
(This assumes the config lifespan runs before the client lifespan; apx composes
them in dependency order — confirm the ordering when wiring, and read the name
from `AppConfig()` directly if it isn't yet on `app.state`.) No try/except: the
SDK error is the diagnostic.

## Authentication

The agent calls FMAPI with the **app service principal** —
`Dependencies.Client` (the app-level `WorkspaceClient`), not `UserClient`.
Diagnosis is an app capability that should work regardless of whether an
on-behalf-of user token is present, and FMAPI usage bills to the app SP. (When
real `/validate` lands it may use `UserClient` for warehouse access; that's an
orthogonal choice made in its own spec.)

## API contract

One route in `src/c2db/backend/router.py`, with `response_model` + `operation_id`
so apx generates the typed `useDiagnose` hook.

```python
@router.post("/diagnose", response_model=DiagnoseOut, operation_id="diagnose")
def diagnose_sql(
    body: DiagnoseIn,
    ws: Dependencies.Client,
    config: Dependencies.Config,
) -> DiagnoseOut:
    return DiagnoseOut(**diagnose(ws, config.diagnose_endpoint, body))
```

### Models (`src/c2db/backend/models.py`)

`DiagnoseIn` is a **discriminated request**: a `failure` literal selects the
mode, and the mode-specific fields are optional. Both modes always carry the
source dialect and the original query; conversion failures add the structured
`ConvertErrorDetail` (reused from main); validation failures add the converted
SQL, the warehouse error string, and the conversion changelog.

```python
from typing import Literal

class DiagnoseIn(BaseModel):
    failure: Literal["conversion", "validation"]
    source_dialect: str
    source_sql: str                                # original pasted query (always present)

    # conversion-failure mode:
    conversion_error: ConvertErrorDetail | None = None

    # validation-failure mode:
    converted_sql: str | None = None               # the Databricks SQL that ran and failed
    validation_error: str | None = None            # warehouse error message(s), newline-joined
    changes: list[RuleChange] = []                 # conversion changelog (from ConvertOut.changes)
    warnings: list[str] = []                       # advisory warnings (from ConvertOut.warnings)


class DiagnoseOut(BaseModel):
    explanation: str
    suggested_sql: str
```

`ConvertErrorDetail`, `ConvertErrorLocation`, `RuleChange`, and `ConvertOut`
already exist in `models.py` (the latter three predate this spec; the error
models arrived with main's structured-error PR), so `DiagnoseIn` is additive.
`DiagnoseOut` is byte-for-byte the shape the mock already emits — see the
`DiagnoseOut` interface in `ui/lib/migrate-api.ts`.

> The presence of `conversion_error` vs. `converted_sql`/`validation_error` is
> itself enough to tell the modes apart, but the explicit `failure` discriminator
> keeps `build_messages` and the UI call sites unambiguous and lets pydantic
> reject a malformed request rather than silently diagnosing the wrong thing.

## The agent

`diagnose(ws, endpoint, body)` is the whole feature: build messages, query the
endpoint, parse the reply. It returns a plain `dict` (the route wraps it in
`DiagnoseOut`), mirroring how `convert()` returns a dict.

```python
# agent/diagnose.py
import re

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.serving import ChatMessage, ChatMessageRole

from ..models import DiagnoseIn

SYSTEM_PROMPT = """\
You are a Databricks SQL migration assistant. A query is being migrated from a \
source dialect to Databricks SQL and it failed — either during conversion (the \
parser could not produce Databricks SQL) or during validation (the converted \
query was rejected by a Databricks SQL Warehouse). Given the available context, \
explain the root cause in plain language and provide a corrected Databricks SQL \
query.

Rules:
- Keep the explanation concise and concrete: name the exact construct or \
identifier at fault and why it failed on Databricks.
- Produce valid Databricks SQL. Prefer the smallest change that works; do not \
restructure parts of the query that are fine.
- If the fix depends on something you can't know (a real catalog name, a true \
table mapping), state the assumption you're making.
- Respond with your explanation first, then the corrected query as ONE fenced \
code block tagged ```sql. Output exactly one such block."""

_SQL_BLOCK = re.compile(r"```sql\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def build_messages(body: DiagnoseIn) -> list[ChatMessage]:
    """Assemble the system + mode-specific user message. Pure — no SDK calls."""
    parts = [f"Failure stage: {body.failure}", f"Source dialect: {body.source_dialect}"]

    if body.failure == "conversion":
        parts.append(f"\nSource query that failed to convert:\n{body.source_sql}")
        err = body.conversion_error
        if err:
            parts.append(f"\nConverter error ({err.stage} / {err.error_type}):\n{err.message}")
            for loc in err.locations:
                where = ", ".join(
                    f"{k}={v}" for k, v in (("line", loc.line), ("col", loc.col)) if v is not None
                )
                snippet = "".join(filter(None, (loc.start_context, loc.highlight, loc.end_context)))
                if where or snippet:
                    parts.append(f"  at {where}: {snippet}".rstrip())
    else:  # validation
        parts.append(f"\nFailed Databricks SQL:\n{body.converted_sql}")
        parts.append(f"\nWarehouse error:\n{body.validation_error}")
        if body.source_sql:
            parts.append(f"\nOriginal source query:\n{body.source_sql}")
        if body.changes:
            log = "\n".join(
                f"- {c.description}" + (f": {'; '.join(c.messages)}" if c.messages else "")
                for c in body.changes
            )
            parts.append(f"\nWhat the converter did:\n{log}")
        if body.warnings:
            parts.append("\nConverter warnings:\n" + "\n".join(f"- {w}" for w in body.warnings))

    return [
        ChatMessage(role=ChatMessageRole.SYSTEM, content=SYSTEM_PROMPT),
        ChatMessage(role=ChatMessageRole.USER, content="\n".join(parts)),
    ]


def parse_reply(content: str, fallback_sql: str) -> dict:
    """Split the model reply into explanation + suggested_sql. Pure.

    The suggested query is the (single) ```sql fenced block. The explanation is
    the surrounding prose with that block removed. If no fenced block is present,
    the whole reply is the explanation and we fall back to `fallback_sql`."""
    match = _SQL_BLOCK.search(content)
    if not match:
        return {"explanation": content.strip(), "suggested_sql": fallback_sql}
    suggested_sql = match.group(1).strip()
    explanation = (content[: match.start()] + content[match.end() :]).strip()
    return {"explanation": explanation, "suggested_sql": suggested_sql}


def diagnose(ws: WorkspaceClient, endpoint: str, body: DiagnoseIn) -> dict:
    resp = ws.serving_endpoints.query(
        name=endpoint,
        messages=build_messages(body),
        temperature=0.0,
        max_tokens=1500,
    )
    content = resp.choices[0].message.content
    # Fall back to whatever SQL the user has: the converted query (validation
    # mode) or the original source (conversion mode, where no Databricks SQL exists).
    fallback = body.converted_sql or body.source_sql
    return parse_reply(content, fallback_sql=fallback)
```

Notes:

- **One system prompt, two user shapes.** The system prompt covers both failure
  stages; `build_messages` assembles only the context that exists for the mode —
  conversion failures have no converted SQL or changelog, validation failures
  have no `locations`.
- **`temperature=0.0`** for determinism, **`max_tokens=1500`** to cover an
  explanation plus a rewritten query; tune if real queries run long.
- **Reply shape, not `response_format`.** The system prompt pins the output to
  "prose + one ```sql block", and `parse_reply` extracts it — the reliable path
  given the SDK's `query()` has no `response_format`, and exactly what the UI's
  `CodeBlock` renders.
- **Mode-aware fallback.** If the model omits the fence, `suggested_sql` falls
  back to the converted SQL (validation) or the source query (conversion) —
  never empty — and the full reply becomes the explanation.
- **No try/except.** A bad endpoint, an FMAPI outage, or a malformed response
  raises; the error bubbles to the router, is logged, and surfaces as a 500 the
  frontend error boundary catches.

## UI integration

The agent now has **two call sites**, one per failure mode. `DiagnoseOut` is
unchanged, so `CodeBlock` rendering and "apply suggestion" are reused in both.

1. **Conversion failure — `ConvertErrorCard` (already on `main`, currently
   button-less).** When `/convert` returns its 422 `ConvertErrorDetail`, the card
   parses it out (`parseFailureMessage`). Add a "Diagnose with AI" button that
   calls `useDiagnose` with:
   ```ts
   { failure: "conversion",
     source_dialect: dialect,
     source_sql: source,
     conversion_error: <the parsed ConvertErrorDetail from the 422 body> }
   ```
   then render the explanation + suggested query inside the card (or apply it
   back into the source box to re-convert).
2. **Validation failure — `DiagnoseCard` (already wired to the mock).** Replace
   the `diagnose(...)` import from `lib/migrate-api.ts` with the generated
   `useDiagnose` hook, and send:
   ```ts
   { failure: "validation",
     source_dialect: dialect,
     source_sql: source,
     converted_sql: convertedSql,
     validation_error: validation.errors.map(e => e.message).join("\n"),
     changes: converted.changes,
     warnings: converted.warnings }
   ```
   The page already holds every field.

The `diagnose` mock (and only that function) is then deleted from
`lib/migrate-api.ts`; `validate` and the dialect/example fixtures stay until the
validate spec lands.

## Testing

The two pure functions carry the test weight; the SDK call is mocked.

- **`build_messages`** — table-driven across both modes:
  - `failure="conversion"` → user message includes the source query and the
    converter error message; `locations` (line/col/snippet) are rendered when
    present and omitted when not; no "Failed Databricks SQL" / changelog sections.
  - `failure="validation"` → user message includes the converted SQL and
    warehouse error; changelog/warnings/source sections appear only when those
    fields are populated.
- **`parse_reply`** — the parsing contract:
  - one ```sql block → `suggested_sql` is the block, `explanation` is the prose;
  - no fence → `suggested_sql == fallback_sql`, explanation is the whole reply;
  - whitespace/case around the fence is tolerated.
- **`diagnose`** — monkeypatch `ws.serving_endpoints.query` to return a canned
  `QueryEndpointResponse`-shaped object; assert the dict it produces and that the
  fallback resolves correctly per mode (converted SQL vs. source SQL). No live
  FMAPI call.

Tests live under `tests/backend/agent/` (alongside main's `tests/backend/`).

## Open questions

1. **Prompt-injection surface.** The error string and SQL are pasted into the
   prompt verbatim. Acceptable for an internal migration tool; revisit if
   diagnose is ever exposed to untrusted input.
2. **Agentic re-validation (future).** Once real `/validate` exists, a
   validation-mode diagnosis could loop — propose a fix, re-validate, iterate —
   and the UI could stream the steps. Out of scope; the one-shot contract leaves
   room for a `/diagnose/iterate` variant later without changing this endpoint.
3. **Conversion-failure fix re-entry.** A suggested fix for a conversion failure
   is Databricks SQL, but the user's flow started from source dialect. Decide
   whether "apply" drops the fix into the converted-SQL pane (skipping
   re-conversion) or replaces the source box (re-running `/convert`). Leaning
   toward the former, since the suggestion is already Databricks SQL.
4. **Caller-supplied vs. server-fetched context.** The UI passes conversion
   `changes`/`warnings` (validation mode) and the `ConvertErrorDetail`
   (conversion mode) back into diagnose. An alternative is to re-derive them
   server-side from `source_sql` + `source_dialect`. Kept client-supplied for
   now (no redundant conversion, matches existing UI state); revisit if the
   payload proves unwieldy.
```
