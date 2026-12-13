"""Observador Bot3.v13 — el daemon: arranque, bucle y salida (§20.1–§20.6).

Este es el proceso que el wrapper lanza. Hace UNA cosa por vez, en un solo
hilo: arranca en el orden congelado de §20.2, abre ciclos a la cadencia de
§20.3 y sale con la taxonomía cerrada de §20.6.1.

Lo que NO hace (§20.7): no crea su acta ni su `verificacion.json`, no escribe
en el repositorio, no elige ningún parámetro en operación, y no toca ningún
sistema de ejecución ni de despliegue. Lo único que pide a la red son klines
y `serverTime` públicos, sin credenciales.
"""
from __future__ import annotations

import errno
import os
import sys
import time
import traceback

from ..v9 import runner as R
from ..v9 import store as S
from ..v9.engine import Motor
from ..v9.ledger import Ledger
from . import acta as A
from . import contrato as C
from . import daemon as D
from . import diagnostico as G
from . import estado as E
from . import silencio as SIL
from . import supervision as SUP
from . import proceso as P
from . import trabajador as TB
from . import transporte as TR
from .apagado import Apagado, ApagadoSolicitado

SALIDA_OK, SALIDA_CERRADO, SALIDA_TRANSITORIO = 0, 1, 2

# §20.6.1: el registro de `2` es CERRADO, corto y con cota. Todo lo que no
# esté acá es `1`, incluida cualquier excepción que nadie previó.
ERRNOS_TRANSITORIOS = (errno.EBUSY, errno.EAGAIN, errno.ETIMEDOUT)

# El código que corre es el motor Y el observador: el commit tiene que
# autenticar los dos.
ALCANCE_CODIGO = "modules/bot3"

TFS = ("15m", "4h")
CAMPOS_COHORTE_MANIFIESTO = ("contrato", "commit", "universo",
                             "bootstrap_hasta", "parametros_sha")


class ArranqueBloqueado(RuntimeError):
    """Hay un `fallo_cerrado.json` con `codigo: 1`. Solo un humano lo saca
    (§20.6.4, §20.6.5); el daemon NO lo sobrescribe con el suyo."""

    def __init__(self, diagnostico: dict):
        super().__init__(
            f"arranque bloqueado por `{diagnostico['motivo']}` "
            f"({diagnostico['checksum'][:12]}…): requiere acreditación humana")
        self.diagnostico = diagnostico


class EstadoAusente(RuntimeError):
    """Falta algo que la activación debió dejar. El servicio no lo fabrica."""


def ahora_ms() -> int:
    return int(time.time() * 1000)


# --------------------------------------------------------------------------
# §20.1 — el código que corre es el del acta
# --------------------------------------------------------------------------
def exigir_codigo(repo: str, acta: dict) -> None:
    if not R._hay_git(repo):
        raise EstadoAusente(
            f"{repo} no tiene metadata Git: el `commit` que firma cada evento "
            f"no se puede acreditar contra el código que corre")
    R.validar_arbol_limpio(repo, ALCANCE_CODIGO)
    head = R.commit_actual(repo)
    if head != acta["commit"]:
        raise ValueError(
            f"el HEAD que corre ({head}) no es el commit del acta "
            f"({acta['commit']}): sería otra cohorte bajo esta identidad")


# --------------------------------------------------------------------------
# §20.6.4 — el arranque distingue por CÓDIGO, no por presencia
# --------------------------------------------------------------------------
def clasificar_arranque(estado_dir: str, identidad: dict, ahora: int) -> int:
    """Devuelve la serie transitoria de PARTIDA, o levanta.

    | qué encuentra | qué hace |
    |---|---|
    | nada | serie en cero |
    | `codigo: 1` | `ArranqueBloqueado` |
    | `codigo: 2` de esta cohorte | continúa con su contador |
    | `codigo: 2` con la cota alcanzada | lo escala a `transitorios_agotados` y bloquea |
    | corrupto o de otra identidad | `DocumentoInvalido` (no se toca) |
    """
    # Media operación de archivado (caída entre `link` y `unlink`): se
    # completa antes de clasificar, o un diagnóstico YA archivado volvería a
    # gobernar este arranque.
    G.completar_archivado_pendiente(estado_dir)
    bloqueo = G.bloquea_arranque(estado_dir, identidad)
    if bloqueo is None:
        vigente = G.leer_diagnostico(estado_dir)
        return vigente["transitorios"] if vigente is not None else 0
    if bloqueo["codigo"] == 2:
        # La cota se alcanzó sin que nadie la escalara —lo escribe el wrapper
        # cuando el daemon murió sin dejar diagnóstico—. Un transitorio que no
        # se despeja en `MAX_TRANSITORIOS` intentos ya no lo es.
        bloqueo = G.diagnostico(
            identidad, G.MOTIVO_TRANSITORIOS, 1, ahora,
            transitorios=bloqueo["transitorios"],
            excepcion=bloqueo.get("excepcion") or (
                f"serie transitoria agotada (motivo previo: "
                f"{bloqueo['motivo']}, estado crudo: "
                f"{bloqueo.get('estado_crudo')})"))
        G.publicar_diagnostico(estado_dir, bloqueo)
    raise ArranqueBloqueado(bloqueo)


def registrar_fallo(estado_dir: str, identidad: dict, exc: BaseException,
                    ahora: int) -> int:
    """El DAEMON escribe el diagnóstico antes de salir `1` o `2` (§20.6.2): el
    wrapper solo recibe el estado de salida, no el motivo.

    Devuelve el código con que hay que salir. Nunca sobrescribe un diagnóstico
    que ya bloquea, ni uno que no puede leer: ese documento es la causa raíz
    —o la evidencia de que algo mezcló dos estados—, y este fallo es
    consecuencia."""
    transitorio = (isinstance(exc, OSError)
                   and exc.errno in ERRNOS_TRANSITORIOS)
    texto = f"{type(exc).__name__}: {exc}".strip() or type(exc).__name__
    rastro = "".join(traceback.format_exception(
        type(exc), exc, exc.__traceback__)).strip() or texto
    ruta = os.path.join(estado_dir, C.ARCHIVO_FALLO_CERRADO)
    previo = None
    if os.path.exists(ruta):
        try:
            previo = G.validar_diagnostico(G._leer_json(ruta), ruta)
        except (G.DocumentoInvalido, ValueError):
            return SALIDA_CERRADO                   # ilegible: no se toca
        if any(previo.get(k) != identidad.get(k)
               for k in ("cohorte", "contrato", "commit")):
            return SALIDA_CERRADO                   # ajeno: no se toca
        if previo["codigo"] == 1:
            return SALIDA_CERRADO                   # ya bloquea: se conserva
    serie = previo["transitorios"] if previo is not None else 0
    if transitorio:
        serie += 1
        if serie >= C.MAX_TRANSITORIOS:
            cuerpo = G.diagnostico(
                identidad, G.MOTIVO_TRANSITORIOS, 1, ahora,
                transitorios=serie, excepcion=texto, traceback=rastro)
        else:
            cuerpo = G.diagnostico(
                identidad, G.MOTIVO_EXCEPCION, 2, ahora, transitorios=serie,
                excepcion=texto, traceback=rastro)
    else:
        if previo is not None:
            # Había una serie transitoria en curso y ahora el fallo es
            # cerrado: la serie se ARCHIVA antes de publicar. La severidad no
            # baja y el rastro de los reintentos no se pierde.
            G.archivar_diagnostico(estado_dir, previo)
        cuerpo = G.diagnostico(identidad, G.MOTIVO_EXCEPCION, 1, ahora,
                               excepcion=texto, traceback=rastro)
    G.publicar_diagnostico(estado_dir, cuerpo)
    return cuerpo["codigo"]


def archivar_serie(estado_dir: str) -> str | None:
    """§20.6.4: el ARRANQUE COMPLETO archiva el diagnóstico transitorio y la
    serie vuelve a cero. Archivar y no borrar: cinco reintentos seguidos son
    dato operacional, no basura."""
    vigente = G.leer_diagnostico(estado_dir)
    if vigente is None:
        return None
    return G.archivar_diagnostico(estado_dir, vigente)


# --------------------------------------------------------------------------
# §20.2, paso 4 — manifiesto y almacenes
# --------------------------------------------------------------------------
def cargar_almacenes(estado_dir: str, acta: dict) -> tuple[dict, dict]:
    """Los `2 × N` almacenes, con `requerido=True`: uno ausente es fallo
    cerrado, nunca un almacén vacío que reescribiría historia sellada.

    `Almacen.cargar` revalida la cadena entera. Acá se agrega lo que la cadena
    no puede decir: que el archivo es el de ESE mercado —por su prefijo de
    nacimiento— y que el manifiesto es el de ESTA cohorte."""
    ruta = os.path.join(estado_dir, R.MANIFIESTO)
    if not os.path.exists(ruta):
        raise EstadoAusente(
            f"falta {ruta}: la cohorte no nació. El servicio no la crea")
    crudo = G._leer_json(ruta)
    cohorte = crudo.get("cohorte")
    if not isinstance(cohorte, dict):
        raise EstadoAusente(
            f"{ruta} no declara la identidad de la cohorte: no se puede "
            f"acreditar que estos almacenes sean los del acta")
    esperada = {"contrato": acta["contrato"], "commit": acta["commit"],
                "universo": list(acta["mercados"]),
                "bootstrap_hasta": acta["bootstrap_hasta"],
                "parametros_sha": R.huella_parametros()}
    difs = sorted(k for k in CAMPOS_COHORTE_MANIFIESTO
                  if cohorte.get(k) != esperada[k])
    if difs:
        raise ValueError(
            f"el manifiesto de {estado_dir} es de otra cohorte: difieren "
            f"{difs}")
    declarados = R.leer_manifiesto(estado_dir)
    m15, h4 = {}, {}
    for tf, mapa in (("15m", m15), ("4h", h4)):
        for mercado in acta["mercados"]:
            nombre = f"{mercado}_{tf}"
            prov = declarados.get(nombre)
            if not isinstance(prov, dict):
                raise EstadoAusente(
                    f"el manifiesto no declara {nombre}: el universo del acta "
                    f"exige ese almacén")
            alm = S.Almacen.cargar(mercado, tf,
                                   R.ruta_estado(estado_dir, mercado, tf),
                                   requerido=True)
            cuenta, cabeza = (prov.get("snapshot_record_count"),
                              prov.get("snapshot_head"))
            if type(cuenta) is not int or cuenta < 1 \
                    or not isinstance(cabeza, str) \
                    or not R.RE_SHA256.fullmatch(cabeza):
                raise ValueError(
                    f"provenance inválida para {nombre} en el manifiesto")
            if len(alm.registros) < cuenta \
                    or alm.registros[cuenta - 1]["hash_acum"] != cabeza:
                raise ValueError(
                    f"el archivo de {nombre} no corresponde a su prefijo de "
                    f"nacimiento: truncado o intercambiado")
            mapa[mercado] = alm
    sobran = sorted(set(declarados) - {f"{m}_{tf}" for m in acta["mercados"]
                                       for tf in TFS})
    if sobran:
        raise ValueError(
            f"el manifiesto declara almacenes fuera del universo del acta: "
            f"{sobran}")
    return m15, h4


# --------------------------------------------------------------------------
# §20.5 — quién escribe `verify.request`
# --------------------------------------------------------------------------
def referencia_de_verificacion(verificacion) -> int | None:
    """El instante de «la última captura» según el ESTADO del sidecar. `None`
    cuando no corresponde pedir otra: con `pending` ya hay una comparación
    corriendo y con `divergent` la fase B va a publicar `BLOCKED_INTEGRITY`."""
    if verificacion.estado == C.VERIF_OK:
        return int(verificacion.ultima_ok["instante"])
    if verificacion.estado == C.VERIF_DIFERIDA:
        return int(verificacion.ultima_deferencia)
    return None


def programar_verificacion(estado_dir: str, verificacion,
                           elegibilidad: int) -> bool:
    """Lo escribe el PROCESO al iniciar un ciclo, nunca el ciclo. La cadencia
    se mide en `eligibility_time` contra el sidecar —no contra una variable en
    memoria, que cada reinicio pondría en cero—.

    `O_CREAT | O_EXCL`: si el archivo ya está —lo dejó un operador, o un ciclo
    anterior que todavía no se atendió— NO se toca. Reemplazarlo le cambiaría
    el inodo y el `mtime` con que el operador lo reconoce."""
    referencia = referencia_de_verificacion(verificacion)
    if referencia is None:
        return False
    if int(elegibilidad) - referencia < C.CADENCIA_VERIFICACION_MS:
        return False
    ruta = os.path.join(estado_dir, C.ARCHIVO_PEDIDO_VERIFICACION)
    try:
        fd = os.open(ruta, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    G._fsync_dir(estado_dir)
    return True


# --------------------------------------------------------------------------
# §20.4 — el `fetch` del ciclo: un trabajador aislado y el backoff adentro
# --------------------------------------------------------------------------
def fetch_por_canal(canal, apagado: Apagado, azar=None):
    """`fetch(url, params)` para `ciclo`. El backoff se agota DENTRO de una
    llamada; el ciclo nunca reintenta por su cuenta.

    Dos puntos de cancelación viven acá (§20.6): entre INTENTOS —antes de cada
    pedido— y durante el sueño del backoff, que es una espera interrumpible."""
    extra = {} if azar is None else {"azar": azar}

    def fetch(url, params):
        def uno():
            apagado.punto()
            return canal.pedir(url, params or {})
        return TR.con_reintentos(uno, dormir=apagado.dormir, **extra)["body"]
    return fetch


def _con_punto(fetch, apagado: Apagado):
    def envuelto(url, params):
        apagado.punto()
        return fetch(url, params)
    return envuelto


def registrar_trabajador(estado_dir: str):
    """`supervision.json` sigue a la generación VIVA (§20.4.3): durable antes
    del primer pedido a la generación nueva. Si el sidecar no existe —el daemon
    corre sin wrapper, en un ensayo— no hay nada que seguir."""
    def al_respawnear(trabajador) -> None:
        if SUP.leer_supervision(estado_dir) is None:
            return
        rama = P.identidad_de(trabajador.pid)
        if rama is None:
            raise TR.TransporteCerrado(
                f"el trabajador pid={trabajador.pid} murió antes de quedar "
                f"registrado")
        SUP.actualizar_trabajador(
            estado_dir, dict(rama, generacion=trabajador.generacion))
    return al_respawnear


# --------------------------------------------------------------------------
# §20.2 y §20.3 — arranque y bucle
# --------------------------------------------------------------------------
def _parte_breve(parte: dict) -> str:
    terminal = parte.get("terminal") or {}
    return G.canon({
        "t": ahora_ms(), "ingirio": parte.get("ingirio"),
        "motivo": parte.get("motivo"),
        "lotes": len(parte.get("procesados") or ()),
        "ultimo_T": parte.get("ultimo_T"),
        "terminal": terminal.get("estado")})


def _bajo_lock(rutas: dict, repo: str, apagado: Apagado, contexto: dict,
               fetch, servir, monotonic, reloj_ms, al_ciclo, al_arrancar,
               azar, deadline_ms) -> int:
    estado = rutas["estado"]
    # 2. acta, árbol limpio y commit. Nada de estado se cargó todavía.
    acta = A.cargar(rutas["acta"])
    identidad = contexto["identidad"] = A.identidad(acta)
    exigir_codigo(repo, acta)
    # 3. el diagnóstico previo gobierna ANTES de cargar estado.
    clasificar_arranque(estado, identidad, reloj_ms())
    apagado.punto()
    # 4. manifiesto y almacenes.
    m15, h4 = cargar_almacenes(estado, acta)
    # 5. libro y motor.
    if not os.path.exists(rutas["libro"]):
        raise EstadoAusente(
            f"falta {rutas['libro']}: un libro vacío fabricado acá haría "
            f"pasar por primera corrida una cohorte que perdió su historia")
    libro = Ledger(rutas["libro"], commit=acta["commit"])
    libro.durable = True
    contexto["sincronizar"] = [a.sincronizar for a in
                               (*m15.values(), *h4.values())] + [
                                   libro.sincronizar]
    motor = Motor(m15, h4, tuple(acta["mercados"]), libro,
                  bootstrap_hasta=acta["bootstrap_hasta"])
    # 6. REPLAY del prefijo sellado, sin ingerir. Acotado a lo que el libro ya
    #    acredita: lo sellado y no procesado es del ciclo.
    acreditado = D.lotes_del_libro(libro)
    hecho = D.replay(motor, m15, h4, cancelar=apagado.punto,
                     hasta=D.cota_del_libro(libro, acta["bootstrap_hasta"]),
                     exigir=True)
    if acreditado is not None and hecho["watermark"] != acreditado \
            and not motor.cortado:
        raise ValueError(
            f"el replay llegó a {hecho['watermark']} y el libro acredita "
            f"{acreditado}: el prefijo sellado no reproduce la historia")
    # 7. sidecars. `verificacion.json` es OBLIGATORIO también en el primer
    #    arranque: lo deja el acta, y crearlo acá sería fabricar la
    #    acreditación que §13.4.2 exige leer.
    silencio = SIL.Silencio.cargar(
        os.path.join(estado, C.ARCHIVO_SILENCIO), identidad["cohorte"],
        identidad["contrato"], identidad["commit"])
    silencio.abrir_corrida()
    verificacion = D._cargar_verificacion(estado)
    # 8. reanudar, ANTES de abrir ningún ciclo.
    barrera = D.BarreraCiclo()
    D.reanudar(barrera, estado, identidad, motor, m15, h4, libro, reloj_ms(),
               verificacion, cancelar=apagado.punto)
    if not barrera.terminal and verificacion.estado == C.VERIF_PENDIENTE:
        # Una comparación fría que un apagado abortó: el sidecar quedó
        # `pending` con su copia COMPLETA y nadie más la va a retomar — los
        # ciclos no piden otra mientras haya una en curso (§20.5). El arranque
        # la COMPLETA, igual que §13.5.1 hace cuando además hay un request.
        # El instante es el de la CAPTURA (§20.5: reloj de elegibilidad, no
        # local): acá no hay ciclo que aporte otro.
        captura = D.captura_desde_copia(verificacion, motor)
        D.verificar_y_reaccionar(
            barrera, captura, verificacion, captura["instante"], estado,
            identidad, motor, m15, h4, libro, commit=identidad["commit"],
            cancelar=apagado.punto)
    # Arranque COMPLETO: la serie transitoria se archiva y vuelve a cero. El
    # punto de éxito es este y no el primer ciclo, para no mezclarla con
    # fallas de red, que no salen por acá.
    archivar_serie(estado)
    if al_arrancar is not None:
        al_arrancar({"motor": motor, "m15": m15, "h4": h4, "libro": libro,
                     "silencio": silencio, "verificacion": verificacion,
                     "barrera": barrera, "replay": hecho})
    # 9. con terminal, NO se abre ningún ciclo.
    if barrera.terminal:
        return SALIDA_OK
    # 10. el bucle.
    canal = None
    if fetch is None:
        canal = contexto["canal"] = TR.Canal(
            servir or TB.servir, deadline_ms=deadline_ms,
            al_respawnear=registrar_trabajador(estado))
        fetch = fetch_por_canal(canal, apagado, azar)
    else:
        fetch = _con_punto(fetch, apagado)

    def al_iniciar(elegibilidad: int) -> None:
        programar_verificacion(estado, verificacion, elegibilidad)

    while True:
        apagado.punto()
        t0 = monotonic()
        parte = D.ciclo(fetch, barrera, motor, m15, h4, libro, verificacion,
                        reloj_ms, silencio, estado, identidad,
                        al_iniciar=al_iniciar, cancelar=apagado.punto)
        captura = parte.get("captura")
        if captura:
            # La comparación fría corre FUERA del ciclo y de la barrera. Se
            # puede abortar entre lotes: el sidecar queda `pending` con su
            # copia completa y el arranque siguiente la retoma (§13.5.1).
            parte["comparacion"] = D.verificar_y_reaccionar(
                barrera, captura, verificacion, parte["eligibility_time"],
                estado, identidad,
                motor, m15, h4, libro, commit=identidad["commit"],
                cancelar=apagado.punto)
            parte["terminal"] = (parte["comparacion"].get("terminal")
                                 or parte.get("terminal"))
        if al_ciclo is not None:
            al_ciclo(parte)
        if barrera.terminal:
            return SALIDA_OK
        # La deuda se DESCARTA: un ciclo que se pasó no encadena pulls.
        proximo = t0 + C.CADENCIA_MS / 1000.0
        apagado.dormir(max(0.0, proximo - monotonic()))


def correr(raiz: str | None = None, *, repo: str | None = None, fetch=None,
           servir=None, apagado: Apagado | None = None,
           monotonic=time.monotonic, reloj_ms=ahora_ms, al_ciclo=None,
           al_arrancar=None, azar=None, deadline_ms: int | None = None,
           instalar_senales: bool = True) -> int:
    """Corre el daemon hasta su salida y devuelve el código (§20.6.1).

    | código | qué significa |
    |---|---|
    | `0` | terminal publicado, apagado ordenado, o el lock lo tiene otra instancia |
    | `2` | transitorio acotado del host, con el contador ya movido |
    | `1` | todo lo demás |
    """
    apagado = apagado or Apagado()
    if instalar_senales:
        apagado.instalar()
    rutas = A.rutas(raiz)
    repo = repo or R.ROOT
    contexto: dict = {"identidad": None, "canal": None, "sincronizar": []}
    try:
        # 1. el lock, PRIMERO: dos procesos sobre los mismos almacenes es la
        #    corrupción que §7 impide.
        with E.Singleton(rutas["singleton"]):
            try:
                return _bajo_lock(rutas, repo, apagado, contexto, fetch,
                                  servir, monotonic, reloj_ms,
                                  al_ciclo or (lambda p: print(
                                      _parte_breve(p), flush=True)),
                                  al_arrancar, azar, deadline_ms)
            except ApagadoSolicitado:
                for sincronizar in contexto["sincronizar"]:
                    sincronizar()
                return SALIDA_OK
            except ArranqueBloqueado as exc:
                print(f"observador: {exc}", file=sys.stderr, flush=True)
                return SALIDA_CERRADO
            except BaseException as exc:                # noqa: BLE001
                # Con el lock TODAVÍA retenido: el diagnóstico es estado.
                return _fallar(rutas, contexto, exc, reloj_ms)
            finally:
                canal = contexto["canal"]
                if canal is not None:
                    # Nivel 1 (§20.4.1): EOF, plazo corto, `SIGKILL`, y
                    # `waitpid` siempre. En TODA salida, también la de error.
                    canal.cerrar()
    except E.SingletonTomado:
        # Hay otra instancia SANA: no hay nada que hacer, y reintentar en loop
        # sería ruido contra un sistema que funciona.
        return SALIDA_OK
    except ApagadoSolicitado:
        return SALIDA_OK
    except BaseException as exc:                        # noqa: BLE001
        return _fallar(rutas, contexto, exc, reloj_ms)


def _fallar(rutas: dict, contexto: dict, exc: BaseException, reloj_ms) -> int:
    traceback.print_exception(type(exc), exc, exc.__traceback__,
                              file=sys.stderr)
    sys.stderr.flush()
    transitorio = (isinstance(exc, OSError)
                   and exc.errno in ERRNOS_TRANSITORIOS)
    identidad = contexto["identidad"]
    if identidad is None:
        # Sin acta no hay identidad con que firmar un diagnóstico. Lo escribe
        # el wrapper, que es quien clasifica una salida sin documento.
        return SALIDA_TRANSITORIO if transitorio else SALIDA_CERRADO
    try:
        return registrar_fallo(rutas["estado"], identidad, exc, reloj_ms())
    except BaseException as otra:                       # noqa: BLE001
        traceback.print_exception(type(otra), otra, otra.__traceback__,
                                  file=sys.stderr)
        sys.stderr.flush()
        return SALIDA_TRANSITORIO if transitorio else SALIDA_CERRADO


if __name__ == "__main__":                              # pragma: no cover
    sys.exit(correr(sys.argv[1] if len(sys.argv) > 1 else None))
