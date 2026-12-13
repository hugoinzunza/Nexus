# Registro hacia adelante — cajas del gráfico del profesor (BTA)

Gráfico público, de solo lectura: <https://es.tradingview.com/chart/c07zDMmj/>
(BTCUSDT.P, M15, Bitcoin Traders Academy). Según Hugo, cada caja de posición
dibujada ahí es una entrada que el profesor manda a su grupo pagado de
Telegram. La entrada es la línea roja; los bordes azules son SL y TP.

**Para qué sirve.** El gráfico no guarda cuándo se dibujó cada caja, así que
mirando hacia atrás no se puede saber si una caja se dibujó antes o después de
que el precio se moviera. Este registro anota la primera vez que se ve cada
caja y solo cuenta como muestra la que se vio **antes** de que el precio tocara
su entrada.

**Qué no es.** No es parte del Bot3: no lee ni modifica su contrato, sus
cohortes ni su estado, y nada de acá sirve para ajustarlo. No opera, no es una
señal y no es una recomendación de inversión. Es material derivado de un
servicio pagado ajeno: se usa para estudio propio y no se redistribuye.

## Cómo se toma una foto

1. Abrir el gráfico en Chrome y **recargar la página** (los dibujos se leen al
   cargar).
2. Ejecutar `capturar.js` en la página. Solo lee; deja el resultado en
   `window.__bta`.
3. Guardar ese objeto como `fotos/<AAAA-MM-DDTHHMMSSZ>.json`.
4. `python3 registro.py foto fotos/<archivo>.json` y después
   `python3 registro.py evaluar`.
5. Si hay cajas nuevas pendientes, guardar una captura en `capturas/` con las
   cajas enteras a la vista (se comprime la escala arrastrando el eje de
   precios y se desplaza el gráfico; `setVisibleRange` no funciona en modo
   solo lectura).

Mientras más seguidas las fotos, menos cajas quedan fuera: una caja que aparece
y se llena entre dos fotos no se puede contar como vista a tiempo.

## El libro (`registro.jsonl`)

Solo se le agregan líneas; nunca se reescribe. Un evento por línea:

| evento | qué registra |
|---|---|
| `foto` | la foto incorporada, con su SHA-256 |
| `primera_vista` | la caja, el precio en ese momento, su clase y su contexto |
| `cambio` | la caja se movió: niveles antes y después |
| `desaparece` / `reaparece` | la caja se borró o volvió |
| `id_cambiado` | misma caja con otro identificador |

Clase de cada caja al verla por primera vez:

| clase | significado | ¿cuenta? |
|---|---|---|
| `pendiente` | el precio no había tocado la entrada desde el borde izquierdo de la caja | **sí** |
| `tocada_antes` | ya la había tocado: el resultado pudo conocerse al dibujarla | no |
| `antigua_sin_toque` | dibujo de más de 3 días que el precio no volvió a tocar | no |
| `invalida` | precio de entrada negativo (dibujo suelto) | no |

El contexto guarda en qué zona rotulada cae la entrada (Premium / Discount POI)
y a qué nivel dibujado apunta el TP, si hay alguno a menos de 0,3%.

## Criterios de evaluación

Fijados el 2026-12-13, antes de que se resolviera ninguna muestra. Cambiarlos
después invalida la comparación.

- Velas de 1 minuto de Binance USDⓈ-M, BTCUSDT, desde que se vio la caja.
- Rige el último plan **visto antes** del llenado. Un cambio posterior no
  altera el resultado; si cae en el mismo intervalo entre fotos que el llenado,
  queda avisado.
- Dos lecturas del llenado, siempre las dos: **toque** (el precio llega a la
  entrada) y **penetración** (la pasa por 2 puntos base o más). La segunda es
  la realista para una orden límite; es el mismo umbral del estudio
  `research/fill_realism`.
- En la vela del llenado solo puede salir por SL. Después, si una vela toca SL
  y TP, cuenta SL.
- Caja borrada antes de llenarse: orden retirada. Catorce días sin llenarse:
  caduca.
- Resultado en R: `+TP/SL` o `−1`. Neto: menos 0,10% del nocional (ida y
  vuelta), expresado en R. Bruto y neto se informan por separado.

`evaluacion.json` se regenera en cada corrida; la fuente es el libro.

## Línea base (2026-12-13)

Primera foto: 60 cajas. 51 ya tocadas, 3 antiguas sin toque, 3 inválidas y
**3 pendientes**, que son las primeras muestras hacia adelante:

| id | lado | entrada | SL | TP | RR | zona |
|---|---|---|---|---|---|---|
| `KzYs9m` | largo | 45.379,8 | 44.816,6 | 46.443,2 | 1,89 | Discount POI |
| `vmtinL` | largo | 44.063,8 | 43.521,5 | 44.566,2 | 0,93 | Discount POI |
| `5v7YRV` | largo | 42.868,9 | 42.354,1 | 43.593,4 | 1,41 | Discount POI |

Precio al verlas: 47.699,9. Captura:
`capturas/2026-12-13T221433Z_pendientes.png`.

Las otras 57 quedan anotadas pero **no entran en ninguna estadística**. El
análisis retrospectivo que se hizo ese día sobre ellas dio resultados muy
distintos según qué toque se tomara como llenado, que es justamente la razón
de este registro.

## Pruebas

```bash
python3 -m pytest research/bta_registro_senales/test_registro.py -q
```
