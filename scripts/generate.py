"""
Pipeline end-to-end para el caso de prueba 21314E (SKF):
partnumber -> parser por reglas -> ficha técnica -> estimación geométrica -> CAD -> .glb
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bearing_gen.data.specs import load_datasheet
from bearing_gen.export.glb import export_glb
from bearing_gen.pipeline import generate_assembly

DEFAULT_PARTNUMBER = "21314E"


def print_report(spec, geom) -> None:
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

    record = load_datasheet(partnumber)
    assembly, spec, geom = generate_assembly(partnumber, record)
    print_report(spec, geom)

    output_dir = Path(__file__).resolve().parent.parent / "output"
    output_dir.mkdir(exist_ok=True)
    safe_name = partnumber.replace("/", "-")
    output_path = output_dir / f"{safe_name}.glb"
    export_glb(assembly, str(output_path))
    print(f"\nModelo exportado a: {output_path}")


if __name__ == "__main__":
    main()
