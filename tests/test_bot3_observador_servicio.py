"""Observador Bot3.v13 — gates del DAEMON (§20.2–§20.6, bloque 4).

Corren el `servicio.correr` real sobre un estado activado real: motor, libro,
almacenes, sidecars y repositorio Git son los de verdad. Lo único sustituido
es la red.

Gates de §20.8 que se ejercen acá: 45bis, 46, 47, 47ter, 47bis (lado daemon),
48 (fronteras cooperativas), 49, 50 y 51. Los que necesitan un árbol de
procesos real —señales, wrapper, huérfanos— están en
`test_bot3_observador_wrapper.py`.
"""
import errno
import json
import os
import shutil

import pytest

import bot3_servicio_util as U
from modules.bot3.observador import acta as A
from modules.bot3.observador import binance as B
from modules.bot3.observador import contrato as C
from modules.bot3.observador import daemon as D
from modules.bot3.observador import diagnostico as G
from modules.bot3.observador import estado as E
from modules.bot3.observador import servicio as SV
from modules.bot3.observador import transporte as TR
from modules.bot3.observador.apagado import Apagado
from modules.bot3.v9 import marco
from modules.bot3.v9 import runner as R
from modules.bot3.v9.ledger import Ledger


def eventos_de(mundo) -> list:
    return Ledger(mundo["libro"], commit=mundo["head"]).eventos


def firma_de(mundo) -> str:
    return Ledger(mundo["libro"], commit=mundo["head"]).firma()


def historia_de(mundo) -> list:
    """El libro sin su telemetría: `commit` es metadato de build —cada mundo
    de prueba tiene su propio repositorio— y `processed_at` es el reloj local
    (CF-34). Lo demás es el CONTENIDO, y es lo que tiene que coincidir."""
    return [{k: v for k, v in e.items() if k not in ("commit", "processed_at")}
            for e in eventos_de(mundo)]


def diagnostico_de(mundo):
    return G.leer_diagnostico(mundo["estado"])


def archivados(mundo) -> list:
    carpeta = os.path.join(mundo["estado"], G.CARPETA_DIAGNOSTICOS)
    return sorted(os.listdir(carpeta)) if os.path.isdir(carpeta) else []


class ApagadoTras(Apagado):
    """Pide el apagado al llegar al N-ésimo punto de cancelación."""

    def __init__(self, n):
        super().__init__()
        self.faltan = n
        self.puntos = 0

    def punto(self):
        self.puntos += 1
        self.faltan -= 1
        if self.faltan <= 0:
            self.pedir()
        super().punto()


# =============================== gate 46 ===================================
def test_g46_sin_lock_no_se_carga_NADA(tmp_path, monkeypatch):
    """El lock va PRIMERO. Con otra instancia sana sale `0` —no `2`—, y antes
    de eso no se leyó ni el acta."""
    m = U.activar(tmp_path)
    monkeypatch.setattr(A, "cargar", lambda *a, **k: pytest.fail(
        "se leyó el acta sin tener el lock"))
    antes = U.bytes_de(m["raiz"])
    with E.Singleton(m["singleton"]):
        codigo, vistos = U.correr(m, fetch=U.fetch_prohibido)
    assert codigo == 0 and vistos == []
    despues = U.bytes_de(m["raiz"])
    despues.pop(os.path.join("state", C.ARCHIVO_LOCK))
    antes.pop(os.path.join("state", C.ARCHIVO_LOCK), None)
    assert despues == antes


def test_g46_un_error_al_tomar_el_lock_NO_es_otra_instancia(tmp_path,
                                                            monkeypatch):
    """Solo `EAGAIN` significa «lo tiene otro». Un `EIO` leído así salía `0`
    con el disco roto."""
    m = U.activar(tmp_path)

    def flock_roto(fd, op):
        raise OSError(errno.EIO, "disco roto")
    monkeypatch.setattr(E.fcntl, "flock", flock_roto)
    codigo, _ = U.correr(m, fetch=U.fetch_prohibido)
    assert codigo == 1


@pytest.mark.parametrize("falta", ["acta", "verificacion", "manifiesto",
                                   "almacen", "libro"])
def test_g46_sin_estado_se_falla_cerrado_y_no_se_fabrica(tmp_path, falta):
    """§20.7: el servicio no crea su acta, su `verificacion.json`, su
    manifiesto, un almacén ni un libro. Falla cerrado y no pide nada."""
    m = U.activar(tmp_path)
    ruta = {"acta": m["acta_ruta"],
            "verificacion": os.path.join(m["estado"], C.ARCHIVO_VERIFICACION),
            "manifiesto": os.path.join(m["estado"], R.MANIFIESTO),
            "almacen": R.ruta_estado(m["estado"], "ETHUSDT", "4h"),
            "libro": m["libro"]}[falta]
    os.unlink(ruta)
    almacenes = U.almacenes_de(m)
    codigo, vistos = U.correr(m, fetch=U.fetch_prohibido)
    assert codigo == 1 and vistos == []
    assert not os.path.exists(ruta), "el servicio fabricó lo que faltaba"
    assert U.almacenes_de(m) == almacenes
    if falta == "acta":
        # sin acta no hay identidad con que firmar un diagnóstico
        assert not os.path.exists(os.path.join(m["estado"],
                                               C.ARCHIVO_FALLO_CERRADO))
    else:
        d = diagnostico_de(m)
        assert d["motivo"] == G.MOTIVO_EXCEPCION and d["codigo"] == 1
        assert d["traceback"]


def test_g46_reanudar_corre_ANTES_del_primer_ciclo(tmp_path):
    """Con un `terminal.request` pendiente, el arranque dispara la fase B y
    sale `0` sin abrir ningún ciclo: no se pidió nada y ningún almacén se
    movió."""
    m = U.activar(tmp_path)
    assert U.correr(m)[0] == 0                         # procesa la historia
    # CAÍDA entre fase A y fase B: la causa quedó anotada y no se publicó
    vivo = {}
    U.correr(m, al_arrancar=vivo.update)
    D.registrar_causa(D.BarreraCiclo(), m["estado"], "muestra",
                      m["identidad"], {"cierres": 50}, m["ahora"],
                      vivo["m15"], vivo["h4"], vivo["libro"])
    almacenes, n = U.almacenes_de(m), len(eventos_de(m))
    codigo, vistos = U.correr(m, fetch=U.fetch_prohibido)
    assert codigo == 0 and vistos == []
    assert os.path.exists(os.path.join(m["estado"], C.ARCHIVO_COMPLETADO))
    assert not os.path.exists(os.path.join(m["estado"],
                                           C.ARCHIVO_SOLICITUD_TERMINAL))
    assert U.almacenes_de(m) == almacenes
    assert len(eventos_de(m)) == n

    # y con el terminal YA publicado: sale `0` sin abrir ninguno, otra vez
    codigo, vistos = U.correr(m, fetch=U.fetch_prohibido)
    assert codigo == 0 and vistos == []
    assert U.almacenes_de(m) == almacenes


# ============================== gate 45bis =================================
def test_g45bis_el_reinicio_RECONSTRUYE_y_no_escribe_nada(tmp_path):
    """El motor no persiste nada: tras un reinicio, el replay tiene que dejar
    el mismo watermark y el mismo digest de estado, sin un solo evento nuevo
    en el libro y sin pedirle nada a la red."""
    m = U.activar(tmp_path)
    primero = {}
    assert U.correr(m, al_arrancar=primero.update)[0] == 0
    digest = E.observer_state_digest(primero["motor"], primero["m15"],
                                     primero["h4"], None)
    watermark = D.watermark_lotes(primero["motor"])
    assert watermark == m["ahora"]
    firma, n = firma_de(m), len(eventos_de(m))
    crudo = open(m["libro"], "rb").read()

    segundo = {}

    def al_arrancar(vivo):
        segundo.update(vivo)
        segundo["eventos"] = len(vivo["libro"].eventos)
        segundo["digest"] = E.observer_state_digest(
            vivo["motor"], vivo["m15"], vivo["h4"], None)
        segundo["watermark"] = D.watermark_lotes(vivo["motor"])
    ap = Apagado()
    codigo = SV.correr(m["raiz"], repo=m["repo"], fetch=U.fetch_prohibido,
                       apagado=ap, instalar_senales=False,
                       reloj_ms=U.reloj_de(m),
                       al_arrancar=lambda v: (al_arrancar(v), ap.pedir()))
    assert codigo == 0
    assert segundo["watermark"] == watermark
    assert segundo["digest"] == digest
    assert segundo["eventos"] == n
    assert open(m["libro"], "rb").read() == crudo      # ni un byte
    assert firma_de(m) == firma


def test_g45bis_el_replay_NO_pasa_de_lo_que_el_libro_acredita(tmp_path):
    """Lo sellado y no procesado es del CICLO —que aplica la precondición H4,
    el lag y la zona de corte—, no del replay. Un arranque con velas selladas
    de más reconstruye exactamente hasta donde se había llegado."""
    m = U.activar(tmp_path)
    # apagado ENTRE lotes del primer ciclo: quedan lotes sellados sin procesar
    ap = ApagadoTras(60)
    assert U.correr(m, apagado=ap)[0] == 0
    hechos = D.lotes_del_libro(Ledger(m["libro"], commit=m["head"]))
    assert hechos is not None and hechos < m["ahora"], (
        "el apagado tenía que caer a mitad del backlog")
    n = len(eventos_de(m))

    visto = {}

    def al_arrancar(vivo):
        visto["watermark"] = D.watermark_lotes(vivo["motor"])
        visto["eventos"] = len(vivo["libro"].eventos)
    codigo, vistos = U.correr(m, al_arrancar=al_arrancar)
    assert codigo == 0
    assert visto["watermark"] == hechos                # ni un lote de más
    assert visto["eventos"] == n                       # ni un evento nuevo
    # y el ciclo siguiente COMPLETA el resto
    assert vistos[0]["ultimo_T"] == m["ahora"]

    # el libro final es el de una corrida CONTINUA sobre el mismo mundo
    otro = tmp_path / "continuo"
    otro.mkdir()
    c = U.activar(otro)
    assert U.correr(c)[0] == 0
    assert historia_de(m) == historia_de(c)


def test_g45bis_un_prefijo_alterado_falla_por_PAYLOAD_DISTINTO(tmp_path):
    """El replay es además una verificación: si el prefijo sellado dejara de
    reproducir los mismos eventos, el libro rechaza el append. Acá el
    adversario reescribe almacenes Y manifiesto de forma coherente, así que la
    cadena y el prefijo de nacimiento pasan: lo detecta el libro."""
    m = U.activar(tmp_path)
    assert U.correr(m)[0] == 0
    registro = U.sembrar_almacenes(m["estado"], m["n15"], m["mercados"],
                                   precio=250.0)       # otra historia
    R.escribir_manifiesto(m["estado"], registro, U.cohorte_de(m["acta"]))
    crudo = open(m["libro"], "rb").read()
    codigo, vistos = U.correr(m, fetch=U.fetch_prohibido)
    assert codigo == 1 and vistos == []
    d = diagnostico_de(m)
    assert d["codigo"] == 1 and "payload distinto" in d["excepcion"]
    assert open(m["libro"], "rb").read() == crudo


def test_g45bis_un_libro_que_acredita_lotes_que_ya_no_finalizan(tmp_path):
    """El libro dice que se llegó hasta `T` y los almacenes ya no alcanzan:
    la historia dejó de reproducirse. Fallo cerrado."""
    m = U.activar(tmp_path)
    assert U.correr(m)[0] == 0
    registro = U.sembrar_almacenes(m["estado"], m["n15"] - 40, m["mercados"])
    R.escribir_manifiesto(m["estado"], registro, U.cohorte_de(m["acta"]))
    codigo, _ = U.correr(m, fetch=U.fetch_prohibido)
    assert codigo == 1
    assert "no reproduce la historia" in diagnostico_de(m)["excepcion"] \
        or "dejó de reproducirse" in diagnostico_de(m)["excepcion"]


def test_g46_el_manifiesto_tiene_que_ser_de_ESTA_cohorte(tmp_path):
    m = U.activar(tmp_path)
    ruta = os.path.join(m["estado"], R.MANIFIESTO)
    crudo = json.load(open(ruta, encoding="utf-8"))
    for mutar in (lambda c: c["cohorte"].update(bootstrap_hasta=999),
                  lambda c: c["cohorte"].update(universo=["BTCUSDT"]),
                  lambda c: c["cohorte"].update(parametros_sha="0" * 64),
                  lambda c: c.pop("cohorte"),
                  lambda c: c["almacenes"].pop("ETHUSDT_4h"),
                  lambda c: c["almacenes"].update(XRPUSDT_15m={}),
                  lambda c: c["almacenes"]["BTCUSDT_15m"].update(
                      snapshot_head="0" * 64),
                  lambda c: c["almacenes"]["BTCUSDT_15m"].update(
                      snapshot_record_count=True)):
        mutado = json.loads(json.dumps(crudo))
        mutar(mutado)
        json.dump(mutado, open(ruta, "w", encoding="utf-8"))
        fallo = os.path.join(m["estado"], C.ARCHIVO_FALLO_CERRADO)
        if os.path.exists(fallo):
            os.unlink(fallo)
        assert U.correr(m, fetch=U.fetch_prohibido)[0] == 1


def test_g46_dos_almacenes_INTERCAMBIADOS_no_cargan(tmp_path):
    """La cadena de cada archivo es válida; lo que no coincide es de QUIÉN es.
    Eso lo dice el prefijo de nacimiento."""
    m = U.activar(tmp_path)
    a = R.ruta_estado(m["estado"], "BTCUSDT", "4h")
    b = R.ruta_estado(m["estado"], "ETHUSDT", "4h")
    # mismas velas en los dos mercados → se siembra ETH con otro precio
    registro = U.sembrar_almacenes(m["estado"], m["n15"], ("ETHUSDT",),
                                   precio=300.0)
    todo = R.leer_manifiesto(m["estado"])
    todo.update(registro)
    R.escribir_manifiesto(m["estado"], todo, U.cohorte_de(m["acta"]))
    os.rename(a, a + ".x"), os.rename(b, a), os.rename(a + ".x", b)
    assert U.correr(m, fetch=U.fetch_prohibido)[0] == 1


# ================================ gate 51 ==================================
@pytest.mark.parametrize("caso", ["sucio", "otro_head", "otra_cohorte",
                                  "sin_git"])
def test_g51_arbol_commit_y_acta_fallan_ANTES_de_tomar_datos(tmp_path, caso,
                                                             monkeypatch):
    m = U.activar(tmp_path)
    if caso == "sucio":
        with open(os.path.join(m["repo"], "modules", "bot3", "observador",
                               "x.py"), "a") as fh:
            fh.write("sin_commitear = True\n")
    elif caso == "otro_head":
        assert U.commit_nuevo(m["repo"]) != m["head"]
    elif caso == "otra_cohorte":
        otra = A.construir("otra", m["head"], 1, ("BTCUSDT",), 1)
        A.publicar(m["acta_ruta"], otra)
    else:
        shutil.rmtree(os.path.join(m["repo"], ".git"))
    monkeypatch.setattr(SV, "cargar_almacenes", (
        (lambda *a, **k: pytest.fail("se cargó estado con el código sin "
                                     "autenticar"))
        if caso != "otra_cohorte" else SV.cargar_almacenes))
    almacenes = U.almacenes_de(m)
    libro = open(m["libro"], "rb").read()
    codigo, vistos = U.correr(m, fetch=U.fetch_prohibido)
    assert codigo == 1 and vistos == []
    assert U.almacenes_de(m) == almacenes
    assert open(m["libro"], "rb").read() == libro


def test_g51_el_alcance_del_arbol_limpio_cubre_el_OBSERVADOR():
    """El guardia del runner solo mira `modules/bot3/v9`. El código que corre
    acá es además el observador: un cambio sin commitear ahí también produce
    un libro que el commit no describe."""
    assert SV.ALCANCE_CODIGO == "modules/bot3"


# ============================ gates 47 y 47ter =============================
class _Desconocida(Exception):
    pass


FAMILIAS = [
    (OSError(errno.EBUSY, "ocupado"), 2),
    (OSError(errno.EAGAIN, "reintentar"), 2),
    (OSError(errno.ETIMEDOUT, "tiempo"), 2),
    (OSError(errno.ENOSPC, "disco lleno"), 1),
    (OSError(errno.EIO, "error de E/S"), 1),
    (TimeoutError("sin errno"), 1),
    (marco.MarcoCorrupto("trama rota"), 1),
    (E.VerificacionInvalida("sidecar"), 1),
    (E.RequestInvalido("request"), 1),
    (B.PaginaInvalida("página"), 1),
    (TR.TransporteCerrado("http_4xx"), 1),
    (ValueError("árbol sucio"), 1),
    (_Desconocida("nadie la previó"), 1),
    (KeyboardInterrupt(), 1),
    (SystemExit(0), 1),
]


@pytest.mark.parametrize("exc,codigo", FAMILIAS,
                         ids=[type(e).__name__ + str(getattr(e, "errno", ""))
                              for e, _ in FAMILIAS])
def test_g47_cada_familia_sale_con_SU_codigo(tmp_path, monkeypatch, exc,
                                             codigo):
    """El registro de `2` es cerrado y corto; `1` es el default, incluida una
    excepción que nadie previó y un `SystemExit(0)` que quisiera pasar por
    salida limpia."""
    m = U.activar(tmp_path)

    def romper(*a, **k):
        raise exc
    monkeypatch.setattr(SV, "cargar_almacenes", romper)
    assert U.correr(m, fetch=U.fetch_prohibido)[0] == codigo
    d = diagnostico_de(m)
    assert d["codigo"] == codigo and d["motivo"] == G.MOTIVO_EXCEPCION
    assert d["transitorios"] == (1 if codigo == 2 else 0)
    assert type(exc).__name__ in d["excepcion"]


def test_g47_el_lock_ocupado_sale_0_y_no_deja_diagnostico(tmp_path):
    m = U.activar(tmp_path)
    with E.Singleton(m["singleton"]):
        assert U.correr(m, fetch=U.fetch_prohibido)[0] == 0
    assert diagnostico_de(m) is None


def test_g47_un_fallo_cerrado_del_transporte_NO_se_lee_como_sin_reloj(
        tmp_path):
    """`eligibility_time` atrapa cualquier excepción como «sin reloj». Un
    `http_4xx` ahí —estamos bloqueados, o el contrato del exchange cambió— se
    habría convertido en un ciclo que no ingiere y reintenta para siempre."""
    m = U.activar(tmp_path)

    def fetch(url, params):
        raise TR.TransporteCerrado("http_4xx: no se reintenta")
    codigo, vistos = U.correr(m, fetch=fetch)
    assert codigo == 1 and vistos == []
    assert "http_4xx" in diagnostico_de(m)["excepcion"]

    # mientras que una falla de RED sí es «sin reloj», y no es un error
    m2 = U.activar(tmp_path / "otro")

    def sin_red(url, params):
        raise TR.FalloDeRed(TR.ERR_DNS, "no resuelve")
    codigo, vistos = U.correr(m2, fetch=sin_red)
    assert codigo == 0 and "sin reloj" in vistos[0]["motivo"]
    assert diagnostico_de(m2) is None


def test_g47_la_red_agotada_a_mitad_de_la_ingesta_NO_es_fallo_cerrado(
        tmp_path):
    """§20.4: agotados los intentos, la paginación falla y el ciclo queda sin
    ingerir. No actualiza el silencio —medio universo observado es evidencia
    sesgada—, no procesa lotes, y el ciclo siguiente lo rehace."""
    m = U.activar(tmp_path)
    falla = {"activa": True}

    def fetch(url, params):
        if url == C.ENDPOINT_TIME:
            return {"serverTime": m["ahora"]}
        if falla["activa"] and params["symbol"] == "ETHUSDT":
            raise TR.FalloDeRed(TR.ERR_CONEXION, "caída")
        return []

    ap = Apagado()
    vistos = []

    def al_ciclo(parte):
        vistos.append(parte)
        falla["activa"] = False
        if len(vistos) == 2:
            ap.pedir()
    codigo = SV.correr(m["raiz"], repo=m["repo"], fetch=fetch, apagado=ap,
                       al_ciclo=al_ciclo, instalar_senales=False,
                       monotonic=U.RelojSalton(), reloj_ms=U.reloj_de(m))
    assert codigo == 0
    assert vistos[0]["ingirio"] is False and vistos[0]["ingesta_parcial"]
    assert "red:" in vistos[0]["motivo"] and not vistos[0].get("procesados")
    assert vistos[1]["ingirio"] is True and len(vistos[1]["procesados"]) == 210
    assert diagnostico_de(m) is None


def test_g47ter_la_serie_transitoria_es_ALCANZABLE_y_escala(tmp_path,
                                                            monkeypatch):
    """`MAX_TRANSITORIOS` fallos `EBUSY` seguidos llegan al quinto: un
    diagnóstico con `codigo: 2` NO bloquea, el contador avanza uno por intento,
    y el quinto publica `transitorios_agotados` con `codigo: 1`. Ahí bloquea."""
    m = U.activar(tmp_path)
    real = SV.cargar_almacenes

    def ocupado(*a, **k):
        raise OSError(errno.EBUSY, "ocupado")
    monkeypatch.setattr(SV, "cargar_almacenes", ocupado)
    codigos, series = [], []
    for _ in range(C.MAX_TRANSITORIOS):
        codigos.append(U.correr(m, fetch=U.fetch_prohibido)[0])
        series.append(diagnostico_de(m)["transitorios"])
    assert codigos == [2] * (C.MAX_TRANSITORIOS - 1) + [1]
    assert series == list(range(1, C.MAX_TRANSITORIOS + 1))
    final = diagnostico_de(m)
    assert final["motivo"] == G.MOTIVO_TRANSITORIOS and final["codigo"] == 1

    # desde acá BLOQUEA: no se carga estado ni aunque el disco ya responda
    monkeypatch.setattr(SV, "cargar_almacenes", lambda *a, **k: pytest.fail(
        "un arranque bloqueado cargó estado"))
    assert U.correr(m, fetch=U.fetch_prohibido)[0] == 1
    assert diagnostico_de(m) == final                  # no se sobrescribe
    monkeypatch.setattr(SV, "cargar_almacenes", real)
    assert U.correr(m, fetch=U.fetch_prohibido)[0] == 1


def test_g47ter_un_arranque_COMPLETO_archiva_y_reinicia_la_serie(tmp_path,
                                                                 monkeypatch):
    """Dos `EBUSY`, un arranque completo, y otro `EBUSY`: el contador vuelve a
    1 —no a 3—, y la primera serie queda en `diagnosticos/`. Dos series dejan
    DOS archivos, ninguno pisado (47quinquies)."""
    m = U.activar(tmp_path)
    real = SV.cargar_almacenes

    def ocupado(*a, **k):
        raise OSError(errno.EBUSY, "ocupado")
    relojes = iter(range(m["ahora"], m["ahora"] + 9000, 7))
    kw = {"reloj_ms": lambda: next(relojes)}

    monkeypatch.setattr(SV, "cargar_almacenes", ocupado)
    assert U.correr(m, fetch=U.fetch_prohibido, **kw)[0] == 2
    assert U.correr(m, fetch=U.fetch_prohibido, **kw)[0] == 2
    assert diagnostico_de(m)["transitorios"] == 2
    monkeypatch.setattr(SV, "cargar_almacenes", real)
    assert U.correr(m, **kw)[0] == 0                   # arranque COMPLETO
    assert diagnostico_de(m) is None
    assert len(archivados(m)) == 1

    monkeypatch.setattr(SV, "cargar_almacenes", ocupado)
    assert U.correr(m, fetch=U.fetch_prohibido, **kw)[0] == 2
    assert diagnostico_de(m)["transitorios"] == 1      # serie NUEVA
    monkeypatch.setattr(SV, "cargar_almacenes", real)
    assert U.correr(m, **kw)[0] == 0
    assert len(archivados(m)) == 2
    cuerpos = [json.load(open(os.path.join(
        m["estado"], G.CARPETA_DIAGNOSTICOS, n))) for n in archivados(m)]
    assert sorted(c["transitorios"] for c in cuerpos) == [1, 2]


def test_g47ter_la_cota_que_dejo_el_wrapper_la_escala_el_arranque(tmp_path):
    """Un `codigo: 2` con el contador YA en la cota —lo escribe el wrapper
    cuando el daemon murió sin diagnóstico— se reescribe como
    `transitorios_agotados` / `codigo: 1` y sale `1`."""
    m = U.activar(tmp_path)
    G.publicar_diagnostico(m["estado"], G.diagnostico(
        m["identidad"], G.MOTIVO_SIN_DIAGNOSTICO, 2, 10,
        transitorios=C.MAX_TRANSITORIOS, estado_crudo=2))
    assert U.correr(m, fetch=U.fetch_prohibido)[0] == 1
    d = diagnostico_de(m)
    assert d["motivo"] == G.MOTIVO_TRANSITORIOS and d["codigo"] == 1
    assert d["transitorios"] == C.MAX_TRANSITORIOS


def test_g47ter_un_fallo_cerrado_en_plena_serie_ARCHIVA_la_serie(tmp_path,
                                                                 monkeypatch):
    m = U.activar(tmp_path)

    def romper(exc):
        def f(*a, **k):
            raise exc
        return f
    monkeypatch.setattr(SV, "cargar_almacenes",
                        romper(OSError(errno.EBUSY, "ocupado")))
    assert U.correr(m, fetch=U.fetch_prohibido)[0] == 2
    monkeypatch.setattr(SV, "cargar_almacenes",
                        romper(OSError(errno.EIO, "medio roto")))
    assert U.correr(m, fetch=U.fetch_prohibido)[0] == 1
    d = diagnostico_de(m)
    assert d["codigo"] == 1 and d["transitorios"] == 0
    assert len(archivados(m)) == 1                     # la serie no se perdió


# ============================== gate 47bis =================================
def test_g47bis_un_diagnostico_previo_gobierna_el_arranque(tmp_path,
                                                           monkeypatch):
    """`codigo: 1` bloquea sin cargar estado y NO se sobrescribe; uno de otra
    cohorte y uno corrupto fallan cerrado, y tampoco se tocan."""
    m = U.activar(tmp_path)
    monkeypatch.setattr(SV, "cargar_almacenes", lambda *a, **k: pytest.fail(
        "se cargó estado con el arranque bloqueado"))
    ruta = os.path.join(m["estado"], C.ARCHIVO_FALLO_CERRADO)

    bloqueo = G.diagnostico(m["identidad"], G.MOTIVO_SENAL, 1, 10, senal=9,
                            estado_crudo=-9)
    G.publicar_diagnostico(m["estado"], bloqueo)
    crudo = open(ruta, "rb").read()
    assert U.correr(m, fetch=U.fetch_prohibido)[0] == 1
    assert open(ruta, "rb").read() == crudo

    ajeno = G.diagnostico(dict(m["identidad"], cohorte="otra"),
                          G.MOTIVO_EXCEPCION, 2, 10, transitorios=1,
                          excepcion="EBUSY")
    G.publicar_diagnostico(m["estado"], ajeno)
    crudo = open(ruta, "rb").read()
    assert U.correr(m, fetch=U.fetch_prohibido)[0] == 1
    assert open(ruta, "rb").read() == crudo            # ni se ignora ni se pisa

    for basura in (b"{no es json", b"{}", b"\xff\xfe\x00"):
        open(ruta, "wb").write(basura)
        assert U.correr(m, fetch=U.fetch_prohibido)[0] == 1
        assert open(ruta, "rb").read() == basura


def test_g47quinquies_el_arranque_completa_un_archivado_a_medias(tmp_path):
    """Caída ENTRE `link` y `unlink`: las dos rutas sobre el mismo inodo. El
    arranque siguiente completa el retiro —y entonces ese diagnóstico ya NO
    gobierna—; con inodos distintos es una colisión y falla cerrado."""
    m = U.activar(tmp_path)
    d = G.diagnostico(m["identidad"], G.MOTIVO_SENAL, 1, 10, senal=9)
    ruta = G.publicar_diagnostico(m["estado"], d)
    destino = G.ruta_archivo_de(m["estado"], d)
    os.makedirs(os.path.dirname(destino))
    os.link(ruta, destino)                             # …y acá se cayó
    assert U.correr(m)[0] == 0                         # ya no bloquea
    assert not os.path.exists(ruta) and os.path.exists(destino)

    # colisión: mismo nombre de destino, OTRO archivo
    otro = tmp_path / "colision"
    otro.mkdir()
    m2 = U.activar(otro)
    d2 = G.diagnostico(m2["identidad"], G.MOTIVO_SENAL, 1, 10, senal=9)
    ruta2 = G.publicar_diagnostico(m2["estado"], d2)
    destino2 = G.ruta_archivo_de(m2["estado"], d2)
    os.makedirs(os.path.dirname(destino2))
    shutil.copy(ruta2, destino2)                       # otro inodo
    assert U.correr(m2, fetch=U.fetch_prohibido)[0] == 1
    assert os.path.exists(ruta2), "la colisión no puede consumir el origen"


# ================================ gate 49 ==================================
def test_g49_un_ciclo_atrasado_NO_acumula_deuda(tmp_path):
    """`proximo = t0 + CADENCIA; espera = max(0, proximo − monotonic())`. Un
    ciclo que tardó casi siete minutos no encadena siete pulls: el siguiente
    arranca UNA vez, apenas termina."""
    m = U.activar(tmp_path)
    duraciones = iter([10.0, 400.0, 10.0, 59.5])
    t = {"ahora": 1000.0}
    pulls = []

    def fetch(url, params):
        if url == C.ENDPOINT_TIME:
            pulls.append(t["ahora"])
            t["ahora"] += next(duraciones)             # lo que tarda el ciclo
            return {"serverTime": m["ahora"]}
        return []

    class Registra(Apagado):
        def __init__(self):
            super().__init__()
            self.esperas = []

        def dormir(self, segundos):
            self.esperas.append(round(segundos, 3))
            t["ahora"] += segundos
            if len(self.esperas) == 4:
                self.pedir()
            super().dormir(0)
    ap = Registra()
    codigo = SV.correr(m["raiz"], repo=m["repo"], fetch=fetch, apagado=ap,
                       al_ciclo=lambda p: None, instalar_senales=False,
                       monotonic=lambda: t["ahora"], reloj_ms=U.reloj_de(m))
    assert codigo == 0
    assert ap.esperas == [50.0, 0.0, 50.0, 0.5]
    assert len(pulls) == 4                             # uno por ciclo, no más
    assert pulls[2] - pulls[1] == 400.0                # arranca al terminar


def test_g49_la_cadencia_no_mira_el_reloj_de_pared(tmp_path):
    """Un salto del reloj de pared —NTP, cambio de hora— no puede detener ni
    disparar pulls: la espera sale solo del monótono."""
    m = U.activar(tmp_path)

    class Registra(Apagado):
        esperas = []

        def dormir(self, segundos):
            self.esperas.append(segundos)
            self.pedir()
            super().dormir(0)
    dia = 86_400_000                    # saltos de DÍAS, adelante y atrás
    saltos = iter([m["ahora"] + k * dia for k in (9, -700, 3, -1, 8, 0, -30, 5,
                                                  -2, 7)] * 50)
    ap = Registra()
    codigo = SV.correr(m["raiz"], repo=m["repo"],
                       fetch=U.fetch_fijo(m["ahora"]), apagado=ap,
                       al_ciclo=lambda p: None, instalar_senales=False,
                       monotonic=lambda: 500.0,
                       reloj_ms=lambda: next(saltos))
    assert codigo == 0
    assert ap.esperas == [C.CADENCIA_MS / 1000.0]


def test_g49_el_fetch_del_servicio_agota_el_backoff_ADENTRO(tmp_path):
    """El backoff vive en el `fetch`: cinco intentos, cuatro esperas con la
    fórmula congelada, `Retry-After` acotado, y un fallo cerrado no reintenta
    ni una vez."""
    class Canal:
        def __init__(self, respuestas):
            self.respuestas = list(respuestas)
            self.pedidos = 0

        def pedir(self, url, params):
            self.pedidos += 1
            r = self.respuestas.pop(0)
            if isinstance(r, BaseException):
                raise r
            return {"body": r}

    class Registra(Apagado):
        def __init__(self):
            super().__init__()
            self.esperas = []

        def dormir(self, segundos):
            self.esperas.append(segundos)
    techo = lambda a, b: b                             # jitter en su techo

    ap = Registra()
    canal = Canal([TR.FalloDeRed(TR.ERR_DNS)] * 5)
    with pytest.raises(TR.FalloDeRed):
        SV.fetch_por_canal(canal, ap, techo)("u", None)
    assert canal.pedidos == C.BACKOFF_INTENTOS
    assert ap.esperas == [1.0, 2.0, 4.0, 8.0]          # no se duerme tras el 5º

    ap = Registra()
    canal = Canal([TR.FalloDeRed(TR.ERR_429, "", 7),
                   TR.FalloDeRed(TR.ERR_5XX, "", 9999), {"ok": 1}])
    assert SV.fetch_por_canal(canal, ap, techo)("u", None) == {"ok": 1}
    assert ap.esperas == [7.0, C.BACKOFF_MAX_MS / 1000.0]

    ap = Registra()
    canal = Canal([TR.TransporteCerrado("http_4xx"), {"ok": 1}])
    with pytest.raises(TR.TransporteCerrado):
        SV.fetch_por_canal(canal, ap, techo)("u", None)
    assert canal.pedidos == 1 and ap.esperas == []


# ================================ gate 50 ==================================
def _sidecar(tmp_path, nombre="v.json"):
    return E.Verificacion(str(tmp_path / nombre))


def test_g50_la_cadencia_usa_el_campo_de_CADA_estado(tmp_path):
    d = str(tmp_path)
    pedido = os.path.join(d, C.ARCHIVO_PEDIDO_VERIFICACION)
    seis = C.CADENCIA_VERIFICACION_MS

    v = _sidecar(tmp_path)
    v.conforme(1000, U.DIG, U.FIR)
    assert SV.programar_verificacion(d, v, 1000 + seis - 1) is False
    assert not os.path.exists(pedido)
    assert SV.programar_verificacion(d, v, 1000 + seis) is True
    assert os.path.exists(pedido) and os.path.getsize(pedido) == 0
    os.unlink(pedido)

    # `deferred`: manda `ultima_deferencia`, no el `ok` viejo
    v.diferir(5000, {"BTCUSDT_15m": 2})
    assert SV.referencia_de_verificacion(v) == 5000
    assert SV.programar_verificacion(d, v, 1000 + seis) is False
    assert SV.programar_verificacion(d, v, 5000 + seis) is True
    os.unlink(pedido)

    # `pending` y `divergent`: NUNCA se escribe uno nuevo
    v.pendiente(6000, U.DIG, U.FIR, str(tmp_path / "copia"))
    assert SV.referencia_de_verificacion(v) is None
    assert SV.programar_verificacion(d, v, 10 ** 15) is False
    v.divergente(7000, {"digest": U.DIG, "firma": U.FIR},
                 {"digest": "c" * 64, "firma": "d" * 64})
    assert SV.programar_verificacion(d, v, 10 ** 15) is False
    assert not os.path.exists(pedido)


def test_g50_una_solicitud_manual_NO_se_pisa(tmp_path):
    """`O_CREAT | O_EXCL`: mismo inodo, mismo `mtime` y mismo contenido."""
    d = str(tmp_path)
    pedido = os.path.join(d, C.ARCHIVO_PEDIDO_VERIFICACION)
    open(pedido, "w").write("auditoría a mano\n")
    os.utime(pedido, (1_600_000_000, 1_600_000_000))
    antes = os.stat(pedido)
    v = _sidecar(tmp_path)
    v.conforme(1, U.DIG, U.FIR)
    assert SV.programar_verificacion(d, v, 10 ** 15) is False
    despues = os.stat(pedido)
    assert (despues.st_ino, despues.st_mtime_ns) == (antes.st_ino,
                                                     antes.st_mtime_ns)
    assert open(pedido).read() == "auditoría a mano\n"


def test_g50_el_proceso_pide_y_el_ciclo_atiende_con_comparacion_REAL(tmp_path):
    """De punta a punta: con la última verificación a más de 6 h, el proceso
    deja el pedido al iniciar el ciclo, el ciclo captura, y la comparación
    fría corre fuera de la barrera y vuelve a `ok` — en reloj de
    ELEGIBILIDAD, no local."""
    m = U.activar(tmp_path, verificado_en=1)
    local = m["ahora"] + 4242                          # reloj LOCAL, distinto
    codigo, vistos = U.correr(m, reloj_ms=lambda: local)
    assert codigo == 0
    assert vistos[0]["captura"] and vistos[0]["comparacion"]["igual"] is True
    v = E.Verificacion.cargar(os.path.join(m["estado"],
                                           C.ARCHIVO_VERIFICACION))
    assert v.estado == C.VERIF_OK
    assert v.ultima_ok["instante"] == m["ahora"] != local
    assert v.ultima_ok["digest"] != U.DIG              # comparación de verdad
    assert not os.path.exists(os.path.join(m["estado"],
                                           C.ARCHIVO_PEDIDO_VERIFICACION))
    # y el ciclo siguiente NO pide otra: la cadencia se mide contra el sidecar
    codigo, vistos = U.correr(m)
    assert vistos[0]["captura"] is None


def test_g50_la_cadencia_sobrevive_a_los_reinicios(tmp_path):
    """Si el reloj de las 6 h viviera en memoria, una cohorte que se reinicia
    seguido no se verificaría nunca. Sale del sidecar."""
    m = U.activar(tmp_path, verificado_en=1)
    assert U.correr(m)[1][0]["captura"]                # verifica y deja `ok`
    for _ in range(3):                                 # tres reinicios
        assert U.correr(m)[1][0]["captura"] is None
    # y pasado el plazo —en reloj de elegibilidad— vuelve a pedir
    pedido = os.path.join(m["estado"], C.ARCHIVO_PEDIDO_VERIFICACION)
    antes = m["ahora"] + C.CADENCIA_VERIFICACION_MS - 1
    U.correr(m, fetch=U.fetch_fijo(antes))
    assert not os.path.exists(pedido)                  # un milisegundo antes
    U.correr(m, fetch=U.fetch_fijo(antes + 1))
    # con el reloj tan adelante los streams están stale y el ciclo no procesa,
    # pero el PEDIDO se escribió igual: lo escribe el proceso, no el ciclo
    assert os.path.exists(pedido) or E.Verificacion.cargar(os.path.join(
        m["estado"], C.ARCHIVO_VERIFICACION)).ultima_ok["instante"] > m["ahora"]


# ============================ gate 48 (cooperativo) ========================
def test_g48_apagado_durante_el_REPLAY(tmp_path):
    """Entre lotes del replay: sale `0`, no deja diagnóstico, el libro no se
    movió, y el arranque siguiente rehace el mismo camino."""
    m = U.activar(tmp_path)
    assert U.correr(m)[0] == 0
    firma = firma_de(m)
    ap = ApagadoTras(40)                               # a mitad del replay
    arrancado = []
    codigo = SV.correr(m["raiz"], repo=m["repo"], fetch=U.fetch_prohibido,
                       apagado=ap, instalar_senales=False,
                       reloj_ms=U.reloj_de(m), al_arrancar=arrancado.append)
    assert codigo == 0 and arrancado == []             # no llegó a arrancar
    assert 40 <= ap.puntos < 60
    assert diagnostico_de(m) is None and firma_de(m) == firma
    assert U.correr(m)[0] == 0
    assert firma_de(m) == firma


def test_g48_apagado_ENTRE_LOTES_con_backlog(tmp_path):
    """Con cientos de lotes pendientes, la señal aborta entre dos finalizados
    —no al final del backlog—; cada lote hecho es durable por sí mismo, y el
    reinicio retoma exactamente ahí."""
    m = U.activar(tmp_path)
    ap = ApagadoTras(30)
    codigo, vistos = U.correr(m, apagado=ap)
    assert codigo == 0 and vistos == []                # el ciclo no terminó
    hechos = [e["effective_at"] for e in eventos_de(m)
              if e["tipo"] == "lote_finalizado"]
    assert 0 < len(hechos) < 210
    assert hechos == sorted(hechos)
    # unidad de SILENCIO: ya estaba persistida ANTES del primer lote
    assert os.path.exists(os.path.join(m["estado"], C.ARCHIVO_SILENCIO))
    codigo, vistos = U.correr(m)
    assert vistos[0]["ultimo_T"] == m["ahora"]
    todos = [e["effective_at"] for e in eventos_de(m)
             if e["tipo"] == "lote_finalizado"]
    assert len(todos) == 210 and len(set(todos)) == 210


def test_g48_apagado_durante_la_COPIA_no_deja_pending(tmp_path, monkeypatch):
    """Una copia parcial no se puede reanudar: se borra el destino y el
    sidecar NO queda `pending`."""
    m = U.activar(tmp_path, verificado_en=1)
    ap = Apagado()
    real = shutil.copy
    copias = []

    def copiar(a, b):
        copias.append(b)
        if len(copias) == 2:
            ap.pedir()                                 # a mitad de la copia
        return real(a, b)
    monkeypatch.setattr(D.shutil, "copy", copiar)
    codigo, vistos = U.correr(m, apagado=ap)
    assert codigo == 0 and vistos == []
    assert len(copias) == 2                            # se cortó ahí
    v = E.Verificacion.cargar(os.path.join(m["estado"],
                                           C.ARCHIVO_VERIFICACION))
    assert v.estado == C.VERIF_OK                      # NO `pending`
    scratch = os.path.join(m["estado"], "scratch")
    assert not os.path.isdir(scratch) or os.listdir(scratch) == []
    # el pedido sigue ahí: se atiende en el arranque siguiente
    assert os.path.exists(os.path.join(m["estado"],
                                       C.ARCHIVO_PEDIDO_VERIFICACION))
    monkeypatch.setattr(D.shutil, "copy", real)
    codigo, vistos = U.correr(m)
    assert vistos[0]["comparacion"]["igual"] is True


def test_g48_apagado_durante_la_COMPARACION_deja_pending_y_se_retoma(
        tmp_path, monkeypatch):
    """La comparación fría se aborta entre lotes y el sidecar queda `pending`
    con su copia COMPLETA. El arranque siguiente la COMPLETA — no hay nadie
    más que pudiera: los ciclos no piden otra mientras haya una en curso."""
    m = U.activar(tmp_path, verificado_en=1)
    ap = Apagado()
    real = E.Verificacion.pendiente

    def pendiente(self, *a, **k):
        real(self, *a, **k)
        ap.pedir()                                     # la captura ya está
    monkeypatch.setattr(E.Verificacion, "pendiente", pendiente)
    codigo, vistos = U.correr(m, apagado=ap)
    assert codigo == 0 and vistos == []
    ruta_v = os.path.join(m["estado"], C.ARCHIVO_VERIFICACION)
    v = E.Verificacion.cargar(ruta_v)
    assert v.estado == C.VERIF_PENDIENTE
    copia = v.detalle["copia"]
    assert len(os.listdir(copia)) == 2 * len(m["mercados"]) + 2  # completa
    monkeypatch.setattr(E.Verificacion, "pendiente", real)

    visto = {}

    def al_arrancar(vivo):
        visto["estado"] = vivo["verificacion"].estado
    codigo, vistos = U.correr(m, al_arrancar=al_arrancar)
    assert codigo == 0
    assert visto["estado"] == C.VERIF_OK               # resuelta AL ARRANCAR
    v = E.Verificacion.cargar(ruta_v)
    assert v.estado == C.VERIF_OK
    assert v.ultima_ok["instante"] == m["ahora"]       # el de la captura


def test_g48_apagado_entre_FASE_A_y_FASE_B_publica_el_MISMO_terminal(
        tmp_path):
    """Un apagado en la ventana de recolección es un caso NORMAL: sale `0`
    con el `terminal.request` en disco, y el arranque siguiente publica el
    mismo terminal que la corrida continua (gate 40quinquies, desde un apagado
    ordenado y no solo desde una caída)."""
    reloj = lambda: U.T0 + 10 ** 9                 # el mismo en los dos

    def hasta_la_causa(base):
        m = U.activar(base)
        assert U.correr(m, reloj_ms=reloj)[0] == 0
        vivo = {}
        U.correr(m, al_arrancar=vivo.update, reloj_ms=reloj)
        return m, vivo

    # corrida CONTINUA: fase A y fase B seguidas
    (tmp_path / "c").mkdir()
    c, vc = hasta_la_causa(tmp_path / "c")
    barrera = D.BarreraCiclo()
    D.registrar_causa(barrera, c["estado"], "muestra", c["identidad"],
                      {"cierres": 50}, c["ahora"], vc["m15"], vc["h4"],
                      vc["libro"])
    hecho = D.publicar_pendiente(barrera, c["estado"], reloj(),
                                 vc["motor"], vc["m15"], vc["h4"],
                                 vc["libro"], vc["verificacion"],
                                 c["identidad"])
    assert hecho["estado"] == C.COMPLETADO
    continuo = json.load(open(os.path.join(c["estado"], C.ARCHIVO_COMPLETADO),
                              encoding="utf-8"))

    # corrida PARTIDA: fase A, apagado, y el arranque hace la fase B
    (tmp_path / "p").mkdir()
    p, vp = hasta_la_causa(tmp_path / "p")
    D.registrar_causa(D.BarreraCiclo(), p["estado"], "muestra",
                      p["identidad"], {"cierres": 50}, p["ahora"], vp["m15"],
                      vp["h4"], vp["libro"])
    assert os.path.exists(os.path.join(p["estado"],
                                       C.ARCHIVO_SOLICITUD_TERMINAL))
    codigo, vistos = U.correr(p, fetch=U.fetch_prohibido, reloj_ms=reloj)
    assert codigo == 0 and vistos == []
    partido = json.load(open(os.path.join(p["estado"], C.ARCHIVO_COMPLETADO),
                             encoding="utf-8"))
    assert c["head"] == p["head"]                      # mismo código
    assert partido == continuo                         # byte a byte, checksum incluido


def test_g48_una_espera_de_backoff_se_interrumpe_AL_INSTANTE(tmp_path):
    """El sueño del backoff es una espera sobre un evento. Con un `sleep`
    ciego, la señal costaba `BACKOFF_MAX` entero."""
    import threading
    import time
    ap = Apagado()
    threading.Timer(0.05, ap.pedir).start()
    t0 = time.monotonic()
    with pytest.raises(BaseException) as info:
        ap.dormir(30.0)
    assert time.monotonic() - t0 < 2.0
    assert not isinstance(info.value, Exception), (
        "el apagado no puede ser atrapable por un `except Exception`")


def test_g48_el_apagado_atraviesa_los_except_Exception_del_ciclo(tmp_path):
    """`eligibility_time` convierte cualquier `Exception` en «sin reloj». Si
    el apagado fuera una, pedirlo durante el `fetch` del reloj se leería como
    una falla de red y el ciclo seguiría."""
    m = U.activar(tmp_path)
    ap = Apagado()

    def fetch(url, params):
        ap.pedir()
        ap.punto()
    codigo, vistos = U.correr(m, fetch=fetch, apagado=ap)
    assert codigo == 0 and vistos == []
    assert diagnostico_de(m) is None


# ============ la reconstrucción fría procesa lo que procesó el vivo ========
def test_el_clon_frio_NO_procesa_lotes_que_el_vivo_tiene_RETENIDOS(tmp_path):
    """Hallazgo de la integración. Con el ciclo en catch-up —el reloj del
    exchange avanzó y las velas no llegaron— el vivo sella y NO procesa. Si en
    ese estado cae la cadencia de verificación, un clon frío que procesara todo
    lo sellado tendría eventos que el vivo no tiene: divergencia FALSA, y un
    `BLOCKED_INTEGRITY` irreversible sobre una cohorte sana.

    La cota es la del arranque: hasta donde el LIBRO acredita."""
    m = U.activar(tmp_path)
    tarde = m["ahora"] + C.CADENCIA_VERIFICACION_MS + 1   # stale Y toca verificar
    codigo, vistos = U.correr(m, fetch=U.fetch_fijo(tarde))
    assert codigo == 0
    parte = vistos[0]
    assert parte["decision"]["catch_up"] is True and parte["procesados"] == []
    assert parte["captura"], "el escenario tenía que capturar en catch-up"
    assert parte["comparacion"]["igual"] is True
    assert not os.path.exists(os.path.join(m["estado"], C.ARCHIVO_BLOQUEADO))
    v = E.Verificacion.cargar(os.path.join(m["estado"],
                                           C.ARCHIVO_VERIFICACION))
    assert v.estado == C.VERIF_OK

    # y lo mismo con un backlog a MEDIO procesar (apagado entre dos lotes)
    (tmp_path / "medio").mkdir()
    m2 = U.activar(tmp_path / "medio", verificado_en=1)
    assert U.correr(m2, apagado=ApagadoTras(60))[0] == 0
    hechos = D.lotes_del_libro(Ledger(m2["libro"], commit=m2["head"]))
    assert hechos is not None and hechos < m2["ahora"]
    # una captura tomada EXACTAMENTE ahí —lotes sellados sin procesar— coincide
    from modules.bot3.v9 import store as S
    from modules.bot3.v9.engine import Motor
    m15 = {x: S.Almacen.cargar(x, "15m", R.ruta_estado(m2["estado"], x, "15m"),
                               requerido=True) for x in m2["mercados"]}
    h4 = {x: S.Almacen.cargar(x, "4h", R.ruta_estado(m2["estado"], x, "4h"),
                              requerido=True) for x in m2["mercados"]}
    libro = Ledger(m2["libro"], commit=m2["head"])
    motor = Motor(m15, h4, m2["mercados"], libro, bootstrap_hasta=1)
    D.replay(motor, m15, h4, hasta=D.cota_del_libro(libro, 1), exigir=True)
    assert D.watermark_lotes(motor) == hechos
    v2 = E.Verificacion(str(tmp_path / "v2.json"))
    barrera = D.BarreraCiclo()
    with barrera:
        captura = D.capturar(barrera, motor, m15, h4, libro, None,
                             str(tmp_path / "copia"), 5, v2)
    assert D.verificar_en_frio(captura, v2, 6, commit=m2["head"])["igual"]
