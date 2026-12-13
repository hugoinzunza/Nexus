# Realismo de llenado del diario — resultado

**Corrido el 2026-12-13** con la regla fijada en `ESPEC_EXPLORATORIA.md`
(commit `f65c425`, anterior al cálculo). 901 cierres del store canónico, velas
de 1 minuto de Binance Futuros para las 901. Salida cruda en
`salida_2026-12-13.txt`; penetraciones por operación en `penetraciones.json`.

## Resultado

| Regla de llenado | Operaciones | Ganadoras | Bruto por operación | Neto por operación | IC95 del neto |
|---|---|---|---|---|---|
| Diario tal cual (tocar = llenar) | 901 | 49,7% | +0,106 R | +0,003 R | −0,088 a +0,091 |
| Penetra ≥ 1 punto base | 871 | 48,1% | +0,061 R | −0,042 R | −0,132 a +0,050 |
| **Penetra ≥ 2 puntos base (primaria)** | **863** | **47,6%** | **+0,048 R** | **−0,055 R** | **−0,146 a +0,036** |
| Penetra ≥ 5 puntos base | 847 | 46,8% | +0,028 R | −0,075 R | −0,168 a +0,016 |
| Penetra ≥ 10 puntos base | 804 | 44,5% | −0,035 R | −0,139 R | −0,231 a −0,049 |

Con la regla primaria quedan fuera 38 operaciones (4,2%): **37 ganadoras y 1
perdedora**, con un bruto medio de +1,42 R. Con solo 1 punto base ya salen 30,
de las cuales 29 son ganadoras.

## Lectura

Más de la mitad de la ventaja bruta del diario viene de un 4% de operaciones en
las que el precio apenas rozó el nivel y se devolvió. Son las que una orden
límite real tiene menos probabilidad de tomar. Sin ellas la ventaja bruta baja
de +0,106 R a +0,048 R, y el neto pasa a negativo.

El efecto es el esperado por selección adversa: las perdedoras siempre
atraviesan el nivel —el precio sigue hasta el stop—, así que una regla de
llenado estricta saca casi solo ganadoras.

## Diagnóstico por relación riesgo/beneficio (no es decisión)

| Corte | Regla | Operaciones | Neto por operación | IC95 |
|---|---|---|---|---|
| Relación < 5 | tocar = llenar | 222 | +0,104 R | −0,092 a +0,289 |
| Relación < 5 | penetra ≥ 2 pb | 215 | +0,059 R | −0,135 a +0,251 |
| Relación ≥ 5 | tocar = llenar | 679 | −0,029 R | −0,126 a +0,071 |
| Relación ≥ 5 | penetra ≥ 2 pb | 648 | −0,093 R | −0,193 a +0,011 |

Ningún corte tiene un intervalo que excluya el cero por arriba.

## Límites

1. Retrospectivo sobre datos ya vistos.
2. Parte del efecto puede ser diferencia de precio entre mercados: el diario
   detecta el toque con su propia fuente de precio, y acá se mide contra Binance
   Futuros. Para un bot que opera en Binance Futuros esa diferencia igual cuenta.
3. Precisión de 1 minuto en la vela de activación.
4. Una operación no llenada podría llenarse en un toque posterior; acá se
   descarta. Una penetración de δ tampoco garantiza llenar toda la cantidad.

## Consecuencias

- El resultado bruto del diario **sobrestima** lo que una orden límite real
  habría capturado. Cualquier cohorte futura sobre el diario tiene que medir con
  una regla de llenado por penetración, no por toque.
- No hay base para pre-registrar una política nueva del bot sobre esta señal:
  bajo llenado realista el neto del flujo completo es −0,055 R y ningún corte
  muestra ventaja distinguible de cero.
- Bot3.v13 usa la misma convención: `evaluar_fill` llena cuando el mínimo de la
  vela M15 toca el nivel (`l <= E`). El contrato está congelado y no se toca,
  pero su evaluación debería declarar de antemano una sensibilidad por
  penetración calculada sobre el libro.
