"""Vista "base" por familia: rotación fija aplicada al ensamblaje antes de exportar, para
que la vista "Frontal" (Euler (0,0,0), cámara mirando a lo largo de Z -- ver
bearing_gen/export/glb.py, que ya aplica el flip fijo Z-up de CadQuery -> Y-up de glTF
antes de exportar) muestre siempre el mismo encuadre "base" al cargar en el visor 3D. El
propio visor debe pedir cameraView: {cameraPosition: "front"} al cargar en vez de caer al
ángulo "initial" por defecto -- así no necesita saber nada de familias, cada familia
define su "front" correcto aquí.

La rotación de aquí se aplica ANTES de ese flip, es decir, en el sistema de coordenadas
nativo de CadQuery (Z-up).
"""

import cadquery as cq

# family -> (axis, angle_deg) rotado alrededor del origen, en coordenadas CadQuery (Z-up).
#
# spherical_roller_bearing: el eje del taladro (Z en CadQuery) rotado 90 grados sobre X
# para que, tras el flip Z-up->Y-up de la exportación, quede alineado con el eje Z de
# glTF -- el eje que mira la cámara "front" (Euler (0,0,0)). Así "Frontal" muestra el
# taladro de cara (círculos concéntricos) en vez del lateral del rodamiento.
BASE_VIEW_ROTATION: dict[str, tuple[tuple[float, float, float], float]] = {
    "spherical_roller_bearing": ((1.0, 0.0, 0.0), -90.0),
}


def apply_base_view(assembly: cq.Assembly, family: str | None) -> cq.Assembly:
    rotation = BASE_VIEW_ROTATION.get(family)
    if rotation is None:
        return assembly

    axis, angle_deg = rotation
    assembly.loc = assembly.loc * cq.Location((0, 0, 0), axis, angle_deg)
    return assembly
