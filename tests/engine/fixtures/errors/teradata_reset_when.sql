-- dialect: teradata
-- note: Teradata RESET WHEN windowing has no Databricks equivalent and sqlglot cannot parse it
SELECT
    Store_ID,
    SUM(Sales_Amt) OVER (
        PARTITION BY Store_ID
        ORDER BY Sale_Date
        RESET WHEN Sales_Amt = 0
    ) AS Running_Sales_Cycle
FROM Retail_Sales
QUALIFY Running_Sales_Cycle > 5000
