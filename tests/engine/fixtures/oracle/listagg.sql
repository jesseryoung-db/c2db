-- dialect: oracle
SELECT LISTAGG(name, ', ') WITHIN GROUP (ORDER BY name) FROM t
