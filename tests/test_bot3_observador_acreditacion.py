"""Observador Bot3.v13 — gates de la ACREDITACIÓN humana (§20.6.5).

Gates de §20.8 que se ejercen acá: 48quinquies completo y el punto 3 de 48bis
(la reanudación por intervención humana continúa la serie de silencio).
"""
import json
import os
import signal
import time

import pytest

import bot3_servicio_util as U
from modules.bot3.observador import acreditar as AR
from modules.bot3.observador import contrato as C
from modules.bot3.observador import diagnostico as G
from modules.bot3.observador import silencio as SIL
from modules.bot3.observador import wrapper as W
from modules.bot3.v9.contract import CORTE_ADMIN_GRACIA_MS, T_CORTE

QUIEN, PORQUE = "hugo", "revisado: fue un OOM del host, sin daño en el estado"


def bloquear(m, **kw) -> dict:
    """Un diagnóstico `codigo: 1` vigente, como el que deja un fallo cerrado."""
    cuerpo = G.diagnostico(m["identidad"], G.MOTIVO_EXCEPCION, 1,
                           kw.pop("ocurrido_en", 1000),
                           excepcion=kw.pop("excepcion", "OSError: EIO"), **kw)
    G.publicar_diagnostico(m["estado"], cuerpo)
    return cuerpo


def activo(m) -> str:
    return os.path.join(m["estado"], C.ARCHIVO_FALLO_CERRADO)


def carpeta(m) -> list:
    ruta = os.path.join(m["estado"], G.CARPETA_DIAGNOSTICOS)
    return sorted(os.listdir(ruta)) if os.path.isdir(ruta) else []


def acreditar(m, checksum, quien=QUIEN, porque=PORQUE, reloj=5000):
    return AR.acreditar(m["raiz"], checksum, quien, porque,
                        reloj_ms=lambda: reloj)


def bloqueado(m) -> bool:
    return U.correr(m, fetch=U.fetch_prohibido)[0] == 1


# ============================ el camino normal =============================
def test_g48quinquies_acreditar_deja_registro_archiva_y_DESBLOQUEA(tmp_path):
    m = U.activar(tmp_path)
    # historia previa en `diagnosticos/`: no se puede pisar
    viejo = bloquear(m, ocurrido_en=10, excepcion="OSError: viejo")
    G.archivar_diagnostico(m["estado"], viejo)
    d = bloquear(m)
    assert bloqueado(m)                                  # antes: bloquea
    r = acreditar(m, d["checksum"])
    assert r["estado"] == AR.ACREDITADO
    reg = G.validar_acreditacion(json.load(open(r["acreditacion"])))
    assert reg == r["registro"]
    assert reg["diagnostico_checksum"] == d["checksum"]  # CITA el documento
    assert (reg["acreditado_por"], reg["motivo_humano"]) == (QUIEN, PORQUE)
    assert reg["acreditado_en"] == 5000
    for campo in ("cohorte", "contrato", "commit"):
        assert reg[campo] == m["identidad"][campo]
    # se archiva, no se borra; y la historia anterior sigue ahí
    assert not os.path.exists(activo(m))
    assert r["archivo"] == G.ruta_archivo_de(m["estado"], d)
    assert json.load(open(r["archivo"])) == d
    assert carpeta(m) == sorted([
        os.path.basename(G.ruta_archivo_de(m["estado"], viejo)),
        os.path.basename(r["archivo"]),
        os.path.basename(r["acreditacion"])])
    assert not bloqueado(m)                              # recién ahora


def test_g48quinquies_no_toca_almacenes_ni_libro(tmp_path):
    m = U.activar(tmp_path)
    assert U.correr(m)[0] == 0
    d = bloquear(m)
    antes = (U.almacenes_de(m), open(m["libro"], "rb").read())
    acreditar(m, d["checksum"])
    assert (U.almacenes_de(m), open(m["libro"], "rb").read()) == antes


# ======================= lo que NO se puede acreditar ======================
@pytest.mark.parametrize("romper", ["bytes", "checksum", "campo_extra"])
def test_g48quinquies_un_diagnostico_que_NO_VALIDA_no_se_acredita(tmp_path,
                                                                  romper):
    m = U.activar(tmp_path)
    d = bloquear(m)
    if romper == "bytes":
        open(activo(m), "wb").write(b"{roto")
    elif romper == "checksum":
        json.dump(dict(d, excepcion="otra cosa"), open(activo(m), "w"))
    else:
        json.dump(dict(d, acreditado=True), open(activo(m), "w"))
    crudo = open(activo(m), "rb").read()
    with pytest.raises((G.DocumentoInvalido, ValueError)):
        acreditar(m, d["checksum"])
    assert open(activo(m), "rb").read() == crudo and carpeta(m) == []


def test_g48quinquies_uno_de_OTRA_identidad_no_se_acredita(tmp_path):
    m = U.activar(tmp_path)
    ajeno = G.diagnostico(dict(m["identidad"], cohorte="otra"),
                          G.MOTIVO_SENAL, 1, 10, senal=9)
    G.publicar_diagnostico(m["estado"], ajeno)
    with pytest.raises(G.DocumentoInvalido, match="otra identidad"):
        acreditar(m, ajeno["checksum"])
    assert os.path.exists(activo(m)) and carpeta(m) == []


@pytest.mark.parametrize("campo", ["quien", "porque"])
@pytest.mark.parametrize("vacio", ["", "   ", None])
def test_g48quinquies_sin_operador_o_sin_motivo_no_hay_acreditacion(
        tmp_path, campo, vacio):
    m = U.activar(tmp_path)
    d = bloquear(m)
    with pytest.raises(G.DocumentoInvalido, match="vacío"):
        acreditar(m, d["checksum"], **{campo: vacio})
    assert os.path.exists(activo(m)) and carpeta(m) == []


@pytest.mark.parametrize("checksum", [None, "", "abc", "A" * 64, "g" * 64])
def test_g48quinquies_SIN_checksum_esperado_se_rechaza(tmp_path, checksum):
    """Acreditar «lo que haya ahí» sería acreditar un documento no leído. Y el
    `sha8` de la ruta no alcanza: se exige el checksum completo."""
    m = U.activar(tmp_path)
    d = bloquear(m)
    with pytest.raises(G.DocumentoInvalido, match="LEYÓ"):
        acreditar(m, checksum if checksum != "abc" else d["checksum"][:8])
    assert os.path.exists(activo(m)) and carpeta(m) == []


def test_g48quinquies_un_checksum_DISTINTO_del_vigente_falla_cerrado(
        tmp_path):
    """El diagnóstico cambió entre que el operador lo miró y que corrió la
    herramienta: se estaría acreditando otra cosa."""
    m = U.activar(tmp_path)
    mirado = bloquear(m, excepcion="OSError: el que miró")
    vigente = bloquear(m, excepcion="OSError: el que hay ahora",
                       ocurrido_en=2000)
    with pytest.raises(G.DocumentoInvalido, match="cambió"):
        acreditar(m, mirado["checksum"])
    assert json.load(open(activo(m))) == vigente and carpeta(m) == []
    with pytest.raises(AR.NadaQueAcreditar):
        os.unlink(activo(m))
        acreditar(m, mirado["checksum"])


def test_g48quinquies_un_transitorio_no_es_asunto_de_un_humano(tmp_path):
    m = U.activar(tmp_path)
    d = G.diagnostico(m["identidad"], G.MOTIVO_EXCEPCION, 2, 10,
                      transitorios=1, excepcion="EBUSY")
    G.publicar_diagnostico(m["estado"], d)
    with pytest.raises(G.DocumentoInvalido, match="transitorio"):
        acreditar(m, d["checksum"])
    assert json.load(open(activo(m))) == d


def test_g48quinquies_NO_levanta_un_terminal_publicado(tmp_path):
    """Eso es §20.0 y exige identidad nueva. La herramienta ni siquiera sabe
    nombrar un terminal: solo conoce `fallo_cerrado.json`."""
    m = U.activar(tmp_path)
    tarde = T_CORTE + CORTE_ADMIN_GRACIA_MS + 60_000
    assert U.correr(m, fetch=U.fetch_fijo(tarde),
                    reloj_ms=lambda: tarde)[0] == 0
    marcador = os.path.join(m["estado"], C.ARCHIVO_COMPLETADO)
    crudo = open(marcador, "rb").read()
    terminal = json.loads(crudo)
    for nombre in (terminal["firma"], G.sha_de_bytes(marcador)):
        with pytest.raises(AR.NadaQueAcreditar):
            acreditar(m, nombre)
    assert open(marcador, "rb").read() == crudo
    # y acreditar un diagnóstico de esa cohorte tampoco la reabre
    d = bloquear(m)
    acreditar(m, d["checksum"])
    assert open(marcador, "rb").read() == crudo
    codigo, vistos = U.correr(m, fetch=U.fetch_prohibido)
    assert codigo == 0 and vistos == []                  # ningún ciclo


# =================== recuperación en CADA frontera =========================
class Caida(BaseException):
    pass


def test_g48quinquies_caida_TRAS_la_acreditacion_y_antes_de_archivar(
        tmp_path, monkeypatch):
    m = U.activar(tmp_path)
    d = bloquear(m)
    monkeypatch.setattr(G, "archivar_diagnostico",
                        lambda *a, **k: (_ for _ in ()).throw(Caida()))
    with pytest.raises(Caida):
        acreditar(m, d["checksum"], reloj=5000)
    monkeypatch.undo()
    # la acreditación ya está; el diagnóstico sigue ahí y SIGUE bloqueando
    assert len(carpeta(m)) == 1 and os.path.exists(activo(m))
    assert bloqueado(m)
    # otro humano con otro motivo: conflicto, y nada se mueve
    with pytest.raises(G.Conflicto):
        acreditar(m, d["checksum"], porque="otra razón")
    with pytest.raises(G.Conflicto):
        acreditar(m, d["checksum"], quien="otra persona")
    assert os.path.exists(activo(m)) and len(carpeta(m)) == 1
    # el MISMO acto, con otro reloj: continúa por el paso 4 sin duplicar
    r = acreditar(m, d["checksum"], reloj=99_999)
    assert r["estado"] == AR.ACREDITADO
    assert r["registro"]["acreditado_en"] == 5000        # el de la PRIMERA vez
    assert len(carpeta(m)) == 2 and not os.path.exists(activo(m))
    assert not bloqueado(m)


@pytest.mark.parametrize("quien_retoma", ["herramienta", "arranque"])
def test_g48quinquies_caida_ENTRE_link_y_unlink(tmp_path, monkeypatch,
                                                quien_retoma):
    m = U.activar(tmp_path)
    d = bloquear(m)
    real = os.unlink

    def unlink(ruta, *a, **k):
        if os.path.abspath(str(ruta)) == activo(m):
            raise Caida()
        return real(ruta, *a, **k)
    monkeypatch.setattr(os, "unlink", unlink)
    with pytest.raises(Caida):
        acreditar(m, d["checksum"])
    monkeypatch.undo()
    archivo = G.ruta_archivo_de(m["estado"], d)
    a, b = os.stat(activo(m)), os.stat(archivo)
    assert (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino)  # las dos rutas, UN archivo
    if quien_retoma == "arranque":
        # la mitad durable ya incluye la acreditación: el arranque completa el
        # `unlink` y deja de bloquear
        assert not bloqueado(m)
        assert not os.path.exists(activo(m))
        assert acreditar(m, d["checksum"])["estado"] == AR.YA_ACREDITADO
    else:
        assert acreditar(m, d["checksum"])["estado"] == AR.ACREDITADO
        assert not os.path.exists(activo(m))
    assert len(carpeta(m)) == 2 and json.load(open(archivo)) == d


def test_g48quinquies_un_tmp_HUERFANO_se_descarta(tmp_path):
    """Una caída DURANTE la publicación: el `.tmp` no es la acreditación, que
    es solo el nombre definitivo."""
    m = U.activar(tmp_path)
    d = bloquear(m)
    destino = G.ruta_acreditacion(m["estado"], d["checksum"])
    os.makedirs(os.path.dirname(destino))
    open(destino + ".tmp", "w").write('{"a medio escribir')
    assert bloqueado(m)                                  # no acredita nada
    r = acreditar(m, d["checksum"])
    assert r["estado"] == AR.ACREDITADO
    assert not os.path.exists(destino + ".tmp")
    assert len(carpeta(m)) == 2
    # y huérfano también en el camino idempotente
    open(destino + ".tmp", "w").write("basura")
    assert acreditar(m, d["checksum"])["estado"] == AR.YA_ACREDITADO
    assert not os.path.exists(destino + ".tmp")


# ========================= el acto ya ocurrió ==============================
def test_g48quinquies_repetir_el_MISMO_acto_es_exito_idempotente(tmp_path):
    m = U.activar(tmp_path)
    d = bloquear(m)
    primero = acreditar(m, d["checksum"], reloj=5000)
    antes = U.bytes_de(m["estado"])
    segundo = acreditar(m, d["checksum"], reloj=777_777)  # OTRO reloj
    assert segundo["estado"] == AR.YA_ACREDITADO
    assert segundo["registro"] == primero["registro"]     # instante conservado
    assert U.bytes_de(m["estado"]) == antes               # no se repite nada
    for kw in ({"quien": "otra persona"}, {"porque": "otra razón"}):
        with pytest.raises(G.Conflicto):
            acreditar(m, d["checksum"], **kw)
    assert U.bytes_de(m["estado"]) == antes
    with pytest.raises(AR.NadaQueAcreditar):
        acreditar(m, "0" * 64)


def test_g48quinquies_una_acreditacion_CORRUPTA_no_cuenta_como_exito(
        tmp_path):
    m = U.activar(tmp_path)
    d = bloquear(m)
    r = acreditar(m, d["checksum"])
    cuerpo = json.load(open(r["acreditacion"]))
    for malo in (b"{roto", json.dumps(dict(cuerpo, motivo_humano="x")).encode(),
                 json.dumps(dict(cuerpo, extra=1)).encode()):
        open(r["acreditacion"], "wb").write(malo)
        with pytest.raises((G.DocumentoInvalido, ValueError)):
            acreditar(m, d["checksum"])
    # y una acreditación VÁLIDA de otro documento en esa ruta: fallo cerrado
    otra = G._sellar({k: v for k, v in dict(
        cuerpo, diagnostico_checksum=d["checksum"][:8] + "0" * 56).items()
        if k != "checksum"})
    json.dump(otra, open(r["acreditacion"], "w"))
    with pytest.raises(G.DocumentoInvalido, match="acredita"):
        acreditar(m, d["checksum"])


# ======================== dos operadores a la vez ==========================
@pytest.mark.parametrize("segundo,esperado", [
    ({}, "ya_acreditado"),
    ({"porque": "otra razón"}, "Conflicto"),
    ({"quien": "otra persona"}, "Conflicto"),
    ({"checksum": "f" * 64}, "NadaQueAcreditar"),
])
def test_g48quinquies_dos_procesos_se_SERIALIZAN_por_el_lock(tmp_path,
                                                             segundo,
                                                             esperado):
    """El segundo entra cuando el diagnóstico YA fue archivado, y se resuelve
    por su checksum esperado: no hay documento vigente contra el cual
    comparar, que era lo que hacía irresoluble este caso."""
    m = U.activar(tmp_path)
    d = bloquear(m)
    entro, sigue = str(tmp_path / "entro"), str(tmp_path / "sigue")
    salida = str(tmp_path / "segundo.txt")

    primero = os.fork()
    if primero == 0:
        try:
            real = G.publicar_acreditacion

            def lenta(*a, **k):
                open(entro, "w").close()
                while not os.path.exists(sigue):
                    time.sleep(0.01)
                return real(*a, **k)
            G.publicar_acreditacion = lenta
            acreditar(m, d["checksum"])
            os._exit(0)
        except BaseException:                           # noqa: BLE001
            os._exit(9)
    fin = time.monotonic() + 20
    while not os.path.exists(entro) and time.monotonic() < fin:
        time.sleep(0.01)
    assert os.path.exists(entro)
    otro = os.fork()
    if otro == 0:
        try:
            kw = dict(segundo)
            r = acreditar(m, kw.pop("checksum", d["checksum"]), **kw)
            open(salida, "w").write(r["estado"])
        except BaseException as exc:                    # noqa: BLE001
            open(salida, "w").write(type(exc).__name__)
        os._exit(0)
    try:
        time.sleep(0.4)
        assert not os.path.exists(salida), "el segundo no esperó el lock"
        assert os.path.exists(activo(m))                 # el primero no terminó
    finally:
        open(sigue, "w").close()
        assert os.WEXITSTATUS(os.waitpid(primero, 0)[1]) == 0
        os.waitpid(otro, 0)
    assert open(salida).read() == esperado
    assert not os.path.exists(activo(m))
    assert len(carpeta(m)) == 2                          # una sola acreditación
    reg = json.load(open(G.ruta_acreditacion(m["estado"], d["checksum"])))
    assert (reg["acreditado_por"], reg["motivo_humano"]) == (QUIEN, PORQUE)


# ============================ gate 48bis, punto 3 ==========================
def test_g48bis_tras_acreditar_la_serie_de_silencio_CONTINUA(tmp_path):
    """La reanudación es por intervención humana, y lo que retoma es el
    sidecar: las 72 h siguen contando desde donde iban, no desde cero."""
    m = U.activar(tmp_path)
    ruta_s = os.path.join(m["estado"], C.ARCHIVO_SILENCIO)
    ultimo_h4 = U.T0 + ((m["n15"] * U.DUR) // U.DUR4 + 1) * U.DUR4
    reloj = {"t": ultimo_h4 + 2 * U.DUR4 + C.MARGEN_CIERRE_MS + 1}

    def fetch(url, params):
        if url == C.ENDPOINT_TIME:
            reloj["t"] += C.CADENCIA_MS
            return {"serverTime": reloj["t"]}
        return []

    def cargar():
        return SIL.Silencio.cargar(ruta_s, m["identidad"]["cohorte"],
                                   m["identidad"]["contrato"],
                                   m["identidad"]["commit"]).entradas
    assert U.correr(m, fetch=fetch, ciclos=3)[0] == 0
    antes = cargar()
    assert antes and all(len(e["observaciones"]) == 3 for e in antes.values())

    # el daemon muere por SIGKILL: el wrapper clasifica y el arranque BLOQUEA
    def morir():
        os.kill(os.getpid(), signal.SIGKILL)
    assert W.correr(m["raiz"], arrancar=morir, instalar_senales=False,
                    reloj_ms=U.reloj_de(m)) == 0
    d = G.leer_diagnostico(m["estado"])
    assert (d["motivo"], d["codigo"], d["senal"]) == (G.MOTIVO_SENAL, 1, 9)
    assert U.correr(m, fetch=fetch)[0] == 1
    assert cargar() == antes                             # ni perdido ni tocado

    with pytest.raises(G.DocumentoInvalido):             # sin motivo, no
        acreditar(m, d["checksum"], porque="")
    assert U.correr(m, fetch=fetch)[0] == 1
    r = acreditar(m, d["checksum"])
    assert r["registro"]["diagnostico_checksum"] == d["checksum"]

    assert U.correr(m, fetch=fetch, ciclos=1)[0] == 0    # recién ahí continúa
    despues = cargar()
    assert set(despues) == set(antes)
    for clave, e in despues.items():
        obs = e["observaciones"]
        assert obs[:3] == antes[clave]["observaciones"]  # la serie, intacta
        assert len(obs) == 4                             # y SIGUE, no reinicia
        assert obs[3]["run_epoch"] > obs[2]["run_epoch"]
        assert obs[3]["eligibility_time"] > obs[2]["eligibility_time"]
