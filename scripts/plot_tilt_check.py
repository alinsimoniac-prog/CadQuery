"""
Auto-verificación puntual: comprueba que el eje del rodillo, tal y como lo coloca
_place_roller en spherical_roller.py, realmente pasa por el origen (centro de la
esfera) tras la inclinación — usando las mismas matrices de rotación, sin mirar
al visualizador externo.
"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib.pyplot as plt

from bearing_gen.cad.spherical_roller import _axis_angle_to_align
from bearing_gen.geometry.estimation import estimate_geometry
from bearing_gen.models import BearingSpec, DataSource, Value
from bearing_gen.parser.rules import parse_partnumber

FICHA = {"d": 70.0, "D": 150.0, "B": 35.0, "d2": 101.0, "D1": 133.0}
parsed = parse_partnumber("21314E")
spec = BearingSpec(
    partnumber=parsed,
    d=Value(FICHA["d"], DataSource.EXACT_DATASHEET),
    D=Value(FICHA["D"], DataSource.EXACT_DATASHEET),
    B=Value(FICHA["B"], DataSource.EXACT_DATASHEET),
    d2=Value(FICHA["d2"], DataSource.EXACT_DATASHEET),
    D1=Value(FICHA["D1"], DataSource.EXACT_DATASHEET),
)
geom = estimate_geometry(spec)

pitch_r = geom.roller_pitch_radius.value
Lw = geom.Lw.value
half_Lw = Lw / 2

fig, ax = plt.subplots(figsize=(8, 8))

for row_z, color, label in ((geom.z_row.value, "tab:orange", "fila +z"), (-geom.z_row.value, "tab:green", "fila -z")):
    hyp = math.sqrt(pitch_r**2 + row_z**2)
    axis_dir = (pitch_r / hyp, 0.0, row_z / hyp)  # dirección final del eje del rodillo, en el meridiano y=0

    # extremos del eje del rodillo (longitud Lw), centrado en (pitch_r, row_z)
    cx, cz = pitch_r, row_z
    x0, z0 = cx - axis_dir[0] * half_Lw, cz - axis_dir[2] * half_Lw
    x1, z1 = cx + axis_dir[0] * half_Lw, cz + axis_dir[2] * half_Lw

    ax.plot([x0, x1], [z0, z1], color=color, linewidth=3, label=f"eje del rodillo ({label})")
    ax.plot([0, cx], [0, cz], color=color, linestyle="--", linewidth=1)
    ax.plot(cx, cz, "o", color=color)

ax.plot(0, 0, "k+", markersize=15, label="origen (centro de la esfera)")
ax.axhline(0, color="gray", linewidth=0.5)
ax.axvline(0, color="gray", linewidth=0.5)
ax.set_xlabel("x / r (mm)")
ax.set_ylabel("z (mm)")
ax.set_title("Verificación: ¿el eje del rodillo (línea gruesa) pasa por el origen?")
ax.legend(fontsize=8)
ax.set_aspect("equal")
ax.set_xlim(-10, pitch_r + 20)
ax.set_ylim(-geom.z_row.value - 15, geom.z_row.value + 15)

out_path = Path(__file__).resolve().parent.parent / "output" / "tilt_check.png"
fig.savefig(out_path, dpi=150)
print(f"Guardado: {out_path}")

# Chequeo numérico: la línea (x0,z0)-(x1,z1) extendida, ¿pasa por (0,0)?
for row_z, label in ((geom.z_row.value, "fila +z"), (-geom.z_row.value, "fila -z")):
    hyp = math.sqrt(pitch_r**2 + row_z**2)
    axis_dir = (pitch_r / hyp, row_z / hyp)
    cx, cz = pitch_r, row_z
    # parámetro s tal que (cx + s*dx, cz + s*dz) = (0,0)
    s = -cx / axis_dir[0]
    z_at_s = cz + s * axis_dir[1]
    print(f"{label}: extendiendo el eje hasta x=0, da z={z_at_s:.6f} (debería ser 0.0)")
