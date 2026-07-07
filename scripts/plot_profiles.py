"""
Auto-verificación: reconstruye los perfiles (r,z) que usa spherical_roller.py con las
MISMAS fórmulas, y los dibuja con matplotlib. No pasa por CadQuery/OCC — es una
comprobación independiente de los números crudos, para poder inspeccionar visualmente
si la pista esférica, los surcos del anillo interior y el rodillo abombado tienen
sentido geométrico antes de fiarse del render del .glb.
"""

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import matplotlib.pyplot as plt

from bearing_gen.cad.spherical_roller import (
    INNER_RING_RIB_HALF_WIDTH_RATIO,
    INNER_RING_SHOULDER_RATIO,
    INNER_RING_SHOULDER_Z_RATIO,
)
from bearing_gen.geometry.estimation import estimate_geometry
from bearing_gen.models import BearingSpec, DataSource, Value
from bearing_gen.parser.rules import parse_partnumber

FICHA = {"d": 70.0, "D": 150.0, "B": 35.0, "d2": 101.0, "D1": 133.0}


def build_spec():
    parsed = parse_partnumber("21314E")
    return BearingSpec(
        partnumber=parsed,
        d=Value(FICHA["d"], DataSource.EXACT_DATASHEET),
        D=Value(FICHA["D"], DataSource.EXACT_DATASHEET),
        B=Value(FICHA["B"], DataSource.EXACT_DATASHEET),
        d2=Value(FICHA["d2"], DataSource.EXACT_DATASHEET),
        D1=Value(FICHA["D1"], DataSource.EXACT_DATASHEET),
    )


def outer_ring_profile(spec, geom, n=200):
    D, B, R_outer = spec.D.value, spec.B.value, geom.R_outer.value
    half_B = B / 2
    zs = [-half_B + i * B / n for i in range(n + 1)]
    race = [(math.sqrt(R_outer**2 - z**2), z) for z in zs]
    outer = [(D / 2, -half_B), (D / 2, half_B)]
    return race, outer


def inner_ring_profile(spec, geom):
    d, B = spec.d.value, spec.B.value
    z_row = geom.z_row.value
    r_rib = spec.d2.value / 2
    r_groove = geom.r_groove_local.value
    r_shoulder = r_groove + (r_rib - r_groove) * INNER_RING_SHOULDER_RATIO
    z_rib_half = B * INNER_RING_RIB_HALF_WIDTH_RATIO
    z_shoulder = B * INNER_RING_SHOULDER_Z_RATIO
    z_edge = B / 2
    pts_half = [
        (r_rib, 0), (r_rib, z_rib_half), (r_groove, z_row),
        (r_shoulder, z_shoulder), (r_shoulder, z_edge), (d / 2, z_edge),
    ]
    pts_neg = [(r, -z) for r, z in reversed(pts_half[1:])]
    return pts_half + pts_neg


def roller_profile(geom, n=100):
    Dw, Lw, crown = geom.Dw.value, geom.Lw.value, geom.crown_radius.value
    half_Lw = Lw / 2
    zs = [-half_Lw + i * Lw / n for i in range(n + 1)]
    return [(math.sqrt(crown**2 - z**2) - (crown - Dw / 2), z) for z in zs]


def main():
    spec = build_spec()
    geom = estimate_geometry(spec)

    race, outer_edges = outer_ring_profile(spec, geom)
    inner_pts = inner_ring_profile(spec, geom)
    roller_pts = roller_profile(geom)

    fig, (ax_full, ax_zoom) = plt.subplots(1, 2, figsize=(14, 8))
    half_B = spec.B.value / 2
    z_row = geom.z_row.value

    for ax, title in ((ax_full, "sección completa (r desde el eje)"), (ax_zoom, "zoom sobre la zona de rodadura")):
        # Anillo exterior: OD + pista cóncava (solo mitad superior, r>=0, es una revolución)
        rz = [p[1] for p in race]
        rr = [p[0] for p in race]
        ax.plot(rz, rr, color="tab:blue", linewidth=2, label="Anillo exterior: pista esférica")
        ax.plot([-half_B, half_B], [spec.D.value / 2] * 2, color="tab:blue", linestyle="--", label="Anillo exterior: OD")
        ax.plot([-half_B, -half_B], [race[0][0], spec.D.value / 2], color="tab:blue")
        ax.plot([half_B, half_B], [race[-1][0], spec.D.value / 2], color="tab:blue")

        # Anillo interior
        iz = [p[1] for p in inner_pts]
        ir = [p[0] for p in inner_pts]
        ax.plot(iz, ir, color="tab:red", linewidth=2, label="Anillo interior: reborde + surcos")
        ax.plot([-half_B, half_B], [spec.d.value / 2] * 2, color="tab:red", linestyle=":", label="bore d/2")

        # Rodillo, colocado en ambas filas, montado en su pitch_r tangente real (no dm)
        for row_z in (z_row, -z_row):
            rolz = [p[1] + row_z for p in roller_pts]
            rolr = [geom.roller_pitch_radius.value + p[0] for p in roller_pts]
            ax.plot(rolz, rolr, color="tab:orange", linewidth=2, label="Rodillo" if row_z == z_row else None)

        ax.axvline(0, color="gray", linewidth=0.5)
        ax.set_xlabel("z (eje del rodamiento, mm)")
        ax.set_ylabel("r (radio, mm)")
        ax.set_title(title)
        ax.legend(loc="lower center", fontsize=7)
        ax.set_aspect("equal")

    ax_zoom.set_xlim(-half_B * 1.1, half_B * 1.1)
    ax_zoom.set_ylim(spec.d.value / 2 - 5, spec.D.value / 2 + 5)
    fig.suptitle("21314E — sección axial (auto-verificación de perfiles, sin CadQuery)")

    out_path = Path(__file__).resolve().parent.parent / "output" / "21314E_profile_check.png"
    fig.savefig(out_path, dpi=150)
    print(f"Guardado: {out_path}")


if __name__ == "__main__":
    main()
