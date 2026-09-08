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

# --- Cobertura del generador: qué formas sabe construir HOY este módulo ---
# No es validación de datos (eso es cosa del schema/parser) -- es una comprobación de
# cobertura, sobre los campos que seleccionan una rama de generación distinta (no cotas
# numéricas: esas ya tienen heurística de respaldo en geometry/estimation.py). Un valor
# ausente (None) nunca está en ningún conjunto soportado, así que falla igual que un
# valor reconocido pero no implementado, sin necesitar un caso especial por campo.
SUPPORTED_FAMILIES = {"spherical_roller_bearing"}
SUPPORTED_ROWS = {2}
SUPPORTED_SEALING = {
    "none",
    "sealed",
    "2rs",
    "2rs5",
    "contact_seal_both_sides_nbr",
    "contact_seal_both_sides_hnbr",
}


def _is_supported_bore_type(bore_type) -> bool:
    if bore_type == "cylindrical":
        return True
    if not isinstance(bore_type, str) or not bore_type.startswith("tapered_"):
        return False
    parts = bore_type.split("_")
    return len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit()


def check_supported(spec: BearingSpec) -> list[str]:
    """Comprueba si BearingSpec describe una forma que este módulo sabe construir hoy.
    Devuelve la lista de motivos de rechazo (vacía si se puede generar). No genera nada
    ni lanza excepciones -- lo que se haga con el resultado (rechazar, avisar, etc.) es
    decisión de quien llama."""
    reasons = []

    if spec.partnumber.family not in SUPPORTED_FAMILIES:
        reasons.append(f"family no soportada: {spec.partnumber.family!r} (soportadas: {sorted(SUPPORTED_FAMILIES)})")

    if spec.rows not in SUPPORTED_ROWS:
        reasons.append(f"rows no soportado: {spec.rows!r} (soportados: {sorted(SUPPORTED_ROWS)})")

    if not _is_supported_bore_type(spec.bore_type):
        reasons.append(f"bore_type no soportado: {spec.bore_type!r}")

    if spec.sealing not in SUPPORTED_SEALING:
        reasons.append(f"sealing no soportado: {spec.sealing!r} (soportados: {sorted(SUPPORTED_SEALING)})")

    return reasons

# --- Heurísticas visuales del anillo interior (no son dato de catálogo) ---
INNER_RING_SHOULDER_RATIO = 0.35      # cuánto sube el hombro entre groove y borde, relativo a (r_rib - r_groove)
INNER_RING_SHOULDER_Z_RATIO = 0.48      # posición axial del hombro, como fracción de B
                                          # (ambos subidos junto con LW_DW_RATIO/ROW_CENTER_FACTOR en estimation.py:
                                          # con rodillos más largos e inclinados, el hombro tenía que ensancharse
                                          # para seguir cubriendo el extremo exterior del rodillo sin que asomara)

CAGE_WALL_THICKNESS_RATIO = 0.09   # margen de sobra (sin efecto visual) para que el corte de cada ventana
                                    # atraviese limpio el espesor radial de la corona, como fracción de Dw
CAGE_RADIAL_WIDTH_RATIO = 0.30     # grosor radial VISIBLE de la corona (r_out = r_in + Dw*esto), como fracción
                                    # de Dw — este es el que controla cuánto rodillo tapa la jaula; súbelo o
                                    # bájalo directamente para hacer la corona más ancha o más estrecha
CAGE_INNER_CLEARANCE_RATIO = 0.008  # holgura entre el borde interior de la jaula y el anillo interior, como
                                    # fracción de Dw — casi pegada (visualmente "apoyada"), no un hueco visible
CAGE_AXIAL_MARGIN_RATIO = 1.05     # margen axial de cada ventana respecto a Lw (poco margen: el hueco axial es
                                    # escaso una vez reservado sitio para el carril, ver CAGE_RIM_RESERVE_RATIO)
CAGE_WINDOW_ANGULAR_RATIO = 1.15   # margen angular ideal de cada ventana respecto al ancho del rodillo
                                    # (se recorta en build_cage si no cabe entre rodillos consecutivos, por seguridad)
CAGE_MIN_BRIDGE_RATIO = 0.80        # fracción del paso entre rodillos que como máximo puede ocupar la ventana
                                    # (deja un puente de material sólido, visible, entre ventanas — con 1.0 el
                                    # puente podía llegar a 0mm y la jaula se veía "pegada" a los rodillos)
CAGE_RIM_THICKNESS_RATIO = 0.06    # grosor axial del carril sólido que cierra cada corona por el lado exterior
                                    # (lejos del centro), como fracción de Dw — es lo que mantiene unidos todos
                                    # los puentes entre ventanas en una sola pieza en vez de cuñas sueltas.
                                    # Debe caber dentro de CAGE_RIM_RESERVE_RATIO (estimation.py) — si ese
                                    # número baja, este también tiene que bajar o el carril no tendrá sitio.
CAGE_PROFILE_SAMPLES = 6           # en cuántos escalones se muestrea el contorno real del anillo interior
                                    # a lo largo de cada corona — más muestras siguen mejor el perfil real,
                                    # pero cada una cuesta una consulta geométrica (build_cage se hace más lento)

LUBRICATION_GROOVE_DEPTH_RATIO = 1.2   # profundidad de la ranura de lubricación, como fracción de K
                                        # (mayor que K: en la foto real es un escalón hundido bien marcado,
                                        # no un rebaje apenas perceptible)

SEAL_AXIAL_THICKNESS_RATIO = 0.08  # grosor axial del sello, como fracción de B
SEAL_AXIAL_RECESS_RATIO = 0.02     # cuánto se mete hacia dentro la cara del sello respecto a la cara del
                                     # anillo (z=B/2), como fracción de B -- deja un fino labio de metal
                                     # macizo justo en el borde, sin cortar, como en la foto real
SEAL_RADIAL_MARGIN_RATIO = 0.05    # margen a cada lado (bore y OD), como fracción del hueco d/2..D/2
                                     # -- deja asomar un fino borde metálico en cada extremo, como en la foto real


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


def _seal_geometry(spec: BearingSpec) -> tuple:
    """(r_in, r_out, thickness, recess) del sello. Compartido entre build_seal y el rebaje
    que build_outer_ring/build_inner_ring cortan para recibirlo: el sello cubre casi toda la
    cara (cerca del bore a cerca del OD, no el hombro de la pista — ver build_seal), y
    ambos anillos ya tienen material sólido ahí, así que sin ese rebaje el sello no puede
    quedar embebido dentro de B/2 sin solaparse con ellos. `recess` mete la cara del sello
    hacia dentro respecto a la cara del anillo (z=B/2), dejando un labio de metal macizo sin
    cortar justo en el borde — no perfectamente a ras, como en la foto real."""
    D = spec.D.value
    d = spec.d.value
    B = spec.B.value
    face_span = D / 2 - d / 2
    margin = face_span * SEAL_RADIAL_MARGIN_RATIO
    r_in = d / 2 + margin
    r_out = D / 2 - margin
    thickness = B * SEAL_AXIAL_THICKNESS_RATIO
    recess = B * SEAL_AXIAL_RECESS_RATIO
    return r_in, r_out, thickness, recess


def _cut_seal_recess(solid: cq.Shape, r_lo: float, r_hi: float, z_outer: float, thickness: float) -> cq.Shape:
    """Vacía el anillo en la banda radial [r_lo, r_hi] (límites generosos más allá del
    propio material son seguros — solo cuenta lo que de verdad se solapa con el anillo),
    en la franja axial [z_outer-thickness, z_outer] de cada cara (z_outer ya lleva restado
    el recess si lo hay, ver _seal_geometry). Ahí es donde se embebe el sello (ver
    build_seal) en vez de sobresalir por fuera del volumen del anillo."""
    cutters = []
    for sign in (1, -1):
        z_face = sign * z_outer
        z_in = z_face - sign * thickness
        cutter = (
            cq.Workplane("XZ")
            .moveTo(r_hi, z_face)
            .lineTo(r_lo, z_face)
            .lineTo(r_lo, z_in)
            .lineTo(r_hi, z_in)
            .close()
            .revolve(360)
            .val()
        )
        cutters.append(cutter)
    return solid.cut(*cutters)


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

    if spec.sealing != "none":
        _, r_out_seal, seal_thickness, seal_recess = _seal_geometry(spec)
        solid = _cut_seal_recess(solid, 0.0, r_out_seal, half_B - seal_recess, seal_thickness)

    return cq.Workplane(obj=solid)


def build_inner_ring(spec: BearingSpec, geom: GeometryEstimate) -> cq.Workplane:
    d = spec.d.value
    B = spec.B.value
    Dw = geom.Dw.value
    z_row = geom.z_row.value
    r_groove = geom.r_groove_local.value
    pitch_r = geom.roller_pitch_radius.value
    crown = geom.crown_radius.value
    clearance = Dw * CONTACT_CLEARANCE_RATIO

    r_rib = geom.r_rib.value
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

    if spec.sealing != "none":
        r_in_seal, _, seal_thickness, seal_recess = _seal_geometry(spec)
        solid = _cut_seal_recess(solid, r_in_seal, spec.D.value, z_edge - seal_recess, seal_thickness)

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
    """Tres piezas sueltas, como dice la ficha: "Two Window-Type Steel Cages, ... Guide Ring
    Centered On The Cages". Dos coronas (una por hilera), cada una apoyada sobre el anillo
    interior y NO un tubo con ventanas pasantes: eso deja cada puente entre ventanas como una
    cuña suelta, sin nada que la conecte con la de al lado (la banda es casi tan alta como el
    propio rodillo, así que no queda radio libre para un carril). En vez de eso, cada corona
    queda cerrada y sólida por el lado que mira hacia el hombro del anillo (lejos del centro) —
    ese cierre es el carril que mantiene unidos todos los puentes — y abierta con ventanas por
    el lado que mira al centro. El radio de apoyo se mide localmente en cada tramo de Z (no un
    único radio para toda la corona): el perfil del anillo interior no es cilíndrico, así que
    un solo radio dejaba hueco visible donde el anillo real es más estrecho. El tercer anillo,
    el guía, llena el hueco en z=0 entre las dos coronas, donde ningún rodillo llega."""
    pitch_r = geom.roller_pitch_radius.value
    Dw = geom.Dw.value
    Lw = geom.Lw.value
    z_row = geom.z_row.value
    B = spec.B.value
    z_per_row = int(geom.Z_per_row.value)
    # sitio reservado en el tope exterior para el sello (si lo hay): sin esto el carril se
    # extendía hasta donde ahora se corta _cut_seal_recess, y quedaba dentro del sello.
    # Incluye el recess: el sello (y su rebaje) empiezan un poco antes de B/2, no en B/2.
    seal_reserve = B * (SEAL_AXIAL_THICKNESS_RATIO + SEAL_AXIAL_RECESS_RATIO) if spec.sealing != "none" else 0.0

    inner_ring_solid = build_inner_ring(spec, geom).val()

    def local_max_r(z_lo: float, z_hi: float) -> float:
        """Radio real máximo del anillo interior, SOLO dentro de ese tramo de Z — no el máximo
        global. El perfil del anillo no es cilíndrico: sube al reborde central, baja por la
        pista curva y vuelve a subir al hombro cerca del borde. Usar el máximo global como radio
        de apoyo en TODO el largo de la jaula la dejaba flotando (con hueco visible) en los
        tramos donde el anillo real es más estrecho que ese máximo."""
        lo, hi = sorted((z_lo, z_hi))
        slab = cq.Workplane("XY").workplane(offset=lo).rect(2.2 * pitch_r, 2.2 * pitch_r).extrude(hi - lo).val()
        return inner_ring_solid.intersect(slab).BoundingBox().xmax

    def sample_r_in(z_lo: float, z_hi: float, n_samples: int):
        """Muestrea el radio real de apoyo en n_samples tramos entre z_lo y z_hi. Devuelve los
        bordes de cada tramo y el radio (máximo real + holgura) de cada uno — no un único radio
        para todo el rango: el perfil del anillo interior no es cilíndrico."""
        lo, hi = sorted((z_lo, z_hi))
        edges = [lo + i * (hi - lo) / n_samples for i in range(n_samples + 1)]
        r_in_at = [local_max_r(edges[i], edges[i + 1]) + clearance for i in range(n_samples)]
        return edges, r_in_at

    def revolve_profile(edges: list, r_in_at: list, r_out_width: float) -> cq.Shape:
        """UN único perfil escalonado, revolucionado — no varios tubos independientes fusionados.
        En rodamientos grandes, con más recorrido entre el reborde central y el hombro, el radio
        de apoyo puede caer más que el ancho de la corona entre dos tramos: dos tubos con radios
        tan distintos ni se tocan (el fuse no conecta nada) y quedan decenas de esquirlas sueltas.
        Un único perfil revolucionado es una sola pieza por construcción, sin ese riesgo."""
        inner_pts = []
        for i in range(len(r_in_at)):
            inner_pts.append((r_in_at[i], edges[i]))
            inner_pts.append((r_in_at[i], edges[i + 1]))
        outer_pts = [(r + r_out_width, z) for r, z in reversed(inner_pts)]

        # sin escalón real entre tramos consecutivos (mismo radio a ambos lados), el punto
        # intermedio queda prácticamente repetido — nunca exacto, por ruido de coma flotante de
        # local_max_r, así que hace falta tolerancia, no igualdad exacta — y crea una arista de
        # longitud ~0, que OCC rechaza (o deja una geometría degenerada más adelante).
        def close(a, b, tol=1e-4):
            return abs(a[0] - b[0]) < tol and abs(a[1] - b[1]) < tol

        pts = inner_pts + outer_pts
        pts = [p for i, p in enumerate(pts) if i == 0 or not close(p, pts[i - 1])]

        return cq.Workplane("XZ").polyline(pts).close().revolve(360).val()

    # el grosor radial visible de la corona ya NO depende de pitch_r: antes r_out=pitch_r+wall
    # daba una banda mucho más ancha que en la foto real (r_in vive pegado al anillo interior,
    # bastante más adentro que pitch_r) — ahora r_out se calcula sobre r_in de cada tramo, así
    # que el grosor es el mismo diga lo que diga pitch_r.
    wall = Dw * CAGE_WALL_THICKNESS_RATIO  # margen de sobra solo para el corte de las ventanas
    radial_width = Dw * CAGE_RADIAL_WIDTH_RATIO
    clearance = Dw * CAGE_INNER_CLEARANCE_RATIO

    # la ventana es un prisma recto (caras a Z constante), pero el rodillo está inclinado: su
    # punta no vive en un plano Z constante, sino que un lado se adelanta ~ (Dw/2)*sin(tilt) más
    # allá de donde llegaría un rodillo sin inclinar. Sin este término la punta se salía del
    # corte por ese lado en los rodamientos con más ángulo de contacto.
    sin_tilt = z_row / math.hypot(pitch_r, z_row)
    window_axial_half = Lw * CAGE_AXIAL_MARGIN_RATIO / 2 + Dw / 2 * sin_tilt
    rim_thickness = Dw * CAGE_RIM_THICKNESS_RATIO

    # ventana en cuña (ángulo constante), no en rectángulo (ancho lineal constante): un
    # rectángulo tan ancho como el rodillo en pitch_r ocupa, cerca de r_in, más ángulo del que
    # realmente hay hueco (la circunferencia ahí es más corta) e invade la ventana vecina. La
    # cuña deja el mismo hueco angular a cualquier radio, así que nunca se cruza con la de al
    # lado, y sigue siendo tan ancha como el rodillo justo donde es más grueso (en pitch_r).
    # el puente (CAGE_MIN_BRIDGE_RATIO) nunca puede achicar la ventana por debajo de lo que el
    # rodillo necesita para pasar (min_half_angle, con solo un 12% de margen): si con muchos
    # rodillos no hay ángulo para ambas cosas a la vez, cede el puente, no el paso del rodillo.
    slot_angle = 2 * math.pi / z_per_row
    min_half_angle = math.atan2(Dw * 1.12 / 2, pitch_r)
    ideal_half_angle = math.atan2(Dw * CAGE_WINDOW_ANGULAR_RATIO / 2, pitch_r)
    max_half_angle = slot_angle * CAGE_MIN_BRIDGE_RATIO / 2
    half_angle = max(min_half_angle, min(ideal_half_angle, max_half_angle))

    def wedge_solid(z_lo: float, z_hi: float, r_in: float, r_out: float) -> cq.Shape:
        r_in_cut, r_out_cut = r_in - wall, r_out + wall
        return (
            cq.Workplane("XY")
            .workplane(offset=z_lo)
            .polyline(
                [
                    (r_in_cut * math.cos(-half_angle), r_in_cut * math.sin(-half_angle)),
                    (r_out_cut * math.cos(-half_angle), r_out_cut * math.sin(-half_angle)),
                    (r_out_cut * math.cos(half_angle), r_out_cut * math.sin(half_angle)),
                    (r_in_cut * math.cos(half_angle), r_in_cut * math.sin(half_angle)),
                ]
            )
            .close()
            .extrude(z_hi - z_lo)
            .val()
        )

    def build_row_crown(sign: int) -> cq.Shape:
        center_edge = sign * z_row - sign * window_axial_half  # cara abierta, mira al centro
        far_edge = sign * z_row + sign * window_axial_half  # hasta donde llega la ventana
        # recorta el carril a lo que de verdad quede libre más allá de far_edge, en vez de
        # recortar rim_edge a secas: si no cupiera el grosor completo, un recorte ciego podía
        # dejar rim_edge MÁS CERCA del centro que far_edge — la ventana "se comería" el carril
        # entero y el puente volvía a quedar suelto, sin nada que lo conecte con el de al lado.
        available_rim = B / 2 * 0.98 - seal_reserve - abs(far_edge)
        actual_rim_thickness = max(0.0, min(rim_thickness, available_rim))
        rim_edge = far_edge + sign * actual_rim_thickness

        # se muestrea la zona de ventanas y la del carril por separado, pero se combinan en UN
        # solo perfil (no una fusión de dos sólidos): el borde donde se juntan es el mismo punto
        # exacto en ambas listas, así que revolve_profile las trata como un único contorno.
        win_edges, win_r_in_at = sample_r_in(center_edge, far_edge, CAGE_PROFILE_SAMPLES)
        if actual_rim_thickness > 1e-6:
            rim_edges, rim_r_in_at = sample_r_in(far_edge, rim_edge, max(2, CAGE_PROFILE_SAMPLES // 3))
            if sign > 0:
                all_edges, all_r_in_at = win_edges + rim_edges[1:], win_r_in_at + rim_r_in_at
            else:
                all_edges, all_r_in_at = rim_edges + win_edges[1:], rim_r_in_at + win_r_in_at
        else:
            all_edges, all_r_in_at = win_edges, win_r_in_at

        blank = revolve_profile(all_edges, all_r_in_at, radial_width)

        # el corte de la ventana usa el mínimo y el máximo real de TODA la zona de ventanas (no
        # solo un radio): tiene que llegar más adentro que el punto más bajo del propio sólido
        # de apoyo ahí (o deja sin cortar el tramo donde el anillo real es más estrecho, justo
        # por donde pasa el rodillo) y más afuera que el punto más alto (o no atraviesa limpio).
        r_in_cut_ref, r_out_cut_ref = min(win_r_in_at), max(win_r_in_at) + radial_width
        win_lo, win_hi = sorted((center_edge, far_edge))
        window_template = wedge_solid(win_lo, win_hi, r_in_cut_ref, r_out_cut_ref)
        windows = [window_template.rotate((0, 0, 0), (0, 0, 1), j * 360.0 / z_per_row) for j in range(z_per_row)]

        return blank.cut(*windows)

    crown_pos = build_row_crown(1)
    crown_neg = build_row_crown(-1)
    pieces = [crown_pos, crown_neg]

    # "Guide Ring Centered On The Cages" (ficha): un tercer anillo suelto, sin ventanas, que
    # llena el hueco en z=0 entre las dos coronas — ninguna corona llega hasta ahí (ahí no pasa
    # ningún rodillo), así que sin esto las dos piezas se ven flotando, sin nada entre ellas.
    guide_half_width = z_row - window_axial_half
    if guide_half_width > Dw * 0.02:
        # sanity check físico (fichas de baja fidelidad, sin d2/D1, donde el anillo interior
        # estimado puede salir más ancho que pitch_r): si el anillo "interior" no es más
        # pequeño que el propio círculo primitivo del rodillo, algo no cuadra — mejor omitir
        # la pieza que construirla ya invadida.
        if local_max_r(-guide_half_width, guide_half_width) + clearance < pitch_r:
            guide_edges, guide_r_in_at = sample_r_in(-guide_half_width, guide_half_width, max(2, CAGE_PROFILE_SAMPLES // 3))
            pieces.append(revolve_profile(guide_edges, guide_r_in_at, radial_width))

    return cq.Workplane(obj=cq.Compound.makeCompound(pieces))


CAGE_COLORS = {
    "steel": cq.Color(0.75, 0.55, 0.2),
    "case_hardened_steel": cq.Color(0.5, 0.42, 0.38),
    "machined_brass": cq.Color(0.85, 0.65, 0.15),
    "injection_molded_glass_fiber_polyamide": cq.Color(0.82, 0.78, 0.6),
}
DEFAULT_CAGE_COLOR = cq.Color(0.6, 0.6, 0.6)  # gris neutro: cage_type sin color asignado, no se disfraza de ningún material real

SEAL_COLOR = cq.Color(0.55, 0.15, 0.55)  # morado: distinguible del resto, no casi-negro (se confundía con sombras)


def build_seal(spec: BearingSpec) -> list[cq.Shape]:
    """Tapa de sello: cubre casi toda la cara, de cerca del bore a cerca del OD (no del
    hombro de la pista -- d2/D1 son el radio de la pista en z=0, no el radio real del
    anillo en la cara, y además dejan una tapa mucho más estrecha que en la realidad).
    Embebida dentro del volumen axial de los anillos (dentro de B/2, no por fuera): en la
    foto real el sello queda contenido por el anillo exterior, no sobresaliendo de él, así
    que build_outer_ring/build_inner_ring cortan un rebaje (_cut_seal_recess) donde encaja
    exactamente esta pieza. Su cara además queda un poco metida hacia dentro respecto a la
    cara del anillo (recess), no a ras — deja un labio de metal macizo visible justo en el
    borde, como en la foto real. No modela el labio de goma con precisión; es una
    aproximación visual, no una pieza de precisión."""
    half_B = spec.B.value / 2
    r_in, r_out, thickness, recess = _seal_geometry(spec)

    seals = []
    for sign in (1, -1):
        z_face = sign * (half_B - recess)
        z_in = z_face - sign * thickness
        profile = (
            cq.Workplane("XZ")
            .moveTo(r_out, z_face)
            .lineTo(r_in, z_face)
            .lineTo(r_in, z_in)
            .lineTo(r_out, z_in)
            .close()
        )
        seals.append(profile.revolve(360).val())
    return seals


def build_bearing_assembly(spec: BearingSpec, geom: GeometryEstimate) -> cq.Assembly:
    """Colores elegidos por distinguibilidad entre piezas (debug visual), no por realismo de
    material: antes anillo exterior e interior eran dos grises casi idénticos (0.55,0.57,0.6 vs
    0.6,0.62,0.65) e indistinguibles en una captura."""
    assembly = cq.Assembly(name=spec.partnumber.raw)
    assembly.add(build_outer_ring(spec, geom), name="outer_ring", color=cq.Color(0.15, 0.45, 0.75))  # azul
    assembly.add(build_inner_ring(spec, geom), name="inner_ring", color=cq.Color(0.80, 0.20, 0.20))  # rojo

    cage_color = CAGE_COLORS.get(spec.cage_type, DEFAULT_CAGE_COLOR)
    assembly.add(build_cage(spec, geom), name="cage", color=cage_color)  # dorado/marrón, ver CAGE_COLORS

    rollers = build_rollers(spec, geom)
    rollers_compound = cq.Compound.makeCompound(rollers)
    assembly.add(cq.Workplane(obj=rollers_compound), name="rollers", color=cq.Color(0.20, 0.60, 0.30))  # verde

    if spec.sealing != "none":
        for i, seal in enumerate(build_seal(spec)):
            assembly.add(cq.Workplane(obj=seal), name=f"seal_{i}", color=SEAL_COLOR)

    return assembly
