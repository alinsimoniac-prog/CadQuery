"""
Parser de partnumbers.

Fabricante y familia se leen tal cual de "partnumber_info" en la ficha de ese
producto. El significado de cada sufijo (y si afecta a la estimación geométrica
o a las cotas externas) YA NO se lee de la ficha: se resuelve por "code" contra
el diccionario compartido skf_suffix_dictionary.json (ver
bearing_gen.data.suffix_dictionary). La ficha de cada producto solo necesita
traer el code; meaning es opcional y solo se usa como fallback si el code
todavía no está catalogado.

Lo único que sí se deriva por regla es bore_mm, y solo como verificación cruzada
best-effort: si el partnumber sigue el patrón ISO estándar <serie(3 dígitos)>
<código de agujero(2 dígitos)><sufijos> (00/01/02/03 especiales, resto ×5), se calcula
por regla y se contrasta contra el "d" de la ficha. Si el partnumber usa una
nomenclatura no estándar (p.ej. designaciones "BS2" o "45xxxx" de SKF) — ya sea porque
no encaja en el patrón, o porque encaja por pura coincidencia de forma pero el número
resultante no coincide con el "d" real — no se bloquea el parseo: simplemente no hay
verificación cruzada válida y bore_mm se toma directamente del "d" de la ficha.
"""

import re

from bearing_gen.data.specs import load_datasheet
from bearing_gen.data.suffix_dictionary import resolve as resolve_suffix
from bearing_gen.models import DataSource, ParsedPartNumber, SuffixMeaning, Value

_PARTNUMBER_RE = re.compile(r"^(?P<series>\d{3})(?P<bore>\d{2})(?P<suffix>[A-Z0-9/\-]*)$")

_SPECIAL_BORE_CODES = {"00": 10, "01": 12, "02": 15, "03": 17}


class UnrecognizedPartNumberError(Exception):
    pass


def _bore_code_to_mm(bore_code: str) -> Value:
    if bore_code in _SPECIAL_BORE_CODES:
        return Value(float(_SPECIAL_BORE_CODES[bore_code]), DataSource.EXACT_RULE, "código de agujero especial")
    return Value(float(int(bore_code) * 5), DataSource.EXACT_RULE, "código de agujero × 5 (regla ISO)")


def parse_partnumber_record(raw: str, record: dict) -> ParsedPartNumber:
    """Misma lógica que parse_partnumber, pero a partir de un record ya en memoria
    (characteristics + partnumber_info) en vez de leerlo de bearing_specs.json. Es lo que
    usa la API para partnumbers que llegan en el propio request y no están registrados
    en el fichero estático."""
    cleaned = raw.strip().upper()
    info = record["partnumber_info"]
    family = info.get("family")

    suffixes = []
    unresolved_suffixes = []
    for raw_suffix in info.get("suffixes", []):
        code = raw_suffix["code"].strip().upper()
        meaning, affects_external_dimensions, affects_geometry_estimation, unresolved = resolve_suffix(
            code, family, raw_suffix.get("meaning")
        )
        suffixes.append(
            SuffixMeaning(
                code=code,
                meaning=meaning,
                affects_external_dimensions=affects_external_dimensions,
                affects_geometry_estimation=affects_geometry_estimation,
            )
        )
        if unresolved:
            unresolved_suffixes.append(code)

    real_d = record["characteristics"]["d"]
    match = _PARTNUMBER_RE.match(cleaned)
    rule_bore_mm = _bore_code_to_mm(match.group("bore")) if match else None

    if match and abs(rule_bore_mm.value - real_d) < 0.01:
        series_code = match.group("series")
        bore_code = match.group("bore")
        bore_mm = rule_bore_mm
    else:
        series_code = None
        bore_code = None
        note = "partnumber con nomenclatura no estándar: bore_mm tomado del 'd' de la ficha, sin verificación cruzada por regla ISO"
        if match:
            note = (
                f"el partnumber encaja en el patrón ISO por forma, pero la regla daría "
                f"{rule_bore_mm.value:.0f}mm, que no coincide con el d={real_d:.0f}mm de la ficha "
                f"(numeración no estándar, p.ej. prefijo especial de SKF): se descarta la regla y se usa 'd' directo"
            )
        bore_mm = Value(real_d, DataSource.EXACT_DATASHEET, note)

    return ParsedPartNumber(
        raw=raw,
        manufacturer=info["manufacturer"],
        family=family,
        series_code=series_code,
        bore_code=bore_code,
        bore_mm=bore_mm,
        suffixes=suffixes,
        recognized=True,
        unresolved_suffixes=unresolved_suffixes,
    )


def parse_partnumber(raw: str) -> ParsedPartNumber:
    """Intenta parsear un partnumber. Lanza UnrecognizedPartNumberError si no hay ficha
    registrada para él en bearing_specs.json (ese es el punto de entrada para un
    fallback vía LLM, no implementado aquí)."""
    record = load_datasheet(raw)
    return parse_partnumber_record(raw, record)
