# Observador Bot3.v13 — servicio launchd

**NO DESPLEGADO.** Este directorio contiene el plist y la medición que lo
justifica. Nada de acá está instalado ni cargado, y `deploy/launchd-daemons/
instalar.sh` **no** lo incluye a propósito: habilitar el servicio es el paso 8
de §20.0 y lo decide y ejecuta Hugo, después de la auditoría integrada de §20,
de actualizar los snapshots canónicos y de firmar el acta de activación.

## Qué corre

`launchd` lanza el **wrapper** (`modules.bot3.observador.wrapper`), que toma
`supervisor.lock`, lanza el daemon en su propio grupo de procesos, espera,
barre el grupo y traduce la salida:

| salida del daemon | salida del wrapper | launchd |
|---|---|---|
| `0` | `0` | no reinicia |
| `1` con diagnóstico válido | `0` | no reinicia: bloquea hasta la acreditación |
| `1` sin diagnóstico | lo escribe (`sin_diagnostico`) y sale `0` | no reinicia |
| `2` | `2` | reinicia tras `ThrottleInterval`, hasta 5 veces |
| no puede escribir el diagnóstico | `3` | reinicia: el loop es el síntoma |

`KeepAlive.SuccessfulExit = false` es lo que hace que solo las salidas ≠ 0
reinicien.

## De dónde sale cada número

| clave | valor | origen |
|---|---|---|
| `ExitTimeOut` | **120 s** = `EXIT_TIMEOUT_S` de `contrato.py` | `3 × max(analítica, empírica)` (§20.6). La empírica es `medicion_apagado.json`, medida a escala completa con `tests/bot3_escala.py`. El gate `test_bot3_observador_plist.py` falla si el plist queda por debajo |
| `StandardErrorPath` | `…/NexUX/Bot3/diagnostico.err` | de ahí saca el wrapper la cola de `stderr` cuando el daemon muere sin dejar diagnóstico (§20.6.2) |
| `StandardOutPath` | `…/NexUX/Bot3/observador.out.log` | una línea por ciclo. Fuera del repositorio: el servicio no escribe en el árbol (§20.7) |
| `ThrottleInterval` | 30 s | espaciado de los reintentos de la serie transitoria |

`launchd` manda `SIGTERM` al wrapper, que lo **reenvía** al daemon; el daemon
sale en el punto de cancelación más cercano. Vencido `ExitTimeOut`, `launchd`
manda `SIGKILL` al wrapper: eso es una interrupción del supervisor, queda
registrada como `supervisor_interrumpido` y exige acreditación humana.

## La medición (2026-12-13, commit `5d100de`, Mac mini)

Siete mercados, 140.163 lotes de bootstrap, 8 velas forward, 280.410 puntos de
cancelación. El servicio salió `0` y la comparación fría dio `igual`.

| cota | valor | de dónde |
|---|---|---|
| analítica | 37,365 s | `REQUEST_DEADLINE` 30 s + sellado 0,002 s + lote más largo 7,364 s |
| empírica | 7,364 s | peor tramo medido entre dos puntos de cancelación (dentro del replay) |
| requerido | 112,1 s | `3 × max` |
| **`ExitTimeOut`** | **120 s** | el requerido, redondeado hacia arriba |

Lo que el ensayo dejó a la vista, además de la cota:

| etapa | tiempo medido | nota |
|---|---|---|
| activación completa | 9.123 s (2 h 32 min) | un replay del bootstrap más su comparación fría |
| arranque del servicio | 5.176 s (1 h 26 min) | el replay de CADA arranque, antes de observar una sola vela |
| verificación fría | ≈ 83 min | se repite cada `CADENCIA_VERIFICACION` (6 h) |
| ensayo entero | 5 h 21 min | |

El diseño suponía ≈ 400 s por replay. La diferencia está en
`modules/bot3/v9/engine.py`, `Motor.finalidad`, que recorre todos los registros
en cada lote. Es código de v9, congelado: acá solo queda medido. Cada reinicio
del servicio cuesta una hora y media de replay; durante ese replay un `SIGTERM`
se atiende en menos de 8 s.

## Lo que hay que resolver ANTES de habilitar

1. **Un checkout CONGELADO.** `WorkingDirectory` apunta a
   `/Users/hugh/crisol/nexux-bot3-observador`, que hoy no existe. El daemon
   exige árbol limpio en `modules/bot3` y `HEAD == acta.commit` en CADA
   arranque (§20.1): si corriera desde el worktree de desarrollo, el primer
   commit nuevo lo bloquearía con `codigo: 1`. La cohorte necesita su propio
   checkout, en el commit del acta, que nadie mueve mientras dure.
2. **El intérprete.** `ProgramArguments` usa el Python del venv de `nexux`,
   como los demás servicios. El observador solo usa la biblioteca estándar.
3. **Activar la cohorte** con `python -m modules.bot3.observador.activar
   activar <cohorte>`, desde ESE checkout.
4. **`T_CORTE`.** El contrato congelado corta el 2026-12-31T23:59:59.999Z. La
   herramienta de activación se niega a activar después de esa fecha.

## Operación

```bash
# volver a medir la cota (más de 5 h, solo lectura sobre los snapshots)
python3 tests/bot3_escala.py /ruta/de/scratch deploy/bot3-observador/medicion_apagado.json
```

```bash
# levantar un bloqueo (codigo 1) después de leer el diagnóstico
python3 -m modules.bot3.observador.acreditar --checksum <sha256> --operador <quién> --motivo "<por qué>"
```
