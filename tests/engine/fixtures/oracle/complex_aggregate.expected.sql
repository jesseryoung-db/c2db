SELECT
  d.name AS dept,
  COUNT(*) AS headcount,
  AVG(e.salary) AS avg_salary
FROM emp AS e
LEFT JOIN dept AS d
  ON e.dept_id = d.id
WHERE
  e.hire_date > TO_DATE('2020-01-01')
GROUP BY
  d.name
HAVING
  COUNT(*) > 5
ORDER BY
  avg_salary DESC NULLS FIRST
