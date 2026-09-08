"""
Regenera el .glb de todos los partnumbers registrados en bearing_gen/data/bearing_specs.json.

Uso: python scripts/generate_all.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bearing_gen.data.specs import load_all_datasheets
from bearing_gen.export.glb import export_glb
from bearing_gen.pipeline import generate_assembly


def main():
    output_dir = Path(__file__).resolve().parent.parent / "output"
    output_dir.mkdir(exist_ok=True)

    for partnumber, record in load_all_datasheets().items():
        assembly, spec, _geom = generate_assembly(partnumber, record)
        safe_name = partnumber.replace("/", "-")
        output_path = output_dir / f"{safe_name}.glb"
        export_glb(assembly, str(output_path))
        print(f"{partnumber} -> {output_path}")
        if spec.partnumber.unresolved_suffixes:
            print(f"  aviso: sufijos sin resolver en el diccionario: {spec.partnumber.unresolved_suffixes}")


if __name__ == "__main__":
    main()
