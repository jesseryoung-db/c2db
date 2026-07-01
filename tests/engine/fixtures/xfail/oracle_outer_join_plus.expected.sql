SELECT
  e.name AS name,
  d.name AS name
FROM emp AS e
LEFT JOIN dept AS d
  ON e.dept_id = d.id
