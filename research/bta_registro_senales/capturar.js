// Foto del gráfico público del profesor (solo lectura). Se ejecuta en la
// consola de https://es.tradingview.com/chart/c07zDMmj/ y NO modifica nada del
// gráfico: cambia el símbolo en la vista local, que en modo solo lectura no se
// guarda, y lee las formas ya dibujadas.
//
// Los dibujos de TradingView viven por símbolo y no hay un índice de cuáles
// tienen: se recorre una lista de candidatos. Un símbolo que el profesor use y
// no esté en SIMBOLOS queda FUERA del registro: hay que agregarlo acá.
//
// Deja en `window.__bta`, por símbolo:
//   pos    id,lado,t1,t2,entrada,stop_ticks,tp_ticks   (tick = minmov/pricescale)
//   zonas  id,t1,t2,precio1,precio2,texto              (rectángulos)
//   lineas id,tipo,t1,t2,precio1,precio2,texto
// Zonas y líneas, solo de los últimos 45 días y solo para los símbolos con una
// caja reciente: son contexto, no señal.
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
