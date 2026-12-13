"""Proceso de prueba: un wrapper REAL con su daemon REAL y su trabajador REAL.

    python bot3_servicio_driver.py <raiz> <repo> <reloj_ms> [deadline_ms]

Lo único falso es la red: el trabajador responde desde memoria en vez de
llamar al exchange. Su comportamiento se cambia en caliente dejando archivos
marcadores en `<raiz>/../`:

    COLGAR      el trabajador no responde nunca (DNS bloqueada, cuerpo eterno)
    FALLAR      el trabajador devuelve una falla de red reintentable
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from modules.bot3.observador import contrato as C            # noqa: E402
from modules.bot3.observador import servicio as SV           # noqa: E402
from modules.bot3.observador import trabajador as TB         # noqa: E402
from modules.bot3.observador import wrapper as W             # noqa: E402
import bot3_servicio_util as U                               # noqa: E402


def servir_falso(raiz: str, reloj: int):
    exterior = os.path.dirname(raiz)

    def hacer(url, params, connect_timeout, read_timeout):
        if os.path.exists(os.path.join(exterior, "COLGAR")):
            time.sleep(3600)
        if os.path.exists(os.path.join(exterior, "FALLAR")):
            raise ConnectionRefusedError(61, "rechazada")
        time.sleep(0.02)                    # que el bucle no gire en vacío
        if url == C.ENDPOINT_TIME:
            return 200, {"serverTime": reloj}
        return 200, []

    def servir(leer_fd, escribir_fd):
        return TB.servir(leer_fd, escribir_fd, hacer=hacer)
    return servir


def main() -> int:
    raiz, repo, reloj = sys.argv[1], sys.argv[2], int(sys.argv[3])
    deadline = int(sys.argv[4]) if len(sys.argv) > 4 else None
    exterior = os.path.dirname(raiz)

    def al_ciclo(parte):
        with open(os.path.join(exterior, "CICLOS"), "a") as fh:
            fh.write(f"{parte.get('motivo')}\n")

    def arrancar() -> int:
        return SV.correr(raiz, repo=repo, servir=servir_falso(raiz, reloj),
                         deadline_ms=deadline, reloj_ms=lambda: reloj + 250,
                         monotonic=U.RelojSalton(), al_ciclo=al_ciclo)
    return W.correr(raiz, arrancar=arrancar)


if __name__ == "__main__":
    sys.exit(main())
