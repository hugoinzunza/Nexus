"""Ayudas de los gates del bloque 4 (§20): un estado ACTIVADO de verdad.

No hay dobles del motor, del libro, de los almacenes ni del repositorio Git:
lo único sustituido es la RED, que es lo único que un gate no puede tener.
"""
import json
import os
import subprocess

from modules.bot3.observador import acta as A
from modules.bot3.observador import contrato as C
from modules.bot3.observador import estado as E
from modules.bot3.observador import servicio as SV
from modules.bot3.observador.apagado import Apagado
from modules.bot3.v9 import runner as R
from modules.bot3.v9 import store as S
from modules.bot3.v9.contract import GENESIS_H4, TF_MS

DUR = TF_MS["15m"]
DUR4 = TF_MS["4h"]
T0 = GENESIS_H4 + 4000 * DUR4
MERCADOS = ("BTCUSDT", "ETHUSDT")
DIG, FIR = "a" * 64, "b" * 64


def vela(t, p=100.0):
    return {"t": t, "o": p, "h": p + 1, "l": p - 1, "c": p + 0.5, "v": 1.0}


def fila(v):
    """Una vela como la entrega el exchange."""
    return [v["t"], repr(v["o"]), repr(v["h"]), repr(v["l"]), repr(v["c"]),
            repr(v["v"]), v["t"] + DUR - 1, "0", 0, "0", "0", "0"]


def repo_git(base) -> tuple[str, str]:
    """Repo Git real y limpio, con un archivo dentro del alcance de Bot3."""
    raiz = os.path.join(str(base), "repo")
    os.makedirs(os.path.join(raiz, "modules", "bot3", "observador"))
    with open(os.path.join(raiz, "modules", "bot3", "observador", "x.py"),
              "w") as fh:
        fh.write("a = 1\n")
    g = ["git", "-C", raiz]
    # Fechas FIJAS: el mismo árbol da el mismo `HEAD` en todos los mundos de
    # prueba, así que dos corridas comparables firman con el mismo commit.
    fijo = dict(os.environ, GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
                GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
    subprocess.run(g + ["init", "-q", "-b", "main"], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["-c", "user.email=t@t", "-c", "user.name=t",
                        "-c", "commit.gpgsign=false", "commit", "-qm", "base"],
                   check=True, env=fijo)
    head = subprocess.run(g + ["rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()
    return raiz, head


def commit_nuevo(repo: str) -> str:
    with open(os.path.join(repo, "modules", "bot3", "observador", "x.py"),
              "a") as fh:
        fh.write("b = 2\n")
    g = ["git", "-C", repo]
    subprocess.run(g + ["-c", "user.email=t@t", "-c", "user.name=t",
                        "-c", "commit.gpgsign=false", "commit", "-qam", "otro"],
                   check=True)
    return subprocess.run(g + ["rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()


def sembrar_almacenes(estado: str, n15: int, mercados, precio=100.0) -> dict:
    registro = {}
    n4 = (n15 * DUR) // DUR4 + 2
    os.makedirs(os.path.join(estado, R.CARPETA_ALMACENES), exist_ok=True)
    for m in mercados:
        for tf, dur, n, paso in (("15m", DUR, n15, 0.1), ("4h", DUR4, n4, 1)):
            ruta = R.ruta_estado(estado, m, tf)
            if os.path.exists(ruta):
                os.unlink(ruta)
            alm = S.Almacen(m, tf, ruta=ruta)
            alm.nacer_en(T0)
            alm.ofrecer([vela(T0 + i * dur, precio + i * paso)
                         for i in range(n)], "push")
            alm.drenar()
            alm.sincronizar()
            registro[f"{m}_{tf}"] = {
                "mercado": m, "tf": tf, "ancla": T0, "ruta": ruta,
                "snapshot_record_count": len(alm.registros),
                "snapshot_head": alm.head}
    return registro


def cohorte_de(acta: dict) -> dict:
    return {"contrato": acta["contrato"], "commit": acta["commit"],
            "universo": list(acta["mercados"]),
            "bootstrap_hasta": acta["bootstrap_hasta"],
            "parametros_sha": R.huella_parametros()}


def activar(base, n15=210, mercados=MERCADOS, verificado_en=None,
            cohorte="ensayo") -> dict:
    """Lo que la herramienta de activación deja: acta, manifiesto, almacenes,
    libro y `verificacion.json` en `ok`."""
    repo, head = repo_git(base)
    rutas = A.rutas(os.path.join(str(base), "Bot3", "v13"))
    estado = rutas["estado"]
    os.makedirs(estado)
    registro = sembrar_almacenes(estado, n15, mercados)
    acta = A.construir(cohorte, head, 1, mercados, 1)
    A.publicar(rutas["acta"], acta)
    R.escribir_manifiesto(estado, registro, cohorte_de(acta))
    os.makedirs(os.path.dirname(rutas["libro"]))
    open(rutas["libro"], "w").close()
    ahora = T0 + n15 * DUR                  # cierre de la última vela M15
    v = E.Verificacion(os.path.join(estado, C.ARCHIVO_VERIFICACION))
    v.conforme(ahora if verificado_en is None else verificado_en, DIG, FIR)
    return dict(rutas, acta_ruta=rutas["acta"], repo=repo, head=head,
                acta=acta, ahora=ahora,
                identidad=A.identidad(acta), mercados=tuple(mercados),
                n15=n15)


def fetch_fijo(reloj, paginas=None, llamadas=None):
    def fetch(url, params):
        if llamadas is not None:
            llamadas.append((url, dict(params or {})))
        if url == C.ENDPOINT_TIME:
            return {"serverTime": reloj() if callable(reloj) else reloj}
        return (paginas or {}).get((params["symbol"], params["interval"]), [])
    return fetch


def fetch_prohibido(url, params):
    raise AssertionError(f"este arranque no puede pedirle nada a la red: {url}")


class RelojSalton:
    """Monótono que avanza más que la cadencia en cada lectura: la espera
    entre ciclos da cero y un gate de varios ciclos no tarda minutos."""

    def __init__(self, paso=1000.0):
        self.t, self.paso = 0.0, paso

    def __call__(self):
        self.t += self.paso
        return self.t


def reloj_de(mundo):
    """Reloj LOCAL fijo y contemporáneo al mundo de prueba. Con el reloj de
    pared real, estos gates dependerían de la fecha en que se corren: pasado
    `T_CORTE + gracia` el motor ejecuta el cierre administrativo por su cuenta
    y todo ciclo termina en `COMPLETED`."""
    fijo = mundo["ahora"] + 250
    return lambda: fijo


def correr(mundo, fetch=None, ciclos=1, apagado=None, **kw):
    """Corre el daemon EN ESTE proceso hasta `ciclos` ciclos y lo apaga."""
    ap = apagado or Apagado()
    vistos = []

    def al_ciclo(parte):
        vistos.append(parte)
        if len(vistos) >= ciclos:
            ap.pedir()
    kw.setdefault("monotonic", RelojSalton())
    kw.setdefault("reloj_ms", reloj_de(mundo))
    codigo = SV.correr(mundo["raiz"], repo=mundo["repo"],
                       fetch=fetch or fetch_fijo(mundo["ahora"]), apagado=ap,
                       al_ciclo=al_ciclo, instalar_senales=False, **kw)
    return codigo, vistos


def bytes_de(carpeta: str) -> dict:
    fuera = {}
    for raiz, _dirs, archivos in os.walk(carpeta):
        for n in archivos:
            ruta = os.path.join(raiz, n)
            with open(ruta, "rb") as fh:
                fuera[os.path.relpath(ruta, carpeta)] = fh.read()
    return fuera


def almacenes_de(mundo) -> dict:
    return bytes_de(os.path.join(mundo["estado"], R.CARPETA_ALMACENES))


# --------------------------------------------------------------------------
# la herramienta de activación REAL (§20.0), sobre snapshots sintéticos
# --------------------------------------------------------------------------
G0 = GENESIS_H4                 # el ancla H4 del contrato: los snapshots parten acá


def repo_con_snapshots(base, n15=400, mercados=MERCADOS, sobra_h4=2,
                       recorte=None) -> tuple[str, str]:
    """Repo Git limpio con código de Bot3 y los snapshots canónicos
    VERSIONADOS: `runner.correr` valida sus bytes contra el commit (CF-28).

    `sobra_h4` deja velas H4 que cierran DESPUÉS de la frontera, y `recorte`
    —`{mercado: velas M15 de menos}`— hace que los snapshots terminen en
    instantes distintos: las dos cosas que §16 dice que no son teóricas."""
    raiz = os.path.join(str(base), "repo")
    os.makedirs(os.path.join(raiz, "modules", "bot3", "observador"))
    os.makedirs(os.path.join(raiz, "data"))
    with open(os.path.join(raiz, "modules", "bot3", "observador", "x.py"),
              "w") as fh:
        fh.write("a = 1\n")
    n4 = (n15 * DUR) // DUR4 + sobra_h4
    for k, m in enumerate(sorted(mercados)):
        mio = n15 - (recorte or {}).get(m, 0)
        for tf, dur, n, paso in (("15m", DUR, mio, 0.1), ("4h", DUR4, n4, 1)):
            with open(R.ruta_snapshot(raiz, m, tf), "w") as fh:
                json.dump([vela(G0 + i * dur, 100.0 + 10 * k + i * paso)
                           for i in range(n)], fh)
    g = ["git", "-C", raiz]
    fijo = dict(os.environ, GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
                GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
    subprocess.run(g + ["init", "-q", "-b", "main"], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["-c", "user.email=t@t", "-c", "user.name=t",
                        "-c", "commit.gpgsign=false", "commit", "-qm", "base"],
                   check=True, env=fijo)
    head = subprocess.run(g + ["rev-parse", "HEAD"], check=True,
                          capture_output=True, text=True).stdout.strip()
    return raiz, head


def mundo_activado(base, raiz, repo, resultado) -> dict:
    """El mismo `dict` que devuelve `activar`, sobre un estado que publicó la
    herramienta de verdad."""
    rutas = A.rutas(raiz)
    acta = A.cargar(rutas["acta"])
    return dict(rutas, acta_ruta=rutas["acta"], repo=repo,
                head=resultado["commit"], acta=acta,
                ahora=resultado["bootstrap_hasta"],
                identidad=A.identidad(acta),
                mercados=tuple(resultado["mercados"]), n15=None)
