// Foto del gráfico público del profesor (solo lectura). Se ejecuta en la
// consola de https://es.tradingview.com/chart/c07zDMmj/ y NO modifica nada:
// solo lee las formas ya dibujadas. Deja el resultado en `window.__bta`.
//
//   pos    id,lado,t1,t2,entrada,stop_ticks,tp_ticks   (ticks de 0,1)
//   zonas  id,t1,t2,precio1,precio2,texto              (rectángulos)
//   lineas id,tipo,t1,t2,precio1,precio2,texto
//
// Zonas y líneas se recortan a los últimos 45 días: son contexto, no señal.
(() => {
  const c = window.TradingViewApi.activeChart();
  const formas = c.getAllShapes();
  const pos = [], zon = [], lin = [], conteo = {};
  const r1 = x => (x === undefined || x === null) ? '' : Math.round(x * 10) / 10;
  const txt = s => String(s || '').replace(/[,;|\n\r]/g, ' ').replace(/=/g, ' ')
    .replace(/%/g, 'pct').slice(0, 40);
  for (const s of formas) {
    conteo[s.name] = (conteo[s.name] || 0) + 1;
    let p, pr;
    try {
      const o = c.getShapeById(s.id);
      p = o.getPoints() || []; pr = o.getProperties() || {};
    } catch (e) { continue; }
    const a = p[0] || {}, b = p[1] || {};
    if (s.name === 'long_position' || s.name === 'short_position') {
      pos.push([s.id, s.name[0], a.time || 0, b.time || 0, r1(a.price),
                pr.stopLevel, pr.profitLevel].join(','));
    } else if (s.name === 'rectangle') {
      zon.push([s.id, a.time || 0, b.time || 0, r1(a.price), r1(b.price),
                txt(pr.text)].join(','));
    } else if (['trend_line', 'horizontal_line', 'horizontal_ray', 'ray']
               .includes(s.name)) {
      lin.push([s.id, s.name[0], a.time || 0, b.time || 0, r1(a.price),
                r1(b.price), txt(pr.text)].join(','));
    }
  }
  const corte = Math.floor(Date.now() / 1000) - 45 * 86400;
  const recientes = filas => filas.filter(f => {
    const ts = f.split(',').slice(1, 4).map(Number).filter(x => x > 1e9);
    return ts.length && Math.max(...ts) >= corte;
  });
  window.__bta = {
    t_pagina_ms: Date.now(), url: location.href.split('?')[0],
    simbolo: c.symbol(), resolucion: c.resolution(),
    total_formas: formas.length, conteo, alcance_contexto_dias: 45,
    pos: pos.join(';'), zonas: recientes(zon).join(';'),
    lineas: recientes(lin).join(';'),
  };
  return [formas.length, pos.length, window.__bta.pos.length,
          window.__bta.zonas.length, window.__bta.lineas.length].join(' ');
})()
