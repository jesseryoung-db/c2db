-- dialect: oracle
-- xfail: Oracle (+) outer join is silently dropped to a CROSS JOIN (sqlglot warns it is unsupported)
SELECT e.name, d.name FROM emp e, dept d WHERE e.dept_id = d.id(+)
