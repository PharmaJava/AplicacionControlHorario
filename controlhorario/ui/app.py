"""Ventana principal: navegación lateral, sesión de administración y arranque."""

from __future__ import annotations

import datetime as dt
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from .. import actualizaciones, cuelgues, db, migracion, normativa
from ..config import Ajustes, directorio_datos
from ..empaquetado import ruta_recurso
from ..dominio import Trabajador, listar_trabajadores
from ..seguridad import Cifrador, hash_secreto, verificar_secreto
from ..version import NOMBRE_LARGO, __version__, credito
from .dialogos import AsistenteInicial, DialogoAcceso
from .actualizador import Actualizador
from .tema import Tema, activar_nitidez
from .vistas import VISTAS
from .widgets import Aviso, Pastilla, centrar

# La sesión de administración caduca sola: el equipo suele estar en una zona
# común y quedarse abierto sería un agujero de acceso a datos personales.
MINUTOS_SESION = 15


class Aplicacion(tk.Tk):
    def __init__(self) -> None:
        activar_nitidez()
        super().__init__()

        self.ajustes = Ajustes.cargar()
        self.title(f"{NOMBRE_LARGO} · {__version__}")
        self.minsize(940, 620)

        self.tema = Tema(self, self.ajustes.tema)
        self.conexion = db.conectar()
        self.cifrador = Cifrador()

        self._admin_hasta: dt.datetime | None = None
        self._vistas: dict[str, ttk.Frame] = {}
        self._botones: dict[str, ttk.Button] = {}
        self.vista_actual = "fichar"

        self._ultimo_uso = dt.datetime.now()
        self._instalador: Path | None = None
        self.actualizador = Actualizador(self)

        self._construir()
        self._poner_icono()
        self.aviso_flotante = Aviso(self, self.tema)

        centrar(self, int(1120 * self.tema.escala), int(720 * self.tema.escala))
        if self.ajustes.modo_terminal:
            self._maximizar()
        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.bind("<Control-q>", lambda _e: self.cerrar())
        self.bind("<F5>", lambda _e: self.refrescar_todo())
        # Windows avisa de la rueda con <MouseWheel>; Linux, con dos botones.
        self.bind("<MouseWheel>", lambda e: self._rueda(-e.delta / 120))
        self.bind("<Button-4>", lambda _e: self._rueda(-1))
        self.bind("<Button-5>", lambda _e: self._rueda(1))
        for gesto in ("<KeyPress>", "<ButtonPress>"):
            self.bind_all(gesto, self._en_uso, add="+")

        self.after(200, self._primera_ejecucion)
        self._vigilar_sesion()
        self.actualizador.arrancar()
        self._latir()

    # -- construcción -------------------------------------------------------- #
    def _construir(self) -> None:
        p = self.tema.paleta

        self.lateral = tk.Frame(self, bg=p.superficie, width=int(236 * self.tema.escala))
        self.lateral.pack(side="left", fill="y")
        self.lateral.pack_propagate(False)

        marca = tk.Frame(self.lateral, bg=p.superficie)
        marca.pack(fill="x", padx=18, pady=(20, 6))
        tk.Label(
            marca, text="Control Horario", bg=p.superficie, fg=p.texto,
            font=self.tema.f_seccion, anchor="w",
        ).pack(fill="x")
        self.etiqueta_empresa = tk.Label(
            marca, text=self.ajustes.rotulo() or "Registro de jornada",
            bg=p.superficie, fg=p.texto_suave, font=self.tema.f_micro,
            anchor="w", wraplength=int(196 * self.tema.escala), justify="left",
        )
        self.etiqueta_empresa.pack(fill="x", pady=(2, 0))

        tk.Frame(self.lateral, height=1, bg=p.borde).pack(fill="x", pady=12, padx=14)

        for clave, etiqueta, _ in VISTAS:
            boton = ttk.Button(
                self.lateral, text=f"  {etiqueta}", style="Nav.TButton",
                command=lambda c=clave: self.navegar(c), takefocus=False,
            )
            boton.pack(fill="x", padx=10, pady=1)
            self._botones[clave] = boton

        pie = tk.Frame(self.lateral, bg=p.superficie)
        pie.pack(side="bottom", fill="x", padx=10, pady=14)

        # El estado de acceso se explica solo: nada de «Sin sesión», que no
        # dice a nadie qué es ni qué hacer con ello. Va en su propio marco para
        # que al repintarlo no se cuele por debajo de lo que hay más abajo.
        self.marco_acceso = tk.Frame(pie, bg=p.superficie)
        self.marco_acceso.pack(fill="x")
        self.pastilla_sesion = Pastilla(self.marco_acceso, self.tema, "", "info")
        self.boton_sesion = ttk.Button(
            self.marco_acceso, text="", style="Nav.TButton",
            command=self.alternar_sesion, takefocus=False,
        )
        self.aviso_acceso = tk.Label(
            self.marco_acceso, bg=p.superficie, fg=p.texto_suave,
            font=self.tema.f_micro, anchor="w", justify="left",
            wraplength=int(196 * self.tema.escala),
        )
        ttk.Button(
            pie, text="  Cambiar tema", style="Nav.TButton",
            # Se deja para después: el propio botón se destruye al repintar.
            command=lambda: self.after_idle(self.alternar_tema), takefocus=False,
        ).pack(fill="x")
        self._pintar_estado_sesion()

        tk.Label(
            pie, text=credito(), bg=p.superficie, fg=p.texto_suave,
            font=self.tema.f_micro, anchor="w",
        ).pack(fill="x", padx=16, pady=(10, 0))

        self.contenido = ttk.Frame(self)
        self.contenido.pack(side="left", fill="both", expand=True)
        self.navegar("fichar")

    # -- navegación ----------------------------------------------------------- #
    def navegar(self, clave: str) -> None:
        definicion = next((v for v in VISTAS if v[0] == clave), None)
        if definicion is None:
            return
        _, _, clase = definicion

        if clase.requiere_admin and not self.sesion_activa():
            if not self.exigir_admin(f"Para entrar en «{definicion[1]}»"):
                return

        for vista in self._vistas.values():
            vista.pack_forget()

        if clave not in self._vistas:
            self._vistas[clave] = clase(self.contenido, self)
        vista = self._vistas[clave]
        vista.pack(fill="both", expand=True)
        vista.refrescar()
        self.vista_actual = clave

        for otra, boton in self._botones.items():
            boton.configure(
                style="NavActivo.TButton" if otra == clave else "Nav.TButton"
            )

    def _rueda(self, pasos: float) -> None:
        vista = self._vistas.get(self.vista_actual)
        if vista is not None and pasos:
            vista.rueda(pasos)

    def refrescar_todo(self) -> None:
        self._cache_trabajadores = None
        self.etiqueta_empresa.configure(
            text=self.ajustes.rotulo() or "Registro de jornada"
        )
        vista = self._vistas.get(self.vista_actual)
        if vista is not None:
            vista.refrescar()

    # -- sesión de administración ---------------------------------------------- #
    def sesion_activa(self) -> bool:
        return (
            self._admin_hasta is not None
            and dt.datetime.now() < self._admin_hasta
        )

    def exigir_admin(self, motivo: str = "") -> bool:
        if self.sesion_activa():
            self._renovar_sesion()
            return True
        almacenada = db.leer_config(self.conexion, "clave_admin")
        if not almacenada:
            return False
        clave = DialogoAcceso(
            self, self.tema, f"{motivo} necesitas la contraseña de administración."
        ).mostrar()
        if clave is None:
            return False
        if not verificar_secreto(clave, almacenada):
            db.registrar_auditoria(
                self.conexion, actor="desconocido", accion="ACCESO_FALLIDO"
            )
            messagebox.showerror(
                "Acceso denegado", "La contraseña no es correcta.", parent=self
            )
            return False
        self._renovar_sesion()
        db.registrar_auditoria(self.conexion, actor="admin", accion="ACCESO_ADMIN")
        return True

    def _en_uso(self, _evento: tk.Event | None = None) -> None:
        """Teclear o pulsar en una pantalla de gestión alarga la sesión.

        Sólo ahí: en «Fichar» y en el Panel puede haber cualquiera, y sus
        clics no deben mantener abierta la administración.
        """
        self._ultimo_uso = dt.datetime.now()
        definicion = next((v for v in VISTAS if v[0] == self.vista_actual), None)
        if definicion and definicion[2].requiere_admin and self.sesion_activa():
            self._admin_hasta = dt.datetime.now() + dt.timedelta(
                minutes=MINUTOS_SESION
            )

    def _renovar_sesion(self) -> None:
        self._admin_hasta = dt.datetime.now() + dt.timedelta(minutes=MINUTOS_SESION)
        self._pintar_estado_sesion()

    def _pintar_estado_sesion(self) -> None:
        """Deja claro si la administración está abierta y qué protege."""
        for widget in (self.pastilla_sesion, self.boton_sesion, self.aviso_acceso):
            widget.pack_forget()

        if self.sesion_activa():
            self.pastilla_sesion.tono("info", "Administración abierta")
            self.pastilla_sesion.pack(anchor="w", padx=8, pady=(0, 6))
            self.boton_sesion.configure(text="  Salir de la gestión")
            self.aviso_acceso.configure(
                text=f"Se cierra sola tras {MINUTOS_SESION} min sin usarla."
            )
        else:
            self.boton_sesion.configure(text="  Acceder a la gestión")
            self.aviso_acceso.configure(
                text="Equipo, Registros, Informes y Ajustes piden contraseña."
            )
        self.boton_sesion.pack(fill="x")
        self.aviso_acceso.pack(fill="x", padx=8, pady=(4, 8))

    def alternar_sesion(self) -> None:
        """Un único botón: abre la administración o la cierra."""
        if self.sesion_activa():
            self.cerrar_sesion()
        elif self.exigir_admin("Para administrar el programa"):
            self.aviso("Administración abierta.", "exito")
            self.navegar("panel")

    def cerrar_sesion(self) -> None:
        if self._admin_hasta is None:
            return
        self._admin_hasta = None
        self._pintar_estado_sesion()
        for clave, vista in list(self._vistas.items()):
            definicion = next((v for v in VISTAS if v[0] == clave), None)
            if definicion and definicion[2].requiere_admin:
                vista.destroy()
                del self._vistas[clave]
        self.navegar("fichar")
        self.aviso("Administración cerrada. El terminal sigue disponible.", "info")

    def _vigilar_sesion(self) -> None:
        if self._admin_hasta is not None and not self.sesion_activa():
            self.cerrar_sesion()
            self.aviso(
                f"Administración cerrada tras {MINUTOS_SESION} minutos "
                "sin usarla.", "aviso",
            )
        self.after(30_000, self._vigilar_sesion)

    def _latir(self) -> None:
        cuelgues.latido()
        self.after(2_000, self._latir)

    def desocupada(self, segundos: int) -> bool:
        """¿Nadie está usando el programa desde hace un rato?"""
        fichar = self._vistas.get("fichar")
        return (
            not self.sesion_activa()
            and getattr(fichar, "trabajador", None) is None
            and self.grab_current() is None
            and dt.datetime.now() - self._ultimo_uso > dt.timedelta(seconds=segundos)
        )

    def actualizar_con(self, instalador: Path, version: str) -> None:
        """Cierra el programa y deja paso al instalador de la versión nueva."""
        self.ajustes.version_intentada = version
        self.ajustes.guardar()
        db.registrar_auditoria(
            self.conexion, actor=self.actor(), accion="ACTUALIZACION",
            detalle=f"{__version__} -> {version}",
        )
        self._instalador = instalador
        self.cerrar()

    def actor(self) -> str:
        return "admin" if self.sesion_activa() else "sistema"

    # -- datos ------------------------------------------------------------------ #
    _cache_trabajadores = None

    def trabajadores(self, incluir_bajas: bool = False) -> list[Trabajador]:
        return listar_trabajadores(self.conexion, self.cifrador, incluir_bajas)

    # -- utilidades -------------------------------------------------------------- #
    def aviso(self, texto: str, tono: str = "info", milisegundos: int = 4000) -> None:
        self.aviso_flotante.mostrar(texto, tono, milisegundos)

    def alternar_tema(self) -> None:
        """Cambia de claro a oscuro, o al revés, en el momento.

        Parte de los colores se fijan al crear cada pieza, así que se vuelve a
        montar la ventana. Lo que estuviera a medio escribir se conserva,
        salvo en «Fichar», donde se vuelve a pedir el código y el PIN.
        """
        nuevo = self.tema.alternar()
        self.ajustes.tema = nuevo
        self.ajustes.guardar()

        clave = self.vista_actual
        lienzo = getattr(self._vistas[clave], "lienzo", None)
        altura = lienzo.yview()[0] if lienzo else 0.0
        borrador = _borrador(self._vistas[clave]) if clave != "fichar" else None
        self.lateral.destroy()
        self.contenido.destroy()
        self._vistas = {}
        self._botones = {}
        self._construir()
        if clave != "fichar":
            self.navegar(clave)
            if self.vista_actual == clave:
                _recuperar(self._vistas[clave], borrador)
                if lienzo:
                    self.update_idletasks()
                    self._vistas[clave].lienzo.yview_moveto(altura)
        self.aviso_flotante.lift()

    # -- arranque ---------------------------------------------------------------- #
    def _primera_ejecucion(self) -> None:
        if db.leer_config(self.conexion, "clave_admin"):
            self._avisar_pendientes()
            return

        hay_historico = migracion.hay_datos_antiguos()
        datos = AsistenteInicial(self, self.tema, hay_historico).mostrar()
        if datos is None:
            self.destroy()
            return

        self.ajustes.empresa = datos["empresa"]
        self.ajustes.cif = datos["cif"]
        self.ajustes.centro_trabajo = datos["centro_trabajo"]
        self.ajustes.guardar()

        db.guardar_config(
            self.conexion, "clave_admin", hash_secreto(datos["contrasena"])
        )
        db.registrar_auditoria(
            self.conexion, actor="admin", accion="CONFIGURACION_INICIAL",
            detalle=f"Control Horario {__version__}",
        )
        self._renovar_sesion()

        if datos["importar"] and hay_historico:
            resultado = migracion.importar(self.conexion, self.cifrador)
            messagebox.showinfo(
                "Histórico importado",
                f"{resultado.resumen()}\n\n"
                "Los trabajadores importados no tienen PIN todavía. "
                "Asígnales uno en «Equipo» para que puedan fichar.",
                parent=self,
            )

        self.etiqueta_empresa.configure(
            text=self.ajustes.rotulo() or "Registro de jornada"
        )
        self.refrescar_todo()
        self._avisar_pendientes()

    def _avisar_pendientes(self) -> None:
        alertas = normativa.diagnostico(
            self.conexion, self.trabajadores(), self.ajustes
        )
        graves = [a for a in alertas if a.gravedad == normativa.GRAVE]
        if graves:
            self.aviso(
                f"{len(graves)} aviso(s) de cumplimiento pendientes. "
                "Míralos en el Panel.",
                "error",
                7000,
            )

    def _poner_icono(self) -> None:
        """Icono de la ventana y de la barra de tareas.

        Se intenta primero el .ico (lo único que entiende Windows para la
        ventana) y luego el .png. Que falle no debe impedir arrancar: sin
        icono el programa funciona igual.
        """
        try:
            ico = ruta_recurso("icono.ico")
            if ico.exists():
                self.iconbitmap(default=str(ico))
                return
        except tk.TclError:
            pass
        try:
            png = ruta_recurso("icono_256.png")
            if png.exists():
                self._icono = tk.PhotoImage(file=str(png))
                self.iconphoto(True, self._icono)
        except tk.TclError:
            pass

    def _maximizar(self) -> None:
        """Pantalla completa para el equipo que hace de terminal de fichaje.

        La forma de maximizar cambia según el gestor de ventanas, así que se
        prueban las dos y se deja pasar el fallo: no arrancar por no poder
        maximizar sería peor.
        """
        for intento in (
            lambda: self.state("zoomed"),
            lambda: self.attributes("-zoomed", True),
        ):
            try:
                intento()
                return
            except tk.TclError:
                continue

    def cerrar(self) -> None:
        try:
            if self.ajustes.copia_automatica:
                db.copia_seguridad(self.conexion, actor="cierre")
        except Exception as exc:  # no impedir el cierre por un fallo de copia
            if self._instalador is None:  # al actualizar no hay nadie delante
                messagebox.showwarning(
                    "Copia de seguridad",
                    f"No se ha podido crear la copia automática:\n{exc}\n\n"
                    f"Tus datos siguen en {directorio_datos()}.",
                    parent=self,
                )
        try:
            self.conexion.close()
        except Exception:
            pass
        self.destroy()
        if self._instalador is not None:
            actualizaciones.instalar(self._instalador)


def _campos(widget: tk.Misc) -> list[ttk.Entry]:
    """Campos de texto y desplegables que cuelgan de un widget, en orden."""
    encontrados = [widget] if isinstance(widget, ttk.Entry) else []
    for hijo in widget.winfo_children():
        encontrados += _campos(hijo)
    return encontrados


def _borrador(vista: tk.Misc) -> tuple[list[str], dict[str, object]]:
    casillas = {
        nombre: valor.get() for nombre, valor in vars(vista).items()
        if isinstance(valor, tk.Variable)
    }
    return [campo.get() for campo in _campos(vista)], casillas


def _recuperar(vista: tk.Misc, borrador: tuple[list[str], dict[str, object]]) -> None:
    textos, casillas = borrador
    for campo, texto in zip(_campos(vista), textos, strict=True):
        if isinstance(campo, ttk.Combobox):
            campo.set(texto)
        else:
            campo.delete(0, "end")
            campo.insert(0, texto)
    for nombre, valor in casillas.items():
        getattr(vista, nombre).set(valor)
    vista.refrescar()


def ejecutar() -> None:
    Aplicacion().mainloop()


__all__ = ["Aplicacion", "ejecutar"]
