"""Pruebas de las actualizaciones automáticas. No salen a internet."""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import time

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


def test_se_nota_si_la_carpeta_admite_escritura(tmp_path):
    assert act._se_puede_escribir(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_una_carpeta_denegada_se_intenta_una_sola_vez(monkeypatch, tmp_path):
    intentos = []

    def denegado(*a, **_k):
        intentos.append(a)
        if len(intentos) > 50:
            pytest.fail("reintenta sin fin")
        raise PermissionError(13, "Acceso denegado")

    monkeypatch.setattr(act.os, "open", denegado)
    assert not act._se_puede_escribir(tmp_path)
    assert len(intentos) == 1


@pytest.mark.skipif(sys.platform != "win32", reason="permisos de Windows")
def test_instalado_para_todos_los_usuarios(monkeypatch, tmp_path):
    """Como en «Archivos de programa»: leer sí, crear ficheros no."""
    (tmp_path / "unins000.exe").touch()
    monkeypatch.setattr(act, "esta_empaquetado", lambda: True)
    monkeypatch.setattr(act, "directorio_ejecutable", lambda: tmp_path)
    assert act.puede_instalarse()
    todos = "*S-1-1-0"
    subprocess.run(["icacls", str(tmp_path), "/deny", f"{todos}:(WD)"], check=True)
    try:
        antes = time.monotonic()
        assert not act.puede_instalarse()
        assert time.monotonic() - antes < 2
    finally:
        subprocess.run(["icacls", str(tmp_path), "/remove:d", todos], check=True)
