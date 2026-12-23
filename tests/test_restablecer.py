"""Pruebas del restablecimiento de la contraseña de administración."""

from __future__ import annotations

import runpy
from pathlib import Path

import pytest

tk = pytest.importorskip("tkinter")

from controlhorario import db, restablecer  # noqa: E402
from controlhorario.seguridad import hash_secreto, verificar_secreto  # noqa: E402

NUEVA = "una frase larga que recuerdo"


def test_cambia_la_clave_y_lo_anota(conexion, trabajador):
    db.guardar_config(conexion, "clave_admin", hash_secreto("LaQueSeOlvido123"))
    restablecer.aplicar(conexion, NUEVA)
    almacenada = db.leer_config(conexion, "clave_admin")
    assert verificar_secreto(NUEVA, almacenada)
    assert not verificar_secreto("LaQueSeOlvido123", almacenada)
    fila = conexion.execute(
        "SELECT accion FROM auditoria ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert fila["accion"] == "CLAVE_ADMIN_RESTABLECIDA"
    assert db.verificar_integridad(conexion)["integro"]


def test_se_indica_la_carpeta_de_datos():
    assert restablecer.parametros(Path("mis datos"))[-3:-1] == [
        restablecer.OPCION, "mis datos",
    ]


def test_sin_permiso_de_windows_no_se_abre_nada(monkeypatch, tmp_path):
    pedidos = []
    monkeypatch.setenv("CONTROLHORARIO_DATOS", str(tmp_path))
    monkeypatch.setattr(restablecer.sys, "platform", "win32")
    monkeypatch.setattr(restablecer, "_es_administrador", lambda: False)
    monkeypatch.setattr(
        restablecer, "pedir_permiso", lambda *a: pedidos.append(a) or False
    )
    assert restablecer.ejecutar([str(tmp_path)]) == 1
    assert len(pedidos) == 1


def test_la_ventana_se_ve_y_cambia_la_clave(monkeypatch, tmp_path):
    from controlhorario.ui import dialogos

    monkeypatch.setenv("CONTROLHORARIO_DATOS", str(tmp_path))
    monkeypatch.setattr(restablecer, "_es_administrador", lambda: True)
    monkeypatch.setattr(restablecer.messagebox, "showinfo", lambda *a, **k: None)
    db.conectar().close()
    visto = []

    def rellenar(dialogo):
        dialogo.colocar()
        dialogo.update()
        visto.append(dialogo.winfo_viewable())
        dialogo.nueva1.insert(0, NUEVA)
        dialogo.nueva2.insert(0, NUEVA)
        dialogo.aceptar()
        return dialogo.resultado

    monkeypatch.setattr(dialogos.DialogoCambiarClave, "mostrar", rellenar)
    try:
        assert restablecer.ejecutar([str(tmp_path)]) == 0
    except tk.TclError as exc:  # pragma: no cover - depende del entorno
        pytest.skip(f"sin pantalla disponible: {exc}")
    assert visto == [1]
    conexion = db.conectar()
    assert verificar_secreto(NUEVA, db.leer_config(conexion, "clave_admin"))
    conexion.close()


def test_si_windows_no_da_el_permiso_no_se_pide_sin_fin(monkeypatch, tmp_path):
    monkeypatch.setenv("CONTROLHORARIO_DATOS", str(tmp_path))
    monkeypatch.setattr(restablecer.sys, "platform", "win32")
    monkeypatch.setattr(restablecer, "_es_administrador", lambda: False)
    monkeypatch.setattr(restablecer.messagebox, "showerror", lambda *a, **k: None)
    monkeypatch.setattr(
        restablecer, "pedir_permiso", lambda *a: pytest.fail("se ha vuelto a pedir")
    )
    opciones = restablecer.parametros(tmp_path)
    assert restablecer.ejecutar(opciones[opciones.index(restablecer.OPCION) + 1:]) == 1


def test_el_exe_atiende_la_opcion(monkeypatch):
    """El .exe no arranca por __main__, sino por construir/lanzador.py."""
    recibido = []
    monkeypatch.setattr(restablecer, "ejecutar", lambda a: recibido.append(a) or 0)
    monkeypatch.setattr("sys.argv", ["ControlHorario.exe", restablecer.OPCION, "x"])
    raiz = Path(__file__).resolve().parent.parent
    lanzador = runpy.run_path(str(raiz / "construir" / "lanzador.py"))
    assert lanzador["main"]() == 0
    assert recibido == [["x"]]


def test_el_panel_avisa_del_cambio(conexion, ajustes):
    from controlhorario import normativa

    restablecer.aplicar(conexion, NUEVA)
    codigos = {a.codigo for a in normativa.diagnostico(conexion, [], ajustes)}
    assert "CLAVE_RESTABLECIDA" in codigos
