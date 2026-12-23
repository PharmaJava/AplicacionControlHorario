"""Búsqueda e instalación de versiones nuevas sin bloquear la ventana."""

from __future__ import annotations

import threading
from collections.abc import Callable
from tkinter import messagebox
from typing import TYPE_CHECKING, Any

from .. import actualizaciones
from ..empaquetado import esta_empaquetado
from ..version import __version__

if TYPE_CHECKING:  # pragma: no cover
    from .app import Aplicacion

MS_PRIMERA = 15_000
MS_ENTRE_BUSQUEDAS = 12 * 60 * 60 * 1000
MS_ESPERAR_HUECO = 30_000
SEGUNDOS_SIN_USO = 120


class Actualizador:
    """Estado de las actualizaciones; la pantalla «Acerca de» lo enseña.

    La red va en un hilo aparte que nunca toca la ventana: Tk no lo admite. El
    resultado se recoge desde el hilo principal.
    """

    def __init__(self, app: Aplicacion) -> None:
        self.app = app
        self.version: actualizaciones.Version | None = None
        self.ocupado = False
        self._avisada = ""
        self.mensaje = "Pulsa el botón para comprobar si hay una versión nueva."

    # -- a mano ------------------------------------------------------------- #
    def buscar(self) -> None:
        self._decir("Buscando…", ocupado=True)
        self._en_segundo_plano(actualizaciones.buscar, self._encontrada)

    def instalar_ahora(self) -> None:
        if self.version is not None and not self.ocupado:
            self._descargar(self._preguntar)

    def _preguntar(self, instalador) -> None:
        # Mientras se descargaba se ha podido seguir trabajando.
        if messagebox.askyesno(
            "Actualizar el programa",
            "La versión nueva está lista. El programa se cerrará y se volverá a "
            "abrir; lo que esté a medio escribir se pierde.\n\n¿Actualizar ahora?",
            parent=self.app,
        ):
            self._instalar(instalador)

    # -- solas -------------------------------------------------------------- #
    def arrancar(self) -> None:
        """Cuenta cómo fue la última actualización y programa las búsquedas."""
        if self.app.ajustes.version_intentada == __version__:
            self.app.ajustes.version_intentada = ""
            self.app.ajustes.guardar()
            self.app.aviso(f"Programa actualizado a la versión {__version__}.", "exito")
        if esta_empaquetado():  # desde el código fuente no hay qué actualizar
            self.app.after(MS_PRIMERA, self._ronda)

    def _ronda(self) -> None:
        self.app.after(MS_ENTRE_BUSQUEDAS, self._ronda)
        if not self.ocupado:
            self.buscar()

    def _instalar_cuando_se_pueda(self, instalador) -> None:
        if not self.app.ajustes.actualizar_solo:
            self._decir(self._disponible())
        elif self.app.desocupada(SEGUNDOS_SIN_USO):
            self._instalar(instalador)
        else:
            self.app.after(
                MS_ESPERAR_HUECO, lambda: self._instalar_cuando_se_pueda(instalador)
            )

    # -- pasos -------------------------------------------------------------- #
    def _encontrada(self, version: actualizaciones.Version | None) -> None:
        self.version = version
        if version is None:
            self._decir("Tienes la última versión.")
            return
        fallida = self.app.ajustes.version_intentada == version.numero
        self._decir(
            f"La versión {version.numero} no se pudo instalar. Prueba otra vez "
            "desde aquí." if fallida else self._disponible()
        )
        if (
            self.app.ajustes.actualizar_solo and not fallida
            and actualizaciones.puede_instalarse()
        ):
            self._descargar(self._instalar_cuando_se_pueda)
        elif self._avisada != version.numero:
            self._avisada = version.numero
            self.app.aviso(f"{self._disponible()} Está en «Acerca de».", "info", 10_000)

    def _disponible(self) -> str:
        assert self.version is not None
        return f"Hay una versión nueva: {self.version.numero}."

    def _descargar(self, despues: Callable[[Any], None]) -> None:
        version = self.version
        assert version is not None
        self._decir(f"Descargando la versión {version.numero}…", ocupado=True)

        def lista(instalador) -> None:
            self._decir(f"La versión {version.numero} está lista para instalarse.")
            despues(instalador)

        self._en_segundo_plano(lambda: actualizaciones.descargar(version), lista)

    def _instalar(self, instalador) -> None:
        assert self.version is not None
        self.app.actualizar_con(instalador, self.version.numero)

    # -- interno ------------------------------------------------------------ #
    def _decir(self, mensaje: str, *, ocupado: bool = False) -> None:
        self.mensaje = mensaje
        self.ocupado = ocupado
        if self.app.vista_actual == "acerca":
            self.app.refrescar_todo()

    def _en_segundo_plano(
        self, tarea: Callable[[], Any], al_acabar: Callable[[Any], None]
    ) -> None:
        resultado: list[tuple[bool, Any]] = []

        def trabajar() -> None:
            try:
                resultado.append((True, tarea()))
            except actualizaciones.ErrorActualizacion as exc:
                resultado.append((False, str(exc)))
            except Exception as exc:  # noqa: BLE001 - se enseña, no se pierde
                resultado.append((False, f"No se ha podido actualizar: {exc}"))

        def recoger() -> None:
            if not resultado:
                self.app.after(200, recoger)
                return
            bien, valor = resultado[0]
            if bien:
                al_acabar(valor)
            else:
                self._decir(valor)

        threading.Thread(target=trabajar, daemon=True).start()
        self.app.after(200, recoger)


__all__ = ["Actualizador"]
