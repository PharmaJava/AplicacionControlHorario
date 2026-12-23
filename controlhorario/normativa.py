"""Reglas de cumplimiento y alertas.

Cada alerta cita el precepto que la sostiene para que quien la lea pueda
comprobarla.  Las referencias corresponden al texto refundido del Estatuto de
los Trabajadores (Real Decreto Legislativo 2/2015).

Aviso importante: esta comprobación es una **ayuda**, no un dictamen jurídico.
Los convenios colectivos pueden endurecer o flexibilizar varios de estos
límites (distribución irregular de jornada, descansos compensatorios, jornadas
especiales del RD 1561/1995…), así que los umbrales son configurables en
``Ajustes`` y las alertas deben revisarse con criterio.
"""

from __future__ import annotations

import datetime as dt
import sqlite3
from collections import defaultdict
from dataclasses import dataclass
from collections.abc import Iterable, Sequence

from . import db
from .config import Ajustes
from .dominio import Jornada, Trabajador, formatear_horas, jornadas_de

GRAVE = "grave"
AVISO = "aviso"
INFO = "info"

_ORDEN_GRAVEDAD = {GRAVE: 0, AVISO: 1, INFO: 2}


@dataclass(frozen=True)
class Alerta:
    codigo: str
    gravedad: str
    mensaje: str
    referencia: str
    trabajador_id: int | None = None
    trabajador: str = ""
    fecha: dt.date | None = None

    @property
    def fecha_texto(self) -> str:
        return self.fecha.strftime("%d/%m/%Y") if self.fecha else ""


# Pasadas estas horas sin salida se da por hecho que alguien olvidó fichar, y
# no que sigue trabajando.
HORAS_SIN_CERRAR = 16


def olvidada(jornada: Jornada, ahora: dt.datetime | None = None) -> bool:
    """¿Falta la salida, o simplemente la jornada está en curso?"""
    if not jornada.abierta:
        return False
    ahora = ahora or db.ahora_utc()
    return ahora - jornada.inicio > dt.timedelta(hours=HORAS_SIN_CERRAR)


def salida_dudosa(jornada: Jornada, ahora: dt.datetime | None = None) -> bool:
    """¿Conviene preguntar a qué hora salió, en vez de poner la actual?

    Además de las olvidadas, las que vienen de otro día y pasan de doce horas:
    quien se fue anoche sin fichar vuelve antes de que se cumplan dieciséis.
    Un turno de noche normal no llega a doce y se cierra como siempre.
    """
    if not jornada.abierta:
        return False
    ahora = ahora or db.ahora_utc()
    otro_dia = db.a_local(jornada.inicio).date() != db.a_local(ahora).date()
    return olvidada(jornada, ahora) or (
        otro_dia and ahora - jornada.inicio > dt.timedelta(hours=12)
    )


# --------------------------------------------------------------------------- #
# Reglas sobre jornadas
# --------------------------------------------------------------------------- #

def analizar_trabajador(
    jornadas: Sequence[Jornada],
    trabajador: Trabajador,
    ajustes: Ajustes,
    *,
    ahora: dt.datetime | None = None,
) -> list[Alerta]:
    """Aplica todas las reglas de jornada a una persona."""
    ahora = ahora or db.ahora_utc()
    alertas: list[Alerta] = []
    ordenadas = sorted(jornadas, key=lambda j: j.inicio)

    def alerta(codigo: str, gravedad: str, mensaje: str, referencia: str,
               fecha: dt.date | None) -> None:
        alertas.append(
            Alerta(
                codigo=codigo,
                gravedad=gravedad,
                mensaje=mensaje,
                referencia=referencia,
                trabajador_id=trabajador.id,
                trabajador=trabajador.nombre,
                fecha=fecha,
            )
        )

    # -- Jornadas abiertas -------------------------------------------------- #
    for jornada in ordenadas:
        if olvidada(jornada, ahora):
            horas = (ahora - jornada.inicio).total_seconds() / 3600
            alerta(
                "JORNADA_SIN_CERRAR",
                GRAVE,
                f"Jornada del {db.a_local(jornada.inicio):%d/%m/%Y %H:%M} sin "
                f"salida desde hace {horas:.0f} horas. Falta el fichaje de "
                "salida: anótala con un fichaje manual y su motivo.",
                "art. 34.9 ET (el registro debe reflejar inicio y fin)",
                jornada.fecha,
            )

    # -- Jornada diaria y pausas -------------------------------------------- #
    umbral_pausa = 4.5 if trabajador.es_menor else ajustes.umbral_pausa_horas
    minutos_pausa_exigidos = 30 if trabajador.es_menor else ajustes.pausa_minima_minutos

    # El límite es por día: en jornada partida, mañana y tarde se suman.
    limite_diario = ajustes.horas_diarias_ordinarias
    if trabajador.es_menor:
        limite_diario = min(limite_diario, 8)
    cerradas = [j for j in ordenadas if not j.abierta]
    dias = _dias_de_trabajo(cerradas, ajustes.descanso_entre_jornadas_horas)
    for grupo in dias:
        trabajadas = sum(
            j.minutos_trabajados(ajustes.pausas_computan_como_trabajo) for j in grupo
        )
        if trabajadas > limite_diario * 60:
            alerta(
                "JORNADA_DIARIA",
                AVISO,
                f"{formatear_horas(trabajadas)} trabajados en un día "
                f"(ordinaria máxima: {limite_diario:g} h"
                + (
                    " por ser menor de 18 años)." if trabajador.es_menor
                    else "). Sólo es válido si el convenio permite otra "
                    "distribución."
                ),
                "art. 34.3 ET",
                grupo[0].fecha,
            )

    for jornada in ordenadas:
        if jornada.abierta:
            continue
        if jornada.minutos_presencia > umbral_pausa * 60 and (
            jornada.minutos_pausa < minutos_pausa_exigidos
        ):
            alerta(
                "PAUSA_INSUFICIENTE",
                AVISO,
                f"Jornada continuada de {formatear_horas(jornada.minutos_presencia)} "
                f"con sólo {jornada.minutos_pausa} min de pausa "
                f"(mínimo {minutos_pausa_exigidos} min"
                + (" por ser menor de 18 años" if trabajador.es_menor else "")
                + ").",
                "art. 34.4 ET",
                jornada.fecha,
            )

    # -- Descanso entre jornadas -------------------------------------------- #
    # De la última salida de un día a la primera entrada del siguiente: el
    # mediodía de una jornada partida no es descanso entre jornadas.
    for hoy, manana in zip(dias, dias[1:], strict=False):
        anterior = max(hoy, key=lambda j: j.fin)
        siguiente = manana[0]
        descanso = (siguiente.inicio - anterior.fin).total_seconds() / 3600
        if 0 <= descanso < ajustes.descanso_entre_jornadas_horas:
            alerta(
                "DESCANSO_ENTRE_JORNADAS",
                GRAVE,
                f"Sólo {descanso:.1f} h entre la salida del "
                f"{db.a_local(anterior.fin):%d/%m} y la entrada del "
                f"{db.a_local(siguiente.inicio):%d/%m} "
                f"(mínimo {ajustes.descanso_entre_jornadas_horas:g} h).",
                "art. 34.3 ET",
                siguiente.fecha,
            )

    # -- Descanso semanal ---------------------------------------------------- #
    alertas.extend(_descanso_semanal(cerradas, trabajador, ajustes))

    # -- Cómputo semanal ----------------------------------------------------- #
    limite_semanal = trabajador.jornada_semanal or ajustes.horas_semanales
    for (anio, semana), grupo in _por_semana(ordenadas).items():
        minutos = sum(
            j.minutos_trabajados(ajustes.pausas_computan_como_trabajo) for j in grupo
        )
        if minutos > limite_semanal * 60:
            exceso = minutos - int(limite_semanal * 60)
            alerta(
                "EXCESO_SEMANAL",
                AVISO,
                f"Semana {semana}/{anio}: {formatear_horas(minutos)} trabajados, "
                f"{formatear_horas(exceso)} por encima de las "
                f"{limite_semanal:g} h pactadas. Si no se compensan ni responden a "
                "una distribución irregular, son horas extraordinarias "
                "(complementarias a tiempo parcial).",
                "art. 34.1, 35 y 12.5 ET",
                min(j.fecha for j in grupo),
            )

    # -- Horas extraordinarias anuales --------------------------------------- #
    for anio, grupo in _por_anio(ordenadas).items():
        minutos = sum(
            j.minutos_trabajados(ajustes.pausas_computan_como_trabajo) for j in grupo
        )
        semanas = len({(j.inicio.isocalendar()[0], j.inicio.isocalendar()[1])
                       for j in grupo})
        ordinarias = limite_semanal * 60 * semanas
        extra = minutos - ordinarias
        if extra > ajustes.horas_extra_anuales * 60:
            alerta(
                "HORAS_EXTRA_ANUALES",
                GRAVE,
                f"Año {anio}: aproximadamente {formatear_horas(int(extra))} por "
                f"encima de la jornada ordinaria, más del tope anual de "
                f"{ajustes.horas_extra_anuales} horas extraordinarias. Las que se "
                "compensen con descanso en cuatro meses no cuentan.",
                "art. 35.2 ET",
                dt.date(anio, 12, 31),
            )

    return alertas


# Salir a cenar en un turno de noche no termina la jornada, aunque la vuelta
# sea ya del día siguiente.
HORAS_MISMO_TURNO = 4


def _dias_de_trabajo(
    cerradas: Sequence[Jornada], descanso_horas: float
) -> list[list[Jornada]]:
    """Junta los tramos de un mismo día de trabajo.

    Son del mismo día los que empiezan en la misma fecha sin el descanso diario
    por medio (jornada partida) y los que separan pocas horas aunque se cruce la
    medianoche.
    """
    dias: list[list[Jornada]] = []
    for jornada in sorted(cerradas, key=lambda j: j.inicio):
        if dias:
            hueco = (jornada.inicio - dias[-1][-1].fin).total_seconds() / 3600
            misma_fecha = (
                db.a_local(jornada.inicio).date()
                == db.a_local(dias[-1][0].inicio).date()
            )
            if hueco < HORAS_MISMO_TURNO or (misma_fecha and hueco < descanso_horas):
                dias[-1].append(jornada)
                continue
        dias.append([jornada])
    return dias


def _por_semana(
    jornadas: Iterable[Jornada],
) -> dict[tuple[int, int], list[Jornada]]:
    grupos: dict[tuple[int, int], list[Jornada]] = defaultdict(list)
    for jornada in jornadas:
        local = db.a_local(jornada.inicio)
        anio, semana, _ = local.isocalendar()
        grupos[(anio, semana)].append(jornada)
    return grupos


def _por_anio(jornadas: Iterable[Jornada]) -> dict[int, list[Jornada]]:
    grupos: dict[int, list[Jornada]] = defaultdict(list)
    for jornada in jornadas:
        grupos[db.a_local(jornada.inicio).year].append(jornada)
    return grupos


def _semanas_sin_descanso(cerradas: Sequence[Jornada], minimo: float) -> list[dt.date]:
    """Lunes de las semanas a las que no les corresponde ningún descanso.

    Cada semana trabajada necesita un descanso de ``minimo`` horas, que puede
    caer hasta en la semana de al lado (catorce días). Cada descanso compensa
    tantas semanas como veces quepa el mínimo en él, nunca más.
    """
    ordenadas = sorted(cerradas, key=lambda j: j.inicio)
    fechas = [db.a_local(j.inicio).date() for j in ordenadas]
    lunes = sorted({f - dt.timedelta(days=f.weekday()) for f in fechas})

    descansos = []  # [desde, hasta, a cuántas semanas llega]
    for anterior, siguiente in zip(ordenadas, ordenadas[1:], strict=False):
        horas = (siguiente.inicio - anterior.fin).total_seconds() / 3600
        if horas >= minimo:
            descansos.append([anterior.fin, siguiente.inicio, int(horas // minimo)])

    faltan = []
    for semana in lunes:
        domingo = semana + dt.timedelta(days=6)
        # De lo que hubo antes del primer día y después del último no se sabe
        # nada: si en esa semana quedan días sin trabajar, no se afirma que
        # faltara descanso.
        if semana < fechas[0] <= domingo or semana <= fechas[-1] < domingo:
            continue
        desde = _medianoche(semana - dt.timedelta(days=7))
        hasta = _medianoche(semana + dt.timedelta(days=14))
        # Van en orden, así que se gasta primero el que antes deja de servir.
        for descanso in descansos:
            util = min(descanso[1], hasta) - max(descanso[0], desde)
            if descanso[2] and util.total_seconds() / 3600 >= minimo:
                descanso[2] -= 1
                break
        else:
            faltan.append(semana)
    return faltan


def _medianoche(fecha: dt.date) -> dt.datetime:
    return dt.datetime.combine(fecha, dt.time()).astimezone()


def _descanso_semanal(
    cerradas: Sequence[Jornada], trabajador: Trabajador, ajustes: Ajustes
) -> list[Alerta]:
    """Comprueba el descanso semanal ininterrumpido.

    El día y medio (dos días para menores) se suma a las doce horas entre
    jornadas en vez de absorberlas: 48 horas seguidas, según la STS 274/2026,
    de 12 de marzo.  Por debajo del día y medio es grave.  Entre medias queda en
    un único aviso por persona: la sentencia es reciente, el convenio puede
    matizarlo y afecta a horarios tan corrientes como librar desde el sábado a
    mediodía.
    """
    propio = ajustes.descanso_semanal_horas
    if trabajador.es_menor:
        propio = max(propio, 48)  # art. 37.1 ET: dos días para menores de 18
    completo = propio + ajustes.descanso_entre_jornadas_horas

    def alerta(gravedad: str, mensaje: str, fecha: dt.date) -> Alerta:
        return Alerta(
            codigo="DESCANSO_SEMANAL",
            gravedad=gravedad,
            mensaje=mensaje,
            referencia="art. 37.1 ET y STS 274/2026",
            trabajador_id=trabajador.id,
            trabajador=trabajador.nombre,
            fecha=fecha,
        )

    graves = _semanas_sin_descanso(cerradas, propio)
    justas = [s for s in _semanas_sin_descanso(cerradas, completo) if s not in graves]
    alertas = [
        alerta(
            GRAVE,
            f"Semana del {semana:%d/%m/%Y}: falta el descanso de {propio:g} h "
            "seguidas, ni en esa semana ni acumulado con la de al lado.",
            semana,
        )
        for semana in graves
    ]
    if justas:
        cuantas = (
            "1 semana" if len(justas) == 1 else f"{len(justas)} semanas"
        )
        alertas.append(
            alerta(
                AVISO,
                f"{cuantas} con un descanso de menos de {completo:g} h seguidas "
                f"({propio:g} de descanso semanal más "
                f"{ajustes.descanso_entre_jornadas_horas:g} entre jornadas); la "
                f"última, la del {justas[-1]:%d/%m/%Y}. Consúltalo con tu asesoría.",
                justas[-1],
            )
        )
    return alertas


# --------------------------------------------------------------------------- #
# Diagnóstico global de la instalación
# --------------------------------------------------------------------------- #

def analizar_periodo(
    conexion: sqlite3.Connection,
    trabajadores: Sequence[Trabajador],
    ajustes: Ajustes,
    desde: dt.datetime,
    hasta: dt.datetime,
) -> list[Alerta]:
    alertas: list[Alerta] = []
    for trabajador in trabajadores:
        jornadas = jornadas_de(conexion, trabajador.id, desde=desde, hasta=hasta)
        alertas.extend(analizar_trabajador(jornadas, trabajador, ajustes))
    return ordenar(alertas)


def diagnostico(
    conexion: sqlite3.Connection,
    trabajadores: Sequence[Trabajador],
    ajustes: Ajustes,
) -> list[Alerta]:
    """Revisa el estado de cumplimiento de la propia instalación."""
    alertas: list[Alerta] = []

    if not ajustes.empresa.strip():
        alertas.append(
            Alerta(
                "SIN_EMPRESA",
                AVISO,
                "No has rellenado los datos de la empresa. Los informes para la "
                "Inspección de Trabajo deben identificar a la empresa y el "
                "centro de trabajo.",
                "art. 34.9 ET",
            )
        )

    sin_pin = [t for t in trabajadores if not t.tiene_pin]
    if sin_pin:
        alertas.append(
            Alerta(
                "SIN_PIN",
                GRAVE,
                f"{len(sin_pin)} trabajador(es) sin PIN: "
                f"{', '.join(t.codigo for t in sin_pin[:5])}"
                + (" …" if len(sin_pin) > 5 else "")
                + ". Sin identificación personal el registro no es fiable, "
                "porque cualquiera puede fichar por otro.",
                "art. 34.9 ET (registro fiable)",
            )
        )

    informe = db.verificar_integridad(conexion)
    if not informe["integro"]:
        total = len(informe["eventos"]["incidencias"]) + len(
            informe["auditoria"]["incidencias"]
        )
        alertas.append(
            Alerta(
                "INTEGRIDAD",
                GRAVE,
                f"La cadena de integridad presenta {total} incidencia(s): la "
                "base de datos se ha modificado fuera de la aplicación. "
                "Revisa el informe de integridad y restaura una copia.",
                "trazabilidad del registro",
            )
        )

    # A la vista de todos y sin poder quitarlo: si no fue quien administra, que
    # se entere.
    cambio = conexion.execute(
        "SELECT ts_utc FROM auditoria WHERE accion = 'CLAVE_ADMIN_RESTABLECIDA' "
        "AND ts_utc >= ? ORDER BY id DESC LIMIT 1",
        (db.a_iso(db.ahora_utc() - dt.timedelta(days=30)),),
    ).fetchone()
    if cambio:
        cuando = db.a_local(db.desde_iso(cambio["ts_utc"]))
        alertas.append(
            Alerta(
                "CLAVE_RESTABLECIDA",
                INFO,
                "La contraseña de administración se cambió con «La he olvidado» "
                f"el {cuando:%d/%m/%Y a las %H:%M}. Si no has sido tú, cámbiala.",
                "seguridad del registro",
            )
        )

    caducan = db.eventos_proximos_a_caducar(conexion, ajustes.anios_conservacion)
    if caducan:
        alertas.append(
            Alerta(
                "CONSERVACION",
                INFO,
                f"{caducan} fichaje(s) cumplen en los próximos 30 días los "
                f"{ajustes.anios_conservacion} años de conservación obligatoria. "
                "A partir de esa fecha puedes purgarlos.",
                "art. 34.9 ET · art. 5.1.e) RGPD",
            )
        )

    # Quien está trabajando ahora mismo también tiene la jornada abierta, y eso
    # no es un incumplimiento: sólo se avisa de las salidas olvidadas.
    olvidos = []
    antiguas = 0
    for trabajador in trabajadores:
        jornadas = jornadas_de(conexion, trabajador.id)
        # Sólo la última admite todavía su salida; si después hay más jornadas,
        # ya no se puede completar y pedirlo sería mandar a hacer un imposible.
        antiguas += sum(1 for j in jornadas[:-1] if j.abierta)
        if jornadas and olvidada(jornadas[-1]):
            olvidos.append((jornadas[-1].inicio, trabajador.nombre))
    if antiguas:
        alertas.append(
            Alerta(
                "JORNADAS_INCOMPLETAS",
                INFO,
                f"{antiguas} jornada(s) antiguas se quedaron sin salida. Ya no "
                "se pueden completar: suman cero horas y constan como "
                "incompletas.",
                "art. 34.9 ET",
            )
        )
    if olvidos:
        olvidos.sort(reverse=True)
        detalle = ", ".join(
            f"{nombre} ({db.a_local(inicio):%d/%m/%Y})"
            for inicio, nombre in olvidos[:3]
        )
        if len(olvidos) > 3:
            detalle += f" y {len(olvidos) - 3} más"
        alertas.append(
            Alerta(
                "JORNADAS_ABIERTAS",
                AVISO,
                f"Falta la salida de {detalle}.",
                "art. 34.9 ET",
            )
        )

    return ordenar(alertas)


def ordenar(alertas: Iterable[Alerta]) -> list[Alerta]:
    return sorted(
        alertas,
        key=lambda a: (
            _ORDEN_GRAVEDAD.get(a.gravedad, 9),
            a.fecha or dt.date.min,
            a.trabajador,
        ),
    )


def resumen_gravedad(alertas: Sequence[Alerta]) -> dict[str, int]:
    conteo = {GRAVE: 0, AVISO: 0, INFO: 0}
    for alerta in alertas:
        conteo[alerta.gravedad] = conteo.get(alerta.gravedad, 0) + 1
    return conteo


__all__ = [
    "AVISO",
    "Alerta",
    "GRAVE",
    "HORAS_SIN_CERRAR",
    "INFO",
    "analizar_periodo",
    "analizar_trabajador",
    "diagnostico",
    "olvidada",
    "ordenar",
    "resumen_gravedad",
    "salida_dudosa",
]
