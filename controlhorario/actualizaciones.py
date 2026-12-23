"""Actualizaciones desde las versiones publicadas en GitHub.

El programa pregunta a GitHub cuál es la última versión estable, descarga su
instalador, comprueba que ha llegado íntegro y lo ejecuta.  Tres cautelas:

* sólo se acepta el instalador de este repositorio, por HTTPS y con la huella
  SHA-256 que publica GitHub: si no coincide, no se ejecuta;
* una versión que falla no se reintenta sola, para no dejar el terminal en un
  bucle de instalaciones;
* no se envía nada: ni datos de la empresa, ni de la plantilla, ni un
  identificador del equipo.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .empaquetado import directorio_ejecutable, ejecutable, esta_empaquetado
from .version import __version__

REPOSITORIO = "PharmaJava/AplicacionControlHorario"
PAGINA = f"https://github.com/{REPOSITORIO}/releases/latest"
_API = f"https://api.github.com/repos/{REPOSITORIO}/releases/latest"
_DESCARGAS = f"https://github.com/{REPOSITORIO}/releases/download/"
_INSTALADOR = "ControlHorario-Instalador.exe"
_CABECERAS = {"User-Agent": "ControlHorario"}
_ESPERA = 20
_TAMANO_MAXIMO = 200 * 1024 * 1024


class ErrorActualizacion(Exception):
    """Algo ha impedido comprobar o descargar la versión nueva."""


@dataclass(frozen=True)
class Version:
    numero: str
    url: str
    sha256: str


def _partes(numero: str) -> tuple[int, ...]:
    if not re.fullmatch(r"\d+(\.\d+)*", numero):
        raise ErrorActualizacion(f"Número de versión no reconocido: {numero!r}")
    return tuple(int(parte) for parte in numero.split("."))


def es_posterior(numero: str, actual: str = __version__) -> bool:
    return _partes(numero) > _partes(actual)


def interpretar(datos: dict) -> Version | None:
    """Versión nueva descrita por GitHub, o ``None`` si ya se tiene."""
    numero = str(datos.get("tag_name", "")).removeprefix("v")
    if not es_posterior(numero):
        return None
    for fichero in datos.get("assets") or []:
        if fichero.get("name") != _INSTALADOR:
            continue
        url = str(fichero.get("browser_download_url", ""))
        huella = str(fichero.get("digest") or "").removeprefix("sha256:")
        if url.startswith(_DESCARGAS) and re.fullmatch(r"[0-9a-f]{64}", huella):
            return Version(numero, url, huella)
    raise ErrorActualizacion(
        f"La versión {numero} está publicada, pero su instalador no se puede "
        "comprobar. Vuelve a intentarlo más tarde."
    )


def buscar() -> Version | None:
    """Pregunta a GitHub. ``None`` significa que ya se tiene la última."""
    try:
        peticion = urllib.request.Request(_API, headers=_CABECERAS)
        with urllib.request.urlopen(peticion, timeout=_ESPERA) as respuesta:
            datos = json.load(respuesta)
    except (OSError, ValueError) as exc:
        raise ErrorActualizacion(
            "No se ha podido preguntar por la última versión. "
            "Comprueba la conexión a internet."
        ) from exc
    return interpretar(datos)


def descargar(version: Version, carpeta: Path | None = None) -> Path:
    """Descarga el instalador y sólo lo entrega si la huella coincide."""
    carpeta = carpeta or Path(tempfile.mkdtemp(prefix="controlhorario-"))
    destino = carpeta / _INSTALADOR
    parcial = destino.with_suffix(".parcial")
    huella = hashlib.sha256()
    recibido = 0
    try:
        peticion = urllib.request.Request(version.url, headers=_CABECERAS)
        with (
            urllib.request.urlopen(peticion, timeout=_ESPERA) as respuesta,
            parcial.open("wb") as fichero,
        ):
            while bloque := respuesta.read(1 << 16):
                recibido += len(bloque)
                if recibido > _TAMANO_MAXIMO:
                    raise ErrorActualizacion("La descarga es demasiado grande.")
                huella.update(bloque)
                fichero.write(bloque)
        if huella.hexdigest() != version.sha256:
            raise ErrorActualizacion(
                "El instalador descargado no coincide con el publicado y se ha "
                "descartado."
            )
    except OSError as exc:
        parcial.unlink(missing_ok=True)
        raise ErrorActualizacion(
            "La descarga se ha cortado. Vuelve a intentarlo."
        ) from exc
    except ErrorActualizacion:
        parcial.unlink(missing_ok=True)
        raise
    parcial.replace(destino)
    return destino


def puede_instalarse() -> bool:
    """¿Es una copia instalada en Windows que podemos sustituir?

    La portátil y el código fuente no: ahí se ofrece la página de descarga.
    """
    if not (sys.platform.startswith("win") and esta_empaquetado()):
        return False
    carpeta = directorio_ejecutable()
    if not (carpeta / "unins000.exe").exists():
        return False
    return _se_puede_escribir(carpeta)


def _se_puede_escribir(carpeta: Path) -> bool:
    """Un solo intento. Si se instaló para todo el equipo, Windows lo deniega.

    Aquí no vale ``tempfile``: en Windows toma la denegación por un nombre
    repetido y prueba con otro, miles de millones de veces, con la ventana
    bloqueada mientras tanto.
    """
    prueba = carpeta / f"escritura-{os.getpid()}.tmp"
    try:
        os.close(os.open(prueba, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        prueba.unlink()
    except OSError:
        return False
    return True


def orden_de_instalacion(instalador: Path, programa: Path) -> str:
    """Orden que instala y, si algo falla, vuelve a abrir lo que había.

    Al terminar bien, el programa nuevo lo abre el propio instalador.  Si no
    arranca o se interrumpe, el terminal no puede quedarse cerrado: ocurre sin
    nadie delante y por la mañana no habría dónde fichar.
    """
    return (
        f'cmd /d /s /c ""{instalador}" /SILENT /SUPPRESSMSGBOXES /NORESTART '
        f'/ACTUALIZACION=1 || start "" "{programa}""'
    )


def instalar(instalador: Path, programa: Path | None = None) -> None:
    """Lanza la instalación. Hay que llamarlo con la base de datos ya cerrada."""
    # Las variables internas de PyInstaller confundirían al programa nuevo.
    entorno = {
        clave: valor for clave, valor in os.environ.items()
        if not clave.startswith(("_PYI", "_MEI"))
    }
    subprocess.Popen(
        orden_de_instalacion(instalador, programa or ejecutable()),
        env=entorno, close_fds=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


__all__ = [
    "ErrorActualizacion", "PAGINA", "REPOSITORIO", "Version", "buscar",
    "descargar", "es_posterior", "instalar", "interpretar", "orden_de_instalacion",
    "puede_instalarse",
]
