# Registro hacia adelante — cajas del gráfico del profesor (BTA)

Gráfico público, de solo lectura: <https://es.tradingview.com/chart/c07zDMmj/>
(Bitcoin Traders Academy). Según Hugo, cada caja de posición dibujada ahí es
una entrada que el profesor manda a su grupo pagado de Telegram. La entrada es
la línea roja; los bordes azules son SL y TP.

El gráfico abre en el símbolo que el profesor dejó guardado, pero sus dibujos
viven **por símbolo**: hay cajas en BTC, en oro y en una veintena de mercados
más. El registro los recorre todos.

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
2. Ejecutar `capturar.js` en la página. Recorre la lista de símbolos
   candidatos (unos 5 minutos) cambiando el símbolo en la vista local, que en
   modo solo lectura no se guarda. Deja el resultado en `window.__bta`.
3. Guardar ese objeto como `fotos/<AAAA-MM-DDTHHMMSSZ>.json`. La página no
   deja enviarlo a un servidor local, así que se copia por tramos; cada
   símbolo lleva una suma de control que se verifica antes de guardar.
4. `python3 registro.py foto fotos/<archivo>.json` y después
   `python3 registro.py evaluar`.
5. Si hay cajas nuevas pendientes, guardar una captura en `capturas/` con las
   cajas enteras a la vista (se comprime la escala arrastrando el eje de
   precios y se desplaza el gráfico; `setVisibleRange` no funciona en modo
   solo lectura).

Mientras más seguidas las fotos, menos cajas quedan fuera: una caja que aparece
y se llena entre dos fotos no se puede contar como vista a tiempo.

**Límite de cobertura.** TradingView no ofrece un índice de los símbolos con
dibujos, así que `capturar.js` prueba una lista fija: 54 perpetuos de Binance
y 15 símbolos más (spot, oro, dominancias, índices). Un mercado que el
profesor use y no esté en esa lista queda fuera hasta que se lo agregue.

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
| `invalida` | sin precio de entrada o con precio negativo (dibujo suelto) | no |
| `sin_velas` | símbolo sin velas en Binance (p. ej. `BITSTAMP:BTCUSD`) | no |

El contexto guarda en qué zona rotulada cae la entrada (Premium / Discount POI)
y a qué nivel dibujado apunta el TP, si hay alguno a menos de 0,3%.

## Criterios de evaluación

Fijados el 2026-12-13, antes de que se resolviera ninguna muestra. Cambiarlos
después invalida la comparación.

- Velas de 1 minuto de Binance, desde que se vio la caja: el perpetuo para
  `BINANCE:…USDT.P` y el spot para `BINANCE:…USDT`.
- El oro (`FOREXCOM:XAUUSD`) no tiene velas propias en Binance. Se evalúa con
  el perpetuo `XAUUSDT`, que no vale exactamente lo mismo y además opera el
  fin de semana. Con stops de 0,1% esa diferencia puede cambiar un resultado:
  todo lo del oro queda marcado `velas_aproximadas` y se resume aparte.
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

Dos fotos: la primera solo de BTC, la segunda de los 69 símbolos candidatos.
En total 171 cajas en 22 símbolos:

| mercado | cajas | largos / cortos | stop (mediana) | RR (mediana) | fechas |
|---|---|---|---|---|---|
| Oro (`FOREXCOM:XAUUSD`) | 72 | 57 / 15 | 0,08% | 1,5 | jun-2026 (59) y nov–dic-2026 (13) |
| `BINANCE:BTCUSDT.P` | 60 | 33 / 24 | 0,20% | 3,1 | 2021 a dic-2026 |
| `BITSTAMP:BTCUSD` | 10 | 6 / 4 | 1,35% | 3,0 | ene-2025 a mar-2026 |
| `BINANCE:ETHUSDT` (spot) | 5 | 2 / 3 | 1,56% | 2,8 | nov-2025 a ago-2026 |
| otros 18 símbolos | 24 | casi todos largos | 0,5% a 4% | — | una o dos cajas cada uno, la mayoría de 2023–2025 |

(Los porcentajes y RR excluyen las 7 cajas inválidas.)

Lo que se ve sin evaluar ningún resultado:

- **Dos estilos distintos.** En oro, y en el bloque de BTC de dic-2024 a
  ene-2025, stops de menos de 0,1% y varias cajas por día. En BTC desde
  oct-2025, stops cercanos al 1% y RR sobre 3.
- **Entradas escalonadas en oro.** 21 de 39 grupos son racimos de 2 a 4
  entradas del mismo lado en menos de una hora, cada una más abajo que la
  anterior. Es el «dos entradas con riesgo repartido» de la clase 8.
- **Horario del oro.** Casi todas las cajas caen entre 03–05 UTC y 14–15 UTC.
- **Actividad reciente** (últimos 45 días): solo en BTC perpetuo y en oro.

De las 171, solo **3 estaban pendientes** al verlas, todas en BTC, y son las
primeras muestras hacia adelante:

| id | lado | entrada | SL | TP | RR | zona |
|---|---|---|---|---|---|---|
| `KzYs9m` | largo | 45.379,8 | 44.816,6 | 46.443,2 | 1,89 | Discount POI |
| `vmtinL` | largo | 44.063,8 | 43.521,5 | 44.566,2 | 0,93 | Discount POI |
| `5v7YRV` | largo | 42.868,9 | 42.354,1 | 43.593,4 | 1,41 | Discount POI |

Precio al verlas: 47.699,9. Captura:
`capturas/2026-12-13T221433Z_pendientes.png`.

Las otras 168 quedan anotadas pero **no entran en ninguna estadística**. El
análisis retrospectivo que se hizo ese día sobre las de BTC dio resultados muy
distintos según qué toque se tomara como llenado, que es justamente la razón
de este registro.

## Pruebas

```bash
python3 -m pytest research/bta_registro_senales/test_registro.py -q
```
