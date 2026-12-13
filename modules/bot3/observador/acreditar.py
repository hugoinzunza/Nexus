"""Observador Bot3.v13 — herramienta de ACREDITACIÓN humana (§20.6.5).

Un `fallo_cerrado.json` con `codigo: 1` bloquea el arranque y solo un humano
lo levanta. Esta herramienta es ESA operación: deja un registro de quién
decidió continuar y por qué, citando el diagnóstico por su `checksum`, y
recién entonces lo saca del directorio de estado —lo archiva, no lo borra—.

Está separada del daemon y del wrapper, y es una máquina IDEMPOTENTE bajo
lock, no una pasada lineal: son dos artefactos y varias operaciones, y una
caída o un segundo operador pueden encontrarla en cualquier frontera.

    0. tomar acreditacion.lock
    1. resolver el caso contra el `checksum` ESPERADO de la invocación
    2. exigir `operador` y `motivo_humano` no vacíos
    3. publicar la acreditación          (durable, §20.6.5.1)
    4. archivar el diagnóstico           (link → fsync → unlink → fsync)

No re-ejecuta nada, no toca almacenes ni libro, y no puede levantar un
terminal publicado: eso es §20.0 y exige identidad nueva.

    python -m modules.bot3.observador.acreditar <raiz> \\
        --checksum <sha256 del diagnóstico leído> \\
        --operador <quién> --motivo <por qué se continúa>
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import sys
import time

from . import acta as A
from . import contrato as C
from . import diagnostico as G

_SHA256 = re.compile(r"\A[0-9a-f]{64}\Z")

ACREDITADO, YA_ACREDITADO = "acreditado", "ya_acreditado"


class NadaQueAcreditar(G.DocumentoInvalido):
    """No hay diagnóstico ni acreditación con ese checksum. Fallo cerrado."""


def ahora_ms() -> int:
    return int(time.time() * 1000)


class _LockBloqueante:
    """`flock` exclusivo que ESPERA (§20.6.5): dos operadores se serializan, y
    el segundo entra cuando el primero ya archivó — ahí la tabla decide entre
    éxito idempotente y conflicto. Con un lock no bloqueante el segundo se iba
    sin saber cuál de los dos casos era el suyo."""

    def __init__(self, ruta: str):
        self.ruta = ruta
        self.fd = None

    def __enter__(self):
        os.makedirs(os.path.dirname(self.ruta) or ".", exist_ok=True)
        self.fd = os.open(self.ruta, os.O_RDWR | os.O_CREAT, 0o600)
        while True:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX)
                return self
            except InterruptedError:
                continue
            except BaseException:
                os.close(self.fd)
                self.fd = None
                raise

    def __exit__(self, *_):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        return False


def _texto(valor, que: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise G.DocumentoInvalido(
            f"`{que}` vacío: sin él la acreditación no registra quién decidió "
            f"continuar ni por qué, que es lo único que la distingue de "
            f"borrar el archivo")
    return valor.strip()


def _de_esta_cohorte(cuerpo: dict, identidad: dict, que: str) -> None:
    for campo in ("cohorte", "contrato", "commit"):
        if cuerpo.get(campo) != identidad.get(campo):
            raise G.DocumentoInvalido(
                f"{que} es de otra identidad ({campo}): acá hay dos estados "
                f"mezclados, y eso no se resuelve acreditando")


def acreditar(raiz: str | None, checksum: str, operador: str,
              motivo_humano: str, *, reloj_ms=ahora_ms) -> dict:
    """Devuelve `{estado, registro, acreditacion, archivo}`.

    | qué hay en disco | qué se hace |
    |---|---|
    | diagnóstico activo cuyo `checksum` coincide | pasos 2–4 |
    | diagnóstico ausente y acreditación archivada IGUAL | éxito idempotente |
    | diagnóstico ausente y acreditación de OTRO operador o motivo | `Conflicto` |
    | diagnóstico o acreditación con otro `checksum` | fallo cerrado |
    | nada de lo anterior | `NadaQueAcreditar` |
    """
    # El acto se nombra en la invocación: acreditar «lo que haya ahí» sería
    # acreditar un documento que el operador no leyó.
    if not isinstance(checksum, str) or not _SHA256.fullmatch(checksum):
        raise G.DocumentoInvalido(
            "la acreditación exige el `checksum` del diagnóstico que el "
            "operador LEYÓ (SHA-256 completo, 64 hex)")
    rutas = A.rutas(raiz)
    estado = rutas["estado"]
    with _LockBloqueante(rutas["lock_acreditacion"]):
        identidad = A.identidad(A.cargar(rutas["acta"]))
        destino = G.ruta_acreditacion(estado, checksum)
        # Una caída DURANTE la publicación deja la fuente temporal huérfana.
        # No es la acreditación —esa es solo el nombre definitivo— y bajo el
        # lock no puede ser de nadie más.
        if os.path.exists(destino + ".tmp"):
            os.unlink(destino + ".tmp")
            G._fsync_dir(os.path.dirname(destino))
        activo = os.path.join(estado, C.ARCHIVO_FALLO_CERRADO)
        # 1. resolver el caso.
        if os.path.exists(activo):
            diag = G.validar_diagnostico(G._leer_json(activo), activo)
            _de_esta_cohorte(diag, identidad, activo)
            if diag["checksum"] != checksum:
                raise G.DocumentoInvalido(
                    f"el diagnóstico vigente es {diag['checksum'][:12]}… y se "
                    f"pidió acreditar {checksum[:12]}…: cambió desde que el "
                    f"operador lo miró")
            if diag["codigo"] != 1:
                raise G.DocumentoInvalido(
                    f"{activo} es transitorio (`codigo: 2`) y no bloquea: su "
                    f"serie la archiva el arranque completo (§20.6.4), no un "
                    f"humano")
        else:
            diag = None
            if not os.path.exists(destino):
                raise NadaQueAcreditar(
                    f"no hay diagnóstico vigente ni acreditación archivada "
                    f"con el checksum {checksum[:12]}…")
        # 2. quién y por qué.
        operador = _texto(operador, "operador")
        motivo_humano = _texto(motivo_humano, "motivo_humano")
        if diag is None:
            # El acto ya ocurrió. Lo que queda por decidir es si fue ESTE.
            previa = G.validar_acreditacion(G._leer_json(destino), destino)
            _de_esta_cohorte(previa, identidad, destino)
            if previa["diagnostico_checksum"] != checksum:
                raise G.DocumentoInvalido(
                    f"{destino} acredita {previa['diagnostico_checksum'][:12]}"
                    f"… y se pidió {checksum[:12]}…")
            propuesta = dict(previa, acreditado_por=operador,
                             motivo_humano=motivo_humano)
            G.comparar_deterministas(previa, propuesta,
                                     G.DETERMINISTAS_ACREDITACION)
            return {"estado": YA_ACREDITADO, "registro": previa,
                    "acreditacion": destino,
                    "archivo": None}
        # 3. la acreditación, durable ANTES de retirar nada. Si ya existe
        #    —caída entre 3 y 4—, idéntica continúa y distinta es conflicto.
        destino, registro = G.publicar_acreditacion(
            estado, identidad, checksum, operador, motivo_humano,
            int(reloj_ms()))
        # 4. archivar. Recién acá el arranque deja de estar bloqueado.
        archivo = G.archivar_diagnostico(estado, diag)
        return {"estado": ACREDITADO, "registro": registro,
                "acreditacion": destino, "archivo": archivo}


def main(argv=None) -> int:                             # pragma: no cover
    p = argparse.ArgumentParser(
        prog="acreditar",
        description="Acredita un fallo_cerrado.json con codigo 1 (§20.6.5).")
    p.add_argument("raiz", nargs="?", default=None,
                   help=f"directorio de la cohorte (por defecto {C.RAIZ})")
    p.add_argument("--checksum", required=True,
                   help="checksum del diagnóstico que se leyó")
    p.add_argument("--operador", required=True)
    p.add_argument("--motivo", required=True)
    a = p.parse_args(argv)
    try:
        r = acreditar(a.raiz, a.checksum, a.operador, a.motivo)
    except (G.DocumentoInvalido, G.Conflicto, A.ActaInvalida) as exc:
        print(f"acreditar: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({k: r[k] for k in ("estado", "acreditacion", "archivo")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":                              # pragma: no cover
    sys.exit(main())
