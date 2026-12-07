-- gold_geo_winnings
-- Grain: one row per (departamento, ciudad) per year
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
  p.departamento           AS departamento,
  p.ciudad                 AS ciudad,
  COUNT(*)                 AS num_ganadores,
  SUM(p.monto)             AS total_monto,
  YEAR(s.fecha_sorteo)     AS year
FROM lottery_santalucia_db.silver_premios_premios p
JOIN lottery_santalucia_db.silver_sorteos_sorteos s
  ON p.numero_sorteo = s.numero_sorteo
WHERE p.vendedor <> 'NO VENDIDO'
  AND s.fecha_sorteo IS NOT NULL
GROUP BY p.departamento, p.ciudad, YEAR(s.fecha_sorteo)
