"""Observador Bot3.v13 — el wrapper: supervisa, clasifica y traduce (§20.6.2).

Es el proceso que launchd ejecuta. Existe porque `KeepAlive.SuccessfulExit =
false` reinicia ante CUALQUIER salida no cero: para launchd, un fallo cerrado
(`1`) y un transitorio (`2`) son lo mismo. El daemon sigue emitiendo `0/1/2`
—la taxonomía que un operador lee— y este proceso traduce:

| salida del daemon | qué hace el wrapper | launchd |
|---|---|---|
| `0` | sale `0` | no reinicia |
| `1` con diagnóstico válido | sale `0` | no reinicia |
| `1` sin diagnóstico | lo escribe (`sin_diagnostico`) y sale `0` | no reinicia |
| `2` | sale ≠ `0` | reinicia, hasta `MAX_TRANSITORIOS` |
| no puede dejar registro | sale ≠ `0` | reinicia: el loop ES el síntoma |

Además es el dueño del ÁRBOL de procesos: toma `supervisor.lock`, registra al
daemon antes de dejarlo correr, y cuando termina barre lo que quede de su
grupo. No está en ese grupo, así que su `killpg` no lo alcanza.

Nunca es un script de shell leyendo `$?`: con `128 + N` no se distingue un
`SIGKILL` de un daemon que salió `137` por su cuenta. Lee el ESTADO DE ESPERA.
"""
from __future__ import annotations

import os
import signal
import sys
import time
import traceback

from . import apagado as AP
from . import acta as A
from . import contrato as C
from . import diagnostico as G
from . import proceso as P
from . import supervision as SUP

SALIDA_OK = 0
SALIDA_REINTENTO = 2          # el daemon salió `2`: launchd reinicia
SALIDA_SIN_REGISTRO = 3       # no se pudo dejar un diagnóstico válido

COLA_STDERR = 4000            # bytes
PLAZO_BARRIDO_S = 5.0

AUSENTE, VALIDO, AJENO, CORRUPTO = "ausente", "valido", "ajeno", "corrupto"


def ahora_ms() -> int:
    return int(time.time() * 1000)


# --------------------------------------------------------------------------
# qué hay hoy en `fallo_cerrado.json`
# --------------------------------------------------------------------------
def leer_vigente(estado_dir: str, identidad: dict) -> tuple[str, dict | None]:
    ruta = os.path.join(estado_dir, C.ARCHIVO_FALLO_CERRADO)
    if not os.path.exists(ruta):
        return AUSENTE, None
    try:
        cuerpo = G.validar_diagnostico(G._leer_json(ruta), ruta)
    except (G.DocumentoInvalido, ValueError):
        return CORRUPTO, None
    if any(cuerpo.get(k) != identidad.get(k)
           for k in ("cohorte", "contrato", "commit")):
        return AJENO, None
    return VALIDO, cuerpo


def cola_de(ruta: str | None) -> str | None:
    """La cola de `stderr` del daemon. Es texto para el operador y no decide
    nada, así que cualquier problema al leerla es simplemente «no hay cola»."""
    if not ruta:
        return None
    try:
        with open(ruta, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - COLA_STDERR))
            texto = fh.read().decode("utf-8", "replace").strip()
    except OSError:
        return None
    return texto or None


# --------------------------------------------------------------------------
# §20.6.3 — tabla de clasificación, congelada
# --------------------------------------------------------------------------
def clasificar(estado_dir: str, identidad: dict, estado_espera: int,
               antes: str | None, ahora: int,
               cola: str | None = None) -> int:
    """Deja en disco lo que corresponde al estado de espera del daemon y
    devuelve la salida del WRAPPER.

    `antes` es el checksum del diagnóstico que había al LANZAR. Sin él, una
    salida `2` de un daemon que no alcanzó a escribir se confundiría con la
    del intento anterior: el contador no avanzaría y la cota de
    `MAX_TRANSITORIOS` dejaría de existir.

    Regla común a todas las filas: un diagnóstico que YA bloquea, uno ilegible
    o uno de otra identidad NO se sobrescriben. El primero es la causa raíz;
    los otros dos, evidencia de que algo mezcló o rompió el estado. Y sin
    poder reemplazarlos no hay diagnóstico válido que justifique traducir a
    `0`."""
    if os.WIFSIGNALED(estado_espera):
        senal = os.WTERMSIG(estado_espera)
        salida = None
    elif os.WIFEXITED(estado_espera):
        senal = None
        salida = os.WEXITSTATUS(estado_espera)
    else:                                               # pragma: no cover
        raise RuntimeError(f"estado de espera no terminal: {estado_espera}")
    if salida == 0:
        return SALIDA_OK
    clase, vigente = leer_vigente(estado_dir, identidad)
    if clase in (AJENO, CORRUPTO):
        return SALIDA_SIN_REGISTRO
    if clase == VALIDO and vigente["codigo"] == 1:
        # El del daemon —o el que ya bloqueaba el arranque—: se conserva.
        return SALIDA_OK
    # Desde acá: no hay diagnóstico, o hay uno transitorio de ESTA cohorte.
    serie = vigente["transitorios"] if vigente is not None else 0
    if senal is not None:
        # Muerte por señal clasifica `1` y no `2`: un `SIGKILL` es el
        # `ExitTimeOut` vencido o un OOM, y reintentarlo repetiría la muerte.
        cuerpo = G.diagnostico(identidad, G.MOTIVO_SENAL, 1, ahora,
                               senal=senal, estado_crudo=-senal)
    elif salida == 2:
        if vigente is not None and vigente["checksum"] != antes:
            return SALIDA_REINTENTO                     # el daemon ya contó
        cuerpo = G.diagnostico(identidad, G.MOTIVO_SIN_DIAGNOSTICO, 2, ahora,
                               transitorios=serie + 1, estado_crudo=2,
                               traceback=cola)
    else:
        cuerpo = G.diagnostico(identidad, G.MOTIVO_SIN_DIAGNOSTICO, 1, ahora,
                               estado_crudo=salida, traceback=cola)
    if vigente is not None and cuerpo["codigo"] == 1:
        # Una serie transitoria que termina en fallo cerrado se ARCHIVA antes
        # de publicar: el rastro de los reintentos es dato operacional.
        G.archivar_diagnostico(estado_dir, vigente)
    G.publicar_diagnostico(estado_dir, cuerpo)
    return SALIDA_REINTENTO if cuerpo["codigo"] == 2 else SALIDA_OK


def registrar_error_interno(estado_dir: str, identidad: dict,
                            exc: BaseException, ahora: int) -> int:
    """Un bug del wrapper no se arregla reintentando: `motivo: wrapper`,
    `codigo: 1`, y sale `0`. Si ni eso se puede escribir, no hay documento
    —no puede haberlo— y sale ≠ `0`."""
    clase, vigente = leer_vigente(estado_dir, identidad)
    if clase in (AJENO, CORRUPTO):
        return SALIDA_SIN_REGISTRO
    if clase == VALIDO and vigente["codigo"] == 1:
        return SALIDA_OK
    rastro = "".join(traceback.format_exception(
        type(exc), exc, exc.__traceback__)).strip()
    cuerpo = G.diagnostico(identidad, G.MOTIVO_WRAPPER, 1, ahora,
                           traceback=rastro or type(exc).__name__)
    if vigente is not None:
        G.archivar_diagnostico(estado_dir, vigente)
    G.publicar_diagnostico(estado_dir, cuerpo)
    return SALIDA_OK


# --------------------------------------------------------------------------
# §20.4.1, nivel 2 — esperar, barrer y recién después recolectar
# --------------------------------------------------------------------------
def esperar_y_barrer(daemon: dict, plazo_s: float = PLAZO_BARRIDO_S,
                     dormir=time.sleep) -> int:
    """Devuelve el estado de espera del daemon, con su grupo ya vacío.

    El orden es lo que lo hace seguro: se espera SIN recolectar, se señala al
    grupo mientras el líder zombi todavía retiene el PID y el PGID —el kernel
    no puede haberlos reciclado—, y recién entonces se recolecta. Así el
    `killpg` no necesita ancla ni identidad: no hay ventana en la que ese
    número de grupo pueda ser de otro."""
    pid, pgid = daemon["pid"], daemon["pgid"]
    P.esperar_sin_recolectar(pid)
    # Un trabajador bloqueado en DNS no ve ningún EOF: solo esto lo alcanza.
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError:
        # Darwin devuelve `EPERM` cuando en el grupo solo quedan ZOMBIS —acá,
        # el propio daemon sin recolectar—: no había a quién señalar. No puede
        # ser un grupo ajeno: el líder zombi es hijo nuestro y retiene el
        # número, y todo lo que haya en el grupo desciende de él.
        pass
    while True:
        try:
            _, estado_espera = os.waitpid(pid, 0)
            break
        except InterruptedError:
            continue
    fin = time.monotonic() + plazo_s
    while P.grupo_vivo(pgid):
        if time.monotonic() >= fin:
            raise P.ProcesoInvalido(
                f"el grupo {pgid} sigue vivo tras el SIGKILL: no se da por "
                f"terminada una corrida con procesos vivos")
        dormir(0.01)
    return estado_espera


def _asegurar_muerto(daemon: dict) -> None:
    """Solo si el daemon sigue siendo NUESTRO hijo sin recolectar: ahí su PID
    y su PGID están retenidos y la señal no puede caer en otro."""
    try:
        recogido, _ = os.waitpid(daemon["pid"], os.WNOHANG)
    except ChildProcessError:
        return                              # ya recolectado: no se señala
    if recogido == 0:
        P.matar_grupo(daemon["pgid"], signal.SIGKILL)
        try:
            os.waitpid(daemon["pid"], 0)
        except ChildProcessError:
            pass


# --------------------------------------------------------------------------
# el wrapper
# --------------------------------------------------------------------------
class _Senales:
    """`SIGTERM`/`SIGINT` al wrapper se REENVÍAN al daemon, que es el que sabe
    apagarse en un punto seguro (§20.6). El wrapper no muere por la señal:
    espera al daemon y traduce su salida, como siempre."""

    def __init__(self):
        self.propio = os.getpid()
        self.daemon: int | None = None
        self.pedida: int | None = None

    def instalar(self) -> None:
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, self._atender)

    def _atender(self, numero, _marco) -> None:
        if os.getpid() != self.propio:
            # El daemon recién nacido, que todavía no instaló su apagado: la
            # señal es SUYA y no se descarta. La recoge `Apagado.instalar()`.
            AP.heredar(numero)
            return
        self.pedida = numero
        self.reenviar()

    def reenviar(self) -> None:
        # Seguro por PID: mientras el wrapper no lo recolecte, ese número
        # sigue siendo del daemon —vivo o zombi—.
        if self.daemon is not None and self.pedida is not None:
            try:
                os.kill(self.daemon, signal.SIGTERM)
            except ProcessLookupError:
                pass


def correr(raiz: str | None = None, *, arrancar=None, repo: str | None = None,
           reloj_ms=ahora_ms, instalar_senales: bool = True) -> int:
    """Una corrida supervisada. Devuelve la salida para launchd."""
    rutas = A.rutas(raiz)
    estado = rutas["estado"]
    senales = _Senales()
    if instalar_senales:
        senales.instalar()
    try:
        with SUP.Lock(rutas["lock_supervisor"]):
            try:
                identidad = A.identidad(A.cargar(rutas["acta"]))
            except BaseException as exc:                # noqa: BLE001
                # Sin acta no hay identidad con que firmar NINGÚN documento.
                _a_stderr(exc)
                return SALIDA_SIN_REGISTRO
            try:
                return _supervisar(rutas, estado, identidad, senales,
                                   arrancar, repo, reloj_ms)
            except BaseException as exc:                # noqa: BLE001
                _a_stderr(exc)
                try:
                    return registrar_error_interno(estado, identidad, exc,
                                                   reloj_ms())
                except BaseException as otra:           # noqa: BLE001
                    _a_stderr(otra)
                    return SALIDA_SIN_REGISTRO
    except SUP.LockOcupado:
        # Hay un supervisor en funciones con su corrida SANA: este proceso no
        # barre nada ni lanza nada.
        return SALIDA_OK
    except BaseException as exc:                        # noqa: BLE001
        _a_stderr(exc)
        return SALIDA_SIN_REGISTRO


def _a_stderr(exc: BaseException) -> None:
    traceback.print_exception(type(exc), exc, exc.__traceback__,
                              file=sys.stderr)
    sys.stderr.flush()


def _supervisar(rutas: dict, estado: str, identidad: dict, senales: _Senales,
                arrancar, repo, reloj_ms) -> int:
    os.makedirs(estado, exist_ok=True)
    if os.path.exists(SUP.ruta_supervision(estado)):
        # Nivel 3 (§20.4.2): el lock se adquirió —el wrapper anterior murió— y
        # el sidecar sigue ahí —no llegó a clausurar—. Se barre, se deja el
        # registro, y NO se lanza ningún daemon: la muerte del supervisor no
        # es un reinicio.
        SUP.barrido_diferido(estado, identidad, reloj_ms())
        return SALIDA_OK
    if senales.pedida is not None:
        return SALIDA_OK                    # apagado pedido antes de lanzar
    clase, vigente = leer_vigente(estado, identidad)
    antes = vigente["checksum"] if vigente is not None else None
    if arrancar is None:
        from . import servicio

        def arrancar() -> int:
            return servicio.correr(rutas["raiz"], repo=repo)
    registro = SUP.lanzar_daemon(estado, identidad, arrancar, reloj_ms())
    senales.daemon = registro["daemon"]["pid"]
    senales.reenviar()                      # una señal llegada en el handshake
    try:
        estado_espera = esperar_y_barrer(registro["daemon"])
    except BaseException:
        # El wrapper no puede salir dejando un daemon corriendo sin
        # supervisor: lo mata y lo recolecta antes de registrar su propio
        # error.
        _asegurar_muerto(registro["daemon"])
        raise
    finally:
        senales.daemon = None
    salida = clasificar(estado, identidad, estado_espera, antes, reloj_ms(),
                        cola_de(rutas.get("stderr")))
    # Sin procesos vivos y con el registro ya en disco: el puntero de liveness
    # se retira. En este orden, igual que el barrido diferido — al revés
    # queda una ventana sin sidecar y sin diagnóstico.
    SUP.retirar_supervision(estado)
    return salida


if __name__ == "__main__":                              # pragma: no cover
    sys.exit(correr(sys.argv[1] if len(sys.argv) > 1 else None))
