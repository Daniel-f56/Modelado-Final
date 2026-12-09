"""Ejecuta con: pytest -v (desde Modelo_Fuente/)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from modelo import verificacion  # noqa: E402


@pytest.mark.parametrize("prueba", verificacion.TODAS, ids=lambda f: f.__name__)
def test_verificacion(prueba):
    fila = prueba()
    assert fila["estado"] == "Cumple", f"{fila['id']} {fila['prueba']}: {fila['observado']}"
