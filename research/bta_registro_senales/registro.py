#!/usr/bin/env python3
"""Registro hacia adelante de las cajas del gráfico del profesor (BTA).

El gráfico no guarda cuándo se dibujó cada caja. Este registro anota la
PRIMERA VEZ que se ve cada una, y solo cuenta como muestra hacia adelante la
que se vio ANTES de que el precio tocara su entrada. Lo demás queda anotado
como retrospectivo y no entra en ninguna estadística.

    registro.py foto fotos/<archivo>.json    incorpora una foto al libro
    registro.py evaluar                      evalúa contra velas de 1 minuto

No tiene nada que ver con el Bot3: no lee ni escribe su contrato, sus
cohortes ni su estado. Ver README.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.request

AQUI = os.path.dirname(os.path.abspath(__file__))
LIBRO = os.path.join(AQUI, "registro.jsonl")
EVALUACION = os.path.join(AQUI, "evaluacion.json")
KLINES = "https://fapi.binance.com/fapi/v1/klines"
SIMBOLO = "BTCUSDT"

# ---- criterios de evaluación: fijados ANTES de ver un solo resultado ------
PEN_PB = 2                 # lectura estricta: penetrar la entrada ≥ 2 pb
COSTO_IDA_VUELTA = 0.001   # 0,10% del nocional, ida y vuelta
TOL_ZONA = 0.001           # la entrada «cae» en una zona con 0,1% de holgura
TOL_OBJETIVO = 0.003       # el TP «apunta» a un nivel a menos de 0,3%
VENTANA_ZONA_S = 3 * 86400
# Una caja cuyo borde izquierdo es más viejo que esto, respecto de la foto
# anterior (o de la primera foto), no es un plan vivo: es un dibujo antiguo que
# el precio no volvió a tocar. No cuenta como muestra hacia adelante.
FRESCURA_MS = 3 * 86400 * 1000
# Una orden que no se llena en este plazo desde que se la vio se da por caduca.
CADUCIDAD_MS = 14 * 86400 * 1000


# ================================ velas ====================================
def velas(intervalo: str, desde_ms: int, hasta_ms: int):
    """Velas [ts, o, h, l, c] con apertura en [desde, hasta)."""
    cur = desde_ms
    while cur < hasta_ms:
        url = (f"{KLINES}?symbol={SIMBOLO}&interval={intervalo}"
               f"&startTime={cur}&endTime={hasta_ms - 1}&limit=1500")
        err = None
        for intento in range(4):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "curl/8"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    filas = json.load(r)
                break
            except Exception as e:           # noqa: BLE001 — se reintenta
                err = e
                time.sleep(1 + intento)
        else:
            raise err
        if not filas:
            return
        for f in filas:
            yield (f[0], float(f[1]), float(f[2]), float(f[3]), float(f[4]))
        cur = filas[-1][0] + 1
        if len(filas) < 1500:
            return
        time.sleep(0.1)


# ============================= foto → cajas ================================
def leer_cajas(doc: dict) -> dict:
    cajas = {}
    for fila in filter(None, doc["pos"].split(";")):
        i, lado, t1, t2, e, st, tp = fila.split(",")
        e, st, tp = float(e), float(st) / 10, float(tp) / 10
        signo = 1 if lado == "l" else -1
        cajas[i] = {"lado": lado, "t1": int(t1), "t2": int(t2), "E": e,
                    "stop": st, "tp": tp,
                    "SL": round(e - signo * st, 1),
                    "TP": round(e + signo * tp, 1)}
    return cajas


def niveles(c: dict) -> tuple:
    return (c["lado"], c["E"], c["stop"], c["tp"])


def contexto(c: dict, doc: dict) -> dict:
    """En qué zona rotulada cae la entrada y a qué nivel dibujado apunta el TP."""
    e, tp = c["E"], c["TP"]
    zonas, niveles_dibujados = [], []
    for fila in filter(None, doc.get("zonas", "").split(";")):
        i, t1, t2, p1, p2, texto = fila.split(",", 5)
        if not p1 or not p2:
            continue
        lo, hi = sorted((float(p1), float(p2)))
        a, b = sorted((int(t1), int(t2)))
        for borde in (lo, hi):
            niveles_dibujados.append(("zona", i, texto.strip(), borde))
        en_precio = lo - e * TOL_ZONA <= e <= hi + e * TOL_ZONA
        en_tiempo = a - VENTANA_ZONA_S <= c["t1"] <= b + VENTANA_ZONA_S
        if en_precio and en_tiempo:
            zonas.append({"id": i, "texto": texto.strip(), "lo": lo, "hi": hi})
    for fila in filter(None, doc.get("lineas", "").split(";")):
        i, tipo, t1, t2, p1, p2, texto = fila.split(",", 6)
        if p1 and (not p2 or abs(float(p1) - float(p2)) < 1e-9):
            niveles_dibujados.append(("linea", i, texto.strip(), float(p1)))
    objetivo = None
    for tipo, i, texto, precio in niveles_dibujados:
        d = abs(precio - tp) / tp
        if d <= TOL_OBJETIVO and (objetivo is None or d < objetivo["dist"]):
            objetivo = {"tipo": tipo, "id": i, "texto": texto,
                        "precio": precio, "dist": round(d, 5)}
    return {"zonas_de_entrada": zonas, "objetivo": objetivo}


# ================================ libro ====================================
def leer_libro() -> list:
    if not os.path.exists(LIBRO):
        return []
    with open(LIBRO, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def estado(eventos: list) -> dict:
    """id → {'vigente', 'caja' (últimos niveles vistos), 'eventos'}."""
    cajas = {}
    for ev in eventos:
        if ev["ev"] == "foto":
            continue
        c = cajas.setdefault(ev["id"], {"vigente": False, "caja": None,
                                        "eventos": []})
        c["eventos"].append(ev)
        if ev["ev"] in ("primera_vista", "reaparece"):
            c["vigente"], c["caja"] = True, ev["caja"]
        elif ev["ev"] == "cambio":
            c["caja"] = ev["despues"]
        elif ev["ev"] == "desaparece":
            c["vigente"] = False
    return cajas


def clasificar(c: dict, t_foto_ms: int, anterior_ms, horas: list) -> dict:
    """¿El precio ya había tocado la entrada cuando se vio la caja?"""
    if c["E"] <= 0:
        return {"clase": "invalida"}
    desde = min(c["t1"] * 1000, t_foto_ms) // 3_600_000 * 3_600_000
    for ts, _o, h, l, _c in horas:
        if ts < desde or ts >= t_foto_ms:
            continue
        if (c["lado"] == "l" and l <= c["E"]) or (c["lado"] == "s" and h >= c["E"]):
            return {"clase": "tocada_antes", "primer_toque_h_ms": ts}
    if c["t1"] * 1000 < (anterior_ms or t_foto_ms) - FRESCURA_MS:
        return {"clase": "antigua_sin_toque"}
    return {"clase": "pendiente"}


def cmd_foto(ruta: str) -> None:
    with open(ruta, "rb") as fh:
        crudo = fh.read()
    doc = json.loads(crudo)
    nombre = os.path.basename(ruta)
    t_ms = int(doc["t_pagina_ms"])
    eventos = leer_libro()
    fotos = [e for e in eventos if e["ev"] == "foto"]
    if any(f["foto"] == nombre for f in fotos):
        sys.exit(f"{nombre} ya está en el libro")
    anterior = fotos[-1]["t_ms"] if fotos else None
    if anterior is not None and t_ms <= anterior:
        sys.exit("la foto es anterior a la última del libro")
    ahora = leer_cajas(doc)
    conocidas = estado(eventos)
    base = {"foto": nombre, "t_ms": t_ms, "foto_anterior_ms": anterior}
    nuevas = [i for i in ahora if i not in conocidas]
    idas = [i for i, c in conocidas.items() if c["vigente"] and i not in ahora]
    # Si TradingView cambiara los ids entre cargas, todo «desaparecería» y
    # «aparecería» a la vez: una caja nueva idéntica a una que se fue es la misma.
    firma = {(niveles(conocidas[i]["caja"]), conocidas[i]["caja"]["t1"]): i
             for i in idas}
    salida = []
    validas = [ahora[i] for i in nuevas if ahora[i]["E"] > 0]
    horas = []
    if validas:
        desde = min(min(c["t1"] * 1000, t_ms) for c in validas)
        horas = list(velas("1h", desde // 3_600_000 * 3_600_000, t_ms))
    precio = None
    for v in velas("1m", t_ms - 180_000, t_ms):
        precio = v[4]
    for i in nuevas:
        c = ahora[i]
        gemela = firma.pop((niveles(c), c["t1"]), None)
        if gemela is not None:
            idas.remove(gemela)
            salida.append({**base, "ev": "id_cambiado", "id": gemela,
                           "id_nuevo": i})
            continue
        salida.append({**base, "ev": "primera_vista", "id": i, "caja": c,
                       "precio_al_verla": precio,
                       **clasificar(c, t_ms, anterior, horas),
                       "contexto": contexto(c, doc)})
    for i, c in ahora.items():
        k = conocidas.get(i)
        if k is None:
            continue
        if not k["vigente"]:
            salida.append({**base, "ev": "reaparece", "id": i, "caja": c})
        elif k["caja"] != c:
            salida.append({**base, "ev": "cambio", "id": i, "antes": k["caja"],
                           "despues": c,
                           "cambian_niveles": niveles(k["caja"]) != niveles(c)})
    for i in idas:
        salida.append({**base, "ev": "desaparece", "id": i})
    salida.append({**base, "ev": "foto", "n_cajas": len(ahora),
                   "total_formas": doc.get("total_formas"),
                   "sha256": hashlib.sha256(crudo).hexdigest()})
    with open(LIBRO, "a", encoding="utf-8") as fh:
        for ev in salida:
            fh.write(json.dumps(ev, ensure_ascii=False, sort_keys=True) + "\n")
    cuenta = {}
    for ev in salida:
        clave = ev["ev"] + (":" + ev["clase"] if "clase" in ev else "")
        cuenta[clave] = cuenta.get(clave, 0) + 1
    print(nombre, json.dumps(cuenta, ensure_ascii=False, sort_keys=True))


# ============================== evaluación =================================
def evaluar_caja(eventos: list, minutos, pen_pb: float = 0.0) -> dict:
    """Resultado de UNA caja vista pendiente. `eventos` son los suyos, en
    orden; `minutos` son velas de 1 m desde que se la vio.

    - Rige el último plan VISTO antes del llenado.
    - Llenado: el precio llega a la entrada (o la penetra `pen_pb` puntos base).
    - En la vela del llenado solo puede salir por SL. Después, si una vela
      toca SL y TP, cuenta SL.
    - Si la caja se borra antes de llenarse, la orden se da por retirada; si
      pasan `CADUCIDAD_MS` sin llenarse, por caduca.
    """
    plan = eventos[0]["caja"]
    cambios = [e for e in eventos[1:] if e["ev"] in ("cambio", "desaparece",
                                                     "reaparece")]
    r = {"estado": "pendiente", "plan": plan, "avisos": []}
    lleno = None

    def al_dia(hasta_ms):
        """Aplica los cambios vistos hasta `hasta_ms`; devuelve si está retirada."""
        while cambios and cambios[0]["t_ms"] <= hasta_ms:
            ev = cambios.pop(0)
            if ev["ev"] == "desaparece":
                r["estado"] = "retirada_sin_llenar"
            elif ev["ev"] == "reaparece":
                r.update(estado="pendiente", plan=ev["caja"])
            elif ev["cambian_niveles"]:
                r["plan"] = ev["despues"]
        return r["estado"] == "retirada_sin_llenar"

    vista_ms = eventos[0]["t_ms"]
    for ts, _o, h, l, _c in minutos:
        if lleno is None:
            retirada = al_dia(ts)
            plan = r["plan"]
            if retirada:
                continue
            if ts >= vista_ms + CADUCIDAD_MS:
                r["estado"] = "caducada_sin_llenar"
                break
            e = plan["E"]
            largo = plan["lado"] == "l"
            gatillo = e * (1 - pen_pb / 1e4) if largo else e * (1 + pen_pb / 1e4)
            if not ((largo and l <= gatillo) or (not largo and h >= gatillo)):
                continue
            lleno = ts
            r.update(estado="abierta", t_llenado_ms=ts)
            # ¿el plan pudo cambiar o retirarse en el intervalo entre dos fotos
            # donde cayó este llenado? No se sabe cuál regía: se avisa.
            for ev in cambios:
                if (ev["foto_anterior_ms"] or 0) < ts < ev["t_ms"]:
                    r["avisos"].append(f"{ev['ev']}_en_el_intervalo_del_llenado")
            if (largo and l <= plan["SL"]) or (not largo and h >= plan["SL"]):
                r.update(estado="SL", t_fin_ms=ts)
                break
            continue
        largo = plan["lado"] == "l"
        if (largo and l <= plan["SL"]) or (not largo and h >= plan["SL"]):
            r.update(estado="SL", t_fin_ms=ts)
            break
        if (largo and h >= plan["TP"]) or (not largo and l <= plan["TP"]):
            r.update(estado="TP", t_fin_ms=ts)
            break
    if lleno is None and r["estado"] != "caducada_sin_llenar":
        al_dia(float("inf"))
    plan = r["plan"]
    if r["estado"] in ("TP", "SL"):
        bruto = plan["tp"] / plan["stop"] if r["estado"] == "TP" else -1.0
        costo = COSTO_IDA_VUELTA * plan["E"] / plan["stop"]
        r.update(R_bruto=round(bruto, 2), R_neto=round(bruto - costo, 2))
    return r


def resumen(filas: list) -> dict:
    cerradas = [f for f in filas if f["estado"] in ("TP", "SL")]
    return {"cajas": len(filas),
            "por_estado": {e: sum(f["estado"] == e for f in filas)
                           for e in sorted({f["estado"] for f in filas})},
            "cerradas": len(cerradas),
            "R_bruto": round(sum(f["R_bruto"] for f in cerradas), 2),
            "R_neto": round(sum(f["R_neto"] for f in cerradas), 2)}


def cmd_evaluar() -> None:
    eventos = leer_libro()
    cajas = estado(eventos)
    ahora_ms = int(time.time() * 1000) // 60_000 * 60_000   # solo velas cerradas
    pendientes = {i: c for i, c in cajas.items()
                  if c["eventos"][0].get("clase") == "pendiente"}
    lecturas = {"toque": 0.0, "penetracion": float(PEN_PB)}
    salida = {k: [] for k in lecturas}
    if pendientes:
        desde = min(c["eventos"][0]["t_ms"] for c in pendientes.values())
        minutos = list(velas("1m", desde // 60_000 * 60_000, ahora_ms))
        for i, c in sorted(pendientes.items(),
                           key=lambda kv: kv[1]["eventos"][0]["t_ms"]):
            vista = c["eventos"][0]["t_ms"]
            tramo = [m for m in minutos if m[0] >= vista]
            for nombre, pen in lecturas.items():
                salida[nombre].append({"id": i, "vista_ms": vista,
                                       **evaluar_caja(c["eventos"], tramo, pen)})
    clases = {}
    for c in cajas.values():
        k = c["eventos"][0].get("clase", "?")
        clases[k] = clases.get(k, 0) + 1
    doc = {"evaluado_hasta_ms": ahora_ms,
           "criterios": {"velas": "Binance USDⓈ-M BTCUSDT, 1 minuto",
                         "penetracion_pb": PEN_PB,
                         "costo_ida_y_vuelta": COSTO_IDA_VUELTA,
                         "misma_vela": "SL antes que TP; en la vela del "
                                       "llenado solo cuenta el SL",
                         "frescura_dias": FRESCURA_MS // 86_400_000,
                         "caducidad_dias": CADUCIDAD_MS // 86_400_000},
           "fotos": sum(e["ev"] == "foto" for e in eventos),
           "cajas_por_clase": clases,
           "resumen": {k: resumen(v) for k, v in salida.items()},
           "cajas": salida}
    with open(EVALUACION, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    print(json.dumps({"fotos": doc["fotos"], "clases": clases,
                      "resumen": doc["resumen"]}, ensure_ascii=False))
    for f in salida["toque"]:
        p = f["plan"]
        print(f"  {f['id']} {p['lado']} E={p['E']} SL={p['SL']} TP={p['TP']} "
              f"RR={p['tp'] / p['stop']:.2f} -> {f['estado']}")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "foto":
        cmd_foto(sys.argv[2])
    elif len(sys.argv) == 2 and sys.argv[1] == "evaluar":
        cmd_evaluar()
    else:
        sys.exit(__doc__)
