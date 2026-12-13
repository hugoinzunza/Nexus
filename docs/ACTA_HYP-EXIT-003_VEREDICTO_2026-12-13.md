# Acta de veredicto — HYP-EXIT-003 (proteger en 3R)

**Fecha del acta:** 2026-12-13 · **Protocolo:** SHA `138c49a8e5f82fb1ab65d2d246d8ce53642dbe4cd324850983b20c13ec6bcbc6`
**Fuente:** salida del observador `com.hugo.nexux-shadow-exit`
(`data/hypothesis_lab/shadow/protect_3r_runner_original.json`).

## Veredicto

**Descarte para producción** (`decision.status = "discard"`, motivo
`terminal_cap_without_all_promotion_criteria`). Según
`BOT_OCTOBER_DECISION_TREE.md`, Evento 2:

- la bandera `exit_protect_3r` **no se enciende**;
- la rama `claude/bot-protect3r-flag` se conserva **sin mergear**, como implementación
  de referencia.

## Lo que emitió el observador

| Medida | Valor |
|---|---|
| Pareadas cerradas | 850 (213 alcanzaron 3R según `decision`; 214 según `meta`) |
| Semanas transcurridas | 19,1 |
| Delta pareado de R neto promedio | +0,042 R · IC95 [−0,057, +0,127] |
| R neto promedio original / protegido | +0,178 / +0,220 |
| Profit factor original / protegido | 1,18 / 1,26 |
| Mejora absoluta de profit factor | +0,078 (se exigía +0,10) |
| Mejora relativa de profit factor | +6,7% (se exigía +5%) |
| Reducción relativa del drawdown máximo | 25,2% (se exigía 10%) |

Criterios que fallan: el límite inferior del IC95 del delta no supera 0, y la mejora
absoluta de profit factor no alcanza +0,10. El protocolo exige todos.

## Limitaciones declaradas

1. **El veredicto se lee tarde y sobre más muestra que el tope.** La regla terminal es
   «200 pareadas o 26 semanas»; la fecha prevista de lectura era el 24-oct. El
   observador siguió recalculando y hoy reporta 850 pareadas. No quedó guardada la
   decisión tal como estaba al llegar a 200 pareadas: el log por ciclo no la incluye.
   Lo que se registra acá es la decisión vigente al 13-dic.
2. **Huecos de observación** del Mac mini en el período: 2,1 h (28-sep), 5,5 h
   (4-oct) y 36,7 h (12 al 13-dic). No se rellenan.
3. Las métricas son del universo de setups del laboratorio («Research only — No señal
   — No bot»), no del bot.

## Evidencia

`docs/evidencia/HYP-EXIT-003_veredicto.json` — bloque `decision`, `decision_protocol`
y SHA-256 del archivo fuente al leerlo.
