# Bot3.v13 — ruta de cierre: terminar §20 tal como está diseñado

**Fecha:** 2026-12-13 · **Estado:** propuesta para decisión de Hugo. No cambia
el contrato (`bf920247…`), el diseño congelado (rev.34, `2e6718b5…`) ni código.

## La pregunta

El observador lleva cuatro meses entre diseño y auditoría y no corre. ¿Conviene
reemplazar el servicio supervisado de §20 por algo más simple —una corrida por
lotes cada cierto tiempo— para empezar a medir antes?

## Lo que dice el contrato

Nada en el contrato exige un proceso permanente. CF-21 define la frontera como
«el primer pull exitoso posterior al despliegue verificado» y CF-34 deja
`processed_at` como telemetría que no participa en IDs ni decisiones. Una
corrida por lotes sería compatible con el contrato.

## Por qué igual no conviene

1. **Cada arranque paga un replay completo.** El motor no persiste su estado; se
   reconstruye procesando la historia (§20.2.1). El ensayo a escala midió unos
   400 segundos por reinicio. Una corrida por lotes cada 15 minutos gastaría casi
   la mitad del tiempo reconstruyendo, y ese costo crece con la historia.
   Evitarlo exige guardar el estado del motor en disco, que es superficie nueva
   sin auditar y contradice el supuesto del diseño.
2. **Tres de los cuatro bloques de §20 ya existen.** Capa registral (conforme),
   supervisión de procesos (conforme) y transporte (corregido, esperando
   veredicto). Cambiar de arquitectura ahora los descarta y reabre decisiones
   que costaron 34 revisiones.
3. **El núcleo ya está aprobado.** Ciclo, silencio, verificación vivo↔frío y
   transición terminal (§1–§13) pasaron auditoría integrada. Lo que falta es
   cablearlos, no rediseñarlos.

## Recomendación

Terminar §20 como está. Lo que queda:

| Paso | Qué es | Depende de |
|---|---|---|
| 1 | Veredicto de Codex sobre el bloque 3 (`7fc7e17`) | Codex |
| 2 | Bloque 4: `main` del daemon (orden de arranque, replay, bucle, señales), wrapper, herramientas de activación y acreditación, plist, gates 45–51 | paso 1 |
| 3 | Auditoría integrada de §20 | paso 2 |
| 4 | Actualizar snapshots canónicos (hoy terminan en junio de 2026) hasta la última vela M15 común | paso 3 |
| 5 | Acta de activación: snapshots, commit, hashes y `bootstrap_hasta` | paso 4 |
| 6 | Desplegar e iniciar la cohorte | decisión de Hugo |

## Qué se puede recortar sin tocar el diseño

Nada del diseño. Lo que sí se puede acotar es el **ritmo de auditoría** del
bloque 4: entregarlo en dos mitades (daemon y wrapper primero; herramientas y
plist después) para que cada ronda de Codex revise menos superficie.

## Una advertencia que surgió el mismo día

El estudio `research/fill_realism/RESULTADO_2026-12-13.md` mostró que, en el
diario, más de la mitad de la ventaja bruta viene de operaciones en las que el
precio apenas tocó el nivel de entrada. Bot3.v13 llena con la misma convención:
`evaluar_fill` da por ejecutada la orden cuando el mínimo de la vela M15 toca el
nivel (`l <= E`). El contrato está congelado y no se cambia, pero conviene que
el acta de activación **declare de antemano** una sensibilidad por penetración
calculada sobre el libro, para que la evaluación de la cohorte no se lea solo
con llenado por toque.

## Lo que esta ruta no resuelve

Bot3.v13 es una estrategia que nunca se midió hacia adelante. Terminar el
observador permite empezar a medirla; no dice nada sobre si tiene ventaja.
