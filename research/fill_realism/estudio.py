"""Realismo de llenado del diario. Ver ESPEC_EXPLORATORIA.md (regla fijada antes)."""
import collections, datetime, json, os, random, sys, time, urllib.parse, urllib.request

CANON = "/Users/hugh/crisol/nexux/data/hypothesis_lab/canonical/setups.json"
AQUI = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(AQUI, "penetraciones.json")
KLINES = "https://fapi.binance.com/fapi/v1/klines"
MIN = 60_000
DELTAS_BP = (0, 1, 2, 5, 10)
PRIMARIO_BP = 2

def get(params):
    url = KLINES + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "nexux-research-fill/1"})
    for intento in range(5):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except Exception:
            time.sleep(2 * (intento + 1))
    raise RuntimeError("Binance no respondió: %s" % params)

def penetracion(symbol, long, entry, ini_ms, fin_ms, tope):
    """Máxima penetración relativa más allá de `entry`. Corta apenas supera
    `tope`: pasado el mayor δ ya no cambia ninguna clasificación."""
    cursor = (ini_ms // MIN) * MIN
    mejor, barras = 0.0, 0
    while cursor <= fin_ms:
        raw = get({"symbol": symbol, "interval": "1m", "startTime": cursor,
                   "endTime": fin_ms, "limit": 1000})
        if not raw:
            break
        for k in raw:
            barras += 1
            p = (entry - float(k[3])) / entry if long else (float(k[2]) - entry) / entry
            if p > mejor:
                mejor = p
        if mejor > tope or len(raw) < 1000:
            break
        cursor = int(raw[-1][0]) + MIN
        time.sleep(0.15)
    return mejor, barras

def cargar():
    S = json.load(open(CANON))
    return [s for s in S if s["status"] in ("ganada", "perdida") and s.get("result_r") is not None
            and s.get("ts_activated") and s.get("ts_closed") and s.get("entry") and s.get("sl")]

def recolectar():
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    T = cargar(); tope = max(DELTAS_BP) / 10_000 * 1.5
    for i, s in enumerate(T):
        clave = "%s:%s" % (s["key"], s["ts_created"])
        if clave in cache:
            continue
        sym = s["pair"].replace("_", "")
        p, n = penetracion(sym, s["dir"] == "long", float(s["entry"]),
                           int(s["ts_activated"]) * 1000, int(s["ts_closed"]) * 1000 + MIN, tope)
        cache[clave] = {"pen": p, "barras": n}
        if i % 50 == 0:
            json.dump(cache, open(CACHE, "w")); print("…", i, "/", len(T), flush=True)
        time.sleep(0.12)
    json.dump(cache, open(CACHE, "w"))
    return cache

def ci(vals, dias, B=4000, seed=7):
    rng = random.Random(seed); g = collections.OrderedDict()
    for v, d in zip(vals, dias): g.setdefault(d, []).append(v)
    bl = list(g.values()); n = len(vals); est = []
    for _ in range(B):
        m = []
        while len(m) < n: m.extend(rng.choice(bl))
        est.append(sum(m[:n]) / n)
    est.sort(); return est[int(.025 * B)], est[int(.975 * B) - 1]

def analizar(cache):
    T = cargar(); F = []
    for s in T:
        c = cache["%s:%s" % (s["key"], s["ts_created"])]
        e, sl = float(s["entry"]), float(s["sl"]); slf = abs(e - sl) / e
        r = s["result_r"]; won = r > 0
        costo = (0.0002 + (0.0002 if won else 0.0007)) / slf
        F.append({"r": r, "neto": r - costo, "pen": c["pen"], "barras": c["barras"], "rr": s.get("rr") or 0,
                  "d": datetime.datetime.fromtimestamp(s["ts_closed"], datetime.timezone.utc).strftime("%Y-%m-%d")})
    print("operaciones: %d | sin velas: %d" % (len(F), sum(1 for x in F if x["barras"] == 0)))
    def fila(nombre, X):
        n = len(X)
        if n < 5: print("%-34s n=%d" % (nombre, n)); return
        b = sum(x["r"] for x in X) / n; ne = sum(x["neto"] for x in X) / n
        lo, hi = ci([x["neto"] for x in X], [x["d"] for x in X])
        print("%-34s n=%4d | ganadas %4.1f%% | bruto %+.3f | neto %+.3f  IC95 [%+.3f, %+.3f]" %
              (nombre, n, 100 * sum(1 for x in X if x["r"] > 0) / n, b, ne, lo, hi))
    fila("diario tal cual (toque = llenado)", F)
    for bp in DELTAS_BP:
        d = bp / 10_000
        lle = [x for x in F if x["pen"] >= d and x["barras"] > 0]; no = [x for x in F if not (x["pen"] >= d and x["barras"] > 0)]
        marca = "  ← PRIMARIO" if bp == PRIMARIO_BP else ""
        fila("llenado si penetra >= %d pb%s" % (bp, marca), lle)
        if no:
            print("      no llenadas: %d (%.1f%%) | de ellas ganadoras %d, perdedoras %d | bruto medio que tenían %+.3f" %
                  (len(no), 100 * len(no) / len(F), sum(1 for x in no if x["r"] > 0), sum(1 for x in no if x["r"] <= 0),
                   sum(x["r"] for x in no) / len(no)))
    d = PRIMARIO_BP / 10_000
    print("\n--- diagnóstico por relación riesgo/beneficio, con el δ primario ---")
    for nom, sel in (("relación < 5", lambda x: x["rr"] < 5), ("relación >= 5", lambda x: x["rr"] >= 5)):
        fila(nom + " · toque", [x for x in F if sel(x)])
        fila(nom + " · llenado >= 2 pb", [x for x in F if sel(x) and x["pen"] >= d and x["barras"] > 0])

if __name__ == "__main__":
    cache = recolectar() if "--solo-analisis" not in sys.argv else json.load(open(CACHE))
    analizar(cache)
