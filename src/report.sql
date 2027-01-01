SELECT
  o_orderdate,
  COUNT(*) AS orders,
  SUM(o_totalprice) AS revenue
FROM IDENTIFIER(:catalog || '.sales.orders')
GROUP BY o_orderdate
ORDER BY o_orderdate DESC
