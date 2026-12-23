"""Poner una contraseña de administración nueva cuando se ha olvidado la que había.

No hay contraseña maestra: abriría la gestión de todas las empresas que usan el
programa a cualquiera que la conociera.  En su lugar, el permiso lo da el propio
ordenador: Windows pide el visto bueno de un administrador del equipo, y el
cambio queda anotado en la auditoría.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from . import db
from .config import Ajustes, directorio_datos, ruta_bd
from .empaquetado import directorio_ejecutable, ejecutable, esta_empaquetado
from .seguridad import hash_secreto

OPCION = "--restablecer-clave"
_YA_PEDIDO = "permiso-pedido"


def aplicar(conexion: sqlite3.Connection, clave: str) -> None:
    with db.transaccion(conexion):
        db.guardar_config(conexion, "clave_admin", hash_secreto(clave))
        db.registrar_auditoria(
            conexion, actor="administrador del equipo",
            accion="CLAVE_ADMIN_RESTABLECIDA",
        )


def parametros(datos: Path) -> list[str]:
    # La carpeta de datos se pasa a propósito: si el permiso lo da otra cuenta
    # de Windows, la suya sería otra y se cambiaría la contraseña equivocada.
    modulo = [] if esta_empaquetado() else ["-m", "controlhorario"]
    return [*modulo, OPCION, str(datos), _YA_PEDIDO]


def pedir_permiso(datos: Path | None = None) -> bool:
    """Abre el restablecimiento con permiso de administrador de Windows."""
    import ctypes

    resultado = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", str(ejecutable()),
        subprocess.list2cmdline(parametros(datos or directorio_datos())),
        str(directorio_ejecutable()), 1,
    )
    return resultado > 32  # por debajo, Windows devuelve un código de error


def _es_administrador() -> bool:
    import ctypes

    return bool(ctypes.windll.shell32.IsUserAnAdmin())


def ejecutar(argumentos: list[str]) -> int:
    """Atiende ``--restablecer-clave [carpeta de datos]``."""
    if argumentos:
        os.environ["CONTROLHORARIO_DATOS"] = argumentos[0]
    if sys.platform.startswith("win") and not _es_administrador():
        # Con el control de cuentas desactivado, Windows puede abrirlo sin dar
        # el permiso; volver a pedirlo sería no acabar nunca.
        if _YA_PEDIDO not in argumentos:
            return 0 if pedir_permiso() else 1
        messagebox.showerror(
            "Control Horario",
            "Hace falta una cuenta de administrador de Windows para cambiar la "
            "contraseña.",
        )
        return 1

    from .ui.dialogos import DialogoCambiarClave
    from .ui.tema import Tema

    raiz = tk.Tk()
    raiz.withdraw()
    try:
        if not ruta_bd().exists():
            messagebox.showerror(
                "Control Horario",
                f"No hay ningún registro en {directorio_datos()}.", parent=raiz,
            )
            return 1
        conexion = db.conectar()
        try:
            dialogo = DialogoCambiarClave(
                raiz, Tema(raiz, Ajustes.cargar().tema), olvidada=True
            )
            # Windows no enseña los diálogos que dependen de una ventana oculta.
            dialogo.transient("")
            dialogo.deiconify()
            datos = dialogo.mostrar()
            if not datos:
                return 1
            aplicar(conexion, datos[1])
        finally:
            conexion.close()
        messagebox.showinfo(
            "Contraseña cambiada",
            "Ya puedes entrar en la gestión con la contraseña nueva.", parent=raiz,
        )
        return 0
    finally:
        raiz.destroy()


__all__ = ["OPCION", "aplicar", "ejecutar", "parametros", "pedir_permiso"]
