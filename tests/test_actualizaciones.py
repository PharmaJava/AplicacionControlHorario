"""Pruebas de las actualizaciones automáticas. No salen a internet."""

from __future__ import annotations

import hashlib
import io
import json

import pytest

from controlhorario import actualizaciones as act

CONTENIDO = b"instalador de mentira"
HUELLA = hashlib.sha256(CONTENIDO).hexdigest()


def _publicada(numero="9999.1.0", **cambios):
    fichero = {
        "name": "ControlHorario-Instalador.exe",
        "browser_download_url": (
            f"https://github.com/{act.REPOSITORIO}/releases/download/"
            f"v{numero}/ControlHorario-Instalador.exe"
        ),
        "digest": f"sha256:{HUELLA}",
    } | cambios
    return {"tag_name": f"v{numero}", "assets": [fichero]}


def _servir(monkeypatch, cuerpo: bytes):
    monkeypatch.setattr(
        act.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(cuerpo)
    )


def test_compara_versiones_por_numeros_y_no_por_letras():
    assert act.es_posterior("2026.10.0", "2026.9.0")
    assert not act.es_posterior("2026.1.1", "2026.1.1")
    assert not act.es_posterior("2025.12.9", "2026.1.0")


def test_encuentra_la_version_nueva(monkeypatch):
    _servir(monkeypatch, json.dumps(_publicada()).encode())
    version = act.buscar()
    assert version.numero == "9999.1.0"
    assert version.sha256 == HUELLA


def test_no_ofrece_la_que_ya_se_tiene():
    assert act.interpretar(_publicada(act.__version__)) is None


@pytest.mark.parametrize("cambios", [
    {"browser_download_url": "https://ejemplo.invalid/ControlHorario-Instalador.exe"},
    {"digest": None},
    {"name": "otro.exe"},
])
def test_no_acepta_un_instalador_que_no_se_puede_comprobar(cambios):
    with pytest.raises(act.ErrorActualizacion):
        act.interpretar(_publicada(**cambios))


def test_sin_internet_lo_dice(monkeypatch):
    def sin_red(*_a, **_k):
        raise OSError("sin red")

    monkeypatch.setattr(act.urllib.request, "urlopen", sin_red)
    with pytest.raises(act.ErrorActualizacion, match="internet"):
        act.buscar()


def test_descarga_y_comprueba_la_huella(monkeypatch, tmp_path):
    _servir(monkeypatch, CONTENIDO)
    ruta = act.descargar(act.interpretar(_publicada()), tmp_path)
    assert ruta.read_bytes() == CONTENIDO


def test_descarta_una_descarga_alterada(monkeypatch, tmp_path):
    _servir(monkeypatch, CONTENIDO + b"!")
    with pytest.raises(act.ErrorActualizacion, match="no coincide"):
        act.descargar(act.interpretar(_publicada()), tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_el_codigo_fuente_no_se_sustituye():
    assert not act.puede_instalarse()


def test_si_el_instalador_falla_se_reabre_lo_que_habia():
    orden = act.orden_de_instalacion(r"C:\Mis cosas\i.exe", r"C:\Un sitio\c.exe")
    assert orden.startswith(r'cmd /d /s /c ""C:\Mis cosas\i.exe" /SILENT')
    assert orden.endswith(r'|| start "" "C:\Un sitio\c.exe""')
