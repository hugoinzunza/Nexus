# Prompt para tomar la foto del gráfico (agente con navegador)

Copiar desde la línea siguiente hasta el final.

---

Necesito que tomes una «foto» de los dibujos de un gráfico público de TradingView y me entregues un archivo JSON. Es una tarea de SOLO LECTURA.

**Reglas**

- No guardes el gráfico, no uses «Copiar» ni «Guardar», no dibujes ni borres nada, no cambies ajustes de la cuenta y no operes.
- Si la página pide iniciar sesión, muestra un error o un cuadro de diálogo que no entiendes, detente y avísame. No inventes datos ni completes a mano lo que falte.
- No compartas el archivo con nadie más que conmigo ni lo subas a ningún servicio.

**Pasos**

1. Abre https://es.tradingview.com/chart/c07zDMmj/ en el navegador y **recarga la página**. Espera a que el gráfico termine de cargar. Debe decir «Modo sólo lectura» arriba.
2. Deja esa pestaña **visible y en primer plano** durante todo el proceso (en segundo plano el navegador frena los temporizadores y la captura se corta).
3. Ejecuta en la consola de esa página (DevTools → Console) el script de abajo, completo y sin modificarlo. Va a cambiar de símbolo solo unas 69 veces; es normal y no se guarda.
4. Espera unos 5 a 8 minutos. Revisa cada minuto `window.__bta.listo` hasta que sea `true`.
5. Verifica antes de guardar:
   - `Object.keys(window.__bta.barrido).length` debe ser `69`.
   - `'BINANCE:BTCUSDT.P' in window.__bta.simbolos` debe ser `true`.
   Si algo no calza, recarga la página y repite desde el paso 3 una sola vez. Si vuelve a fallar, avísame con lo que viste.
6. Guarda el resultado EXACTO de `JSON.stringify(window.__bta)` en un archivo de texto UTF-8, sin editarlo ni resumirlo (en la consola de Chrome sirve `copy(JSON.stringify(window.__bta))` y pegar). Nombre del archivo: la hora UTC en que terminó, con este formato: `2026-12-14T031500Z.json`.
7. Entrégame el archivo y un resumen de una línea: cuántos símbolos tienen cajas (`Object.keys(window.__bta.simbolos).length`) y a qué hora UTC terminó.

Repite esto cada 4 horas. Cada vez es un archivo nuevo; nunca reemplaces uno anterior.

**Script**

```js
(() => {
  const PERP = ['BTC', 'ETH', 'SOL', 'XRP', 'BNB', 'ADA', 'DOGE', 'AVAX', 'LINK',
    'DOT', 'LTC', 'BCH', 'TRX', 'POL', 'NEAR', 'ATOM', 'UNI', 'APT', 'ARB', 'OP',
    'SUI', 'INJ', 'TON', '1000PEPE', '1000SHIB', 'WIF', 'FIL', 'ETC', 'AAVE',
    'HBAR', 'XLM', 'TIA', 'SEI', 'RUNE', 'FET', 'RENDER', 'LDO', 'ENA', 'HYPE',
    'TAO', 'ZEC', 'WLD', 'ORDI', 'JUP', 'ONDO', '1000BONK', 'ICP', 'ALGO', 'SAND',
    'GALA', 'CRV', 'PENDLE', 'TRUMP', 'PAXG'].map(x => 'BINANCE:' + x + 'USDT.P');
  const OTROS = ['BINANCE:BTCUSDT', 'BINANCE:ETHUSDT', 'BINANCE:SOLUSDT',
    'FOREXCOM:XAUUSD', 'OANDA:XAUUSD', 'CRYPTOCAP:USDT.D', 'CRYPTOCAP:BTC.D',
    'CRYPTOCAP:TOTAL', 'CRYPTOCAP:TOTAL2', 'CRYPTOCAP:TOTAL3', 'TVC:DXY',
    'SP:SPX', 'NASDAQ:NDX', 'BITSTAMP:BTCUSD', 'BINANCE:ETHBTC'];
  const SIMBOLOS = PERP.concat(OTROS);
  const DIAS = 45;

  const c = window.TradingViewApi.activeChart();
  const txt = s => String(s || '').replace(/[,;|\n\r]/g, ' ')
    .replace(/\x3d/g, ' ').replace(/%/g, 'pct').slice(0, 40);
  const num = x => (x === undefined || x === null) ? '' : +(+x).toPrecision(12);
  const espera = ms => new Promise(r => setTimeout(r, ms));
  const recientes = (filas, corte) => filas.filter(f => {
    const ts = f.split(',').slice(1, 4).map(Number).filter(x => x > 1e9);
    return ts.length && Math.max(...ts) >= corte;
  });

  window.__bta = { url: location.href.split('?')[0], simbolos: {}, barrido: {},
                   listo: false };
  (async () => {
    for (const s of SIMBOLOS) {
      await new Promise(r => {
        let ok = false;
        try { c.setSymbol(s, () => { ok = true; r(); }); } catch (e) { r(); }
        setTimeout(() => { if (!ok) r(); }, 7000);
      });
      await espera(3500);                       // los dibujos llegan después
      if (c.symbol() !== s) { window.__bta.barrido[s] = 'no_resuelve'; continue; }
      const pos = [], zon = [], lin = [];
      const formas = c.getAllShapes();
      for (const f of formas) {
        let p, pr;
        try {
          const o = c.getShapeById(f.id);
          p = o.getPoints() || []; pr = o.getProperties() || {};
        } catch (e) { continue; }
        const a = p[0] || {}, b = p[1] || {};
        if (f.name === 'long_position' || f.name === 'short_position') {
          pos.push([f.id, f.name[0], a.time || 0, b.time || 0, num(a.price),
                    pr.stopLevel, pr.profitLevel].join(','));
        } else if (f.name === 'rectangle') {
          zon.push([f.id, a.time || 0, b.time || 0, num(a.price), num(b.price),
                    txt(pr.text)].join(','));
        } else if (['trend_line', 'horizontal_line', 'horizontal_ray', 'ray']
                   .includes(f.name)) {
          lin.push([f.id, f.name[0], a.time || 0, b.time || 0, num(a.price),
                    num(b.price), txt(pr.text)].join(','));
        }
      }
      window.__bta.barrido[s] = formas.length + '/' + pos.length;
      if (!pos.length) continue;
      const si = c._chartWidget.model().mainSeries().symbolInfo();
      const corte = Math.floor(Date.now() / 1000) - DIAS * 86400;
      const viva = pos.some(f => +f.split(',')[2] >= corte);
      window.__bta.simbolos[s] = {
        t_pagina_ms: Date.now(), pricescale: si.pricescale, minmov: si.minmov,
        total_formas: formas.length, alcance_contexto_dias: DIAS,
        pos: pos.join(';'),
        zonas: viva ? recientes(zon, corte).join(';') : '',
        lineas: viva ? recientes(lin, corte).join(';') : '',
      };
    }
    c.setSymbol(SIMBOLOS[0], () => {});         // deja la vista como estaba
    window.__bta.listo = true;
  })();
  return SIMBOLOS.length;
})()
```
