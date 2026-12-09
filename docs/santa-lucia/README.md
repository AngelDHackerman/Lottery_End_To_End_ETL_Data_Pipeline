# Santa Lucía — official draw calendar

[`calendario_sorteos.csv`](calendario_sorteos.csv) is the list of draws Lotería Santa Lucía
announced for 2024, 2025 and 2026, transcribed by hand from the calendar image the lottery
publishes once a year:

| Year | Image | Ordinarios | Extraordinarios |
| --- | --- | --- | --- |
| 2024 | [`images/listado_sorteos_2024.jpg`](../../images/listado_sorteos_2024.jpg) | 3031–3069 (39) | 385–395 (11) |
| 2025 | [`images/listado_sorteos_2025.jpg`](../../images/listado_sorteos_2025.jpg) | 3070–3108 (39) | 396–406 (11) |
| 2026 | [`images/listado_sorteos_2026.jpg`](../../images/listado_sorteos_2026.jpg) | 3109–3148 (40) | 407–417 (11) |

It is the only way to check that the lake is not missing a Guatemalan draw. loteria.org.gt
keeps each draw for about six months, there is no calendar before 2024 and no online archive
of older results.

## Columns

The names match `lottery_santalucia_db.silver_sorteos_sorteos`, so the file joins to Silver
directly.

| Column | Meaning |
| --- | --- |
| `fecha_sorteo` | Draw date, `YYYY-MM-DD`, as printed in the image |
| `tipo_sorteo` | `ORDINARIO` or `EXTRAORDINARIO`, upper case as in Silver |
| `numero_sorteo` | Draw number. Each type has its own sequence |
| `premio_mayor_gtq` | Top prize in quetzales, as announced. It is not checked against Silver |
| `fuente` | The image the row was read from |

## Checking Silver against it

Read-only, about 35 KB scanned in the `lottery-wg` workgroup:

```sql
SELECT tipo_sorteo, numero_sorteo, CAST(fecha_sorteo AS varchar) AS fecha_sorteo
FROM lottery_santalucia_db.silver_sorteos_sorteos
WHERE year IN ('2024', '2025', '2026')
ORDER BY tipo_sorteo, numero_sorteo;
```

Then compare the result with the CSV on (`tipo_sorteo`, `numero_sorteo`), and list three
things: draws in the calendar but not in Silver, draws with a different date, and draws in
Silver but not in the calendar. A draw whose date has not come yet is not missing.

**Result on 2026-12-09** (Silver as of the 2026-12-07 run):

| Outcome | Count | Which |
| --- | --- | --- |
| In both, same date | 128 | Everything from Ordinario 3046 (2024-06-01) and Extraordinario 390 (2024-06-08) up to Ordinario 3145 (2026-12-05) |
| In the calendar, not in Silver, already played | 20 | January to May 2024: Ordinarios 3031–3045 and Extraordinarios 385–389 |
| Not played yet | 3 | Ordinarios 3146, 3147 and 3148 |
| Different date | 0 | |
| In Silver, not in the calendar | 0 | |

The 20 draws from early 2024 are not in `raw/` either, so they were never fetched: the lake
starts in June 2024, and the site no longer lists them. From June 2024 on, no draw is
missing.

## Things the calendar shows

- Ordinarios are drawn on Saturdays. The exception is Ordinario 3148, on Wednesday
  2026-12-30, the day before the weekly run. If the site has not published it by then, it
  arrives the following Thursday, and that run brings no new draw without anything being
  wrong.
- The January and July Extraordinarios are drawn on Sundays.
- No draw was held on 2025-04-19 (Holy Week).

## Adding a year

The lottery publishes the next year's image in mid-January. When it does:

1. Save it as `images/listado_sorteos_<YYYY>.jpg`.
2. Append its rows to the CSV. Each sequence carries on from the previous year with no gap:
   the 2027 Ordinarios start at 3149 and the Extraordinarios at 418.
3. Run the check above with the new year added to `year IN (...)`.
