# c2db — Example Queries

Paste-able queries for demoing the **convert → validate → diagnose** loop in the
SQL Migration Assistant. They mirror the in-app **Load example** picker.

Each query references a **legacy `SALES`/`DBO` schema**, which the
`remap_identifiers` rule rewrites onto the seeded demo tables in
**`c2db_catalog.c2db_demo`** (see `spec/04-demo-data.md`). So every example shows
at least a table rename in the **Changes** tab — and most also leave columns
unqualified so `qualify_columns` visibly fires.

For each one: pick it from **Load example** (or paste it and choose the dialect),
click **Convert**, inspect the **Changes**/**Warnings** tabs, then **Validate**.

| Legacy name | Remaps to |
|---|---|
| `SALES.CUSTOMER` | `c2db_catalog.c2db_demo.customer` |
| `SALES.EMPLOYEE` | `c2db_catalog.c2db_demo.employees` |
| `SALES.DEPARTMENT` | `c2db_catalog.c2db_demo.departments` |
| `SALES.CUST` | `c2db_catalog.c2db_demo.customer_master` |
| `DBO.CUSTOMERS` | `c2db_catalog.c2db_demo.customers` |
| column `CUST_ID` | `customer_id` |

---

## 1. Teradata — `TOP` + `QUALIFY` ranking

**Dialect:** Teradata

```sql
SELECT TOP 5
  region,
  balance,
  RANK() OVER (PARTITION BY region ORDER BY balance DESC) AS region_rank
FROM SALES.CUSTOMER
WHERE status = 'ACTIVE'
QUALIFY region_rank <= 2;
```

**Demonstrates:** `remap_identifiers` (`SALES.CUSTOMER` → `…customer`),
`qualify_columns` (the bare `region`/`balance`/`status` get qualified to the
source table), `TOP n` → `LIMIT n`, and the `QUALIFY` alias inlined to the full
window expression. **Validates green.**

## 2. Teradata — CTE + aggregates + window

**Dialect:** Teradata

```sql
WITH dept_stats AS (
  SELECT
    dept_id,
    COUNT(*) AS headcount,
    ZEROIFNULL(SUM(bonus)) AS total_bonus
  FROM SALES.EMPLOYEE
  GROUP BY dept_id
)
SELECT
  d.dept_name,
  s.headcount,
  s.total_bonus,
  RANK() OVER (ORDER BY s.total_bonus DESC) AS bonus_rank
FROM dept_stats s
JOIN SALES.DEPARTMENT d ON s.dept_id = d.dept_id
ORDER BY s.total_bonus DESC;
```

**Demonstrates:** two table remaps (`SALES.EMPLOYEE`, `SALES.DEPARTMENT`),
`qualify_columns` inside the CTE, plus a CTE and `RANK()` window. **Validates
green.**

## 3. Teradata — string & cast functions

**Dialect:** Teradata

```sql
SELECT TOP 10
  TRIM(region) AS region_trimmed,
  CHARACTER_LENGTH(region) AS region_len,
  region || ':' || CAST(balance AS VARCHAR(20)) AS region_balance,
  COALESCE(region, 'N/A') AS region_safe,
  SUBSTRING(status FROM 1 FOR 3) AS status_abbr
FROM SALES.CUSTOMER
ORDER BY balance DESC;
```

**Demonstrates:** table remap + `qualify_columns`, and a cluster of function
rewrites — `CHARACTER_LENGTH` → `LENGTH`, `CAST(... AS VARCHAR(n))` → `STRING`,
`SUBSTRING(x FROM a FOR b)` → positional `SUBSTRING(x, a, b)`. **Validates green.**

## 4. Oracle — schema migration + column rename

**Dialect:** Oracle

```sql
SELECT
  CUST_ID,
  NVL(region, 'NA') AS region,
  balance
FROM SALES.CUST
WHERE status = 'ACTIVE'
ORDER BY balance DESC;
```

**Demonstrates:** the full migration story — `remap_identifiers` rewrites **both**
the table (`SALES.CUST` → `…customer_master`) **and** the column (`CUST_ID` →
`customer_id`), `NVL` → `COALESCE`, and `qualify_columns`. Because
`customer_master` actually has a `customer_id` column, it **validates green.**

## 5. SQL Server (T-SQL) — CTE + `ISNULL`/`IIF` + `RANK`

**Dialect:** SQL Server (T-SQL)

```sql
WITH regional AS (
  SELECT
    Region,
    COUNT(*) AS n
  FROM DBO.CUSTOMERS
  WHERE Status = 'A'
  GROUP BY Region
)
SELECT
  ISNULL(Region, 'UNKNOWN') AS region,
  n,
  IIF(n > 1, 'multi', 'single') AS bucket,
  RANK() OVER (ORDER BY n DESC) AS rnk
FROM regional
ORDER BY n DESC;
```

**Demonstrates:** table remap (`DBO.CUSTOMERS` → `…customers`),
`qualify_columns`, `ISNULL` → `COALESCE`, `IIF(c, a, b)` → `IF(c, a, b)`, and a
`RANK()` window over a CTE. **Validates green.**

## 6. Teradata — `CSUM` with no Databricks equivalent (fails → diagnose)

**Dialect:** Teradata

```sql
SELECT
  cust_id,
  balance,
  CSUM(balance, cust_id) AS running_balance
FROM SALES.CUSTOMER
WHERE status = 'ACTIVE';
```

**Demonstrates Teradata-specific syntax that can't be transpiled.** `CSUM` is one
of Teradata's legacy ordered-analytical functions (alongside `MSUM`, `MAVG`,
`MDIFF`) — sqlglot has no mapping, so it passes through verbatim. The table remap
and `qualify_columns` still apply, and `lint_unsupported` raises a **warning** that
`CSUM` has no Databricks equivalent (check the **Warnings** tab). At the warehouse
it **fails validation** with `UNRESOLVED_ROUTINE`. Click **Diagnose**: the AI
explains that `CSUM(balance, cust_id)` must become a windowed aggregate —
`SUM(balance) OVER (ORDER BY cust_id ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT
ROW)`.

## 7. Oracle — `(+)` outer join + `ROWNUM` (fails → diagnose)

**Dialect:** Oracle

```sql
SELECT e.emp_id, d.dept_name
FROM SALES.EMPLOYEE e, SALES.DEPARTMENT d
WHERE e.dept_id = d.dept_id(+)
  AND ROWNUM <= 50;
```

**Demonstrates the failure → fix loop.** The table remaps still apply, and
`lint_unsupported` raises a **warning** that `ROWNUM` has no Databricks
equivalent (check the **Warnings** tab). sqlglot drops the `(+)` outer join to a
`CROSS JOIN` and leaves `ROWNUM` as an unresolved column, so **validation fails**
with `UNRESOLVED_COLUMN`. Click **Diagnose** to have the AI explain the gap and
suggest the correct rewrite (an explicit `LEFT JOIN` plus `LIMIT 50`) — the whole
reason the convert → validate → diagnose loop exists.

---

## Tip: "Open in SQL editor"

For any converted query, use **Open in SQL editor** to drop it into a Databricks
SQL editor draft (pointed at the demo warehouse) and run it for real — handy for
showing actual result rows after a green validation.
