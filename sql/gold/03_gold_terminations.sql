-- gold_terminations
-- Grain: one row per last-2-digit termination ("terminación")
-- Source: silver_premios_premios (silver only)
--
-- Only the SELECT (PR-055.2). sorteos.core.gold.Builder wraps it in a CTAS into a staging
-- table at gold/<folder>/run=<generation>/, counts the rows of all seven tables, and swaps
-- them together, or none. To try a change, run the SELECT in the Athena console: it
-- publishes nothing. The table name comes from this file's name.

SELECT
  LPAD(CAST(p.numero_premiado % 100 AS VARCHAR), 2, '0')  AS terminacion,
  COUNT(*)                                                AS veces_ganador,
  SUM(p.monto)                                            AS total_monto
FROM lottery_santalucia_db.silver_premios_premios p
WHERE p.numero_premiado IS NOT NULL
GROUP BY LPAD(CAST(p.numero_premiado % 100 AS VARCHAR), 2, '0')
