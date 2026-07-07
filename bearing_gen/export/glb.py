"""Exportación del ensamblaje final a .glb."""

import cadquery as cq
from cadquery.occ_impl.exporters.assembly import exportGLTF


def export_glb(assembly: cq.Assembly, output_path: str) -> None:
    exportGLTF(assembly, output_path, binary=True)
