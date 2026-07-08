"""
Generador CadQuery paramétrico para rodamientos de rodillos a rótula (spherical
roller bearings), doble hilera, anillos macizos, jaula tipo corona.

No es una réplica de ingeniería: es un modelo proporcionalmente fiel construido a
partir de BearingSpec (ficha técnica) + GeometryEstimate (estimación de Z/Dw/R_outer).
Decisiones de geometría fijadas con el usuario:
  - Pista exterior: arco circular exacto de radio R_outer que pasa por (D1/2, z=0).
  - Rodillo: perfil abombado (barrel) con crown_radius tangente a R_outer.
  - Dos hileras alineadas en el mismo ángulo acimutal.
  - Jaula: corona sólida con ventanas rectangulares, una corona por hilera.
"""

import math

import cadquery as cq

from bearing_gen.geometry.estimation import CONTACT_CLEARANCE_RATIO, INNER_RING_RIB_HALF_WIDTH_RATIO
from bearing_gen.models import BearingSpec, GeometryEstimate

# --- Heurísticas visuales del anillo interior (no son dato de catálogo) ---
INNER_RING_SHOULDER_RATIO = 0.3       # cuánto sube el hombro entre groove y borde, relativo a (r_rib - r_groove)
INNER_RING_SHOULDER_Z_RATIO = 0.46      # posición axial del hombro, como fracción de B

CAGE_WALL_THICKNESS_RATIO = 0.18   # grosor radial de la corona, como fracción de Dw
CAGE_AXIAL_MARGIN_RATIO = 1.15     # margen axial de cada ventana respecto a Lw
CAGE_WINDOW_ANGULAR_RATIO = 1.15   # margen angular ideal de cada ventana respecto al ancho del rodillo
                                    # (se recorta en build_cage si no cabe entre rodillos consecutivos, por seguridad)
CAGE_MIN_BRIDGE_RATIO = 1.0        # fracción del hueco entre rodillos que como máximo puede ocupar la ventana
                                    # (deja siempre un puente de material sólido entre ventanas, aunque sea mínimo)

LUBRICATION_GROOVE_DEPTH_RATIO = 1.2   # profundidad de la ranura de lubricación, como fracción de K
                                        # (mayor que K: en la foto real es un escalón hundido bien marcado,
                                        # no un rebaje apenas perceptible)


def _fillet_circular_edges(solid: cq.Shape, target_radius: float, fillet_radius: float, tol: float = 0.5) -> cq.Shape:
    """Redondea las aristas circulares del sólido cuyo radio (por bounding box) coincide con target_radius.
    Se opera a nivel de Shape (no Workplane) porque los selectores de Workplane comparan el centroide de
    cada arista contra un punto — para una arista circular completa el centroide es el centro del círculo,
    no un punto de su circunferencia, así que un NearestToPointSelector elige la arista equivocada."""
    edges = [
        e for e in solid.Edges()
        if e.geomType() == "CIRCLE"
        and abs((e.BoundingBox().xmax - e.BoundingBox().xmin) / 2 - target_radius) < tol
    ]
    if not edges:
        return solid
    return solid.fillet(fillet_radius, edges)


def _cut_lubrication_feature(solid: cq.Shape, D: float, b: float, K: float) -> cq.Shape:
    """Ranura circunferencial de ancho b en el diámetro exterior + 3 agujeros radiales de diámetro K
    que la conectan con la pista, a 120° — ambos centrados en z=0, como en las fichas de catálogo.
    Se restan uno a uno (no como un único Compound): restar un Compound con varias piezas solapadas
    de una sola vez deja la mayoría del volumen sin quitar (bug de BRepAlgoAPI con inputs compuestos)."""
    groove_depth = K * LUBRICATION_GROOVE_DEPTH_RATIO
    groove = (
        cq.Workplane("XY")
        .circle(D / 2 + 1)
        .circle(D / 2 - groove_depth)
        .extrude(b / 2, both=True)
    ).val()
    solid = solid.cut(groove)

    # extrude solo hacia +X (una dirección): con both=True el cilindro pasa por el centro y perfora
    # el anillo también en el lado opuesto (ángulo + 180°), duplicando el número real de agujeros.
    rod = cq.Workplane("YZ").circle(K / 2).extrude(D).val()
    for angle_deg in (0, 120, 240):
        solid = solid.cut(rod.rotate((0, 0, 0), (0, 0, 1), angle_deg))

    return solid


def build_outer_ring(spec: BearingSpec, geom: GeometryEstimate) -> cq.Workplane:
    D = spec.D.value
    B = spec.B.value
    R_outer = geom.R_outer.value

    half_B = B / 2
    r_edge = math.sqrt(R_outer**2 - half_B**2)

    profile = (
        cq.Workplane("XZ")
        .moveTo(D / 2, -half_B)
        .lineTo(D / 2, half_B)
        .lineTo(r_edge, half_B)
        .threePointArc((R_outer, 0), (r_edge, -half_B))
        .close()
    )
    solid = profile.revolve(360).val()

    if spec.r1_2 is not None:
        solid = _fillet_circular_edges(solid, D / 2, spec.r1_2.value)

    if spec.b is not None and spec.K is not None:
        solid = _cut_lubrication_feature(solid, D, spec.b.value, spec.K.value)

    return cq.Workplane(obj=solid)


def build_inner_ring(spec: BearingSpec, geom: GeometryEstimate) -> cq.Workplane:
    d = spec.d.value
    B = spec.B.value
    dm = geom.dm.value
    Dw = geom.Dw.value
    z_row = geom.z_row.value
    r_groove = geom.r_groove_local.value
    pitch_r = geom.roller_pitch_radius.value
    crown = geom.crown_radius.value
    clearance = Dw * CONTACT_CLEARANCE_RATIO

    r_rib = spec.d2.value / 2 if spec.d2 is not None else dm / 2 + Dw * 0.1
    r_shoulder = r_groove + (r_rib - r_groove) * INNER_RING_SHOULDER_RATIO

    z_rib_half = B * INNER_RING_RIB_HALF_WIDTH_RATIO
    z_shoulder = B * INNER_RING_SHOULDER_Z_RATIO
    z_edge = B / 2

    r_bore_pos = r_bore_neg = d / 2
    if spec.bore_type.startswith("tapered_"):
        _, num, den = spec.bore_type.split("_")
        ratio = float(den) / float(num)
        delta = B / (4 * ratio)
        r_bore_pos = d / 2 + delta
        r_bore_neg = d / 2 - delta

    # --- Pista de rodadura: arco que sigue el perfil abombado real del rodillo ---
    # En el plano axial, el costado interior del rodillo (inclinado el ángulo de
    # contacto) es un arco de radio crown centrado en Q = C + (crown - Dw/2)·e1, con
    # C el centro del rodillo y e1 la dirección radial de contacto. La pista es ese
    # mismo arco desplazado la holgura (radio crown + clearance desde Q). Con
    # segmentos rectos, el extremo exterior del barril penetraba en el anillo.
    hyp = math.sqrt(pitch_r**2 + z_row**2)
    cos_a, sin_a = pitch_r / hyp, z_row / hyp
    q = (pitch_r + (crown - Dw / 2) * cos_a, z_row + (crown - Dw / 2) * sin_a)
    arc_scale = (crown + clearance) / crown

    def raceway_point(t: float) -> tuple:
        w = math.sqrt(crown**2 - t**2)
        return (
            q[0] + arc_scale * (-t * sin_a - w * cos_a),
            q[1] + arc_scale * (t * cos_a - w * sin_a),
        )

    def raceway_t_at_z(z_target: float) -> float:
        lo, hi = -0.9 * crown, 0.9 * crown
        for _ in range(60):
            mid = (lo + hi) / 2
            if raceway_point(mid)[1] < z_target:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2

    t_in = raceway_t_at_z(z_rib_half)
    t_out = raceway_t_at_z(z_shoulder)
    p_in = raceway_point(t_in)
    p_mid = raceway_point((t_in + t_out) / 2)
    p_out = raceway_point(t_out)

    profile = (
        cq.Workplane("XZ")
        .moveTo(r_rib, 0)
        .lineTo(r_rib, z_rib_half)
        .lineTo(*p_in)
        .threePointArc(p_mid, p_out)
        .lineTo(r_shoulder, z_shoulder)
        .lineTo(r_shoulder, z_edge)
        .lineTo(r_bore_pos, z_edge)
        .lineTo(r_bore_neg, -z_edge)
        .lineTo(r_shoulder, -z_edge)
        .lineTo(r_shoulder, -z_shoulder)
        .lineTo(p_out[0], -p_out[1])
        .threePointArc((p_mid[0], -p_mid[1]), (p_in[0], -p_in[1]))
        .lineTo(r_rib, -z_rib_half)
        .close()
    )

    solid = profile.revolve(360).val()

    if spec.r1_2 is not None:
        solid = _fillet_circular_edges(solid, r_bore_pos, spec.r1_2.value)
        if abs(r_bore_pos - r_bore_neg) > 1e-6:
            solid = _fillet_circular_edges(solid, r_bore_neg, spec.r1_2.value)

    return cq.Workplane(obj=solid)


def build_roller(geom: GeometryEstimate) -> cq.Shape:
    """Rodillo abombado centrado en el origen, con su eje longitudinal a lo largo de Z."""
    Dw = geom.Dw.value
    Lw = geom.Lw.value
    crown_radius = geom.crown_radius.value

    half_Lw = Lw / 2
    r_edge = math.sqrt(crown_radius**2 - half_Lw**2) - (crown_radius - Dw / 2)

    profile = (
        cq.Workplane("XZ")
        .moveTo(0, -half_Lw)
        .lineTo(r_edge, -half_Lw)
        .threePointArc((Dw / 2, 0), (r_edge, half_Lw))
        .lineTo(0, half_Lw)
        .close()
    )
    return profile.revolve(360).val()


def _axis_angle_to_align(a: tuple, b: tuple) -> tuple:
    """Eje y ángulo (grados) que rotan el vector unitario a sobre el vector unitario b."""
    cross = (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )
    dot = max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]))
    angle_deg = math.degrees(math.acos(dot))
    norm = math.sqrt(sum(c * c for c in cross))
    if norm < 1e-9:
        axis = (1.0, 0.0, 0.0)
    else:
        axis = tuple(c / norm for c in cross)
    return axis, angle_deg


def _place_roller(roller: cq.Shape, pitch_r: float, angle_deg: float, row_z: float) -> cq.Shape:
    """Orienta el rodillo con su eje casi paralelo al eje del rodamiento, inclinado solo
    el ángulo de contacto: perpendicular (en el plano axial) a la línea que une el centro
    de la esfera exterior (el origen) con el centro del rodillo. Así el barril queda
    reclinado contra la pista esférica exterior — rodando sobre ella con su costado
    abombado, con el crown radius concéntrico a R_outer — en vez de apuntando hacia ella.
    El extremo exterior (más alejado de z=0) se inclina hacia el agujero, siguiendo cómo
    la esfera exterior se estrecha al alejarse del plano central."""
    hyp = math.sqrt(pitch_r**2 + row_z**2)
    tilt_axis, tilt_angle = _axis_angle_to_align((0.0, 0.0, 1.0), (-row_z / hyp, 0.0, pitch_r / hyp))

    placed = roller.rotate((0, 0, 0), tilt_axis, tilt_angle)
    placed = placed.rotate((0, 0, 0), (0, 0, 1), angle_deg)

    angle_rad = math.radians(angle_deg)
    x = pitch_r * math.cos(angle_rad)
    y = pitch_r * math.sin(angle_rad)
    return placed.translate((x, y, row_z))


def build_rollers(spec: BearingSpec, geom: GeometryEstimate) -> list[cq.Shape]:
    pitch_r = geom.roller_pitch_radius.value
    z_row = geom.z_row.value
    z_per_row = int(geom.Z_per_row.value)
    base_roller = build_roller(geom)

    rollers = []
    for row_z in (z_row, -z_row):
        for j in range(z_per_row):
            angle_deg = j * 360.0 / z_per_row
            rollers.append(_place_roller(base_roller, pitch_r, angle_deg, row_z))
    return rollers


def build_cage(spec: BearingSpec, geom: GeometryEstimate) -> cq.Workplane:
    pitch_r = geom.roller_pitch_radius.value
    Dw = geom.Dw.value
    Lw = geom.Lw.value
    z_row = geom.z_row.value
    B = spec.B.value
    z_per_row = int(geom.Z_per_row.value)

    wall = Dw * CAGE_WALL_THICKNESS_RATIO
    r_out = pitch_r + wall
    r_in = pitch_r - wall

    axial_half_span = z_row + Lw * CAGE_AXIAL_MARGIN_RATIO / 2
    axial_half_span = min(axial_half_span, B / 2 * 0.98)

    blank = (
        cq.Workplane("XY")
        .circle(r_out)
        .circle(r_in)
        .extrude(axial_half_span, both=True)
    )

    window_axial = Lw * CAGE_AXIAL_MARGIN_RATIO

    pitch_spacing = 2 * math.pi * pitch_r / z_per_row
    window_tangential = min(Dw * CAGE_WINDOW_ANGULAR_RATIO, pitch_spacing * CAGE_MIN_BRIDGE_RATIO)

    windows = cq.Workplane("XY")
    for row_z in (z_row, -z_row):
        row_windows = (
            cq.Workplane("XY", origin=(0, 0, row_z))
            .polarArray(radius=pitch_r, startAngle=0, angle=360, count=z_per_row)
            .rect(window_tangential, window_axial)
            .extrude(wall * 3, both=True)
        )
        windows = windows.add(row_windows)

    return blank.cut(windows)


SEAL_AXIAL_THICKNESS_RATIO = 0.08  # grosor axial del sello, como fracción de B

CAGE_COLORS = {
    "steel": cq.Color(0.75, 0.55, 0.2),
    "case_hardened_steel": cq.Color(0.5, 0.42, 0.38),
    "machined_brass": cq.Color(0.85, 0.65, 0.15),
    "injection_molded_glass_fiber_polyamide": cq.Color(0.82, 0.78, 0.6),
}
DEFAULT_CAGE_COLOR = CAGE_COLORS["steel"]

SEAL_COLOR = cq.Color(0.08, 0.08, 0.08)


def build_seal(spec: BearingSpec) -> list[cq.Shape]:
    """Sello de contacto: un anillo plano por lado, apoyado en el rebaje/resalte de cada aro
    (D1 en el exterior, d2 en el interior). No modela el labio de goma con precisión — NBR vs
    HNBR es un dato de material, no de forma, así que ambos usan la misma geometría."""
    B = spec.B.value
    D1 = spec.D1.value if spec.D1 is not None else spec.D.value
    d2 = spec.d2.value if spec.d2 is not None else spec.d.value
    half_B = B / 2
    thickness = B * SEAL_AXIAL_THICKNESS_RATIO

    seals = []
    for sign in (1, -1):
        z_outer = sign * half_B
        z_inner = z_outer - sign * thickness
        profile = (
            cq.Workplane("XZ")
            .moveTo(D1 / 2, z_outer)
            .lineTo(d2 / 2, z_outer)
            .lineTo(d2 / 2, z_inner)
            .lineTo(D1 / 2, z_inner)
            .close()
        )
        seals.append(profile.revolve(360).val())
    return seals


def build_bearing_assembly(spec: BearingSpec, geom: GeometryEstimate) -> cq.Assembly:
    assembly = cq.Assembly(name=spec.partnumber.raw)
    assembly.add(build_outer_ring(spec, geom), name="outer_ring", color=cq.Color(0.55, 0.57, 0.6))
    assembly.add(build_inner_ring(spec, geom), name="inner_ring", color=cq.Color(0.6, 0.62, 0.65))

    cage_color = CAGE_COLORS.get(spec.cage_type, DEFAULT_CAGE_COLOR)
    assembly.add(build_cage(spec, geom), name="cage", color=cage_color)

    rollers = build_rollers(spec, geom)
    rollers_compound = cq.Compound.makeCompound(rollers)
    assembly.add(cq.Workplane(obj=rollers_compound), name="rollers", color=cq.Color(0.35, 0.35, 0.38))

    if spec.sealing != "none":
        for i, seal in enumerate(build_seal(spec)):
            assembly.add(cq.Workplane(obj=seal), name=f"seal_{i}", color=SEAL_COLOR)

    return assembly
