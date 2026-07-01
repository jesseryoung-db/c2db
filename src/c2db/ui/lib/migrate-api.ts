/**
 * UI-owned static data for the c2db SQL migration flow.
 *
 * `convert`, `validate`, `editorLink`, and `diagnose` are all served by the real
 * backend (see the generated hooks in `lib/api.ts`). What remains here is the
 * source-dialect list and the curated example queries the UI can load — these
 * have no backend yet and live client-side.
 */

export type SourceDialect = "teradata" | "oracle" | "tsql";

export const SOURCE_DIALECTS: { value: SourceDialect; label: string }[] = [
  { value: "teradata", label: "Teradata" },
  { value: "oracle", label: "Oracle" },
  { value: "tsql", label: "SQL Server (T-SQL)" },
];

// ---------------------------------------------------------------------------
// Curated example queries. Each references a legacy `SALES`/`DBO` schema so the
// remap_identifiers rule rewrites it onto the seeded demo tables — every example
// shows a table (and, for #4, column) rename. Most leave columns unqualified so
// qualify_columns visibly fires; the last is intentionally broken to show the
// validate → diagnose loop. All verified against c2db_catalog.c2db_demo.
// Weighted toward Teradata, plus one Oracle, one T-SQL, and one failing query.
// ---------------------------------------------------------------------------

export interface Example {
  label: string;
  dialect: SourceDialect;
  sql: string;
}

export const EXAMPLES: Example[] = [
  {
    label: "Teradata · TOP + QUALIFY ranking",
    dialect: "teradata",
    sql: `SELECT TOP 5
  region,
  balance,
  RANK() OVER (PARTITION BY region ORDER BY balance DESC) AS region_rank
FROM SALES.CUSTOMER
WHERE status = 'ACTIVE'
QUALIFY region_rank <= 2;`,
  },
  {
    label: "Teradata · CTE + aggregates + window",
    dialect: "teradata",
    sql: `WITH dept_stats AS (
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
ORDER BY s.total_bonus DESC;`,
  },
  {
    label: "Teradata · string & cast functions",
    dialect: "teradata",
    sql: `SELECT TOP 10
  TRIM(region) AS region_trimmed,
  CHARACTER_LENGTH(region) AS region_len,
  region || ':' || CAST(balance AS VARCHAR(20)) AS region_balance,
  COALESCE(region, 'N/A') AS region_safe,
  SUBSTRING(status FROM 1 FOR 3) AS status_abbr
FROM SALES.CUSTOMER
ORDER BY balance DESC;`,
  },
  {
    label: "Oracle · schema migration + column rename",
    dialect: "oracle",
    sql: `SELECT
  CUST_ID,
  NVL(region, 'NA') AS region,
  balance
FROM SALES.CUST
WHERE status = 'ACTIVE'
ORDER BY balance DESC;`,
  },
  {
    label: "T-SQL · CTE + ISNULL/IIF + RANK",
    dialect: "tsql",
    sql: `WITH regional AS (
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
ORDER BY n DESC;`,
  },
  {
    label: "Teradata · CSUM — no Databricks equivalent (fails → diagnose)",
    dialect: "teradata",
    sql: `SELECT
  cust_id,
  balance,
  CSUM(balance, cust_id) AS running_balance
FROM SALES.CUSTOMER
WHERE status = 'ACTIVE';`,
  },
  {
    label: "Oracle · (+) outer join + ROWNUM (fails → diagnose)",
    dialect: "oracle",
    sql: `SELECT e.emp_id, d.dept_name
FROM SALES.EMPLOYEE e, SALES.DEPARTMENT d
WHERE e.dept_id = d.dept_id(+)
  AND ROWNUM <= 50;`,
  },
];
