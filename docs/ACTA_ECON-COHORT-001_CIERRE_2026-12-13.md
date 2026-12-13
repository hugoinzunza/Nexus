# Acta de cierre — ECON-COHORT-001

**Fecha del acta:** 2026-12-13 · **Evaluación única ejecutada:** 2026-12-13 13:57 UTC
**Protocolo:** `config/bot_econ_cohort_001.frozen.json`, SHA `a46d073e1e069a7eb61e7000e19cf21b4ef0abf902f00b5a85e2e7ffc098eddf`
**Política congelada:** SHA `6d1b2d7a045e98f6e95bb4a0b8a5faca5efa038b78bf26ce50733ea7ff30820a`
**Release del VPS:** `71649e3` (`/home/hugo/Nexus-bot-env-path-v1`), modo dry.

## Dictamen

**NO LIVE.** El gate pre-registrado no se cumple. Corresponde la **Rama B** de
`BOT_OCTOBER_DECISION_TREE.md`: se archiva la pretensión de live con esta
configuración; diario y laboratorio siguen su curso.

## Regla de parada

La cohorte cerró por `n_exact`: el cierre número 50 ocurrió el **2026-09-08 13:57 UTC**,
antes del plazo del 2026-10-10. La evaluación se hizo tarde (13-dic) porque nadie la
ejecutó al cierre; se hizo una sola vez y sobre exactamente los primeros 50 cierres
elegibles, ordenados por `closed_at` y `setup_id`, como define `operational_status`.

Elegibilidad aplicada: etiqueta `ECON-COHORT-001`, modo `dry`, apertura posterior al
inicio (2026-08-15 04:30 UTC). Sin exclusiones.

## Métricas finales (n = 50)

| Métrica | Valor |
|---|---|
| R neto promedio (`pnl_usd / risk_usd_est`) | −0,220 R |
| Suma de R neto | −10,99 R |
| Profit factor neto | 0,73 |
| Win rate | 22/50 = 44,0% · Wilson 95% [31,2%, 57,7%] |
| Drawdown máximo | −17,93 R |
| PnL neto | −73,97 USD |
| Comisiones estimadas | 86,73 USD |
| Incidentes de ejecución / críticos | 0 / 0 |
| Cobertura de costos confirmados | 0 de 50 (dry, por diseño; HYP-COST-003 no aplica) |

## Gate pre-registrado

| Condición | Exigido | Resultado | Cumple |
|---|---|---|---|
| Cierres elegibles | exactamente 50 | 50 | sí |
| R neto promedio puntual | > +0,20 R | −0,220 R | **no** |
| Límite inferior IC95 del R neto | > 0 | negativo en toda variante (ver abajo) | **no** |
| Win rate puntual | ≥ 55% | 44,0% | **no** |
| Límite inferior Wilson | ≥ 55% | 31,2% | **no** |
| Profit factor neto | > 1,0 | 0,73 | **no** |
| Incidentes críticos | 0 | 0 | sí |

## Limitaciones declaradas

1. **Bootstrap de bloques sin parametrizar.** El protocolo pide «pre-registered block
   bootstrap» para el IC95 del R neto, pero ni el protocolo ni el pre-registro definen
   los bloques. Se usó bloques por día de cierre (20 bloques, 20.000 remuestreos,
   semilla 20260815): IC95 [−0,569, +0,148]. Sensibilidad con bloques móviles de
   longitud 1, 3, 5 y 10: límite inferior entre −0,56 y −0,72. El dictamen no depende
   de esta elección: cuatro condiciones puntuales fallan por sí solas.
2. **Riesgo observado.** 43 de 50 operaciones arriesgaron 9,00 USD; 7 quedaron por
   debajo (mínimo 1,66 USD) por redondeos y topes. Se observan, no se excluyen, como
   manda el protocolo.
3. **Evaluación tardía.** Entre el cierre (8-sep) y la evaluación (13-dic) el bot
   siguió operando en dry con la misma política y la misma etiqueta.

## Fuera de cohorte (descriptivo, no pre-registrado, no altera el dictamen)

Cierres 51 a 316 con la misma política congelada (n = 266): R neto promedio −0,006;
profit factor 1,00; win rate 55,6% (Wilson [49,6%, 61,5%]); PnL neto −5,42 USD tras
378,80 USD de comisiones estimadas; drawdown máximo −29,55 R.

## Evidencia

- `docs/evidencia/ECON-COHORT-001_evaluacion_final.json` — las 50 operaciones con su
  R neto, huella de los `setup_id`
  (`d132ef186dbec7108967be6889796d63cff874a0a986df282bf344cd8c7dad35`) y SHA-256 de
  `bot_trades.json` al evaluar.
- `docs/evidencia/ECON-COHORT-001_evaluacion_final.py` — el cálculo, tal como corrió.

## Decisión humana pendiente

Ninguna que habilite live. Queda a criterio de Hugo si el bot dry sigue recolectando
con la política actual o se detiene.
