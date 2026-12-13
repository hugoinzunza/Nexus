"""Ensayo a ESCALA COMPLETA del apagado (§20.6, gate 48bis).

    python tests/bot3_escala.py <directorio de scratch> [salida.json]

Activa una cohorte de ENSAYO desde los snapshots canónicos del repositorio
—los siete mercados, la historia entera— en un directorio de scratch, corre el
servicio de verdad con un `Cronometro` en lugar del `Apagado`, y mide el peor
tiempo entre dos puntos de cancelación: arranque, replay, ciclos con lotes
forward, captura y comparación fría.

No toca el estado de ninguna cohorte real, no habilita ningún servicio y no
habla con el exchange: la red es la continuación sintética de los snapshots.
"""
import json
import os
import platform
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules.bot3.observador import acta as A                # noqa: E402
from modules.bot3.observador import activar as AC            # noqa: E402
from modules.bot3.observador import contrato as C            # noqa: E402
from modules.bot3.observador import medicion as M            # noqa: E402
from modules.bot3.observador import servicio as SV           # noqa: E402
from modules.bot3.v9 import runner as R                      # noqa: E402
from modules.bot3.v9.contract import MERCADOS, TF_MS         # noqa: E402

COHORTE = "ensayo-escala"


def fetch_de_continuacion(repo, mercados, reloj: int, hasta: int):
    """Velas planas al último cierre de cada snapshot: bien formadas, y sin
    pretender ser mercado."""
    ultimo = {}
    for m in mercados:
        for tf in ("15m", "4h"):
            filas = R.leer_versionado(repo, m, tf)
            ultimo[m, tf] = float(max(filas, key=lambda f: int(f["t"]))["c"])

    def fetch(url, params):
        if url == C.ENDPOINT_TIME:
            return {"serverTime": reloj}
        tf = params["interval"]
        dur, p = TF_MS[tf], ultimo[params["symbol"], tf]
        filas, t = [], int(params["startTime"])
        while t + dur <= hasta and len(filas) < int(params.get("limit", 1000)):
            filas.append([t, repr(p), repr(p), repr(p), repr(p), "1.0",
                          t + dur - 1, "0", 0, "0", "0", "0"])
            t += dur
        return filas
    return fetch


def medir(base: str, mercados=MERCADOS, ciclos: int = 3, velas: int = 8,
          repo=None, reloj_ms=None, eco=print) -> dict:
    repo = repo or R.ROOT
    raiz = os.path.join(os.path.abspath(base), "Bot3", "v13")
    tiempos = {}
    t = time.monotonic()
    kw = {} if reloj_ms is None else {"reloj_ms": reloj_ms}
    r = AC.activar(raiz, COHORTE, repo=repo, mercados=mercados, **kw)
    tiempos["activacion_s"] = round(time.monotonic() - t, 1)
    eco(f"activada en {tiempos['activacion_s']} s: F={r['bootstrap_hasta']}, "
        f"{r['lotes_de_bootstrap']} lotes de bootstrap")
    rutas = A.rutas(raiz)
    F = r["bootstrap_hasta"]
    hasta = F + velas * TF_MS["15m"]
    reloj = hasta + C.MARGEN_CIERRE_MS + 1000
    # Un pedido manual: el PRIMER ciclo captura y la comparación fría —el otro
    # replay entero— queda dentro de lo medido.
    open(os.path.join(rutas["estado"], C.ARCHIVO_PEDIDO_VERIFICACION),
         "w").close()
    partes = []
    crono = M.Cronometro()
    salto = {"t": 0.0}

    def monotonic():                    # la cadencia no se duerme de verdad
        salto["t"] += C.CADENCIA_MS / 1000.0 + 1
        return salto["t"]

    def al_ciclo(parte):
        partes.append({"lotes": len(parte.get("procesados") or ()),
                       "captura": bool(parte.get("captura")),
                       "igual": (parte.get("comparacion") or {}).get("igual"),
                       "motivo": parte.get("motivo")})
        eco(f"ciclo {len(partes)}: {partes[-1]}")
        if len(partes) >= ciclos:
            crono.pedir()

    def al_arrancar(_vivo):
        tiempos["arranque_s"] = round(time.monotonic() - t0, 1)
        eco(f"arranque completo en {tiempos['arranque_s']} s")
    t0 = time.monotonic()
    crono._ultimo = t0
    codigo = SV.correr(raiz, repo=repo, apagado=crono, instalar_senales=False,
                       fetch=fetch_de_continuacion(repo, mercados, reloj,
                                                   hasta),
                       monotonic=monotonic, reloj_ms=lambda: reloj + 250,
                       al_ciclo=al_ciclo, al_arrancar=al_arrancar)
    crono.cerrar()
    tiempos["servicio_s"] = round(time.monotonic() - t0, 1)
    medida = M.resumen(crono)
    return {
        "commit": r["commit"], "medido_en_ms": int(time.time() * 1000),
        "host": platform.node(), "python": platform.python_version(),
        "mercados": list(mercados), "bootstrap_hasta": F,
        "lotes_de_bootstrap": r["lotes_de_bootstrap"], "velas_forward": velas,
        "salida_del_servicio": codigo, "ciclos": partes, "tiempos": tiempos,
        **medida,
    }


if __name__ == "__main__":
    doc = medir(sys.argv[1])
    texto = json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False)
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w", encoding="utf-8") as fh:
            fh.write(texto + "\n")
    print(texto)
