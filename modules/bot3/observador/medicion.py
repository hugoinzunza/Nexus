"""Observador Bot3.v13 — la cota del apagado se MIDE (§20.6, punto 3).

`ExitTimeOut` no se escribe a mano: un número puesto en el plist envejece en
silencio. Sale de dos cotas, y tiene que superar las dos:

| cota | de dónde sale |
|---|---|
| analítica | una petición en vuelo acotada por `REQUEST_DEADLINE`, más el sellado del stream en curso y el lote más largo de la fase posterior |
| empírica | el peor tiempo MEDIDO entre dos puntos de cancelación |

    EXIT_TIMEOUT = 3 × max(analítica, empírica)

La analítica sola no cubre un disco lento; la empírica sola nunca observa un
timeout, porque se mide con la red sana.

`Cronometro` es un `Apagado` que, además de lo suyo, anota cuánto pasó desde
la consulta anterior de la bandera. Ese intervalo es exactamente el tiempo que
un `SIGTERM` habría tenido que esperar.
"""
from __future__ import annotations

import sys
import time

from . import contrato as C
from .apagado import Apagado

# Quién consulta la bandera, por el nombre de la función que lo hace. Un
# intervalo que TERMINA en un punto del `fetch` es el sellado de la respuesta
# anterior; uno que termina entre lotes es un lote —o, para el primero, la
# unidad de silencio más el sellado que lo preceden: la cota queda por arriba—.
TRAMOS_SELLADO = ("uno", "envuelto")
TRAMOS_LOTE = ("avanzar_lotes", "replay")
FACTOR = 3


class Cronometro(Apagado):
    def __init__(self, monotonic=time.monotonic):
        super().__init__()
        self._mono = monotonic
        self._ultimo = monotonic()
        self.puntos = 0
        self.peor = 0.0
        self.donde: str | None = None
        self.por_tramo: dict[str, float] = {}

    def _marcar(self, nombre: str) -> None:
        ahora = self._mono()
        tramo = ahora - self._ultimo
        self._ultimo = ahora
        self.puntos += 1
        if tramo > self.por_tramo.get(nombre, -1.0):
            self.por_tramo[nombre] = tramo
        if tramo > self.peor:
            self.peor, self.donde = tramo, nombre

    def punto(self) -> None:
        self._marcar(sys._getframe(1).f_code.co_name)
        super().punto()

    def dormir(self, segundos: float) -> None:
        self._marcar(sys._getframe(1).f_code.co_name)
        try:
            super().dormir(segundos)
        finally:
            # Dormido, el proceso ESTÁ en un punto de cancelación: la espera
            # es interrumpible y no cuenta como tramo.
            self._ultimo = self._mono()

    def cerrar(self) -> None:
        """El último tramo: desde la última consulta hasta la salida."""
        self._marcar("salida")

    def maximo(self, tramos) -> float:
        return max((self.por_tramo.get(t, 0.0) for t in tramos), default=0.0)


def cota_analitica(sellado_s: float, lote_s: float) -> float:
    return C.REQUEST_DEADLINE_MS / 1000.0 + sellado_s + lote_s


def exit_timeout_requerido(analitica_s: float, empirica_s: float) -> float:
    return FACTOR * max(analitica_s, empirica_s)


def resumen(crono: Cronometro) -> dict:
    sellado = crono.maximo(TRAMOS_SELLADO)
    lote = crono.maximo(TRAMOS_LOTE)
    analitica = cota_analitica(sellado, lote)
    return {
        "puntos": crono.puntos,
        "empirica_s": round(crono.peor, 3), "donde": crono.donde,
        "sellado_max_s": round(sellado, 3), "lote_max_s": round(lote, 3),
        "analitica_s": round(analitica, 3),
        "exit_timeout_requerido_s": round(
            exit_timeout_requerido(analitica, crono.peor), 3),
        "por_tramo_s": {k: round(v, 3)
                        for k, v in sorted(crono.por_tramo.items())},
    }
