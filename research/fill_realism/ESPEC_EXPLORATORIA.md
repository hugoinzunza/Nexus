# Realismo de llenado del diario — estudio EXPLORATORIO

**Escrita el 2026-12-13, antes de calcular nada.** No es una cohorte ni un
pre-registro forward: es una re-medición retrospectiva de lo ya registrado, y
como tal solo sirve para decidir qué vale la pena pre-registrar.

## Pregunta

El diario da por ejecutada la entrada cuando el precio TOCA el nivel
(`entry_model: midpoint_touch_v2`). Una orden límite real en ese nivel solo se
llena con seguridad si el precio lo ATRAVIESA. Las perdedoras siempre lo
atraviesan —el precio sigue hasta el stop—; las ganadoras que apenas tocan y se
devuelven son justo las que una orden real podría no haber tomado. ¿Cuánto de
la ventaja bruta del diario (+0,106 R sobre 901 cierres) depende de esas?

## Regla, fijada antes de mirar

- **Universo:** todos los setups del store canónico con estado `ganada` o
  `perdida`, `result_r`, `ts_activated` y `ts_closed`. Sin exclusiones.
- **Datos:** velas cerradas de 1 minuto de Binance Futuros USD-M, desde el
  minuto de `ts_activated` hasta `ts_closed`.
- **Penetración:** para un long, `(entry − mínimo) / entry` sobre la vida de la
  operación; para un short, `(máximo − entry) / entry`.
- **Llenada** si la penetración es ≥ δ. Si no, la operación NO existe (ni gana
  ni pierde). Su resultado registrado se conserva tal cual para las llenadas.
- **δ primario: 2 puntos base (0,02%).** Sensibilidad: 0 (toque exacto),
  1, 5 y 10 puntos base.
- **Costos:** el modelo del propio diario (entrada límite; salida límite si
  gana, a mercado con deslizamiento si pierde).
- **Intervalos:** bootstrap de bloques por día de cierre, 4.000 remuestreos,
  semilla 7.
- **Cortes por relación riesgo/beneficio (<5, ≥5):** diagnóstico, no decisión.

## Límites conocidos

1. Precisión de 1 minuto: la vela del minuto de activación incluye lo ocurrido
   segundos antes del toque.
2. Es conservador en un sentido: una operación no llenada podría llenarse en un
   toque posterior del mismo nivel, y acá se descarta.
3. Es optimista en otro: una penetración de δ no garantiza el llenado completo
   de la cantidad.
4. Es retrospectivo sobre datos ya vistos; no reemplaza una cohorte forward.
