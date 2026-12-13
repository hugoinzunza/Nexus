"""Observador Bot3.v13 — gates de la herramienta de ACTIVACIÓN (§20.0, §16).

Gates de §20.8 que se ejercen acá: 45 (primer nacimiento completo) y 45ter
(archivo, no borrado). El repositorio es un Git real con los snapshots
VERSIONADOS; el runner de v9 valida sus bytes contra el commit, sin dobles.
"""
import json
import os
import signal
import time

import pytest

import bot3_servicio_util as U
from modules.bot3.observador import acta as A
from modules.bot3.observador import activar as AC
from modules.bot3.observador import contrato as C
from modules.bot3.observador import daemon as D
from modules.bot3.observador import estado as E
from modules.bot3.observador import supervision as SUP
from modules.bot3.v9 import runner as R
from modules.bot3.v9 import store as S
from modules.bot3.v9.contract import CORTE_ADMIN_GRACIA_MS, T_CORTE, TF_MS
from modules.bot3.v9.engine import Motor
from modules.bot3.v9.ledger import Ledger

N15 = 400
F_COMUN = U.G0 + N15 * U.DUR                 # cierre de la última vela M15
RELOJ = lambda: F_COMUN + 5_000              # noqa: E731
ETAPAS = ("staging", "acta", "replay", "captura", "verificacion", "durable")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """El código que corre ES este repositorio: `runner.ROOT` apunta a él."""
    raiz, head = U.repo_con_snapshots(tmp_path, N15)
    monkeypatch.setattr(R, "ROOT", raiz)
    return raiz, head


def donde(tmp_path) -> str:
    return str(tmp_path / "apoyo" / "Bot3" / "v13")


def activar(tmp_path, repo, cohorte="c1", **kw):
    kw.setdefault("reloj_ms", RELOJ)
    kw.setdefault("mercados", U.MERCADOS)
    return AC.activar(donde(tmp_path), cohorte, repo=repo[0], **kw)


def staging(tmp_path) -> str:
    return os.path.join(os.path.dirname(donde(tmp_path)), AC.STAGING)


def fetch_con_velas(reloj: int, hasta: int):
    """El exchange entrega la continuación EXACTA de los snapshots."""
    orden = sorted(U.MERCADOS)

    def fetch(url, params):
        if url == C.ENDPOINT_TIME:
            return {"serverTime": reloj}
        dur = TF_MS[params["interval"]]
        k = orden.index(params["symbol"])
        paso = 0.1 if params["interval"] == "15m" else 1
        filas, t = [], int(params["startTime"])
        while t + dur <= hasta and len(filas) < int(params.get("limit", 1000)):
            v = U.vela(t, 100.0 + 10 * k + ((t - U.G0) // dur) * paso)
            filas.append([v["t"], repr(v["o"]), repr(v["h"]), repr(v["l"]),
                          repr(v["c"]), repr(v["v"]), t + dur - 1, "0", 0,
                          "0", "0", "0"])
            t += dur
        return filas
    return fetch


# ================================ gate 45 ==================================
def test_g45_nace_COMPLETO_sobre_un_directorio_vacio(tmp_path, repo):
    r = activar(tmp_path, repo)
    raiz = donde(tmp_path)
    rutas = A.rutas(raiz)
    assert sorted(os.listdir(raiz)) == ["acta.json", "ledger", "state"]
    assert sorted(os.listdir(rutas["estado"])) == [
        "MANIFIESTO.json", "almacenes", "verificacion.json"]
    assert sorted(os.listdir(os.path.join(rutas["estado"], "almacenes"))) == \
        sorted(f"{m}_{tf}.jsonl" for m in U.MERCADOS for tf in ("15m", "4h"))
    acta = A.cargar(rutas["acta"])
    assert (acta["cohorte"], acta["commit"]) == ("c1", repo[1])
    assert acta["bootstrap_hasta"] == r["bootstrap_hasta"] == F_COMUN
    assert not os.path.exists(staging(tmp_path))         # nada quedó a medias


def test_g45_la_verificacion_inicial_es_de_una_comparacion_REAL(tmp_path,
                                                                repo):
    """`ok` con el digest y la firma de dos motores RECONSTRUIDOS. Se
    recalcula acá, de cero y sin la herramienta: si el sidecar estuviera
    fabricado, o fuera el de dos motores vacíos, no coincidiría."""
    r = activar(tmp_path, repo)
    rutas = A.rutas(donde(tmp_path))
    v = E.Verificacion.cargar(os.path.join(rutas["estado"],
                                           C.ARCHIVO_VERIFICACION))
    assert v.estado == C.VERIF_OK
    assert v.ultima_ok == {"instante": F_COMUN, "digest": r["digest"],
                           "firma": r["firma"]}
    m15 = {m: S.Almacen.cargar(m, "15m", R.ruta_estado(rutas["estado"], m,
                                                       "15m"), requerido=True)
           for m in U.MERCADOS}
    h4 = {m: S.Almacen.cargar(m, "4h", R.ruta_estado(rutas["estado"], m, "4h"),
                              requerido=True) for m in U.MERCADOS}
    libro = Ledger(rutas["libro"], commit=repo[1])
    antes = len(libro.eventos)
    motor = Motor(m15, h4, U.MERCADOS, libro, bootstrap_hasta=F_COMUN)
    D.replay(motor, m15, h4, hasta=F_COMUN)
    assert len(motor.lotes_finalizados) == r["lotes_de_bootstrap"] > 300
    assert len(libro.eventos) == antes                   # nada que reponer
    assert E.observer_state_digest(motor, m15, h4, None) == r["digest"]
    assert libro.firma() == r["firma"]
    # y un motor VACÍO no da ese digest: no son dos ceros que coinciden
    vacio = Motor(m15, h4, U.MERCADOS, Ledger(None, commit=repo[1]),
                  bootstrap_hasta=F_COMUN)
    assert E.observer_state_digest(vacio, m15, h4, None) != r["digest"]


def test_g45_todo_aparece_por_UN_SOLO_rename(tmp_path, repo, monkeypatch):
    raiz = donde(tmp_path)
    renames, real = [], os.rename

    def espia(a, b, *k, **kw):
        if os.path.abspath(str(b)) == raiz:
            # en ese instante el destino NO existe y el staging está entero
            assert not os.path.lexists(raiz)
            assert sorted(os.listdir(a)) == ["acta.json", "ledger", "state"]
            assert not os.path.exists(os.path.join(a, "state", "scratch"))
            renames.append((str(a), str(b)))
        return real(a, b, *k, **kw)
    monkeypatch.setattr(os, "rename", espia)
    vistos = []

    def al_paso(nombre):
        vistos.append((nombre, os.path.lexists(raiz)))
    activar(tmp_path, repo, al_paso=al_paso)
    assert renames == [(staging(tmp_path), raiz)]
    assert [n for n, _ in vistos] == [*ETAPAS, "publicado"]
    assert [existe for _, existe in vistos] == [False] * len(ETAPAS) + [True]


def test_g45_la_publicacion_cumple_la_secuencia_de_fsync(tmp_path, repo,
                                                         monkeypatch):
    """fsync de cada archivo, fsync de `cohorte.new/`, rename, fsync del
    PADRE. Sin el último el rename puede no sobrevivir a un corte de energía."""
    raiz, exterior = donde(tmp_path), os.path.dirname(donde(tmp_path))
    traza, real_fsync, real_rename = [], AC._fsync_archivo, os.rename

    def fsync(ruta):
        traza.append(("fsync", os.path.abspath(ruta)))
        return real_fsync(ruta)

    def rename(a, b, *k, **kw):
        if os.path.abspath(str(b)) == raiz:
            esperado = set()
            for carpeta, _d, archivos in os.walk(a):
                esperado.add(os.path.abspath(carpeta))
                esperado |= {os.path.abspath(os.path.join(carpeta, n))
                             for n in archivos}
            traza.append(("rename", esperado))
        return real_rename(a, b, *k, **kw)
    monkeypatch.setattr(AC, "_fsync_archivo", fsync)
    monkeypatch.setattr(os, "rename", rename)
    activar(tmp_path, repo)
    i = next(n for n, (que, _) in enumerate(traza) if que == "rename")
    antes = [r for que, r in traza[:i] if que == "fsync"]
    assert set(antes) == traza[i][1]            # TODO, archivos y directorios
    assert antes[-1] == staging(tmp_path)       # el staging, el último
    assert traza[i + 1:] == [("fsync", exterior)]            # y el PADRE


def test_g45_correrla_de_nuevo_falla_cerrado_SIN_tocar_nada(tmp_path, repo):
    activar(tmp_path, repo)
    antes = U.bytes_de(os.path.dirname(donde(tmp_path)))
    for cohorte in ("c1", "c2"):
        with pytest.raises(AC.ActivacionRechazada, match="ya existe"):
            activar(tmp_path, repo, cohorte)
    assert U.bytes_de(os.path.dirname(donde(tmp_path))) == antes
    assert not os.path.exists(staging(tmp_path))


class Caida(BaseException):
    """Un corte de energía simulado: no es una `Exception` que alguien atrape."""


@pytest.mark.parametrize("etapa", [*ETAPAS, "nacimiento"])
def test_g45_una_caida_en_CADA_etapa_deja_solo_el_staging(tmp_path, repo,
                                                          monkeypatch, etapa):
    """Y el reintento lo borra y completa: nunca fue el estado vivo, así que
    no hay frontera intermedia que reconciliar."""
    referencia = activar(tmp_path / "ref", repo)
    raiz = donde(tmp_path)

    def al_paso(nombre):
        if nombre == etapa:
            raise Caida(nombre)
    if etapa == "nacimiento":
        # a mitad del runner: almacenes publicados en el staging, sin libro
        monkeypatch.setattr(R, "emitir_nacimientos",
                            lambda *a, **k: (_ for _ in ()).throw(Caida()))
    with pytest.raises(Caida):
        activar(tmp_path, repo, al_paso=al_paso)
    monkeypatch.undo()
    monkeypatch.setattr(R, "ROOT", repo[0])
    assert not os.path.lexists(raiz), "se publicó un estado a medias"
    assert os.path.isdir(staging(tmp_path))
    basura = os.path.join(staging(tmp_path), "resto_de_la_caida")
    open(basura, "w").close()
    r = activar(tmp_path, repo)                          # el reintento
    assert not os.path.exists(staging(tmp_path))
    assert not os.path.exists(os.path.join(raiz, "resto_de_la_caida"))
    # Mismo estado que una activación sin tropiezos. La FIRMA no se compara
    # entre dos directorios: el `nacimiento` que emite el runner cita la ruta
    # absoluta donde nació cada almacén, y con ella la firma del libro depende
    # del lugar. El digest, no.
    assert r["digest"] == referencia["digest"]
    m = U.mundo_activado(tmp_path, raiz, repo[0], r)
    assert Ledger(m["libro"], commit=repo[1]).firma() == r["firma"]
    assert U.correr(m)[0] == 0


def test_g45_una_caida_TRAS_el_rename_ya_es_estado_publicado(tmp_path, repo):
    def al_paso(nombre):
        if nombre == "publicado":
            raise Caida()
    with pytest.raises(Caida):
        activar(tmp_path, repo, al_paso=al_paso)
    raiz = donde(tmp_path)
    assert os.path.isdir(raiz) and not os.path.exists(staging(tmp_path))
    with pytest.raises(AC.ActivacionRechazada, match="ya existe"):
        activar(tmp_path, repo)
    r = {"commit": repo[1], "bootstrap_hasta": F_COMUN,
         "mercados": list(U.MERCADOS)}
    assert U.correr(U.mundo_activado(tmp_path, raiz, repo[0], r))[0] == 0


def test_g45_dos_activaciones_CONCURRENTES_se_serializan(tmp_path, repo):
    """La segunda falla cerrado sin tocar el staging de la primera."""
    entro, sigue = str(tmp_path / "entro"), str(tmp_path / "sigue")
    hijo = os.fork()
    if hijo == 0:
        try:
            def al_paso(nombre):
                if nombre == "acta":
                    open(entro, "w").close()
                    while not os.path.exists(sigue):
                        time.sleep(0.01)
            activar(tmp_path, repo, al_paso=al_paso)
            os._exit(0)
        except BaseException:                           # noqa: BLE001
            os._exit(9)
    try:
        fin = time.monotonic() + 20
        while not os.path.exists(entro) and time.monotonic() < fin:
            time.sleep(0.01)
        assert os.path.exists(entro)
        antes = U.bytes_de(staging(tmp_path))
        assert antes, "el staging de la primera tenía que existir"
        with pytest.raises(AC.ActivacionRechazada, match="otra activación"):
            activar(tmp_path, repo, "c2")
        assert U.bytes_de(staging(tmp_path)) == antes
        assert not os.path.lexists(donde(tmp_path))
    finally:
        open(sigue, "w").close()
        _, estado = os.waitpid(hijo, 0)
    assert os.WEXITSTATUS(estado) == 0
    assert A.cargar(A.rutas(donde(tmp_path))["acta"])["cohorte"] == "c1"


def test_g45_el_lock_NO_vive_dentro_de_lo_que_se_borra(tmp_path, repo):
    activar(tmp_path, repo)
    rutas = A.rutas(donde(tmp_path))
    assert os.path.dirname(rutas["lock_activacion"]) == rutas["exterior"]
    assert os.path.exists(rutas["lock_activacion"])
    assert not rutas["lock_activacion"].startswith(staging(tmp_path) + os.sep)


def test_g45_el_servicio_ARRANCA_y_sigue_desde_la_vela_siguiente(tmp_path,
                                                                 repo):
    r = activar(tmp_path, repo)
    m = U.mundo_activado(tmp_path, donde(tmp_path), repo[0], r)
    libro = lambda: Ledger(m["libro"], commit=repo[1])   # noqa: E731
    assert D.lotes_del_libro(libro()) is None            # nada forward aún
    codigo, vistos = U.correr(m)
    assert codigo == 0 and vistos[0]["procesados"] == []
    # llegan 8 velas M15 nuevas: son los PRIMEROS lotes forward
    hasta = F_COMUN + 8 * U.DUR
    reloj = hasta + C.MARGEN_CIERRE_MS + 1000            # ya son exigibles
    codigo, vistos = U.correr(m, fetch=fetch_con_velas(reloj, hasta),
                              reloj_ms=lambda: reloj + 250)
    assert codigo == 0
    assert vistos[0]["procesados"] == [F_COMUN + (i + 1) * U.DUR
                                       for i in range(8)]
    tipos = [e["tipo"] for e in libro().eventos]
    assert tipos.count("frontera") == 1
    assert tipos.count("lote_finalizado") == 8           # ninguno de bootstrap
    # y un reinicio lo reconstruye sin escribir nada
    n = len(tipos)
    visto = {}
    codigo, _ = U.correr(m, fetch=U.fetch_prohibido,
                         reloj_ms=lambda: reloj + 250,
                         al_arrancar=visto.update)
    assert codigo == 0 and len(libro().eventos) == n
    assert D.watermark_lotes(visto["motor"]) == hasta


# ============================ §16 — la frontera ============================
def test_la_frontera_es_el_ultimo_cierre_M15_COMUN(tmp_path, monkeypatch):
    """Los snapshots terminan en instantes distintos, y hay H4 que cierra
    después de `F`: existe físicamente y no es historia elegible."""
    raiz, head = U.repo_con_snapshots(tmp_path, N15, recorte={"ETHUSDT": 5},
                                      sobra_h4=3)
    monkeypatch.setattr(R, "ROOT", raiz)
    r = activar(tmp_path, (raiz, head))
    F = F_COMUN - 5 * U.DUR
    assert r["bootstrap_hasta"] == F
    fr = A.cargar(A.rutas(donde(tmp_path))["acta"])["frontera"]
    assert fr["F"] == F and len(fr["snapshots"]) == 2 * len(U.MERCADOS)
    assert fr["snapshots"]["BTCUSDT_15m"]["ultimo_cierre"] == F_COMUN
    assert fr["snapshots"]["ETHUSDT_15m"]["ultimo_cierre"] == F
    h4 = fr["snapshots"]["BTCUSDT_4h"]
    assert h4["ultimo_cierre"] > F
    assert h4["elegibles_hasta_F"] == (F - U.G0) // U.DUR4
    assert h4["elegibles_hasta_F"] < h4["velas"]
    for nombre, s in fr["snapshots"].items():
        mercado, tf = nombre.split("_")
        assert s["snapshot_sha256"] == R.sha_snapshot(
            R.ruta_snapshot(raiz, mercado, tf))
    # ningún lote posterior a F se procesó en la activación
    libro = Ledger(A.rutas(donde(tmp_path))["libro"], commit=head)
    assert D.lotes_del_libro(libro) is None
    assert r["hasta_el_corte_ms"] == T_CORTE - F


@pytest.mark.parametrize("reloj", [T_CORTE + 1,
                                   T_CORTE + CORTE_ADMIN_GRACIA_MS + 1])
def test_pasado_T_CORTE_la_activacion_se_RECHAZA(tmp_path, repo, reloj):
    """El contrato congelado corta el 2026-12-31. Una cohorte activada
    después nace cerrada: el motor la cierra administrativamente en su primer
    ciclo. Se rechaza ANTES de crear nada."""
    with pytest.raises(AC.ActivacionRechazada, match="T_CORTE"):
        activar(tmp_path, repo, reloj_ms=lambda: reloj)
    assert not os.path.lexists(donde(tmp_path))
    assert not os.path.exists(staging(tmp_path))


# ====================== lo que NO se activa: fallo cerrado =================
def test_un_arbol_SUCIO_no_se_activa(tmp_path, repo):
    with open(os.path.join(repo[0], "modules", "bot3", "observador", "x.py"),
              "a") as fh:
        fh.write("sucio = 1\n")
    with pytest.raises(ValueError, match="sin commitear"):
        activar(tmp_path, repo)
    assert not os.path.lexists(donde(tmp_path))
    assert not os.path.exists(staging(tmp_path))


def test_un_snapshot_que_NO_es_el_del_commit_no_se_activa(tmp_path, repo):
    """CF-28: los BYTES tienen que ser los versionados. Se detecta dentro del
    runner, con el staging ya creado, y lo publicado sigue siendo nada."""
    ruta = R.ruta_snapshot(repo[0], "BTCUSDT", "15m")
    filas = json.load(open(ruta))
    filas[-1]["c"] += 1
    json.dump(filas, open(ruta, "w"))
    with pytest.raises(ValueError, match="no corresponden al commit"):
        activar(tmp_path, repo)
    assert not os.path.lexists(donde(tmp_path))


def test_sin_un_snapshot_del_universo_no_se_activa(tmp_path, repo):
    with pytest.raises(AC.ActivacionRechazada, match="snapshot canónico"):
        activar(tmp_path, repo, mercados=(*U.MERCADOS, "XRPUSDT"))
    assert not os.path.exists(staging(tmp_path))


@pytest.mark.parametrize("malo", ["", "a/b", "../x", "con espacio", None,
                                  "x" * 65, ".oculta"])
def test_un_identificador_que_no_sirve_de_nombre_se_rechaza(tmp_path, repo,
                                                            malo):
    with pytest.raises(AC.ActivacionRechazada, match="identificador"):
        activar(tmp_path, repo, malo)
    assert not os.path.exists(os.path.dirname(donde(tmp_path)))


def test_otro_repositorio_que_el_que_corre_se_rechaza(tmp_path, repo):
    otro, _ = U.repo_con_snapshots(tmp_path / "otro", N15)
    with pytest.raises(AC.ActivacionRechazada, match="otro árbol"):
        AC.activar(donde(tmp_path), "c1", repo=otro, mercados=U.MERCADOS,
                   reloj_ms=RELOJ)


def test_una_frontera_que_DIVERGE_no_se_publica(tmp_path, repo):
    """La comparación es real: si la copia no reproduce al vivo, no hay
    `verificacion.json` en `ok` que publicar."""
    def al_paso(nombre):
        if nombre == "captura":
            copia = os.path.join(staging(tmp_path), "state", "scratch",
                                 f"captura_{F_COMUN}")
            libro = next(os.path.join(copia, n) for n in os.listdir(copia)
                         if n.startswith("libro"))
            open(libro, "w").close()        # el clon nace con OTRO libro
    with pytest.raises(AC.ActivacionRechazada, match="DIVERGE"):
        activar(tmp_path, repo, al_paso=al_paso)
    assert not os.path.lexists(donde(tmp_path))


# =============================== gate 45ter ================================
def cerrar(m) -> str:
    """Cierre REAL: pasada la gracia de `T_CORTE`, el motor cierra
    administrativamente y el observador publica el terminal."""
    tarde = T_CORTE + CORTE_ADMIN_GRACIA_MS + 60_000
    codigo, _ = U.correr(m, fetch=U.fetch_fijo(tarde), reloj_ms=lambda: tarde)
    assert codigo == 0
    marcador = os.path.join(m["estado"], C.ARCHIVO_COMPLETADO)
    assert os.path.exists(marcador)
    return marcador


def test_g45ter_una_cohorte_cerrada_se_ARCHIVA_integra(tmp_path, repo):
    r = activar(tmp_path, repo)
    raiz = donde(tmp_path)
    m = U.mundo_activado(tmp_path, raiz, repo[0], r)
    cerrar(m)
    antes = U.bytes_de(raiz)
    hecho = AC.archivar(raiz)
    destino = os.path.join(m["cohortes"], "c1")
    assert hecho == {"cohorte": "c1", "archivada_en": destino,
                     "terminal": [C.ARCHIVO_COMPLETADO]}
    assert not os.path.lexists(raiz)
    assert U.bytes_de(destino) == antes                  # libro, almacenes, marcador
    # reusar el identificador falla cerrado; una identidad NUEVA nace
    with pytest.raises(AC.ActivacionRechazada, match="identidad NUEVA"):
        activar(tmp_path, repo, "c1")
    assert not os.path.lexists(raiz)
    r2 = activar(tmp_path, repo, "c2")
    assert U.bytes_de(destino) == antes                  # la anterior, intacta
    m2 = U.mundo_activado(tmp_path, raiz, repo[0], r2)
    assert m2["acta"]["cohorte"] == "c2"
    assert U.correr(m2)[0] == 0


def test_g45ter_una_cohorte_VIVA_no_se_archiva(tmp_path, repo):
    r = activar(tmp_path, repo)
    raiz = donde(tmp_path)
    antes = U.bytes_de(raiz)
    with pytest.raises(AC.ActivacionRechazada, match="no está cerrada"):
        AC.archivar(raiz)
    m = U.mundo_activado(tmp_path, raiz, repo[0], r)
    cerrar(m)
    # con el supervisor en funciones tampoco
    with SUP.Lock(m["lock_supervisor"]):
        with pytest.raises(AC.ActivacionRechazada, match="supervisor"):
            AC.archivar(raiz)
    # ni con una corrida sin clausurar
    open(SUP.ruta_supervision(m["estado"]), "w").close()
    with pytest.raises(AC.ActivacionRechazada, match="sin clausurar"):
        AC.archivar(raiz)
    assert {k: v for k, v in U.bytes_de(raiz).items()
            if k in antes} == antes                      # nada sellado se movió


def test_g45ter_no_se_pisa_una_cohorte_ya_archivada(tmp_path, repo):
    r = activar(tmp_path, repo)
    raiz = donde(tmp_path)
    m = U.mundo_activado(tmp_path, raiz, repo[0], r)
    cerrar(m)
    os.makedirs(os.path.join(m["cohortes"], "c1"))       # ya hay una `c1`
    antes = U.bytes_de(raiz)
    with pytest.raises(AC.ActivacionRechazada, match="no se pisa"):
        AC.archivar(raiz)
    assert U.bytes_de(raiz) == antes
