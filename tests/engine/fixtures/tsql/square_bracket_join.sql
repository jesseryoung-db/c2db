-- dialect: tsql
SELECT TOP 100 o.[order id], c.[customer name]
FROM [dbo].[orders] o
INNER JOIN [dbo].[customers] c ON o.[customer id] = c.[id]
WHERE o.[total] > 1000
ORDER BY o.[total] DESC
