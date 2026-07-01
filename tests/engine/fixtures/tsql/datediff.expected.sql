SELECT
  DATEDIFF(DAY, CAST(orders.start_date AS TIMESTAMP), CAST(orders.end_date AS TIMESTAMP)) AS _col_0
FROM orders AS orders
