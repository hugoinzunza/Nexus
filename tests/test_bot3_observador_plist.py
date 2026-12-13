"""Observador Bot3.v13 — gates del plist y de la cota de apagado (§20.6,
§20.6.2, gate 48bis).

`ExitTimeOut` no es un número escrito a mano: sale de `3 × max(analítica,
empírica)`. La empírica a escala completa tarda más de cinco horas, así que vive en un
registro versionado (`medicion_apagado.json`) que estos gates hacen cumplir, y
se vuelve a medir de verdad con `BOT3_ESCALA_COMPLETA=1`.
"""
import json
import os
import plistlib

import pytest

import bot3_escala as ES
import bot3_servicio_util as U
from modules.bot3.observador import acta as A
from modules.bot3.observador import contrato as C
from modules.bot3.observador import medicion as M
from modules.bot3.observador.apagado import ApagadoSolicitado
from modules.bot3.v9 import runner as R
from modules.bot3.v9.contract import MERCADOS

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARPETA = os.path.join(RAIZ, "deploy", "bot3-observador")
PLIST = os.path.join(CARPETA, "com.hugo.nexux-bot3-observador.plist")
MEDICION = os.path.join(CARPETA, "medicion_apagado.json")
ETIQUETA = "com.hugo.nexux-bot3-observador"


def plist() -> dict:
    with open(PLIST, "rb") as fh:
        return plistlib.load(fh)


def medicion() -> dict:
    with open(MEDICION, encoding="utf-8") as fh:
        return json.load(fh)


# ================================ el plist =================================
def test_el_plist_lanza_el_WRAPPER_y_solo_reinicia_si_sale_distinto_de_0():
    p = plist()
    assert p["Label"] == ETIQUETA
    assert p["ProgramArguments"][1:] == ["-m",
                                         "modules.bot3.observador.wrapper"]
    # `KeepAlive: true` reiniciaría también las salidas `0`: el bloqueo por
    # `codigo: 1` se convertiría en un loop y el terminal en un reinicio.
    assert p["KeepAlive"] == {"SuccessfulExit": False}
    assert p["RunAtLoad"] is True
    assert type(p["ThrottleInterval"]) is int and p["ThrottleInterval"] >= 10


def test_el_stderr_del_plist_es_de_donde_el_wrapper_saca_la_cola():
    p = plist()
    casa = p["EnvironmentVariables"]["HOME"]
    rutas = A.rutas(C.RAIZ.replace("~", casa, 1))
    assert p["StandardErrorPath"] == rutas["stderr"]
    # nada del servicio se escribe dentro del repositorio (§20.7)
    for clave in ("StandardErrorPath", "StandardOutPath"):
        assert os.path.dirname(p[clave]) == rutas["exterior"]
        assert not p[clave].startswith(p["WorkingDirectory"] + os.sep)
    # y la raíz es la del contrato: el plist no elige otra por argumento
    assert len(p["ProgramArguments"]) == 3


def test_el_ExitTimeOut_del_plist_es_el_del_contrato():
    assert plist()["ExitTimeOut"] == C.EXIT_TIMEOUT_S
    assert "EXIT_TIMEOUT_S" in C.PARAMS            # congelado, entra en la huella


# ============================ la cota: 3 × max =============================
def test_g48bis_el_registro_es_una_medicion_a_ESCALA_COMPLETA():
    m = medicion()
    assert sorted(m["mercados"]) == sorted(MERCADOS)          # los siete
    assert m["lotes_de_bootstrap"] > 100_000                  # la historia entera
    assert m["salida_del_servicio"] == 0
    # lo medido incluye los tramos que importan: replay del arranque, lotes
    # forward, captura y la comparación fría —el otro replay entero—
    assert m["ciclos"][0]["lotes"] > 0
    assert m["ciclos"][0]["captura"] is True and m["ciclos"][0]["igual"] is True
    for tramo in ("_bajo_lock", "replay", "avanzar_lotes", "capturar",
                  "envuelto", "salida"):
        assert tramo in m["por_tramo_s"], tramo
    assert m["empirica_s"] == max(m["por_tramo_s"].values())
    assert m["puntos"] > m["lotes_de_bootstrap"]              # un punto por lote


def test_g48bis_la_cota_analitica_sale_del_deadline_el_sellado_y_el_lote():
    m = medicion()
    assert m["sellado_max_s"] == max(m["por_tramo_s"].get(t, 0.0)
                                     for t in M.TRAMOS_SELLADO)
    assert m["lote_max_s"] == max(m["por_tramo_s"].get(t, 0.0)
                                  for t in M.TRAMOS_LOTE)
    esperada = (C.REQUEST_DEADLINE_MS / 1000 + m["sellado_max_s"]
                + m["lote_max_s"])
    assert m["analitica_s"] == pytest.approx(esperada, abs=0.002)
    assert M.cota_analitica(1.5, 2.0) == C.REQUEST_DEADLINE_MS / 1000 + 3.5
    assert M.exit_timeout_requerido(10, 40) == 120
    assert M.exit_timeout_requerido(40, 10) == 120


def test_g48bis_ExitTimeOut_supera_3_veces_la_MAYOR_de_las_dos_cotas():
    """Falla si el plist quedó por debajo. La analítica sola no cubre un disco
    lento; la empírica sola nunca observa un timeout."""
    m = medicion()
    requerido = M.FACTOR * max(m["analitica_s"], m["empirica_s"])
    assert m["exit_timeout_requerido_s"] == pytest.approx(requerido, abs=0.01)
    assert plist()["ExitTimeOut"] >= requerido
    assert M.FACTOR == 3


def test_g48bis_la_medicion_en_VIVO_tambien_queda_bajo_el_plist(tmp_path,
                                                                monkeypatch):
    """El mismo ensayo, de verdad y a escala chica: prueba que el instrumento
    mide lo que dice —arranque, replay, lotes, captura y comparación— y no
    solo que un número guardado es menor que otro."""
    repo, _ = U.repo_con_snapshots(tmp_path, 400)
    monkeypatch.setattr(R, "ROOT", repo)
    F = U.G0 + 400 * U.DUR
    doc = ES.medir(str(tmp_path / "ensayo"), mercados=U.MERCADOS, repo=repo,
                   reloj_ms=lambda: F + 5000, eco=lambda *_: None)
    assert doc["salida_del_servicio"] == 0
    assert doc["ciclos"][0] == {"lotes": 8, "captura": True, "igual": True,
                                "motivo": None}
    assert doc["puntos"] > doc["lotes_de_bootstrap"] + 8
    assert 0 < doc["empirica_s"] < doc["analitica_s"]
    assert doc["exit_timeout_requerido_s"] <= plist()["ExitTimeOut"]
    assert set(medicion()) == set(doc)             # el registro tiene ESTA forma


@pytest.mark.skipif(not os.environ.get("BOT3_ESCALA_COMPLETA"),
                    reason="más de 5 h de cómputo: BOT3_ESCALA_COMPLETA=1")
def test_g48bis_MEDIDO_a_escala_completa(tmp_path):
    doc = ES.medir(str(tmp_path / "escala"))
    assert doc["salida_del_servicio"] == 0
    assert plist()["ExitTimeOut"] >= doc["exit_timeout_requerido_s"]


# ============================= el instrumento ==============================
def test_el_cronometro_mide_el_tramo_ENTRE_consultas():
    t = {"ahora": 100.0}
    c = M.Cronometro(monotonic=lambda: t["ahora"])

    def replay():
        c.punto()

    def uno():
        c.punto()
    t["ahora"] += 4.0
    replay()
    t["ahora"] += 1.5
    uno()
    t["ahora"] += 0.5
    replay()
    assert c.por_tramo == {"replay": 4.0, "uno": 1.5}
    assert (c.peor, c.donde, c.puntos) == (4.0, "replay", 3)
    r = M.resumen(c)
    assert (r["sellado_max_s"], r["lote_max_s"]) == (1.5, 4.0)
    assert r["analitica_s"] == C.REQUEST_DEADLINE_MS / 1000 + 5.5


def test_el_sueño_interrumpible_NO_cuenta_como_tramo():
    """Dormido, el proceso está EN un punto de cancelación."""
    t = {"ahora": 0.0}
    c = M.Cronometro(monotonic=lambda: t["ahora"])
    c._evento.wait = lambda s: t.__setitem__("ahora", t["ahora"] + s) or False
    t["ahora"] = 2.0
    c.dormir(60.0)                                  # 2 s de trabajo, 60 de sueño
    t["ahora"] += 3.0
    c.punto()
    assert c.peor == 3.0 and max(c.por_tramo.values()) == 3.0
    c.cerrar()
    assert c.por_tramo["salida"] == 0.0


def test_el_cronometro_SIGUE_siendo_un_apagado():
    c = M.Cronometro()
    c.punto()
    c.pedir(15)
    with pytest.raises(ApagadoSolicitado):
        c.punto()
    with pytest.raises(ApagadoSolicitado):
        c.dormir(30)


# ============================== NO DESPLEGADO ==============================
def test_el_instalador_de_daemons_NO_incluye_al_observador():
    """Habilitar el servicio es el paso 8 de §20.0 y lo decide un humano. El
    plist vive fuera de `launchd-daemons/` para que correr el instalador de
    los otros servicios no lo arrastre."""
    daemons = os.path.join(RAIZ, "deploy", "launchd-daemons")
    assert not any("bot3" in n.lower() for n in os.listdir(daemons))
    for nombre in ("instalar.sh", "desinstalar.sh"):
        with open(os.path.join(daemons, nombre), encoding="utf-8") as fh:
            assert "bot3" not in fh.read().lower()
