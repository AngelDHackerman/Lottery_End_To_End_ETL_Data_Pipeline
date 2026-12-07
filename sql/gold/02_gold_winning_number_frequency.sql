-- gold_winning_number_frequency
-- Grain: one row per numero_premiado (4-digit winning number)
-- Source: silver_premios_premios (silver only)
--
-- Only the SELECT (PR-055.2). sorteos.core.gold.Builder wraps it in a CTAS into a staging
-- table at gold/<folder>/run=<generation>/, counts the rows of all seven tables, and swaps
-- them together, or none. To try a change, run the SELECT in the Athena console: it
-- publishes nothing. The table name comes from this file's name.

SELECT
  p.numero_premiado          AS numero_premiado,
  COUNT(*)                   AS veces_ganador,
  SUM(p.monto)               AS total_monto,
  MAX(p.monto)               AS max_monto
FROM lottery_santalucia_db.silver_premios_premios p
WHERE p.numero_premiado IS NOT NULL
GROUP BY p.numero_premiado
