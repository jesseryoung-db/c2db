# c2db — Conversion Engine Spec

> Status: draft. Assumes the apx layout: this module lives at
> `src/c2db/backend/engine/`.
>
> **Note on the UI:** the convert→validate→diagnose frontend already landed on
> `main` (`ui/routes/index.tsx` + a mock `ui/lib/migrate-api.ts`). That UI was
> built from the *original* spec draft (phased, itemized `applied_rules`). This
> document has since iterated past that shape, and **these engine decisions take
> precedence**. Reconciling the engine output with the UI contract is a separate,
> upcoming integration feature — not in scope here.

## Purpose

The engine turns a pasted source-dialect query into a formatted Databricks-SQL
query in two steps:

1. **Transpile** the query from its source dialect to Databricks SQL using
   sqlglot's built-in dialect support. This does the heavy lifting — function
   maps (`NVL`→`COALESCE`, `DECODE`→`CASE`), `TOP`/`ROWNUM`→`LIMIT`, Oracle
   `(+)` outer joins → ANSI joins, `FROM DUAL` removal, quoting/casing, etc.
2. **Apply our rules** — a sequence of small functions that do what sqlglot
   *can't* know: customer-specific table/column renames, best-practice
   enforcement, and advisory lint warnings.

It returns the formatted SQL plus a structured changelog of what our rules did —
consumed by the UI and, later, the diagnose agent.

## Design principles

- **sqlglot's transpiler is the engine; our rules are a thin layer on top.** We
  do not reimplement dialect translation as rules. We transpile first, then run
  rules over the resulting Databricks AST.
- **Rules are dialect-agnostic.** Because transpilation happens first, every
  rule operates on a Databricks-dialect AST. Rule authors think only in
  Databricks terms — never Oracle/Teradata quirks. (`source_dialect` is still
  passed to every rule for the rare one that needs to know the origin.)
- **A rule is just a function.** No base classes, no `Rule`/`NodeRule`
  hierarchy. A rule is `(tree, source_dialect) -> (tree, messages, warnings)`,
  registered with a `@rule` decorator and living in its own file. There is no
  shared context object — the only per-request input is the source dialect, and
  a rule's two outputs (changelog `messages`, advisory `warnings`) are returned,
  not written into a mutable sink.
- **Pure Python, zero app deps.** The engine imports only `sqlglot` (and
  stdlib). No FastAPI, no databricks-sdk. Unit-testable in isolation.
- **Many small rules over few big ones.** Each rule does one transform, lives in
  one file, and is independently testable.
- **Explain the work, at a coarse grain.** The changelog is meant to be shown to
  the user, so every entry carries displayable text: a friendly `description`
  plus per-run `messages` of what actually changed. But we keep the grain coarse
  — the dialect translation is reported as **one** summary line, not an itemized
  list of every function/syntax rewrite sqlglot performed. Add an explicit rule
  for a conversion only when it genuinely needs to stand on its own in the UI.

## Module layout

```
src/c2db/backend/engine/
├── __init__.py        # public surface: convert, available_rules, TARGET_DIALECT
├── pipeline.py        # convert(): transpile (sqlglot) → registered rules → format
├── formatter.py       # format_sql(tree, dialect) — thin pretty-print wrapper
└── rules/
    ├── __init__.py    # defines TARGET_DIALECT; auto-imports submodules so every @rule registers
    ├── registry.py    # @rule decorator + registered_rules() + available_rules()
    ├── remap_identifiers.py
    ├── qualify_columns.py
    └── lint_unsupported.py
```

There is no `context.py`. An earlier draft threaded a `RuleContext` object
through every rule, but it collapsed to a single input field (`source_dialect`)
once the target dialect became a constant and the maps moved into their rule —
so rules now just take `source_dialect: str` directly.

Each rule is one file. Dropping a new file into `rules/` auto-registers it — no
central list to edit.

## Core types

### The target dialect

The target is always Databricks. It lives as a single module constant in
`rules/__init__.py` and is imported wherever needed — never passed around as
configurable data:

```python
# rules/__init__.py
TARGET_DIALECT = "databricks"
```

### Customer maps

Table- and column-rename maps are **input-only** config consumed by exactly one
rule, so they live as module-level constants in that rule (`remap_identifiers`),
seeded empty and populated per deployment — not threaded through every rule:

```python
# rules/remap_identifiers.py
TABLE_MAP: dict[str, str] = {}   # "SALES.CUST" -> "main.sales.customer"
COLUMN_MAP: dict[str, str] = {}  # "CUST_ID"    -> "customer_id"
```

(When a customer-specific source eventually feeds these at runtime, that's the
injection point flagged in open question #5 — at which point they move out of
the module.)

### Rule signature

A rule is a plain function. It receives the (Databricks-dialect) AST and the
source dialect, and returns a 3-tuple: the possibly-modified tree, a list of
human-readable changelog `messages` (empty = no-op), and a list of advisory
`warnings` for the UI (empty for most rules).

```python
import sqlglot.expressions as exp

def my_rule(tree: exp.Expression, source_dialect: str) -> tuple[exp.Expression, list[str], list[str]]:
    ...
    return tree, messages, warnings
```

`messages` and `warnings` are distinct channels: `messages` describe successful
transforms the rule applied (shown in the changelog), `warnings` flag things the
rule noticed but couldn't fix (shown as advisories). The pipeline concatenates
each across all rules. Most rules are a single per-node visitor over sqlglot's
`tree.transform()`, which walks every node and replaces any node the visitor
returns.

## Registry

A decorator collects rules; the pipeline runs them sorted by `order`. The rules
package auto-imports its submodules so simply defining a `@rule` in a new file
registers it.

```python
# rules/registry.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable
import sqlglot.expressions as exp

RuleFn = Callable[[exp.Expression, str], tuple[exp.Expression, list[str], list[str]]]

@dataclass
class RegisteredRule:
    fn: RuleFn
    order: int
    name: str
    description: str

_RULES: list[RegisteredRule] = []

def rule(fn: RuleFn | None = None, *, order: int = 100, name: str | None = None):
    """Register a rule. Use bare `@rule` or `@rule(order=10, name=...)`.
    `order` controls run order (lower first); description comes from the docstring."""
    def wrap(f: RuleFn) -> RuleFn:
        _RULES.append(RegisteredRule(
            fn=f,
            order=order,
            name=name or getattr(f, "__name__", "rule"),
            description=(f.__doc__ or "").strip(),
        ))
        return f
    return wrap(fn) if fn is not None else wrap

def registered_rules() -> list[RegisteredRule]:
    return sorted(_RULES, key=lambda r: r.order)   # stable: ties keep import order

def available_rules() -> list[dict[str, str]]:
    """Name + description for every registered rule, in run order — for the UI's
    optional-rule toggles (the names are what `convert(excluded_rules=...)` accepts)."""
    return [{"name": r.name, "description": r.description} for r in registered_rules()]
```

```python
# rules/__init__.py
import importlib
import pkgutil
from .registry import rule, registered_rules, available_rules, RegisteredRule  # noqa: F401

TARGET_DIALECT = "databricks"

# Import every submodule so its @rule decorators run on package import.
for _module in pkgutil.iter_modules(__path__):
    if not _module.name.startswith("_") and _module.name != "registry":
        importlib.import_module(f"{__name__}.{_module.name}")
```

Ordering is an explicit `order` integer rather than a phase enum. Suggested
convention (leaves room between for inserts):

| `order` | kind                | example              |
| ------- | ------------------- | -------------------- |
| 10–19   | identifier remap    | `remap_identifiers`  |
| 20–29   | best-practice       | `qualify_columns`    |
| 90–99   | advisory lint       | `lint_unsupported`   |

## Pipeline

```python
# pipeline.py
import sqlglot
from .formatter import format_sql
from .rules import TARGET_DIALECT, registered_rules

def convert(sql: str, source_dialect: str, excluded_rules: list[str] | None = None) -> dict:
    excluded = set(excluded_rules or [])

    # 1. Transpile source -> Databricks via sqlglot's built-in dialect support,
    #    then re-parse so our rules operate on a Databricks-dialect AST.
    databricks_sql = sqlglot.transpile(sql, read=source_dialect, write=TARGET_DIALECT)[0]
    tree = sqlglot.parse_one(databricks_sql, read=TARGET_DIALECT)

    # One coarse entry for the dialect translation — we deliberately do NOT
    # itemize the individual function/syntax rewrites sqlglot performed.
    changes = [{
        "rule": "dialect-transpile",
        "description": f"Translated {source_dialect} SQL to the Databricks dialect.",
        "messages": [],
    }]
    warnings: list[str] = []

    # 2. Apply our registered rules in order, skipping any the caller excluded.
    #    Each contributes displayable changelog text and/or advisory warnings.
    for r in registered_rules():
        if r.name in excluded:
            continue
        tree, messages, rule_warnings = r.fn(tree, source_dialect)
        if messages:
            changes.append({
                "rule": r.name,                # stable id (function name)
                "description": r.description,  # friendly label, from the docstring
                "messages": messages,          # what it changed this run
            })
        warnings.extend(rule_warnings)

    return {
        "converted_sql": format_sql(tree, TARGET_DIALECT),
        "changes": changes,        # transpile summary + each rule that did something
        "warnings": warnings,      # concatenated across all rules
    }
```

The always-on `dialect-transpile` summary is **not** a registered rule, so it is
absent from `available_rules()` and cannot be excluded — the dialect translation
is the engine's core job, and only the optional rules layered on top are
toggleable.

`formatter.py` is a thin wrapper: `tree.sql(dialect=target, pretty=True)`, with
room later for house style (indentation, keyword case, comma placement).

## Example rule

`remap_identifiers` handles both table and column renames in one visitor (they
share a single tree walk, so they're one rule rather than two). Note the table
branch keys off the name parts and re-attaches any alias — keying off
`node.sql()` would miss aliased tables (`SALES.CUST AS c` never matches the map
key) and `exp.to_table()` alone would drop the alias, breaking column refs.

```python
# rules/remap_identifiers.py
import sqlglot.expressions as exp
from . import TARGET_DIALECT
from .registry import rule

TABLE_MAP: dict[str, str] = {}
COLUMN_MAP: dict[str, str] = {}

@rule(order=10)
def remap_identifiers(tree: exp.Expression, source_dialect: str) -> tuple[exp.Expression, list[str], list[str]]:
    """Apply the customer table- and column-name maps to every reference."""
    messages: list[str] = []

    def visit(node: exp.Expression) -> exp.Expression:
        if isinstance(node, exp.Table):
            key = ".".join(p for p in (node.catalog, node.db, node.name) if p)
            target = TABLE_MAP.get(key)
            if target:
                messages.append(f"renamed table {key} → {target}")
                renamed = exp.to_table(target)
                if node.alias:
                    renamed.set("alias", node.args["alias"])
                return renamed
        elif isinstance(node, exp.Column):
            key = node.sql(dialect=TARGET_DIALECT)
            target = COLUMN_MAP.get(key)
            if target:
                messages.append(f"renamed column {key} → {target}")
                return exp.column(target)
        return node

    return tree.transform(visit), messages, []
```

## Built-in rule set (Phase 1)

Because transpilation runs first, the `normalize`/`rewrite`-style conversions
from earlier drafts (`(+)` joins, `FROM DUAL`, `NVL`, `TOP`/`ROWNUM`) are
handled by sqlglot and need **no** rules. The seed rules are only the genuinely
custom layer:

| `order` | Rule                | What it does                                                        |
| ------- | ------------------- | ------------------------------------------------------------------- |
| 10      | `remap_identifiers` | Apply `TABLE_MAP` + `COLUMN_MAP` to every table/column reference     |
| 20      | `qualify_columns`   | Thin wrap over `sqlglot.optimizer.qualify` to fully-qualify columns |
| 90      | `lint_unsupported`  | Advisory-only: return warnings for constructs needing human review  |

A rule that depends on source semantics sqlglot doesn't preserve (e.g.
Teradata `CASESPECIFIC`/trailing-blank `TRIM` behavior) can branch on its
`source_dialect` argument; add it only if a real case demands it.

## Reporting

`convert()` returns `changes` + `warnings`. Each `changes` entry is
`{rule, description, messages}` — `description` is displayable label text,
`messages` are the specifics of what changed this run. The list always opens
with the coarse `dialect-transpile` summary, followed by one entry per custom
rule that fired. This serves:

1. The **UI** — render each entry's `description` with its `messages` beneath,
   e.g. "Translated oracle SQL to the Databricks dialect" then "Apply the
   customer table-name map · renamed table SALES.CUST → main.sales.customer".
2. The **diagnose agent** — when validation fails, the changelog tells the agent
   what we transformed, sharpening its diagnosis.

The grain is intentionally coarse: the dialect translation is one summary line,
not an itemized rewrite log. If a specific dialect conversion must stand on its
own in the UI, promote it to an explicit rule.

`warnings` is a flat list, concatenated across every rule that returned any (the
`messages`/`warnings` split is per-rule: `messages` = successful transforms,
`warnings` = advisories the rule couldn't act on, e.g. `lint_unsupported`
flagging a `Command` node sqlglot couldn't parse).

### Rule discovery and exclusion (UI)

`available_rules()` returns `[{name, description}]` for every registered rule, in
run order — the set the UI renders as optional toggles. `convert()` takes an
`excluded_rules: list[str]` of rule names to skip; an excluded rule neither
transforms the tree nor appears in `changes`. The two share one vocabulary: the
names from `available_rules()` are exactly what `excluded_rules` accepts. The
`dialect-transpile` summary is not a registered rule, so it is neither listed nor
excludable.

## Testing

Each rule is a pure `(sql_in, source_dialect) -> (sql_out, messages, warnings)`.
Tests live in `tests/engine/` and are table-driven. A `run_single_rule` helper
parses Databricks SQL, applies one rule, and regenerates — so rules are tested in
isolation. The customer maps are module constants, so tests inject entries with
`monkeypatch.setattr` on the rule module rather than through any context. The
full `convert()` pipeline is also tested end-to-end (source SQL → Databricks SQL).

```python
def test_remap_tables(monkeypatch):
    monkeypatch.setattr(remap_mod, "TABLE_MAP", {"SALES.CUST": "main.sales.customer"})
    out, msgs, warns = run_single_rule(remap_identifiers, "SELECT * FROM SALES.CUST")
    assert "main.sales.customer" in out
    assert msgs

# Transpilation is exercised through the full pipeline, not per-rule:
def test_pipeline_transpiles_nvl():
    result = convert("SELECT NVL(a, 0) FROM t", "oracle")
    assert "COALESCE" in result["converted_sql"]
```

The **methodology is test-driven, not speculative**: rely on sqlglot's
transpiler for dialect conversion, write pipeline tests for the conversions you
care about, and add an explicit rule only where sqlglot's output is actually
wrong or where a transform is genuinely customer-specific.

## Open questions

1. **Transpile granularity** — `transpile()` returns a list (one per statement).
   Phase 1 is single-statement (`[0]`); revisit for multi-statement scripts.
2. **`qualify_columns` without schema** — `sqlglot.optimizer.qualify` is far more
   useful with table schemas. Phase 1 runs it best-effort; later we may feed it
   schema pulled from the warehouse.
3. **Parse/transpile-failure handling** — how to surface sqlglot errors to the
   user (and whether the diagnose agent helps with conversion failures, not just
   validation failures).
4. **Rule toggling** — *resolved.* `available_rules()` exposes the toggleable
   rules and `convert(excluded_rules=...)` skips them by name (see "Rule
   discovery and exclusion" above). Exclusion is per-call, not a persisted
   `enabled` flag; if the UI later needs per-customer defaults, persist a set of
   excluded names and pass it in.
5. **Dependency injection into rules** — deliberately deferred. Rules stay pure
   `(tree, source_dialect)` functions and the engine stays sqlglot-only for now.
   When a rule genuinely needs a live resource (e.g. `qualify_columns` fetching
   schemas from a warehouse, see #2) or per-customer maps fed at runtime (the
   `TABLE_MAP`/`COLUMN_MAP` constants), we'll add injection then — keeping the
   engine pure today leaves that path open without committing to a mechanism
   prematurely.
6. **UI contract reconciliation** — the merged UI expects a phased, itemized
   `applied_rules` shape (`{rule_id, phase, description, changed, messages}`) and a
   `tsql` dialect. Our engine emits the simpler `changes` shape. Bridging the two
   (either an adapter in the router or revisiting one side) is a dedicated
   upcoming integration feature, out of scope for the engine itself.
