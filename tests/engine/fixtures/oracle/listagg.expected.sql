SELECT
  LISTAGG(t.name, ', ') WITHIN GROUP (ORDER BY
    t.name NULLS LAST) AS _col_0
FROM t AS t
