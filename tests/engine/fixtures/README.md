# Conversion fixtures

Each `.sql` file here is one conversion test case, run by
`tests/engine/test_fixtures.py`. The harness reads the source SQL, runs it
through `convert()`, and checks it against a sibling expectation file.

Scope: **Oracle, Teradata, and SQL Server (T-SQL)** source dialects → Databricks.

## Source file format

A leading block of `-- key: value` comment lines configures the run; everything
after it is the query body passed to the engine.

```sql
-- dialect: oracle              (required) source dialect for convert()
-- table_map: SALES.CUST=main.sales.customer        (optional, repeatable)
-- column_map: SALES.CUST.CUST_ID=customer_id       (optional, repeatable; per-table:
--   <TABLE_KEY>.<COLUMN>=<new>, the column is the segment after the last dot)
-- exclude: qualify_columns      (optional) comma-separated excluded_rules
-- xfail: reason text            (optional) marks a known engine gap (see below)
SELECT NVL(a, 0) FROM SALES.CUST
```

## Expectation (exactly one per case)

- **`<name>.expected.sql`** — golden Databricks output; the engine must produce
  it verbatim (whitespace-normalized). Optionally pair with **`<name>.warning`**,
  whose lines must each appear in `result["warnings"]`.
- **`<name>.error`** — the conversion must raise; each non-blank line is a
  substring that must appear in `"<ExceptionType>: <message>"`. This is the
  "engine clearly explains why conversion is impossible" path (e.g. a sqlglot
  `ParseError`/`TokenError` on malformed SQL).

## Directories

- `oracle/`, `teradata/`, `tsql/` — dialect function/syntax conversions.
- `remap/` — `remap_identifiers` rule via `table_map`/`column_map` directives.
- `exclude/` — `excluded_rules` behavior.
- `warnings/` — constructs that pass through with an advisory warning.
- `errors/` — malformed SQL that must fail with a clear message.
- `xfail/` — **known gaps**: the engine silently emits semantically wrong SQL
  (neither a correct conversion nor an error). The `.expected.sql` holds the
  *correct* output; the test is marked `xfail`, so it documents the bug today
  and will flip to a failure (prompting removal of the marker) once fixed.
  Current gaps: Oracle `(+)` outer joins degrade to `CROSS JOIN`; Oracle
  `ROWNUM` passes through as a nonexistent column instead of becoming `LIMIT`.

## Adding a case

Drop in a `<name>.sql` with a `-- dialect:` header and one expectation file.
The harness auto-discovers it — no registration needed.
