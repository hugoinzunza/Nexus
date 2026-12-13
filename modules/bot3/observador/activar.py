"""Observador Bot3.v13 — herramienta de ACTIVACIÓN de una sola pasada (§20.0).

§20.2 exige acta, manifiesto, almacenes, libro y `verificacion.json` ANTES de
arrancar, y §20.7 le prohíbe al servicio crearlos. Los crea esta herramienta,
que no es el servicio y no ingiere: corre una vez, antes de habilitar el
daemon.

Todo se construye en `cohorte.new/` —descartable entero, nunca es el estado
vivo— y se publica con UN SOLO rename:

    en cohorte.new/
      1. acta.json          cohorte, commit, bootstrap_hasta y la frontera (§16)
      2. nacimiento de los almacenes desde los snapshots canónicos      (§4)
      3. libro y manifiesto con el prefijo de nacimiento de cada stream (§3)
      4. REPLAY del prefijo sellado sobre ese motor recién nacido  (§20.2.1)
      5. comparación fría REAL en la frontera: dos motores reconstruidos
      6. verificacion.json  `ok`, con el digest y la firma de ESA comparación
    publicación
      7. fsync de cada archivo y directorio, rename, fsync del PADRE

Si existe `cohorte.new/` de una corrida anterior se BORRA y se empieza de
nuevo: nunca fue el estado vivo, así que no hay frontera que reconciliar.

La habilitación del servicio (paso 8) NO es de esta herramienta: es una
decisión humana, posterior.

    python -m modules.bot3.observador.activar activar <cohorte> [raiz]
    python -m modules.bot3.observador.activar archivar [raiz]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time

from ..v9 import runner as R
from ..v9.contract import MERCADOS, T_CORTE, TF_MS
from . import acta as A
from . import contrato as C
from . import daemon as D
from . import estado as E
from . import servicio as SV
from . import supervision as SUP

STAGING = "cohorte.new"
# El identificador nombra un directorio de `cohortes/` y viaja en cada
# documento registral: corto, sin separadores de ruta y sin espacios.
_ID = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
TFS = ("15m", "4h")


class ActivacionRechazada(RuntimeError):
    """La activación no procede. Fallo cerrado: nada se publicó."""


def ahora_ms() -> int:
    return int(time.time() * 1000)


def _fsync_archivo(ruta: str) -> None:
    fd = os.open(ruta, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def fsync_arbol(raiz: str) -> int:
    """§4, un nivel más arriba: cada archivo y cada directorio, de las hojas a
    la raíz. Sin esto el rename publica nombres cuyo contenido puede no haber
    bajado a disco."""
    n = 0
    for carpeta, _dirs, archivos in os.walk(raiz, topdown=False):
        for nombre in archivos:
            _fsync_archivo(os.path.join(carpeta, nombre))
            n += 1
        _fsync_archivo(carpeta)
    return n


# --------------------------------------------------------------------------
# §16 — la frontera congela las dos TF
# --------------------------------------------------------------------------
def frontera_de(repo: str, mercados) -> tuple[int, dict]:
    """`F` = último cierre M15 COMÚN a todos los mercados, y lo que el acta
    congela de cada snapshot: último `t`, último cierre, cuántas velas y el
    hash de sus bytes. En H4, cuántas cierran `≤ F` —la historia causal
    elegible—: una que cierre después no influye en la primera decisión
    forward aunque ya exista físicamente."""
    snapshots, cierres_m15, h4 = {}, [], {}
    for tf in TFS:
        dur = TF_MS[tf]
        for mercado in mercados:
            ruta = R.ruta_snapshot(repo, mercado, tf)
            filas = R.leer_versionado(repo, mercado, tf)
            if filas:
                filas, _ancla = R._normalizar(filas, tf)
            if not filas:
                raise ActivacionRechazada(
                    f"falta el snapshot canónico de {mercado} {tf} ({ruta}): "
                    f"el universo es parte de la identidad de la cohorte")
            ultimo = int(filas[-1]["t"])
            snapshots[f"{mercado}_{tf}"] = {
                "ultimo_t": ultimo, "ultimo_cierre": ultimo + dur,
                "velas": len(filas), "snapshot_sha256": R.sha_snapshot(ruta)}
            if tf == "15m":
                cierres_m15.append(ultimo + dur)
            else:
                h4[mercado] = [int(f["t"]) + dur for f in filas]
    F = min(cierres_m15)
    for mercado, cierres in h4.items():
        snapshots[f"{mercado}_4h"]["elegibles_hasta_F"] = sum(
            1 for c in cierres if c <= F)
    return F, {"F": F, "snapshots": snapshots}


# --------------------------------------------------------------------------
# la activación
# --------------------------------------------------------------------------
def activar(raiz: str | None, cohorte: str, *, repo: str | None = None,
            mercados=None, reloj_ms=ahora_ms, al_paso=None) -> dict:
    """Publica el estado inicial de `cohorte` en `raiz`, o falla cerrado sin
    haber publicado nada.

    `al_paso(nombre)` se llama al terminar cada etapa: es por donde los gates
    simulan una caída en CADA frontera."""
    if not isinstance(cohorte, str) or not _ID.fullmatch(cohorte):
        raise ActivacionRechazada(
            f"identificador de cohorte inválido: {cohorte!r}")
    rutas = A.rutas(raiz)
    repo = os.path.abspath(repo or R.ROOT)
    mercados = tuple(sorted(set(mercados or MERCADOS)))
    os.makedirs(rutas["exterior"], exist_ok=True)
    try:
        # El lock es EXTERIOR al directorio publicado y al staging: se toma
        # antes de mirar, borrar o crear `cohorte.new/`, y se sostiene hasta
        # después del rename. No puede vivir adentro: lo primero que hace la
        # herramienta es borrar ese directorio entero.
        with SUP.Lock(rutas["lock_activacion"]):
            return _activar_bajo_lock(rutas, cohorte, repo, mercados,
                                      reloj_ms, al_paso or (lambda _n: None))
    except SUP.LockOcupado:
        raise ActivacionRechazada(
            f"hay otra activación en curso sobre {rutas['exterior']}: no se "
            f"toca su staging")


def _activar_bajo_lock(rutas: dict, cohorte: str, repo: str, mercados,
                       reloj_ms, al_paso) -> dict:
    raiz, exterior = rutas["raiz"], rutas["exterior"]
    staging = os.path.join(exterior, STAGING)
    # No re-nace una cohorte viva, no pisa un acta publicada y no toca
    # marcadores terminales. Se comprueba ANTES de tocar nada.
    if os.path.lexists(raiz):
        raise ActivacionRechazada(
            f"{raiz} ya existe: la activación no re-nace un estado publicado. "
            f"Una cohorte cerrada se ARCHIVA primero (§20.0)")
    if os.path.lexists(os.path.join(rutas["cohortes"], cohorte)):
        raise ActivacionRechazada(
            f"la cohorte {cohorte!r} ya existe en {rutas['cohortes']}: una "
            f"reactivación exige identidad NUEVA — dos libros distintos no "
            f"pueden afirmar ser la misma cohorte")
    # §20.1: el commit que firma tiene que autenticar el código que corre.
    if os.path.realpath(repo) != os.path.realpath(R.ROOT):
        raise ActivacionRechazada(
            f"la activación corre desde {R.ROOT} y se le pidió activar con "
            f"{repo}: el commit del acta sería el de otro árbol")
    if not R._hay_git(repo):
        raise ActivacionRechazada(
            f"{repo} no tiene metadata Git: no hay commit que congelar")
    R.validar_arbol_limpio(repo, SV.ALCANCE_CODIGO)
    head = R.commit_actual(repo)
    F, frontera = frontera_de(repo, mercados)
    ahora = int(reloj_ms())
    if F >= T_CORTE or ahora > T_CORTE:
        raise ActivacionRechazada(
            f"el contrato corta en T_CORTE={T_CORTE} y la frontera sería "
            f"{F} (reloj {ahora}): no queda ningún lote forward posible. Una "
            f"cohorte activada así nace cerrada")
    # Recuperación SIN matriz: el staging de una corrida anterior se borra
    # entero. Nunca fue el estado vivo.
    if os.path.lexists(staging):
        shutil.rmtree(staging)
    os.makedirs(staging)
    al_paso("staging")
    st = A.rutas(staging)               # la MISMA disposición, en el staging
    # 1. el acta.
    acta = A.construir(cohorte, head, F, mercados, ahora, frontera)
    A.publicar(st["acta"], acta)
    al_paso("acta")
    # 2–4. nacimiento atómico de los almacenes, manifiesto con la identidad,
    #      libro con los nacimientos, y el replay del prefijo sellado. Es el
    #      modo persistente del runner de v9, sin tocarlo: valida el árbol, el
    #      commit y los BYTES de cada snapshot contra ese commit (CF-28).
    #      `hasta=F`: ningún lote posterior a la frontera se procesa acá.
    os.makedirs(st["estado"])
    os.makedirs(os.path.dirname(st["libro"]))
    motor, libro = R.correr(root=repo, mercados=mercados, hasta=F,
                            ledger_ruta=st["libro"], commit=head,
                            bootstrap_hasta=F, estado_dir=st["estado"])
    m15, h4 = motor.m15, motor.h4
    faltan = sorted(set(mercados) - set(motor.mercados))
    if faltan:
        raise ActivacionRechazada(
            f"el motor nació sin {faltan}: el universo del acta no se cumple")
    if not motor.lotes_finalizados:
        raise ActivacionRechazada(
            "el prefijo sellado no finaliza ningún lote: la comparación de la "
            "frontera sería entre dos motores vacíos, que coinciden por estar "
            "los dos en cero")
    for tf, mapa in (("15m", m15), ("4h", h4)):
        for mercado in mercados:
            sellado = int(mapa[mercado].velas[-1]["t"])
            declarado = frontera["snapshots"][f"{mercado}_{tf}"]["ultimo_t"]
            if sellado != declarado:
                raise ActivacionRechazada(
                    f"{mercado} {tf} selló hasta {sellado} y el acta congela "
                    f"{declarado}: la frontera no describe lo que nació")
    al_paso("replay")
    # 5. comparación fría REAL. La captura es la del servicio —misma barrera,
    #    mismo digest, misma copia— y el clon se reconstruye desde la copia.
    for alm in (*m15.values(), *h4.values()):
        alm.sincronizar()
    libro.sincronizar()
    verificacion = E.Verificacion(
        os.path.join(st["estado"], C.ARCHIVO_VERIFICACION))
    scratch = os.path.join(st["estado"], "scratch")
    barrera = D.BarreraCiclo()
    with barrera:
        captura = D.capturar(barrera, motor, m15, h4, libro, None,
                             os.path.join(scratch, f"captura_{F}"), F,
                             verificacion)
    if captura is None:
        raise ActivacionRechazada(
            f"hay buffers sin sellar en la frontera ({verificacion.detalle}): "
            f"no se certifica una barrera con buffers pendientes (§8.1)")
    al_paso("captura")
    comparacion = D.verificar_en_frio(captura, verificacion, F, commit=head)
    if not comparacion["igual"]:
        raise ActivacionRechazada(
            f"la comparación fría de la frontera DIVERGE: vivo "
            f"{captura['digest'][:12]}…/{captura['firma'][:12]}… contra frío "
            f"{comparacion['digest'][:12]}…/{comparacion['firma'][:12]}…")
    # 6. `verificacion.json` quedó `ok` con ESE digest y ESA firma. La copia ya
    #    cumplió: lo que se publica es el estado, no el andamio.
    shutil.rmtree(scratch)
    if verificacion.estado != C.VERIF_OK:
        raise ActivacionRechazada(
            f"el sidecar de verificación quedó {verificacion.estado!r}")
    al_paso("verificacion")
    # Lo que se va a publicar tiene que ser lo que el servicio acepta: mismo
    # cargador, misma identidad, mismos prefijos de nacimiento.
    SV.cargar_almacenes(st["estado"], acta)
    E.Verificacion.cargar(os.path.join(st["estado"], C.ARCHIVO_VERIFICACION))
    # 7. publicación: durable ANTES del rename, y el padre DESPUÉS. Sin el
    #    último, el rename puede no sobrevivir a un corte de energía y el
    #    estado publicado desaparece aunque su contenido esté en disco.
    archivos = fsync_arbol(staging)
    al_paso("durable")
    os.rename(staging, raiz)
    _fsync_archivo(exterior)
    al_paso("publicado")
    return {"cohorte": cohorte, "commit": head, "bootstrap_hasta": F,
            "raiz": raiz, "mercados": list(mercados),
            "digest": captura["digest"], "firma": captura["firma"],
            "lotes_de_bootstrap": len(motor.lotes_finalizados),
            "archivos": archivos, "hasta_el_corte_ms": T_CORTE - F}


# --------------------------------------------------------------------------
# una cohorte cerrada se ARCHIVA, no se borra
# --------------------------------------------------------------------------
def archivar(raiz: str | None) -> dict:
    """Renombra la cohorte CERRADA a `cohortes/<id>/`, intacta: el libro, los
    almacenes sellados y el marcador terminal son exactamente la evidencia que
    la hace evaluable. Borrar el directorio no «deja rastro»: lo destruye."""
    rutas = A.rutas(raiz)
    try:
        with SUP.Lock(rutas["lock_activacion"]):
            try:
                # Con el supervisor vivo no se le saca el estado de debajo.
                with SUP.Lock(rutas["lock_supervisor"]):
                    return _archivar_bajo_lock(rutas)
            except SUP.LockOcupado:
                raise ActivacionRechazada(
                    f"hay un supervisor en funciones sobre {rutas['raiz']}: "
                    f"no se archiva una cohorte que está corriendo")
    except SUP.LockOcupado:
        raise ActivacionRechazada(
            f"hay una activación en curso sobre {rutas['exterior']}")


def _archivar_bajo_lock(rutas: dict) -> dict:
    raiz, estado = rutas["raiz"], rutas["estado"]
    acta = A.cargar(rutas["acta"])
    cohorte = acta["cohorte"]
    if not _ID.fullmatch(cohorte):
        raise ActivacionRechazada(
            f"la cohorte {cohorte!r} no sirve como nombre de archivo")
    terminales = [n for n in (C.ARCHIVO_COMPLETADO, C.ARCHIVO_BLOQUEADO)
                  if os.path.exists(os.path.join(estado, n))]
    if not terminales:
        raise ActivacionRechazada(
            f"{raiz} no tiene marcador terminal: la cohorte no está cerrada, "
            f"y archivar una cohorte viva sería reiniciarla")
    if os.path.exists(SUP.ruta_supervision(estado)):
        raise ActivacionRechazada(
            f"{raiz} tiene una corrida sin clausurar (supervision.json): la "
            f"resuelve el wrapper, no el archivado")
    destino = os.path.join(rutas["cohortes"], cohorte)
    if os.path.lexists(destino):
        raise ActivacionRechazada(
            f"{destino} ya existe: no se pisa una cohorte archivada")
    os.makedirs(rutas["cohortes"], exist_ok=True)
    os.rename(raiz, destino)
    _fsync_archivo(rutas["cohortes"])
    _fsync_archivo(rutas["exterior"])
    return {"cohorte": cohorte, "archivada_en": destino,
            "terminal": terminales}


def main(argv=None) -> int:                             # pragma: no cover
    p = argparse.ArgumentParser(prog="activar")
    sub = p.add_subparsers(dest="orden", required=True)
    a = sub.add_parser("activar", help="publica el estado inicial (§20.0)")
    a.add_argument("cohorte")
    a.add_argument("raiz", nargs="?", default=None)
    b = sub.add_parser("archivar", help="archiva una cohorte CERRADA")
    b.add_argument("raiz", nargs="?", default=None)
    args = p.parse_args(argv)
    try:
        if args.orden == "activar":
            r = activar(args.raiz, args.cohorte)
        else:
            r = archivar(args.raiz)
    except (ActivacionRechazada, A.ActaInvalida, ValueError, OSError) as exc:
        print(f"activar: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(r, ensure_ascii=False))
    return 0


if __name__ == "__main__":                              # pragma: no cover
    sys.exit(main())
