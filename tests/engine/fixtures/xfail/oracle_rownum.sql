-- dialect: oracle
-- xfail: Oracle ROWNUM is passed through as a column reference; Databricks has no ROWNUM (should become LIMIT)
SELECT * FROM t WHERE ROWNUM <= 10
