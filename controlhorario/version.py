"""Versión de la aplicación."""

__version__ = "2026.1.5"

NOMBRE_APP = "Control Horario"
NOMBRE_LARGO = "Control Horario · Registro de jornada"

# Autor del programa. Es una persona, no una empresa: nada de razones sociales.
AUTOR = "PharmaJava"

WEB = "https://conveniodefarmacia.com"

# Página de PayPal donde se dona: quien dona elige la cantidad.
URL_DONACIONES = (
    "https://www.paypal.com/donate/?business=5DNVQN44U8DUA&no_recurring=0"
    "&currency_code=EUR"
)
# Cuenta de PayPal que se enseña en «Acerca de» para quien quiera donar.
CORREO_DONACIONES = "boarding87@gmail.com"


def anio() -> str:
    """Año de la versión, para el aviso de autoría."""
    return __version__.split(".", 1)[0]


def credito() -> str:
    return f"{AUTOR} © {anio()}"
