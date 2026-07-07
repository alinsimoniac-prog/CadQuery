"""
Pipeline end-to-end para el caso de prueba 21314E (SKF):
partnumber -> parser por reglas -> ficha técnica -> estimación geométrica -> CAD -> .glb
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bearing_gen.cad.spherical_roller import build_bearing_assembly
from bearing_gen.data.specs import load_datasheet
from bearing_gen.export.glb import export_glb
from bearing_gen.geometry.estimation import estimate_geometry
from bearing_gen.models import BearingSpec, DataSource, Value
from bearing_gen.parser.rules import parse_partnumber

DEFAULT_PARTNUMBER = "21314E"


def _optional_value(ficha: dict, key: str) -> Value | None:
    return Value(ficha[key], DataSource.EXACT_DATASHEET, "aprox. ficha") if ficha.get(key) is not None else None


def build_spec(partnumber: str) -> BearingSpec:
    parsed = parse_partnumber(partnumber)
    ficha = load_datasheet(partnumber)["characteristics"]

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
        rows=ficha["rows"],
        cage_type=ficha["cage_type"],
        sealing=ficha["sealing"],
        bore_type=ficha["bore_type"],
    )


def print_report(spec: BearingSpec, geom) -> None:
    print(f"Partnumber: {spec.partnumber.raw}")
    print(f"  Fabricante: {spec.partnumber.manufacturer}")
    print(f"  Familia: {spec.partnumber.family}")
    print(f"  Serie: {spec.partnumber.series_code}  Código de agujero: {spec.partnumber.bore_code}")
    print(f"  Bore derivado del código: {spec.partnumber.bore_mm}")
    for s in spec.partnumber.suffixes:
        print(f"  Sufijo '{s.code}': {s.meaning} (afecta_dims_externas={s.affects_external_dimensions})")
    print()
    print("Ficha técnica (exacto):")
    print(f"  d={spec.d}  D={spec.D}  B={spec.B}")
    print(f"  d2={spec.d2}  D1={spec.D1}")
    print()
    print("Estimación geométrica:")
    print(f"  dm={geom.dm}")
    print(f"  hueco_radial={geom.hueco_radial}")
    print(f"  Dw={geom.Dw}")
    print(f"  Z_por_hilera={geom.Z_per_row}  Z_total={geom.Z_total}")
    print(f"  Lw={geom.Lw}")
    print(f"  z_row={geom.z_row}")
    print(f"  R_outer={geom.R_outer}")
    print(f"  crown_radius={geom.crown_radius}")
    if geom.fidelity_notes:
        print("  Avisos de fidelidad:")
        for note in geom.fidelity_notes:
            print(f"    - {note}")


def main():
    partnumber = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_PARTNUMBER

    spec = build_spec(partnumber)
    geom = estimate_geometry(spec)
    print_report(spec, geom)

    assembly = build_bearing_assembly(spec, geom)

    output_dir = Path(__file__).resolve().parent.parent / "output"
    output_dir.mkdir(exist_ok=True)
    safe_name = partnumber.replace("/", "-")
    output_path = output_dir / f"{safe_name}.glb"
    export_glb(assembly, str(output_path))
    print(f"\nModelo exportado a: {output_path}")


if __name__ == "__main__":
    main()
