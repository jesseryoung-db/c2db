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

# MAGIC %md ## departments + employees — Oracle example (join, NVL)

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
# emp 107 -> dept 99 (no match): an inner join drops it; the legacy (+) outer
# join would have kept it — used by the failure/diagnose example.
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

# MAGIC %md ## customer_master — schema-migration target (SALES.CUST -> here, CUST_ID -> customer_id)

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
