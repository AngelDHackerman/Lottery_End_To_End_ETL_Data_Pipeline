-- gold_draw_summary
-- Grain: one row per numero_sorteo
-- Source: silver_premios_premios + silver_sorteos_sorteos (silver only)
--
-- Only the SELECT (PR-055.2). sorteos.core.gold.Builder wraps it in a CTAS into a staging
-- table at gold/<folder>/run=<generation>/, counts the rows of all seven tables, and swaps
-- them together, or none. To try a change, run the SELECT in the Athena console: it
-- publishes nothing. The table name comes from this file's name.

SELECT
  s.numero_sorteo                                                       AS numero_sorteo,
  s.tipo_sorteo                                                         AS tipo_sorteo,
  s.fecha_sorteo                                                        AS fecha_sorteo,
  COUNT(p.numero_premiado)                                              AS total_premios,
  COUNT(p.numero_premiado) FILTER (WHERE p.vendedor <> 'NO VENDIDO')    AS premios_vendidos,
  COUNT(p.numero_premiado) FILTER (WHERE p.vendedor =  'NO VENDIDO')    AS premios_no_vendidos,
  ROUND(
    100.0 * COUNT(p.numero_premiado) FILTER (WHERE p.vendedor <> 'NO VENDIDO')
    / NULLIF(COUNT(p.numero_premiado), 0)
  , 2)                                                                  AS pct_vendido,
  SUM(p.monto)                                                          AS total_monto,
  SUM(p.monto) FILTER (WHERE p.vendedor <> 'NO VENDIDO')               AS monto_pagado,
  MAX(p.monto)                                                          AS top_premio
FROM lottery_santalucia_db.silver_sorteos_sorteos s
JOIN lottery_santalucia_db.silver_premios_premios p
  ON p.numero_sorteo = s.numero_sorteo
GROUP BY s.numero_sorteo, s.tipo_sorteo, s.fecha_sorteo
