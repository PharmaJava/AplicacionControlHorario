"""Usa el programa al azar durante unos segundos buscando que se quede bloqueado.

Pulsa botones, abre y cierra diálogos y cambia de pantalla con los
temporizadores acelerados.  Se ejecuta también en Windows antes de publicar, que
es donde importa: allí un diálogo puede quedar oculto y bloquear la ventana.
"""

from __future__ import annotations

import datetime as dt
import random
import time
import traceback

import pytest

tk = pytest.importorskip("tkinter")
from tkinter import filedialog, messagebox  # noqa: E402

from controlhorario import db, dominio as dom  # noqa: E402
from controlhorario.seguridad import hash_secreto  # noqa: E402

CLAVE = "ContrasenaLargaDePrueba"
SEGUNDOS = 12


def _dentro(widget):
    for hijo in widget.winfo_children():
        yield hijo
        yield from _dentro(hijo)


def test_no_se_queda_bloqueado(monkeypatch, tmp_path):
    from controlhorario import actualizaciones, arranque, restablecer
    from controlhorario.ui import app as modulo, vistas

    azar = random.Random(7)
    monkeypatch.setenv("CONTROLHORARIO_DATOS", str(tmp_path))
    for nombre in ("showinfo", "showwarning", "showerror"):
        monkeypatch.setattr(messagebox, nombre, lambda *a, **k: "ok")
    for nombre in ("askyesno", "askokcancel"):
        monkeypatch.setattr(messagebox, nombre, lambda *a, **k: azar.random() < 0.6)
    for nombre in ("askopenfilename", "asksaveasfilename", "askdirectory"):
        monkeypatch.setattr(filedialog, nombre, lambda *a, **k: "")
    # Nada que salga del programa: ni red, ni navegador, ni arranque de Windows.
    monkeypatch.setattr(actualizaciones, "buscar", lambda: None)
    monkeypatch.setattr(restablecer, "pedir_permiso", lambda *a: False)
    monkeypatch.setattr(arranque, "activar", lambda *a, **k: tmp_path)
    monkeypatch.setattr(arranque, "desactivar", lambda *a, **k: None)
    monkeypatch.setattr(vistas, "_abrir", lambda *a: None)
    monkeypatch.setattr(vistas.webbrowser, "open", lambda *a, **k: True)
    monkeypatch.setattr(vistas.informes, "_destino", lambda n, c=None: tmp_path / n)
    monkeypatch.setattr(vistas.VistaPanel, "MS_ACTUALIZAR", 150)
    for nombre in ("MS_TRAS_FICHAR", "MS_SIN_USO", "MS_DIALOGO"):
        monkeypatch.setattr(vistas.VistaFichar, nombre, 400)

    conexion = db.conectar()
    db.guardar_config(conexion, "clave_admin", hash_secreto(CLAVE))
    conexion.close()
    try:
        app = modulo.Aplicacion()
    except tk.TclError as exc:  # pragma: no cover - depende del entorno
        pytest.skip(f"sin pantalla disponible: {exc}")
    for indice, horas in enumerate((3, 20, 5, 30)):
        persona = dom.alta_trabajador(
            app.conexion, app.cifrador, nombre=f"Persona {indice}", pin="4791"
        )
        dom.fichar(
            app.conexion, persona.id, "ENTRADA",
            momento=db.ahora_utc() - dt.timedelta(hours=horas),
        )

    fallos: list[str] = []
    app.report_callback_exception = lambda *e: fallos.append(
        "".join(traceback.format_exception(*e))
    )
    fin = time.monotonic() + SEGUNDOS
    estado = {"antes": time.monotonic(), "oculto": 0, "pulsados": 0}

    def paso() -> None:
        ahora = time.monotonic()
        if ahora - estado["antes"] > 5:
            fallos.append(f"parado {ahora - estado['antes']:.1f} s")
        estado["antes"] = ahora
        if ahora > fin or fallos:
            for hijo in app.winfo_children():
                if isinstance(hijo, tk.Toplevel):
                    hijo.destroy()
            app.after(50 if app.grab_current() else 1, app.quit)
            return
        app.after(15, paso)

        dialogo = app.grab_current()
        estado["oculto"] = (
            estado["oculto"] + 1 if dialogo and not dialogo.winfo_viewable() else 0
        )
        if estado["oculto"] > 60:
            fallos.append(f"diálogo oculto que bloquea la ventana: {dialogo}")
            return
        if dialogo is None and azar.random() < 0.05:
            app._renovar_sesion()
        visibles = [
            w for w in _dentro(dialogo or app)
            if w.winfo_viewable() and (dialogo or w.winfo_toplevel() == app)
        ]
        if not visibles:
            return
        elegido = azar.choice(visibles)
        clase = elegido.winfo_class()
        if clase in ("TButton", "Button", "TCheckbutton"):
            estado["pulsados"] += 1
            elegido.invoke()
        elif clase == "TEntry":
            elegido.delete(0, "end")
            elegido.insert(0, azar.choice(["4791", "E001", CLAVE, CLAVE, "12:30"]))

    app.after(300, paso)
    app.mainloop()
    app.destroy()
    assert fallos == []
    assert estado["pulsados"] > 30
