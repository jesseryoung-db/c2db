SELECT
  DECODE(accounts.status, 'A', 'Active', 'I', 'Inactive', 'Unknown') AS _col_0
FROM accounts AS accounts
