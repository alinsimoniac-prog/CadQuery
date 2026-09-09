"""
Pipeline compartido para ir de un record de ficha técnica ya en memoria (characteristics
+ partnumber_info, con la misma forma que una entrada de bearing_specs.json) hasta el
ensamblaje CAD final. No toca disco: quien llame decide de dónde sale el record
(bearing_specs.json vía load_datasheet, o el body de un request).
"""

import cadquery as cq

from bearing_gen.cad.orientation import apply_base_view
from bearing_gen.cad.spherical_roller import build_bearing_assembly
from bearing_gen.geometry.estimation import estimate_geometry
from bearing_gen.models import BearingSpec, DataSource, GeometryEstimate, Value
from bearing_gen.parser.rules import parse_partnumber_record


def _optional_value(ficha: dict, key: str) -> Value | None:
    return Value(ficha[key], DataSource.EXACT_DATASHEET, "aprox. ficha") if ficha.get(key) is not None else None


def build_spec_from_record(raw: str, record: dict) -> BearingSpec:
    parsed = parse_partnumber_record(raw, record)
    ficha = record["characteristics"]

    return BearingSpec(
        partnumber=parsed,
        d=Value(ficha["d"], DataSource.EXACT_DATASHEET),
        D=Value(ficha["D"], DataSource.EXACT_DATASHEET),
        B=Value(ficha["B"], DataSource.EXACT_DATASHEET),
        d2=_optional_value(ficha, "d2"),
        D1=_optional_value(ficha, "D1"),
        b=_optional_value(ficha, "b"),
        K=_optional_value(ficha, "K"),
        r1_2=_optional_value(ficha, "r1_2"),
        rows=ficha.get("rows"),
        cage_type=ficha.get("cage_type", "steel"),
        sealing=ficha.get("sealing"),
        bore_type=ficha.get("bore_type"),
    )


def generate_assembly_from_spec(spec: BearingSpec) -> tuple[cq.Assembly, GeometryEstimate]:
    """Segunda mitad de generate_assembly, a partir de un BearingSpec ya construido --
    separada para que quien llame pueda meter check_supported() en medio (spec ya
    construido, pero antes de gastar tiempo en estimar geometría y construir el sólido)."""
    geom = estimate_geometry(spec)
    assembly = build_bearing_assembly(spec, geom)
    apply_base_view(assembly, spec.partnumber.family)
    return assembly, geom


def generate_assembly(raw: str, record: dict) -> tuple[cq.Assembly, BearingSpec, GeometryEstimate]:
    spec = build_spec_from_record(raw, record)
    assembly, geom = generate_assembly_from_spec(spec)
    return assembly, spec, geom
