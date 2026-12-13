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


# Una señal que llegó a ESTE proceso antes de que instalara su apagado. El
# daemon nace por `fork` del wrapper y hereda sus manejadores; hasta que
# `instalar()` los reemplaza, un `SIGTERM` reenviado cae en el heredado. Sin
# esta marca se perdía entero: el wrapper reenvía UNA vez, así que el daemon
# seguía corriendo hasta el `SIGKILL` de launchd.
_HEREDADA: int | None = None


def heredar(senal: int) -> None:
    global _HEREDADA
    _HEREDADA = senal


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
        # DESPUÉS de instalar, nunca antes: una señal que llegue entre las dos
        # cosas ya cae en el manejador nuevo, y una anterior quedó en la marca.
        if _HEREDADA is not None:
            self.pedir(_HEREDADA)


NUNCA = Apagado()          # para llamadores que no cancelan (tests, clon frío)
