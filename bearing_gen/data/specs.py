"""
Carga de fichas tecnicas de catalogo por partnumber, desde bearing_specs.json.

Ese JSON es el unico sitio donde deben vivir las cotas de producto (d, D, B, d2, D1...);
aqui solo se implementa el acceso clave-valor que las consume.
"""

import json
from pathlib import Path

_DATA_PATH = Path(__file__).parent / "bearing_specs.json"


class UnknownPartnumberError(Exception):
    pass


def load_datasheet(partnumber: str) -> dict:
    with open(_DATA_PATH, "r", encoding="utf-8") as f:
        table = json.load(f)

    key = partnumber.strip().upper()
    if key not in table:
        raise UnknownPartnumberError(
            f"No hay ficha tecnica registrada para '{partnumber}' en {_DATA_PATH.name}"
        )
    return table[key]
