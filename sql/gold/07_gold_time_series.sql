-- gold_time_series
-- Grain: one row per (year, month)
-- Source: silver_premios_premios + silver_sorteos_sorteos (silver only)
--
-- Only the SELECT (PR-055.2). sorteos.core.gold.Builder wraps it in a CTAS into a staging
-- table at gold/<folder>/run=<generation>/, counts the rows of all seven tables, and swaps
-- them together, or none. To try a change, run the SELECT in the Athena console: it
-- publishes nothing. The table name comes from this file's name.
--
-- `year` was the table's partition until PR-055.2 and is now its last column: three
-- years of a few KB each saved nothing, and Athena bills 10 MiB per query anyway.

SELECT
  MONTH(s.fecha_sorteo)                    AS month,
  COUNT(DISTINCT s.numero_sorteo)          AS num_sorteos,
  COUNT(p.numero_premiado)                 AS num_premios,
  SUM(p.monto)                             AS total_monto,
  YEAR(s.fecha_sorteo)                     AS year
FROM lottery_santalucia_db.silver_sorteos_sorteos s
JOIN lottery_santalucia_db.silver_premios_premios p
  ON p.numero_sorteo = s.numero_sorteo
WHERE s.fecha_sorteo IS NOT NULL
GROUP BY YEAR(s.fecha_sorteo), MONTH(s.fecha_sorteo)
