"""Observador Bot3.v13 — gates del WRAPPER y del árbol de procesos (§20.4,
§20.6.2, §20.6.3, bloque 4).

Procesos REALES: cada gate hace `fork`, mata con señales de verdad y comprueba
por PID que no quedó nadie. Nada se infiere de la ausencia de un log.

Gates de §20.8 que se ejercen acá: 47bis (lado wrapper), 47quater, 48 (señales
reales), 48bis (hasta el bloqueo; la acreditación es de la segunda mitad) y
48octies en su integración con el wrapper.
"""
import json
import os
import signal
import subprocess
import sys
import time

import pytest

import bot3_servicio_util as U
from modules.bot3.observador import contrato as C
from modules.bot3.observador import daemon as D
from modules.bot3.observador import diagnostico as G
from modules.bot3.observador import estado as E
from modules.bot3.observador import proceso as P
from modules.bot3.observador import servicio as SV
from modules.bot3.observador import silencio as SIL
from modules.bot3.observador import supervision as SUP
from modules.bot3.observador import transporte as TR
from modules.bot3.observador import wrapper as W

AQUI = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(AQUI, "bot3_servicio_driver.py")


def esperar(cond, plazo=15.0, paso=0.02):
    fin = time.monotonic() + plazo
    while time.monotonic() < fin:
        valor = cond()
        if valor:
            return valor
        time.sleep(paso)
    return cond()


def muerto(pid) -> bool:
    """Ni vivo ni ZOMBI: un zombi sigue teniendo entrada de PID."""
    return esperar(lambda: not P.vivo(pid), plazo=10.0)


def diag(m):
    return G.leer_diagnostico(m["estado"])


def fallo(m) -> str:
    return os.path.join(m["estado"], C.ARCHIVO_FALLO_CERRADO)


def wrapper_en_proceso(m, arrancar, **kw):
    return W.correr(m["raiz"], arrancar=arrancar, instalar_senales=False,
                    reloj_ms=U.reloj_de(m), **kw)


def lanzar_driver(m, deadline=None):
    args = [sys.executable, DRIVER, m["raiz"], m["repo"], str(m["ahora"])]
    if deadline is not None:
        args.append(str(deadline))
    return subprocess.Popen(args, stderr=subprocess.PIPE)


def arbol_de(m, generacion=None):
    """El árbol que el sidecar registra, con el trabajador ya publicado."""
    def leer():
        try:
            s = SUP.leer_supervision(m["estado"])
        except (SUP.SupervisionInvalida, ValueError):
            return None
        if s is None or s.get("trabajador") is None:
            return None
        if generacion is not None \
                and s["trabajador"]["generacion"] < generacion:
            return None
        return s
    return esperar(leer)


def marcar(m, nombre):
    open(os.path.join(m["exterior"], nombre), "w").close()


def ciclos(m) -> int:
    ruta = os.path.join(m["exterior"], "CICLOS")
    return len(open(ruta).readlines()) if os.path.exists(ruta) else 0


# ============================ gate 47quater ================================
def test_g47quater_salida_0_no_escribe_nada_y_retira_el_sidecar(tmp_path):
    m = U.activar(tmp_path)
    visto = str(tmp_path / "sidecar.json")

    def arrancar():
        # el daemon ya corre: el sidecar tiene que ser DURABLE desde antes
        with open(SUP.ruta_supervision(m["estado"]), "rb") as a, \
                open(visto, "wb") as b:
            b.write(a.read())
        return 0
    assert wrapper_en_proceso(m, arrancar) == 0
    assert not os.path.exists(fallo(m))
    assert not os.path.exists(SUP.ruta_supervision(m["estado"]))
    s = json.load(open(visto))
    # topología: el daemon lidera SU grupo y el wrapper queda afuera, así que
    # el `killpg` del wrapper no lo alcanza a él mismo
    assert s["wrapper"]["pid"] == os.getpid()
    assert s["daemon"]["pgid"] == s["daemon"]["pid"] != os.getpgid(0)
    assert muerto(s["daemon"]["pid"])


@pytest.mark.parametrize("salida,codigo,crudo,del_wrapper", [
    (1, 1, 1, 0),
    (42, 1, 42, 0),
    (137, 1, 137, 0),          # salió 137 POR SU CUENTA: no es un SIGKILL
    (2, 2, 2, W.SALIDA_REINTENTO),
])
def test_g47quater_salida_sin_diagnostico(tmp_path, salida, codigo, crudo,
                                          del_wrapper):
    m = U.activar(tmp_path)
    assert wrapper_en_proceso(m, lambda: salida) == del_wrapper
    d = diag(m)
    assert d["motivo"] == G.MOTIVO_SIN_DIAGNOSTICO
    assert (d["codigo"], d["estado_crudo"]) == (codigo, crudo)
    assert d["transitorios"] == (1 if codigo == 2 else 0)
    assert not os.path.exists(SUP.ruta_supervision(m["estado"]))


@pytest.mark.parametrize("senal", [signal.SIGKILL, signal.SIGSEGV,
                                   signal.SIGTERM])
def test_g47quater_muerte_por_SENAL_clasifica_1_no_137(tmp_path, senal):
    """El wrapper lee el estado de ESPERA, no `128 + N`: `motivo: senal`,
    `codigo: 1`, `senal: N`. Bloquea — un `SIGKILL` es el `ExitTimeOut`
    vencido o un OOM, y reintentarlo repetiría la misma muerte."""
    m = U.activar(tmp_path)

    def arrancar():
        if senal != signal.SIGKILL:         # `SIGKILL` no admite manejador
            signal.signal(senal, signal.SIG_DFL)
        os.kill(os.getpid(), senal)
        time.sleep(30)
    if sys.platform == "darwin" and senal == signal.SIGSEGV:
        # macOS genera un informe de cierre por cada SIGSEGV real. Simular
        # solo su estado de waitpid, sin core. SIGKILL y SIGTERM siguen
        # recorriendo el wrapper completo con procesos reales.
        estado = int(senal)
        assert os.WIFSIGNALED(estado) and os.WTERMSIG(estado) == senal
        assert W.clasificar(m["estado"], m["identidad"], estado,
                            antes=None, ahora=m["ahora"]) == 0
    else:
        assert wrapper_en_proceso(m, arrancar) == 0
    d = diag(m)
    assert d["motivo"] == G.MOTIVO_SENAL and d["codigo"] == 1
    assert d["senal"] == int(senal) and d["estado_crudo"] == -int(senal)
    assert d["transitorios"] == 0


def test_g47quater_la_cola_de_stderr_viaja_en_el_documento(tmp_path):
    m = U.activar(tmp_path)
    with open(m["stderr"], "w") as fh:
        fh.write("ruido viejo\n" * 2000 + "Traceback: lo último que dijo\n")
    assert wrapper_en_proceso(m, lambda: 1) == 0
    d = diag(m)
    assert d["traceback"].endswith("Traceback: lo último que dijo")
    assert len(d["traceback"].encode()) <= W.COLA_STDERR
    # y sin archivo de stderr el documento igual VALIDA
    m2 = U.activar(tmp_path / "otro")
    assert wrapper_en_proceso(m2, lambda: 1) == 0
    assert "traceback" not in diag(m2)


# ============================== gate 47bis =================================
def test_g47bis_el_diagnostico_del_DAEMON_se_respeta(tmp_path):
    """`1` con diagnóstico válido: el wrapper no escribe nada y sale `0`."""
    m = U.activar(tmp_path)

    def arrancar():
        G.publicar_diagnostico(m["estado"], G.diagnostico(
            m["identidad"], G.MOTIVO_EXCEPCION, 1, 10, excepcion="EIO"))
        return 1
    assert wrapper_en_proceso(m, arrancar) == 0
    d = diag(m)
    assert d["motivo"] == G.MOTIVO_EXCEPCION and d["excepcion"] == "EIO"


def test_g47bis_la_serie_AVANZA_aunque_el_daemon_no_alcance_a_escribir(
        tmp_path):
    """Una salida `2` sin diagnóstico NUEVO no puede confundirse con la del
    intento anterior: si el wrapper diera por bueno el documento viejo, el
    contador no avanzaría y la cota de `MAX_TRANSITORIOS` no existiría."""
    m = U.activar(tmp_path)
    series = []
    for _ in range(C.MAX_TRANSITORIOS):
        assert wrapper_en_proceso(m, lambda: 2) == W.SALIDA_REINTENTO
        series.append(diag(m)["transitorios"])
    assert series == list(range(1, C.MAX_TRANSITORIOS + 1))
    # y el arranque REAL siguiente la escala y bloquea (§20.6.4)
    assert U.correr(m, fetch=U.fetch_prohibido)[0] == 1
    assert diag(m)["motivo"] == G.MOTIVO_TRANSITORIOS

    # cuando el daemon SÍ contó, el wrapper no cuenta dos veces
    m2 = U.activar(tmp_path / "otro")

    def arrancar():
        previo = G.leer_diagnostico(m2["estado"])
        G.publicar_diagnostico(m2["estado"], G.diagnostico(
            m2["identidad"], G.MOTIVO_EXCEPCION, 2, 10,
            transitorios=(previo["transitorios"] if previo else 0) + 1,
            excepcion="EBUSY"))
        return 2
    for esperado in (1, 2, 3):
        assert wrapper_en_proceso(m2, arrancar) == W.SALIDA_REINTENTO
        assert diag(m2)["transitorios"] == esperado
        assert diag(m2)["motivo"] == G.MOTIVO_EXCEPCION


def test_g47bis_un_transitorio_que_termina_en_cerrado_se_ARCHIVA(tmp_path):
    m = U.activar(tmp_path)
    assert wrapper_en_proceso(m, lambda: 2) == W.SALIDA_REINTENTO
    assert wrapper_en_proceso(m, lambda: 1) == 0
    d = diag(m)
    assert d["codigo"] == 1 and d["transitorios"] == 0
    carpeta = os.path.join(m["estado"], G.CARPETA_DIAGNOSTICOS)
    assert len(os.listdir(carpeta)) == 1


@pytest.mark.parametrize("salida", [1, 2, 42, "senal"])
def test_g47bis_un_diagnostico_que_YA_bloquea_no_se_pisa(tmp_path, salida):
    """Es la causa raíz. Lo que pase después es consecuencia."""
    m = U.activar(tmp_path)
    G.publicar_diagnostico(m["estado"], G.diagnostico(
        m["identidad"], G.MOTIVO_EXCEPCION, 1, 10, excepcion="la original"))
    crudo = open(fallo(m), "rb").read()

    def arrancar():
        if salida == "senal":
            os.kill(os.getpid(), signal.SIGKILL)
        return salida
    assert wrapper_en_proceso(m, arrancar) == 0
    assert open(fallo(m), "rb").read() == crudo


@pytest.mark.parametrize("basura", ["ajeno", b"{roto", b"{}"])
@pytest.mark.parametrize("salida", [1, 2, "senal"])
def test_g47bis_uno_ILEGIBLE_o_AJENO_no_se_toca_ni_se_traduce(tmp_path,
                                                              basura, salida):
    """Sin un diagnóstico válido no hay nada que justifique traducir a `0`, y
    reemplazarlo destruiría la evidencia de que algo mezcló dos estados: el
    wrapper sale ≠ 0 y el loop es el síntoma."""
    m = U.activar(tmp_path)
    if basura == "ajeno":
        G.publicar_diagnostico(m["estado"], G.diagnostico(
            dict(m["identidad"], cohorte="otra"), G.MOTIVO_SENAL, 1, 10,
            senal=9))
    else:
        open(fallo(m), "wb").write(basura)
    crudo = open(fallo(m), "rb").read()

    def arrancar():
        if salida == "senal":
            os.kill(os.getpid(), signal.SIGKILL)
        return salida
    assert wrapper_en_proceso(m, arrancar) == W.SALIDA_SIN_REGISTRO
    assert open(fallo(m), "rb").read() == crudo


def test_g47quater_el_wrapper_que_NO_puede_escribir_sale_distinto_de_0(
        tmp_path):
    """Ningún documento —no puede haberlo— y salida ≠ 0: el reinicio repetido
    es la señal más ruidosa disponible, y mejor que un silencio que parece
    éxito."""
    m = U.activar(tmp_path)

    def arrancar():
        os.chmod(m["estado"], 0o500)        # el estado deja de ser escribible
        return 1
    try:
        assert wrapper_en_proceso(m, arrancar) == W.SALIDA_SIN_REGISTRO
        assert not os.path.exists(fallo(m))
    finally:
        os.chmod(m["estado"], 0o700)


def test_g47quater_error_INTERNO_del_wrapper(tmp_path, monkeypatch):
    """Un bug del wrapper no se arregla reintentando: `motivo: wrapper`,
    `codigo: 1`, sale `0`. Y no deja un daemon corriendo sin supervisor."""
    m = U.activar(tmp_path)
    pid = str(tmp_path / "daemon.pid")

    def arrancar():
        open(pid, "w").write(str(os.getpid()))
        time.sleep(60)
        return 0

    def roto(_pid):
        esperar(lambda: os.path.exists(pid) and open(pid).read())
        raise RuntimeError("un bug del wrapper")
    monkeypatch.setattr(P, "esperar_sin_recolectar", roto)
    assert wrapper_en_proceso(m, arrancar) == 0
    d = diag(m)
    assert d["motivo"] == G.MOTIVO_WRAPPER and d["codigo"] == 1
    assert "un bug del wrapper" in d["traceback"]
    assert muerto(int(open(pid).read()))


def test_g47quater_sin_acta_no_hay_identidad_ni_documento(tmp_path):
    m = U.activar(tmp_path)
    os.unlink(m["acta_ruta"])
    lanzado = str(tmp_path / "lanzado")
    assert wrapper_en_proceso(
        m, lambda: open(lanzado, "w").close() or 0) == W.SALIDA_SIN_REGISTRO
    assert not os.path.exists(lanzado) and not os.path.exists(fallo(m))


# ============================== gate 48octies ==============================
def test_g48octies_un_segundo_wrapper_con_la_corrida_SANA_no_barre_nada(
        tmp_path):
    m = U.activar(tmp_path)
    lanzado = str(tmp_path / "lanzado")
    with SUP.Lock(m["lock_supervisor"]):                # el supervisor sano
        G.publicar_diagnostico(m["estado"], G.diagnostico(
            m["identidad"], G.MOTIVO_EXCEPCION, 2, 10, transitorios=1,
            excepcion="EBUSY"))
        antes = U.bytes_de(m["raiz"])
        assert wrapper_en_proceso(
            m, lambda: open(lanzado, "w").close() or 0) == 0
        assert U.bytes_de(m["raiz"]) == antes
    assert not os.path.exists(lanzado)


def test_g48octies_nivel_2_el_killpg_alcanza_al_trabajador_COLGADO(tmp_path):
    """`SIGKILL` al daemon con un hijo bloqueado: no hay EOF que lo despierte,
    y solo el `killpg` del wrapper lo alcanza. Al final: nadie vivo, nadie
    zombi, y el sidecar retirado."""
    m = U.activar(tmp_path)
    nieto = str(tmp_path / "nieto.pid")

    def arrancar():
        hijo = os.fork()
        if hijo == 0:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            time.sleep(120)                  # «bloqueado en DNS»
            os._exit(0)
        open(nieto, "w").write(f"{hijo} {os.getpid()}")
        os.kill(os.getpid(), signal.SIGKILL)
    assert wrapper_en_proceso(m, arrancar) == 0
    hijo, daemon = map(int, open(nieto).read().split())
    assert muerto(hijo) and muerto(daemon)
    assert not P.grupo_vivo(daemon)
    assert diag(m)["motivo"] == G.MOTIVO_SENAL
    assert not os.path.exists(SUP.ruta_supervision(m["estado"]))


def test_g48octies_el_trabajador_NO_hereda_el_singleton(tmp_path):
    """Pendiente explícito de la auditoría del bloque 2: el trabajador cierra
    los descriptores heredados que no le corresponden. Si se llevara el
    `flock` del daemon, un trabajador huérfano mantendría `observador.lock`
    tomado y ningún daemon podría volver a arrancar."""
    m = U.activar(tmp_path)
    pids = str(tmp_path / "pids")
    padre = os.fork()
    if padre == 0:                                      # un «daemon»
        try:
            os.setpgid(0, 0)
            with E.Singleton(m["singleton"]):
                canal = TR.Canal(lambda r, w: time.sleep(120) or 0)
                t = canal.asegurar()
                open(pids, "w").write(str(t.pid))
                time.sleep(120)
        finally:
            os._exit(0)
    try:
        trabajador = int(esperar(
            lambda: os.path.exists(pids) and open(pids).read()))
        with pytest.raises(E.SingletonTomado):
            with E.Singleton(m["singleton"]):
                pass
        os.kill(padre, signal.SIGKILL)                  # muere el daemon
        os.waitpid(padre, 0)
        assert P.vivo(trabajador)                       # el huérfano sigue
        with E.Singleton(m["singleton"]):               # y el lock está LIBRE
            pass
    finally:
        P.matar_grupo(padre, signal.SIGKILL)
    assert muerto(trabajador)


# ================= árbol completo: wrapper + daemon + trabajador ===========
def test_g48_SIGTERM_al_wrapper_apaga_el_arbol_en_orden(tmp_path):
    """La señal llega al wrapper, que la REENVÍA: el daemon termina en un
    punto seguro y sale `0`, el trabajador se va por EOF, y no queda nadie."""
    m = U.activar(tmp_path)
    proc = lanzar_driver(m)
    try:
        s = arbol_de(m)
        assert s, proc.stderr.read().decode()
        assert s["wrapper"]["pid"] == proc.pid
        assert P.pgid_de(s["trabajador"]["pid"]) == s["daemon"]["pgid"]
        assert esperar(lambda: ciclos(m) >= 2)
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=20) == 0
    finally:
        proc.kill()
    for rama in ("daemon", "trabajador"):
        assert muerto(s[rama]["pid"])
    assert not P.grupo_vivo(s["daemon"]["pgid"])
    assert not os.path.exists(SUP.ruta_supervision(m["estado"]))
    assert diag(m) is None
    # el estado quedó consistente y el arranque siguiente continúa
    assert U.correr(m)[0] == 0


def test_g48_SIGTERM_dentro_de_una_peticion_COLGADA(tmp_path):
    """El trabajador no responde. El proceso sale dentro de UN deadline —que
    mata al trabajador y cuenta como intento—, no después de agotar los cinco
    intentos con sus esperas."""
    m = U.activar(tmp_path)
    proc = lanzar_driver(m, deadline=1500)
    try:
        s = arbol_de(m)
        assert s and esperar(lambda: ciclos(m) >= 1)
        marcar(m, "COLGAR")
        time.sleep(0.4)                     # ya hay un pedido sin respuesta
        t0 = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=20) == 0
        assert time.monotonic() - t0 < 4.0, "esperó más de un deadline"
    finally:
        proc.kill()
    assert muerto(s["daemon"]["pid"]) and muerto(s["trabajador"]["pid"])
    assert not P.grupo_vivo(s["daemon"]["pgid"])
    assert diag(m) is None


def test_g48octies_el_sidecar_sigue_a_la_generacion_VIVA(tmp_path):
    """Tras un respawn por deadline, el trabajador registrado es el NUEVO,
    leído desde otro proceso. Si no, el barrido diferido dejaría vivo
    justamente al trabajador colgado."""
    m = U.activar(tmp_path)
    proc = lanzar_driver(m, deadline=400)
    try:
        primera = arbol_de(m)
        assert primera and primera["trabajador"]["generacion"] == 1
        marcar(m, "COLGAR")
        segunda = arbol_de(m, generacion=2)
        assert segunda, "no hubo respawn"
        assert segunda["trabajador"]["pid"] != primera["trabajador"]["pid"]
        assert P.coincide(segunda["trabajador"],
                          P.identidad_de(segunda["trabajador"]["pid"]))
        assert muerto(primera["trabajador"]["pid"])     # matado y recolectado
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=20) == 0
    finally:
        proc.kill()
    assert not P.grupo_vivo(primera["daemon"]["pgid"])


def test_g48_la_red_caida_no_tumba_al_daemon(tmp_path):
    """Con el exchange inalcanzable, cada ciclo queda «sin reloj» y espera la
    cadencia siguiente. No es un error y no deja diagnóstico."""
    m = U.activar(tmp_path)
    marcar(m, "FALLAR")
    proc = lanzar_driver(m)
    try:
        assert arbol_de(m)
        # el primer ciclo agota los cinco intentos con su backoff real
        assert esperar(lambda: ciclos(m) >= 1, plazo=40.0)
        assert "sin reloj" in open(os.path.join(m["exterior"],
                                                "CICLOS")).readline()
        assert proc.poll() is None                      # sigue vivo
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=40) == 0
    finally:
        proc.kill()
    assert diag(m) is None


def test_g48octies_matar_al_wrapper_NO_reinicia(tmp_path):
    """Nivel 3. Tras el `SIGKILL` al wrapper, el siguiente adquiere el lock,
    barre —cero vivos, cero zombis—, deja `supervisor_interrumpido` con
    `codigo: 1`, y NO lanza ningún daemon. El estado queda recuperable y la
    reanudación exige a un humano."""
    m = U.activar(tmp_path)
    proc = lanzar_driver(m)
    try:
        s = arbol_de(m)
        assert s and esperar(lambda: ciclos(m) >= 1)
        proc.kill()                                     # SIGKILL al wrapper
        proc.wait(timeout=10)
    finally:
        proc.kill()
    assert P.vivo(s["daemon"]["pid"]), "el daemon tenía que quedar huérfano"
    lanzado = str(tmp_path / "lanzado")
    assert wrapper_en_proceso(m, lambda: open(lanzado, "w").close() or 0) == 0
    assert not os.path.exists(lanzado), "la muerte del supervisor no reinicia"
    assert muerto(s["daemon"]["pid"]) and muerto(s["trabajador"]["pid"])
    assert not P.grupo_vivo(s["daemon"]["pgid"])
    d = diag(m)
    assert d["motivo"] == G.MOTIVO_SUPERVISOR and d["codigo"] == 1
    assert d["supervision_checksum"] == s["checksum"] or \
        d["supervision_checksum"] == SUP._sellar(
            {k: v for k, v in s.items() if k != "checksum"})["checksum"]
    assert not os.path.exists(SUP.ruta_supervision(m["estado"]))

    # sin acreditación NO vuelve a correr: el daemon real bloquea en el paso 3
    def arrancar():
        return SV.correr(m["raiz"], repo=m["repo"], fetch=U.fetch_prohibido,
                         reloj_ms=U.reloj_de(m))
    crudo = open(fallo(m), "rb").read()
    almacenes = U.almacenes_de(m)
    assert wrapper_en_proceso(m, arrancar) == 0         # traduce 1 → 0
    assert open(fallo(m), "rb").read() == crudo
    assert U.almacenes_de(m) == almacenes

    # y el estado ES recuperable: retirado el diagnóstico —lo que hará la
    # acreditación de §20.6.5—, el arranque continúa sin pérdida
    G.archivar_diagnostico(m["estado"], d)
    assert U.correr(m)[0] == 0


# ================================ gate 48bis ===============================
def test_g48bis_la_evidencia_de_silencio_sobrevive_a_un_SIGKILL(tmp_path):
    """Con observaciones acumuladas y la señal aplicada DESPUÉS de la unidad
    de silencio y ANTES del primer lote: (0) el árbol queda limpio, (1) el
    sidecar en disco conserva el acumulado y valida, (2) la clasificación NO
    se debilita —`senal`, `codigo: 1`, y el arranque siguiente BLOQUEA—.

    El punto (3), reanudar por acreditación humana, es de la segunda mitad."""
    m = U.activar(tmp_path)
    ruta_s = os.path.join(m["estado"], C.ARCHIVO_SILENCIO)
    # la vela H4 siguiente ya es EXIGIBLE y no llega: hay observación probatoria
    ultimo_h4 = U.T0 + ((m["n15"] * U.DUR) // U.DUR4 + 1) * U.DUR4
    base = ultimo_h4 + 2 * U.DUR4 + C.MARGEN_CIERRE_MS + 1
    reloj = {"t": base}

    def fetch(url, params):
        if url == C.ENDPOINT_TIME:
            reloj["t"] += C.CADENCIA_MS
            return {"serverTime": reloj["t"]}
        return []
    assert U.correr(m, fetch=fetch, ciclos=3)[0] == 0   # acumula evidencia

    def cargar():
        return SIL.Silencio.cargar(ruta_s, m["identidad"]["cohorte"],
                                   m["identidad"]["contrato"],
                                   m["identidad"]["commit"])
    antes = cargar()
    assert antes.entradas, "el escenario tenía que producir observaciones"
    acumulado = {k: SIL.acumulado(e["observaciones"])
                 for k, e in antes.entradas.items()}
    assert max(acumulado.values()) > 0
    n_obs = {k: len(e["observaciones"]) for k, e in antes.entradas.items()}

    def arrancar():
        def morir(*a, **k):                 # justo tras la unidad de silencio
            os.kill(os.getpid(), signal.SIGKILL)
        D.avanzar_lotes = morir
        real = D.emitir_huecos_locales
        vistos = {"n": 0}

        def huecos(*a, **k):
            vistos["n"] += 1
            if vistos["n"] >= 2:            # 1ª: replay; 2ª: dentro del ciclo
                morir()
            return real(*a, **k)
        D.emitir_huecos_locales = huecos
        return SV.correr(m["raiz"], repo=m["repo"], fetch=fetch,
                         reloj_ms=U.reloj_de(m), monotonic=U.RelojSalton(),
                         instalar_senales=False)
    assert wrapper_en_proceso(m, arrancar) == 0

    # (1) almacenamiento: el sidecar tiene MÁS, no menos, y valida
    despues = cargar()
    for k, n in n_obs.items():
        assert len(despues.entradas[k]["observaciones"]) == n + 1
        assert SIL.acumulado(despues.entradas[k]["observaciones"]) \
            >= acumulado[k]
    # (2) la clasificación no se debilita
    d = diag(m)
    assert (d["motivo"], d["codigo"], d["senal"]) == (G.MOTIVO_SENAL, 1, 9)
    crudo = open(ruta_s, "rb").read()
    assert U.correr(m, fetch=U.fetch_prohibido)[0] == 1          # BLOQUEA
    assert open(ruta_s, "rb").read() == crudo


# ============ 48octies: acreditación seguida de un arranque REAL ===========
def test_g48octies_tras_ACREDITAR_el_wrapper_arranca_un_daemon_de_verdad(
        tmp_path):
    """El deadlock de rev.31: con la interrupción ya diagnosticada y
    acreditada, el wrapper siguiente NO vuelve a diagnosticarla — lanza un
    daemon, que corre ciclos."""
    from modules.bot3.observador import acreditar as AR
    m = U.activar(tmp_path)
    proc = lanzar_driver(m)
    try:
        s = arbol_de(m)
        assert s and esperar(lambda: ciclos(m) >= 1)
        proc.kill()
        proc.wait(timeout=10)
    finally:
        proc.kill()
    # el siguiente barre y registra; el de después NO reinicia por su cuenta
    assert wrapper_en_proceso(m, lambda: 0) == 0
    d = diag(m)
    assert d["motivo"] == G.MOTIVO_SUPERVISOR
    hechos = ciclos(m)
    proc = lanzar_driver(m)
    assert proc.wait(timeout=30) == 0                    # bloqueado: 1 → 0
    assert ciclos(m) == hechos and diag(m) == d
    assert not os.path.exists(SUP.ruta_supervision(m["estado"]))

    AR.acreditar(m["raiz"], d["checksum"], "hugo",
                 "reinicio del host durante una actualización")
    assert diag(m) is None

    proc = lanzar_driver(m)
    try:
        s2 = arbol_de(m)
        assert s2, proc.stderr.read().decode()
        assert s2["daemon"]["pid"] != s["daemon"]["pid"]
        assert esperar(lambda: ciclos(m) >= hechos + 2)  # corre de verdad
        assert diag(m) is None                           # y no rediagnostica
        proc.send_signal(signal.SIGTERM)
        assert proc.wait(timeout=20) == 0
    finally:
        proc.kill()
    assert muerto(s2["daemon"]["pid"]) and muerto(s2["trabajador"]["pid"])
    assert not os.path.exists(SUP.ruta_supervision(m["estado"]))
    # el registro del acto quedó, y la interrupción archivada con él
    carpeta = sorted(os.listdir(os.path.join(m["estado"],
                                             G.CARPETA_DIAGNOSTICOS)))
    assert any(n.startswith("acreditacion.") for n in carpeta)
    assert any(n.startswith("fallo_cerrado.") for n in carpeta)


# ===== 48: una señal llegada ANTES de que el daemon instale su apagado =====
def _daemon_que_avisa(marca):
    """Lo PRIMERO que hace `servicio.correr`: instalar su apagado. Después
    espera, como un daemon en su cadencia."""
    from modules.bot3.observador.apagado import Apagado

    def arrancar():
        a = Apagado()
        a.instalar()
        fin = time.monotonic() + 8
        while time.monotonic() < fin and not a.pedido():
            time.sleep(0.005)
        with open(marca, "w") as fh:
            fh.write("visto" if a.pedido() else "PERDIDO")
        return 0
    return arrancar


@pytest.mark.parametrize("cuando", ["antes_de_lanzar", "recien_lanzado"])
def test_g48_un_SIGTERM_durante_el_handshake_NO_se_pierde(tmp_path,
                                                          monkeypatch,
                                                          cuando):
    """El daemon nace con los manejadores del wrapper, y recién después
    instala los suyos. Un `SIGTERM` reenviado en esa ventana caía en el
    manejador heredado, que lo descartaba: el apagado se perdía entero y solo
    lo terminaba el `SIGKILL` de launchd, que es una interrupción del
    supervisor y exige acreditación humana."""
    m = U.activar(tmp_path)
    marca = str(tmp_path / "marca")
    real = SUP.lanzar_daemon

    def lanzar(*a, **k):
        if cuando == "antes_de_lanzar":
            os.kill(os.getpid(), signal.SIGTERM)
            return real(*a, **k)
        registro = real(*a, **k)
        # el hijo todavía no corrió ni una línea propia
        os.kill(os.getpid(), signal.SIGTERM)
        return registro
    pid = os.fork()
    if pid == 0:
        try:
            SUP.lanzar_daemon = lanzar
            os._exit(W.correr(m["raiz"], arrancar=_daemon_que_avisa(marca),
                              reloj_ms=U.reloj_de(m)))
        except BaseException:                           # noqa: BLE001
            os._exit(99)
    t = time.monotonic()
    _, estado = os.waitpid(pid, 0)
    assert os.WIFEXITED(estado) and os.WEXITSTATUS(estado) == 0
    assert open(marca).read() == "visto"
    assert time.monotonic() - t < 4                     # y sale AL INSTANTE
    assert diag(m) is None
    assert not os.path.exists(SUP.ruta_supervision(m["estado"]))


def test_g48_la_señal_heredada_la_recoge_el_apagado_al_instalarse():
    """En un proceso aparte: la marca es global del proceso."""
    pid = os.fork()
    if pid == 0:
        try:
            from modules.bot3.observador import apagado as AP
            limpio = AP.Apagado()
            limpio.instalar()
            assert not limpio.pedido()                  # sin herencia, nada
            AP.heredar(signal.SIGTERM)
            a = AP.Apagado()
            assert not a.pedido()                       # solo al INSTALAR
            a.instalar()
            assert a.pedido() and a.senal == signal.SIGTERM
            with pytest.raises(AP.ApagadoSolicitado):
                a.punto()
            os._exit(0)
        except BaseException:                           # noqa: BLE001
            os._exit(1)
    assert os.WEXITSTATUS(os.waitpid(pid, 0)[1]) == 0


def test_g48_el_wrapper_NO_hereda_señales_de_si_mismo(tmp_path):
    """El manejador distingue al hijo por PID: en el propio wrapper una señal
    se reenvía, no se guarda para un apagado que el wrapper no tiene."""
    from modules.bot3.observador import apagado as AP
    s = W._Senales()
    s._atender(signal.SIGTERM, None)
    assert s.pedida == signal.SIGTERM and AP._HEREDADA is None
