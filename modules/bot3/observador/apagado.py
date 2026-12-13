"""Observador Bot3.v13 — apagado cooperativo (§20.6).

`SIGTERM` y `SIGINT` marcan una bandera; no matan una operación a mitad. El
proceso consulta la bandera en los PUNTOS DE CANCELACIÓN declarados —entre
lotes del replay, entre intentos y páginas de un `fetch`, entre lotes de la
fase posterior, entre archivos de una copia— y sale ahí, donde no queda nada a
medias.

La salida viaja como `ApagadoSolicitado`, que deriva de `BaseException` a
propósito: el código del observador tiene varios `except Exception` legítimos
—`eligibility_time` convierte cualquier falla en «sin reloj»—, y un apagado que
se dejara atrapar ahí se leería como una falla de red y el ciclo seguiría.
"""
from __future__ import annotations

import signal
import threading


class ApagadoSolicitado(BaseException):
    """Se pidió terminar. Sale `0`: es un apagado ordenado, no un fallo."""


class Apagado:
    def __init__(self):
        self._evento = threading.Event()
        self.senal: int | None = None

    def pedir(self, senal: int | None = None) -> None:
        self.senal = senal
        self._evento.set()

    def pedido(self) -> bool:
        return self._evento.is_set()

    def punto(self) -> None:
        """Punto de cancelación: acá se puede salir sin dejar nada a medias."""
        if self._evento.is_set():
            raise ApagadoSolicitado()

    def dormir(self, segundos: float) -> None:
        """Espera INTERRUMPIBLE. Un `sleep` ciego haría que un `SIGTERM`
        durante la última espera del backoff costara `BACKOFF_MAX` entero."""
        if self._evento.wait(max(0.0, segundos)):
            raise ApagadoSolicitado()

    def instalar(self) -> None:
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda numero, _marco: self.pedir(numero))


NUNCA = Apagado()          # para llamadores que no cancelan (tests, clon frío)
