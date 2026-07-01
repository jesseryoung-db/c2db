SELECT
  o.`order id` AS `order id`,
  c.`customer name` AS `customer name`
FROM `dbo`.`orders` AS o
INNER JOIN `dbo`.`customers` AS c
  ON o.`customer id` = c.`id`
WHERE
  o.`total` > 1000
ORDER BY
  o.`total` DESC
LIMIT 100
