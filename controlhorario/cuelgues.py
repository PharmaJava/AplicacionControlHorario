"""Deja constancia de dónde estaba el programa si la ventana se bloquea.

La ventana «late» cada dos segundos.  Si deja de hacerlo, se apunta en
``cuelgues.log`` la lista de funciones en curso, sin datos de nadie.  Lo escribe
un vigilante que no depende de la ventana bloqueada.
"""

from __future__ import annotations

import datetime as dt
import faulthandler
from typing import TextIO

from .config import directorio_datos
from .version import __version__

SEGUNDOS = 20

_registro: TextIO | None = None


def empezar() -> None:
    global _registro
    try:
        ruta = directorio_datos() / "cuelgues.log"
        if ruta.exists() and ruta.stat().st_size > 500_000:
            ruta.unlink()
        _registro = ruta.open("a", encoding="utf-8")
        _registro.write(f"--- {dt.datetime.now():%Y-%m-%d %H:%M} · {__version__}\n")
        _registro.flush()
    except OSError:  # sin registro se trabaja igual
        _registro = None


def latido() -> None:
    if _registro is not None:
        faulthandler.dump_traceback_later(SEGUNDOS, file=_registro)


def terminar() -> None:
    global _registro
    if _registro is not None:
        faulthandler.cancel_dump_traceback_later()
        _registro.close()
        _registro = None


__all__ = ["SEGUNDOS", "empezar", "latido", "terminar"]
