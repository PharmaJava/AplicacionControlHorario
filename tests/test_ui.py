"""Pruebas de la interfaz.

Necesitan una pantalla: en Windows la hay siempre, en Linux basta con Xvfb.
Donde no la haya, se saltan solas en vez de fallar.
"""

from __future__ import annotations

import datetime as dt

import pytest

tk = pytest.importorskip("tkinter")

from controlhorario import db, dominio as dom  # noqa: E402
from controlhorario.seguridad import hash_secreto  # noqa: E402

CLAVE = "ContrasenaLargaDePrueba"


@pytest.fixture
def app():
    """Aplicación ya configurada, para que no salte el asistente inicial."""
    from controlhorario.ui.app import Aplicacion

    conexion = db.conectar()
    db.guardar_config(conexion, "clave_admin", hash_secreto(CLAVE))
    conexion.close()

    try:
        ventana = Aplicacion()
    except tk.TclError as exc:  # pragma: no cover - depende del entorno
        pytest.skip(f"sin pantalla disponible: {exc}")
    ventana.withdraw()
    yield ventana
    ventana.destroy()


@pytest.fixture
def ana(app):
    return dom.alta_trabajador(
        app.conexion, app.cifrador, nombre="Ana Ruiz Gómez", pin="4791"
    )


def _panel(app):
    app.navegar("panel")
    return app._vistas["panel"]


# --------------------------------------------------------------------------- #
# Autocompletado del código
# --------------------------------------------------------------------------- #

def test_el_autocompletado_propone_por_codigo_y_por_nombre(app, ana):
    """Quien no recuerda su código teclea su nombre y lo encuentra igual."""
    app.navegar("fichar")
    campo = app._vistas["fichar"].entrada_codigo

    assert [c for c, _ in campo._coincidencias("e00")] == [ana.codigo]
    assert [c for c, _ in campo._coincidencias("ana")] == [ana.codigo]
    assert [c for c, _ in campo._coincidencias("ruiz")] == [ana.codigo]
    assert campo._coincidencias("zzz") == []


def test_el_autocompletado_no_enseña_a_quien_está_de_baja(app, ana):
    dom.baja_trabajador(app.conexion, app.cifrador, ana.id)
    app.navegar("fichar")
    vista = app._vistas["fichar"]
    vista.refrescar()
    assert vista.entrada_codigo._coincidencias("ana") == []


# --------------------------------------------------------------------------- #
# Salida rápida desde el panel
# --------------------------------------------------------------------------- #

def test_el_panel_ficha_la_salida_con_la_sesión_abierta(app, ana, monkeypatch):
    from controlhorario.ui import vistas

    dom.fichar(app.conexion, ana.id, "ENTRADA")
    panel = _panel(app)
    assert panel._presentes == {str(ana.id): ana.nombre}

    app._renovar_sesion()
    monkeypatch.setattr(vistas.messagebox, "askyesno", lambda *a, **k: True)
    panel.fichar_salida(str(ana.id))

    assert dom.estado_actual(app.conexion, ana.id) == dom.FUERA
    evento = dom.eventos_efectivos(app.conexion, trabajador_id=ana.id)[-1]
    assert (evento.tipo, evento.origen, evento.autor) == ("SALIDA", "PANEL", "admin")


def test_el_panel_no_ficha_la_salida_sin_contraseña(app, ana, monkeypatch):
    """El panel se ve sin contraseña, así que el cierre ajeno sí la pide.

    De lo contrario cualquiera podría cerrar la jornada de un compañero y el
    registro dejaría de ser fiable, que es justo lo que exige el art. 34.9 ET.
    """
    from controlhorario.ui import app as modulo_app, vistas

    dom.fichar(app.conexion, ana.id, "ENTRADA")
    panel = _panel(app)

    class AccesoCancelado:
        def __init__(self, *args, **kwargs):
            pass

        def mostrar(self):
            return None

    monkeypatch.setattr(modulo_app, "DialogoAcceso", AccesoCancelado)
    monkeypatch.setattr(vistas.messagebox, "askyesno", lambda *a, **k: True)
    panel.fichar_salida(str(ana.id))

    assert dom.estado_actual(app.conexion, ana.id) == dom.DENTRO


def test_el_panel_sin_nadie_dentro_no_ofrece_filas_que_fichar(app, ana):
    panel = _panel(app)
    assert panel._presentes == {}


def test_el_rótulo_de_pantalla_usa_el_nombre_corto(app):
    app.ajustes.empresa = "Farmacia Ejemplo S.L."
    app.ajustes.nombre_visible = "Farmacia Ejemplo"
    app.refrescar_todo()
    assert app.etiqueta_empresa.cget("text") == "Farmacia Ejemplo"


def test_la_lista_de_sugerencias_no_se_queda_flotando(app, ana):
    """Al cambiar de pantalla con la lista abierta, la lista se recoge."""
    app.navegar("fichar")
    campo = app._vistas["fichar"].entrada_codigo
    campo.entrada.insert(0, "an")
    campo._mostrar(campo._coincidencias("an"))
    assert campo._visible

    app._renovar_sesion()
    app.navegar("equipo")
    app.update_idletasks()
    campo._vigilar_visibilidad()
    assert not campo._visible


# --------------------------------------------------------------------------- #
# Panel al día y salidas olvidadas
# --------------------------------------------------------------------------- #

def test_el_panel_se_actualiza_sin_salir_y_entrar(app, ana, monkeypatch):
    panel = _panel(app)
    dom.fichar(app.conexion, ana.id, "ENTRADA")
    monkeypatch.setattr(panel, "winfo_ismapped", lambda: True)
    panel._actualizar()
    assert str(ana.id) in panel._presentes
    assert panel._datos["Fichados ahora"][0].cget("text") == "1"


def test_la_salida_olvidada_pregunta_la_hora_de_verdad(app, ana, monkeypatch):
    """Con la hora actual saldría una jornada de más de un día."""
    from controlhorario.ui import vistas

    entrada = db.ahora_utc() - dt.timedelta(hours=30)
    salida = entrada + dt.timedelta(hours=8)
    dom.fichar(app.conexion, ana.id, "ENTRADA", momento=entrada)
    panel = _panel(app)
    app._renovar_sesion()
    pedido = {}

    class ManualRelleno:
        def __init__(self, *_args, **kwargs):
            pedido.update(kwargs)

        def mostrar(self):
            return {"tipo": "SALIDA", "momento": salida,
                    "modalidad": "PRESENCIAL", "nota": "Se fue sin fichar"}

    monkeypatch.setattr(vistas, "DialogoFichajeManual", ManualRelleno)
    panel.fichar_salida(str(ana.id))

    assert pedido["tipo"] == "SALIDA"
    jornada = dom.jornadas_de(app.conexion, ana.id)[-1]
    assert jornada.minutos_presencia == 8 * 60
    assert dom.eventos_efectivos(app.conexion)[-1].origen == "MANUAL"


# --------------------------------------------------------------------------- #
# Registros
# --------------------------------------------------------------------------- #

def test_registros_lo_reciente_arriba_y_del_dia_a_sus_fichajes(app, ana):
    ahora = db.ahora_utc()
    for dias in (3, 2):
        inicio = ahora - dt.timedelta(days=dias)
        dom.fichar(app.conexion, ana.id, "ENTRADA", momento=inicio)
        dom.fichar(app.conexion, ana.id, "SALIDA",
                   momento=inicio + dt.timedelta(hours=8))
    app._renovar_sesion()
    app.navegar("registros")
    vista = app._vistas["registros"]
    arbol = vista.tabla.arbol
    filas = arbol.get_children()
    esperado = db.a_local(ahora - dt.timedelta(days=2)).strftime("%d/%m/%Y")
    assert arbol.set(filas[0], "fecha") == esperado

    vista.tabla.elegir(filas[1])
    vista.rectificar()
    assert vista.ver_fichajes.get()
    entrada = dom.eventos_efectivos(app.conexion, trabajador_id=ana.id)[0]
    assert vista.tabla.seleccionado() == str(entrada.id)
    assert arbol.heading("salida", "text") == "Fichaje"


# --------------------------------------------------------------------------- #
# Tema, sesión y terminal
# --------------------------------------------------------------------------- #

def test_el_tema_cambia_al_momento_y_respeta_lo_escrito(app, ana):
    app._renovar_sesion()
    app.navegar("ajustes")
    app._vistas["ajustes"].empresa.insert(0, "A medias")
    antes = app.lateral.cget("bg")

    app.alternar_tema()
    app.update_idletasks()

    assert app.vista_actual == "ajustes"
    assert app.lateral.cget("bg") != antes
    assert app._vistas["ajustes"].empresa.get() == "A medias"


def test_la_sesion_se_alarga_al_usar_la_gestion_pero_no_el_terminal(app):
    app._renovar_sesion()
    app.navegar("equipo")
    app._admin_hasta = corto = dt.datetime.now() + dt.timedelta(minutes=1)
    app._en_uso()
    assert app._admin_hasta > corto

    app.navegar("fichar")
    app._admin_hasta = corto
    app._en_uso()
    assert app._admin_hasta == corto


def test_el_terminal_se_cierra_si_nadie_lo_toca(app, ana):
    app.navegar("fichar")
    vista = app._vistas["fichar"]
    vista.MS_SIN_USO = 1
    vista.entrada_codigo.set(ana.codigo)
    vista.entrada_pin.insert(0, "4791")
    vista.identificar()
    assert vista.trabajador is not None
    app.after(50, lambda: None)
    fin = dt.datetime.now() + dt.timedelta(seconds=2)
    while vista.trabajador is not None and dt.datetime.now() < fin:
        app.update()
    assert vista.trabajador is None


def test_la_pantalla_de_fichar_estrena_el_nombre_nuevo(app):
    app.navegar("fichar")
    app.ajustes.nombre_visible = "Nombre nuevo"
    app.navegar("fichar")
    assert app._vistas["fichar"].etiqueta_empresa.cget("text") == "Nombre nuevo"


def test_los_dialogos_crecen_hasta_que_cabe_todo(app):
    from controlhorario.ui import dialogos

    # Windows no dibuja los diálogos de una ventana oculta: medirían 1 px.
    app.deiconify()
    app.update()
    for crear in (
        lambda: dialogos.DialogoFichajeManual(app, app.tema, "Ana"),
        lambda: dialogos.DialogoPeriodo(app, app.tema),
        lambda: dialogos.AsistenteInicial(app, app.tema, True),
    ):
        dialogo = crear()
        dialogo.colocar()
        dialogo.update()
        assert dialogo.winfo_height() >= dialogo.winfo_reqheight()
        assert dialogo.winfo_width() >= dialogo.winfo_reqwidth()
        dialogo.destroy()


def test_la_rueda_desplaza_los_ajustes(app):
    app.deiconify()
    app._renovar_sesion()
    app.navegar("ajustes")
    app.update()
    app._rueda(2)
    assert app._vistas["ajustes"].lienzo.yview()[0] > 0


def test_el_terminal_no_apunta_la_noche_a_quien_olvido_salir(app, ana, monkeypatch):
    from controlhorario.ui import vistas

    entrada = db.ahora_utc() - dt.timedelta(hours=30)
    dom.fichar(app.conexion, ana.id, "ENTRADA", momento=entrada)
    app.navegar("fichar")
    vista = app._vistas["fichar"]
    vista.entrada_codigo.set(ana.codigo)
    vista.entrada_pin.insert(0, "4791")
    vista.identificar()
    textos = [
        w.cget("text") for w in vista.marco_acciones.winfo_children()
        if isinstance(w, vistas.ttk.Button)
    ]
    assert textos == ["Poner la hora de salida"]

    class SalidaRellena:
        def __init__(self, *_args, **_kwargs):
            pass

        def cancelar(self):
            pass

        def mostrar(self):
            return {"tipo": "SALIDA", "momento": entrada + dt.timedelta(hours=7),
                    "modalidad": "PRESENCIAL", "nota": "Olvidé fichar"}

    monkeypatch.setattr(vistas, "DialogoFichajeManual", SalidaRellena)
    vista.cerrar_olvido(db.a_local(entrada))
    evento = dom.eventos_efectivos(app.conexion)[-1]
    assert (evento.origen, evento.autor) == ("MANUAL", ana.codigo)
    assert dom.jornadas_de(app.conexion, ana.id)[-1].minutos_presencia == 7 * 60


def test_el_panel_no_anota_si_la_gestion_caduca_con_la_pregunta_abierta(
    app, ana, monkeypatch
):
    from controlhorario.ui import vistas

    dom.fichar(app.conexion, ana.id, "ENTRADA")
    panel = _panel(app)
    app._renovar_sesion()

    def caduca(*_args, **_kwargs):
        app._admin_hasta = None
        return True

    monkeypatch.setattr(vistas.messagebox, "askyesno", caduca)
    panel.fichar_salida(str(ana.id))
    assert dom.estado_actual(app.conexion, ana.id) == dom.DENTRO


# --------------------------------------------------------------------------- #
# Acerca de y actualizaciones
# --------------------------------------------------------------------------- #

@pytest.fixture
def nueva(app, monkeypatch):
    """Hay una versión nueva, la copia se puede actualizar y no se usa la red."""
    from controlhorario import actualizaciones

    lanzados = []
    monkeypatch.setattr(actualizaciones, "puede_instalarse", lambda: True)
    monkeypatch.setattr(actualizaciones, "descargar", lambda v: "instalador.exe")
    monkeypatch.setattr(app, "actualizar_con", lambda *a: lanzados.append(a))
    monkeypatch.setattr(
        app.actualizador, "_en_segundo_plano",
        lambda tarea, al_acabar: al_acabar(tarea()),
    )
    return actualizaciones.Version("9999.1.0", "https://github.com/", "0" * 64), lanzados


def test_la_version_nueva_se_instala_sola_si_nadie_usa_el_programa(app, nueva):
    version, lanzados = nueva
    app._ultimo_uso = dt.datetime.now() - dt.timedelta(hours=1)
    app.actualizador._encontrada(version)
    assert lanzados == [("instalador.exe", "9999.1.0")]


def test_no_se_instala_mientras_alguien_lo_usa(app, nueva):
    version, lanzados = nueva
    app._ultimo_uso = dt.datetime.now()
    app.actualizador._encontrada(version)
    assert lanzados == []
    assert "lista para instalarse" in app.actualizador.mensaje


def test_una_actualizacion_fallida_no_se_reintenta_sola(app, nueva):
    version, lanzados = nueva
    app._ultimo_uso = dt.datetime.now() - dt.timedelta(hours=1)
    app.ajustes.version_intentada = "9999.1.0"
    app.actualizador._encontrada(version)
    assert lanzados == []
    assert "no se pudo instalar" in app.actualizador.mensaje


def test_acerca_de_ofrece_la_version_nueva(app, nueva):

    app.ajustes.actualizar_solo = False
    app.navegar("acerca")
    vista = app._vistas["acerca"]
    assert str(vista.boton.cget("text")) == "Buscar actualizaciones"
    app.actualizador._encontrada(nueva[0])
    assert str(vista.boton.cget("text")) == "Actualizar ahora"
    assert nueva[1] == []


@pytest.mark.parametrize("acepta", [True, False])
def test_actualizar_a_mano_pregunta_antes_de_cerrar(app, nueva, monkeypatch, acepta):
    from controlhorario.ui import actualizador

    version, lanzados = nueva
    monkeypatch.setattr(actualizador.messagebox, "askyesno", lambda *a, **k: acepta)
    app.actualizador.version = version
    app.actualizador.instalar_ahora()
    assert bool(lanzados) is acepta


def test_se_puede_copiar_el_correo_de_donaciones(app):
    from controlhorario.version import CORREO_DONACIONES

    app.navegar("acerca")
    app._vistas["acerca"].copiar_correo()
    assert app.clipboard_get() == CORREO_DONACIONES
