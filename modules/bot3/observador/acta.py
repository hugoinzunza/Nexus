"""Observador Bot3.v13 — `acta.json`: la identidad de la cohorte (§20.1).

La identidad NO se elige en operación. `cohorte` y `bootstrap_hasta` salen del
acta, que la herramienta de activación escribe antes de que exista el servicio
(§20.0); `contrato` es el del módulo y `commit` el `HEAD` que corre. El daemon
la LEE y la compara: no la crea ni la corrige. Un servicio que fabricara su
acta al no encontrarla estaría eligiendo su propia identidad.
"""
from __future__ import annotations

import json
import os
import re

from ..v9.contract import CONTRATO_HASH
from . import contrato as C
from .estado import canon, escribir_atomico, sha

SCHEMA_ACTA = 1
ARCHIVO_ACTA = "acta.json"
ARCHIVO_STDERR = "diagnostico.err"
SUBRUTA_COHORTES = "cohortes"            # archivo de cohortes cerradas (§20.0)

CAMPOS = ("schema_version", "cohorte", "contrato", "commit", "bootstrap_hasta",
          "mercados", "frontera", "creada_en", "checksum")
_SHA1 = re.compile(r"\A[0-9a-f]{40}\Z")
_SHA256 = re.compile(r"\A[0-9a-f]{64}\Z")


class ActaInvalida(ValueError):
    """El acta no acredita una cohorte. Fallo cerrado."""


def rutas(raiz: str | None = None) -> dict:
    """Disposición en disco. `raiz` es el directorio de la COHORTE; los locks
    de supervisión y activación viven en su PADRE, exteriores a ella, porque
    tienen que poder tomarse antes de que la cohorte exista y mientras se la
    reemplaza (§20.0, §20.4.2)."""
    raiz = os.path.abspath(os.path.expanduser(raiz or C.RAIZ))
    exterior = os.path.dirname(raiz)
    estado = os.path.join(raiz, C.SUBRUTA_ESTADO)
    return {
        "raiz": raiz, "exterior": exterior, "estado": estado,
        "acta": os.path.join(raiz, ARCHIVO_ACTA),
        "libro": os.path.join(raiz, C.SUBRUTA_LIBRO),
        "singleton": os.path.join(estado, C.ARCHIVO_LOCK),
        "lock_supervisor": os.path.join(exterior, C.ARCHIVO_LOCK_SUPERVISOR),
        "lock_acreditacion": os.path.join(exterior, C.ARCHIVO_LOCK_ACREDITACION),
        "lock_activacion": os.path.join(exterior, C.ARCHIVO_LOCK_ACTIVACION),
        "cohortes": os.path.join(exterior, SUBRUTA_COHORTES),
        # `StandardErrorPath` del plist: de acá sale la cola que el wrapper
        # adjunta cuando el daemon muere sin dejar diagnóstico (§20.6.2).
        "stderr": os.path.join(exterior, ARCHIVO_STDERR),
    }


def _exigir(cond, mensaje: str) -> None:
    if not cond:
        raise ActaInvalida(mensaje)


def validar(cuerpo, ruta: str = "") -> dict:
    donde = f" en {ruta}" if ruta else ""
    _exigir(isinstance(cuerpo, dict), f"acta no es un objeto{donde}")
    sobran = sorted(set(cuerpo) - set(CAMPOS))
    faltan = sorted(set(CAMPOS) - set(cuerpo))
    _exigir(not sobran and not faltan,
            f"acta fuera del schema{donde}: sobran {sobran}, faltan {faltan}")
    _exigir(type(cuerpo["schema_version"]) is int
            and cuerpo["schema_version"] == SCHEMA_ACTA,
            f"schema de acta desconocido{donde}")
    _exigir(isinstance(cuerpo["cohorte"], str) and cuerpo["cohorte"].strip(),
            f"`cohorte` vacía{donde}")
    _exigir(isinstance(cuerpo["contrato"], str)
            and _SHA256.match(cuerpo["contrato"]),
            f"`contrato` no es un SHA-256{donde}")
    _exigir(isinstance(cuerpo["commit"], str) and _SHA1.match(cuerpo["commit"]),
            f"`commit` no es un SHA-1 de Git{donde}")
    _exigir(type(cuerpo["bootstrap_hasta"]) is int
            and cuerpo["bootstrap_hasta"] > 0,
            f"`bootstrap_hasta` no es un instante entero{donde}")
    m = cuerpo["mercados"]
    _exigir(isinstance(m, list) and m and all(isinstance(x, str) and x for x in m)
            and m == sorted(set(m)),
            f"`mercados` no es una lista ordenada y sin repetidos{donde}")
    _exigir(cuerpo["frontera"] is None or isinstance(cuerpo["frontera"], dict),
            f"`frontera` no es un objeto{donde}")
    _exigir(type(cuerpo["creada_en"]) is int, f"`creada_en` no es entero{donde}")
    esperado = cuerpo["checksum"]
    sin = {k: v for k, v in cuerpo.items() if k != "checksum"}
    _exigir(isinstance(esperado, str) and sha(canon(sin)) == esperado,
            f"checksum no corresponde{donde}: el acta fue alterada")
    return cuerpo


def construir(cohorte: str, commit: str, bootstrap_hasta: int, mercados,
              creada_en: int, frontera: dict | None = None) -> dict:
    cuerpo = {"schema_version": SCHEMA_ACTA, "cohorte": cohorte,
              "contrato": CONTRATO_HASH, "commit": commit,
              "bootstrap_hasta": bootstrap_hasta,
              "mercados": sorted(set(mercados)), "frontera": frontera,
              "creada_en": creada_en}
    cuerpo["checksum"] = sha(canon(cuerpo))
    return validar(cuerpo)


def publicar(ruta: str, cuerpo: dict) -> None:
    validar(cuerpo)
    escribir_atomico(ruta, canon(cuerpo))


def cargar(ruta: str) -> dict:
    if not os.path.exists(ruta):
        raise ActaInvalida(
            f"no existe {ruta}: la cohorte no fue activada. El servicio no "
            f"crea su propia acta (§20.7)")
    with open(ruta, encoding="utf-8") as fh:
        try:
            crudo = json.load(fh)
        except ValueError as exc:
            raise ActaInvalida(f"{ruta} no es JSON: {exc}")
    cuerpo = validar(crudo, ruta)
    if cuerpo["contrato"] != CONTRATO_HASH:
        raise ActaInvalida(
            f"el acta es del contrato {cuerpo['contrato'][:12]}… y este código "
            f"implementa {CONTRATO_HASH[:12]}…")
    return cuerpo


def identidad(cuerpo: dict) -> dict:
    return {k: cuerpo[k] for k in ("cohorte", "contrato", "commit")}
