# c2db — Demo Data (Seed Tables + Job) Spec

> Status: draft. Supports the validation feature (`03-validate.md`) with real
> tables so the convert→validate→diagnose loop can be demoed end-to-end against a
> live SQL Warehouse.

## Purpose

Validation (`03-validate.md`) runs `EXPLAIN` against a real warehouse, so a
convincing demo needs **tables that actually exist** in Unity Catalog. This spec
defines:

1. A small set of **demo tables** (`customer`, `employees`, `departments`,
   `customers`) that the example queries reference.
2. A **seeding notebook** that creates and populates them (idempotent).
3. A **Databricks Job** (Asset Bundle resource) that runs the notebook, so the
   demo environment is one `bundle deploy` + run away.
4. A companion **example-queries** file (`demo/example-queries.md`) with paste-able
   source-dialect queries that exercise each transformation and the failure→
   diagnose path.

## Where these live

```
c2db/
├── demo/
│   ├── example-queries.md            # paste-able demo queries (deliverable — already added)
│   └── notebooks/
│       └── seed_demo_tables.py       # Databricks notebook (source format)
└── resources/
    └── seed_demo_data.job.yml        # DAB job resource (included by databricks.yml)
```

## Catalog / schema

- Demo objects live at **`c2db_catalog.c2db_demo`** by default. The **catalog is
  configurable**: the seeding notebook/job take a `catalog` parameter, and the
  backend's `remap_identifiers` rule reads the same value from the
  `C2DB_DEMO_CATALOG` env var (default `c2db_catalog`) so the remap target stays in
  sync with wherever the tables were seeded. Schema is `c2db_demo`. Retarget by
  passing a different `catalog` to the job and setting `C2DB_DEMO_CATALOG` on the
  app to match.
- **Example queries use fully-qualified three-part names**
  (`c2db_catalog.c2db_demo.customer`). This matters: validation's `execute_statement` call
  sets no default catalog/schema, so only three-part names resolve. (One failure
  example deliberately uses a two-part name to trigger `TABLE_OR_VIEW_NOT_FOUND` →
  diagnose.)
- Column names are chosen to match what each example references **after
  conversion** (UC resolves case-insensitively but not across underscores), so the
  happy-path queries validate green. The T-SQL table therefore uses
  `CustomerID`/`Region`/`Status` (not snake_case) to match the bracketed
  identifiers in that example.

## Table definitions

| Table         | Columns                                                       | Feeds example (dialect) | Notes |
|---------------|---------------------------------------------------------------|-------------------------|-------|
| `customer`    | `cust_id BIGINT, region STRING, balance DECIMAL(18,2), status STRING` | Teradata        | `region` has NULLs → shows `NVL`→`COALESCE`. |
| `departments` | `dept_id BIGINT, dept_name STRING`                            | Oracle                  | Join target. |
| `employees`   | `emp_id BIGINT, dept_id BIGINT, bonus DECIMAL(18,2)`          | Oracle                  | `bonus` has NULLs (→ `NVL`/`COALESCE`); one row (`107`) has a `dept_id` with no matching department — the inner-join happy path drops it, the `(+)` failure example would have kept it. |
| `customers`   | `CustomerID BIGINT, Region STRING, Status STRING`            | SQL Server (T-SQL)      | Mixed-case names match the bracketed `[CustomerID]`/`[Region]`/`[Status]` identifiers. |
| `customer_master` | `customer_id BIGINT, region STRING, balance DECIMAL(18,2), status STRING` | Remap (schema migration) | The **target** of the schema-migration example: legacy `SALES.CUST` remaps here, and `CUST_ID` → `customer_id`. Distinct from `customer` so the rename demo doesn't collide with example #1. |

All five are managed Delta tables. Volumes are tiny (5–7 rows each) — enough for
`TOP`/`LIMIT` and `WHERE` filters to return rows in a demo.

## Seeding notebook (`demo/notebooks/seed_demo_tables.py`)

Idempotent: drops and recreates each table, then inserts the seed rows. Parameter
-driven via notebook widgets so the Job can pass `catalog`/`schema`.

```python
# Databricks notebook source
# MAGIC %md
# MAGIC # c2db — seed demo data
# MAGIC Creates and seeds the tables used by the SQL Migration Assistant demo
# MAGIC (`demo/example-queries.md`). Idempotent — safe to re-run.

# COMMAND ----------

dbutils.widgets.text("catalog", "c2db_catalog")
dbutils.widgets.text("schema", "c2db_demo")
catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")

# Catalog is configurable (widget / job parameter). Create it and the schema so
# the demo is self-contained regardless of the target catalog.
spark.sql(f"CREATE CATALOG IF NOT EXISTS `{catalog}`")
spark.sql(f"CREATE SCHEMA IF NOT EXISTS `{catalog}`.`{schema}`")
spark.sql(f"USE `{catalog}`.`{schema}`")
print(f"Seeding into {catalog}.{schema}")

# COMMAND ----------

# MAGIC %md ## customer — Teradata example (TOP, NVL, NULL region)

# COMMAND ----------

spark.sql("DROP TABLE IF EXISTS customer")
spark.sql("""
CREATE TABLE customer (
    cust_id BIGINT,
    region  STRING,
    balance DECIMAL(18, 2),
    status  STRING
)
""")
spark.sql("""
INSERT INTO customer VALUES
    (1, 'EMEA', 15200.50, 'ACTIVE'),
    (2, NULL,    8300.00, 'ACTIVE'),
    (3, 'APAC',   420.00, 'INACTIVE'),
    (4, 'AMER', 97650.25, 'ACTIVE'),
    (5, NULL,       0.00, 'ACTIVE'),
    (6, 'EMEA',  5400.10, 'INACTIVE')
""")

# COMMAND ----------

# MAGIC %md ## departments + employees — Oracle example ((+) join, NVL, ROWNUM)

# COMMAND ----------

spark.sql("DROP TABLE IF EXISTS departments")
spark.sql("""
CREATE TABLE departments (
    dept_id   BIGINT,
    dept_name STRING
)
""")
spark.sql("""
INSERT INTO departments VALUES
    (10, 'Sales'),
    (20, 'Engineering'),
    (30, 'Finance'),
    (40, 'Support')
""")

spark.sql("DROP TABLE IF EXISTS employees")
spark.sql("""
CREATE TABLE employees (
    emp_id  BIGINT,
    dept_id BIGINT,
    bonus   DECIMAL(18, 2)
)
""")
# emp 107 -> dept 99 (no match): the (+) LEFT JOIN keeps it with a NULL dept_name.
spark.sql("""
INSERT INTO employees VALUES
    (101, 10, 5000.00),
    (102, 20,    NULL),
    (103, 20, 7500.00),
    (104, 30,    NULL),
    (105, 40, 1200.00),
    (106, 10, 3000.00),
    (107, 99,  500.00)
""")

# COMMAND ----------

# MAGIC %md ## customers — T-SQL example (TOP, ISNULL, GETDATE, [brackets], NOLOCK)

# COMMAND ----------

spark.sql("DROP TABLE IF EXISTS customers")
spark.sql("""
CREATE TABLE customers (
    CustomerID BIGINT,
    Region     STRING,
    Status     STRING
)
""")
spark.sql("""
INSERT INTO customers VALUES
    (1001, 'West', 'A'),
    (1002,  NULL,  'A'),
    (1003, 'East', 'I'),
    (1004, 'North','A'),
    (1005,  NULL,  'I')
""")

# COMMAND ----------

# MAGIC %md ## customer_master — schema-migration target (SALES.CUST → here, CUST_ID → customer_id)

# COMMAND ----------

spark.sql("DROP TABLE IF EXISTS customer_master")
spark.sql("""
CREATE TABLE customer_master (
    customer_id BIGINT,
    region      STRING,
    balance     DECIMAL(18, 2),
    status      STRING
)
""")
spark.sql("""
INSERT INTO customer_master VALUES
    (1, 'EMEA', 15200.50, 'ACTIVE'),
    (2, NULL,    8300.00, 'ACTIVE'),
    (3, 'APAC',   420.00, 'INACTIVE'),
    (4, 'AMER', 97650.25, 'ACTIVE'),
    (5, NULL,       0.00, 'ACTIVE')
""")

# COMMAND ----------

# MAGIC %md ## Verify

# COMMAND ----------

for t in ("customer", "departments", "employees", "customers", "customer_master"):
    n = spark.table(t).count()
    print(f"{catalog}.{schema}.{t}: {n} rows")
```

## Schema migration & column rename (the `remap_identifiers` demo)

A core selling point of the tool is **migrating references**: a legacy query
points at an old schema and old column names, and conversion rewrites them to the
Databricks target. That work is done by the engine's `remap_identifiers` rule
(`01-engine.md`), which applies two module-level maps **seeded per deployment**.
For the demo we map a legacy `SALES`/`DBO` schema onto the seeded demo tables, so
**every** example query (which references the legacy names) shows at least a table
rename. The target catalog is driven by the `C2DB_DEMO_CATALOG` env var so it
tracks wherever the seeding job ran; lookups are case-insensitive:

```python
# src/c2db/backend/engine/rules/remap_identifiers.py
DEMO_CATALOG = os.environ.get("C2DB_DEMO_CATALOG", "c2db_catalog")
DEMO_SCHEMA = "c2db_demo"

TABLE_MAP = {
    "SALES.CUSTOMER":   f"{DEMO_CATALOG}.{DEMO_SCHEMA}.customer",
    "SALES.EMPLOYEE":   f"{DEMO_CATALOG}.{DEMO_SCHEMA}.employees",
    "SALES.DEPARTMENT": f"{DEMO_CATALOG}.{DEMO_SCHEMA}.departments",
    "SALES.CUST":       f"{DEMO_CATALOG}.{DEMO_SCHEMA}.customer_master",
    "DBO.CUSTOMERS":    f"{DEMO_CATALOG}.{DEMO_SCHEMA}.customers",
}
COLUMN_MAP = {
    "CUST_ID": "customer_id",
}
```

The column rename (`CUST_ID` → `customer_id`) targets the `customer_master`
example specifically; the other examples avoid that column name so the global
column map doesn't misfire. With these in place, the legacy query

```sql
SELECT CUST_ID, NVL(region, 'NA') AS region, balance
FROM SALES.CUST
WHERE status = 'ACTIVE';
```

converts to target the new table and renamed column, and the **Changes** tab shows
`renamed table SALES.CUST → c2db_catalog.c2db_demo.customer_master` and `renamed column
CUST_ID → customer_id`. Because `customer_master` actually has `customer_id`,
validation passes.

Notes / things to confirm during implementation:

- **Seeding the maps is the "update the rule" step.** These entries are demo data
  living in the rule module; they're no-ops for any query that doesn't reference
  `SALES.CUST` / `CUST_ID`, so they don't affect the other examples. (Longer term,
  per `01-engine.md` open Q#5, these maps would be fed at runtime per customer
  rather than hardcoded — for the demo, hardcoding is fine.)
- **Map-key casing.** The keys must match the identifiers as the engine sees them
  after parsing the source dialect (sqlglot may normalize case). Oracle upper-cases
  unquoted identifiers, so `SALES.CUST` / `CUST_ID` are the expected keys — but
  verify against the actual parsed tree and, if needed, normalize keys (casefold)
  in `remap_identifiers` so the lookup is robust. This is the one piece of the
  remap demo to validate empirically.
- **Target catalog is configurable, schema is fixed.** The `TABLE_MAP` value's
  catalog comes from `C2DB_DEMO_CATALOG` (default `c2db_catalog`); the schema
  (`c2db_demo`) and table name are fixed. If you retarget the seeding job to a
  different catalog, set `C2DB_DEMO_CATALOG` on the app to match.

## Databricks Job (`resources/seed_demo_data.job.yml`)

A one-task job that runs the notebook on serverless compute. Declared as a DAB
resource so it ships with `databricks bundle deploy`.

```yaml
resources:
  jobs:
    seed_demo_data:
      name: "c2db — seed demo data"
      tasks:
        - task_key: seed
          notebook_task:
            notebook_path: ../demo/notebooks/seed_demo_tables.py
            base_parameters:
              catalog: c2db_catalog
              schema: c2db_demo
          # No job_cluster / existing_cluster_id → runs on serverless job compute.
```

Notes:

- **Inclusion.** apx's generated `databricks.yml` should pick this up via an
  `include: ["resources/*.yml"]` glob. If it doesn't already, add that to
  `databricks.yml` (verify during implementation).
- **Compute.** Serverless keeps the demo zero-config. If the target workspace
  doesn't have serverless jobs enabled, add a small `job_clusters` entry and
  reference it with `job_cluster_key` instead.
- **Warehouse vs. notebook.** Table creation runs in the notebook (Spark), not on
  the SQL Warehouse — only the app's *validation* uses the warehouse. Both must
  point at the same catalog/schema for the demo to line up (default
  `c2db_catalog` / `c2db_demo`, with the app's `C2DB_DEMO_CATALOG` matching the
  job's `catalog`).
- **Permissions.** The principal running the job needs `CREATE CATALOG` (or a
  pre-existing catalog) plus `CREATE SCHEMA`/`CREATE TABLE`. The user who later
  runs validation needs `SELECT` on these tables — and the app must hold the
  `sql` OBO scope (`databricks.yml` → `user_api_scopes`) so validation can reach
  the warehouse on the user's behalf (see `03-validate.md`).

## How to run the demo

1. `databricks bundle deploy -p <profile>` — ships the app, the notebook, and the
   job.
2. Run the **`seed_demo_data`** job once (UI or `databricks bundle run
   seed_demo_data -p <profile>`). It creates `c2db_catalog.c2db_demo.*`.
   - Alternatively, open `demo/notebooks/seed_demo_tables.py` in the workspace and
     Run All — same result.
3. Open the app and walk through `demo/example-queries.md`: paste each query, pick
   its dialect, Convert, Validate, and (for the failure cases) Diagnose.

## Relationship to the example queries

`demo/example-queries.md` is the script for the demo. Every happy-path query there
references these tables by three-part name and validates green; the failure
queries are designed to fail validation (or conversion) in a way the diagnose
agent can explain and fix. If you change a table's columns here, update the
matching example there.
</content>
