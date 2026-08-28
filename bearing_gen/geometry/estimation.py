"""
Estimación geométrica de lo que ninguna ficha comercial publica: Z, Dw, radio de la
pista esférica exterior y crown radius del rodillo. Todo lo de aquí es heurística
propia (no dato de catálogo) y se etiqueta como tal vía DataSource en cada Value.

Decisiones de diseño fijadas con el usuario para esta familia (spherical roller,
doble hilera, filas alineadas):
  - R_outer se deriva de D1 cuando hay ficha con d2/D1 (arco que pasa por (D1/2, z=0));
    si no hay D1, fallback a k * dm/2.
  - El crown radius del rodillo es tangente a R_outer (crown_radius = R_outer con un
    pequeño margen de holgura), reflejando el principio de autoalineación real.

Punto importante (corregido tras la primera pasada visual): la pista exterior es una
esfera, así que su radio medido desde el eje NO es constante en z — se estrecha al
alejarse del plano central. Como las dos hileras de rodillos viven en z=±z_row (no en
z=0), el radio de paso del rodillo y el fondo del surco del anillo interior deben
calcularse EN ESE z_row, no con el dm genérico de la ficha. Si no, rodillo, pista
exterior y anillo interior quedan cada uno "tangente" a un punto distinto y no
coinciden entre sí (se solapan por un lado, dejan hueco por el otro).
"""

import math

from bearing_gen.models import BearingSpec, DataSource, GeometryEstimate, SuffixMeaning, Value

# --- Constantes heurísticas (no son dato de catálogo, son parámetros del estimador) ---

GAP_FACTOR = 0.95            # Dw como fracción del hueco radial (D1-d2)/2 disponible
FALLBACK_DW_FACTOR = 0.30    # Dw como fracción de (D-d)/2 si no hay d2/D1 en la ficha
BASE_FILL_FACTOR = 0.88      # factor de llenado base (rango 0.85-0.95 acordado)
E_SUFFIX_FILL_BONUS = 0.03   # sufijo E (diseño reforzado) → más elementos rodantes
LW_DW_RATIO = 1.10           # longitud efectiva del rodillo como fracción de Dw (>1: lee como rodillo, no como bola)
ROW_CROSSING_MARGIN_RATIO = 0.05  # holgura extra en los topes anti-cruce (z=0) y anti-asome (z=±B/2), como fracción de Dw
CAGE_RIM_RESERVE_RATIO = 0.08     # sitio reservado en el tope exterior para el carril sólido de la jaula, fracción de Dw
                                    # (debe ser >= CAGE_RIM_THICKNESS_RATIO en spherical_roller.py, o el carril no cabrá)
SEAL_AXIAL_RESERVE_RATIO = 0.08   # sitio reservado en el tope exterior para el grosor del sello (si
                                    # spec.sealing != "none"), fracción de B -- debe coincidir con
                                    # SEAL_AXIAL_THICKNESS_RATIO en spherical_roller.py, o el rodillo
                                    # asomará dentro del sello
SEAL_AXIAL_RECESS_RESERVE_RATIO = 0.02  # sitio reservado ADEMÁS por el recess del sello (su cara no
                                    # empieza en B/2, se mete un poco hacia dentro) -- debe coincidir con
                                    # SEAL_AXIAL_RECESS_RATIO en spherical_roller.py
INNER_RING_RIB_HALF_WIDTH_RATIO = 0.08  # mitad del ancho del reborde central, como fracción de B
                                          # (vive aquí porque Lw necesita el mismo número que usa el anillo interior)
ROW_CENTER_FACTOR = 0.27     # posición axial del centro de cada hilera, como fracción de B
R_OUTER_FALLBACK_K = 1.10    # R_outer ≈ k * dm/2 cuando no hay D1 en la ficha
CROWN_CLEARANCE_RATIO = 0.03 # holgura crown_radius vs R_outer, como fracción de R_outer
CONTACT_CLEARANCE_RATIO = 0.03  # holgura visual rodillo-pista en cada contacto, como fracción de Dw


def pitch_diameter(d: Value, D: Value) -> Value:
    dm = (D.value + d.value) / 2
    source = d.source if d.source == D.source else DataSource.EXACT_DATASHEET
    return Value(dm, source, "dm = (D+d)/2")


def radial_gap(d2: Value | None, D1: Value | None) -> Value | None:
    if d2 is None or D1 is None:
        return None
    gap = (D1.value - d2.value) / 2
    return Value(gap, DataSource.EXACT_DATASHEET, "hueco_radial = (D1-d2)/2")


def estimate_Dw(spec: BearingSpec, gap: Value | None) -> Value:
    if gap is not None:
        dw = gap.value * GAP_FACTOR
        return Value(
            dw,
            DataSource.ESTIMATED_GEOMETRY,
            f"Dw = hueco_radial({gap.value:.2f}) * {GAP_FACTOR} (basado en d2/D1 de ficha)",
        )
    dw = (spec.D.value - spec.d.value) / 2 * FALLBACK_DW_FACTOR
    return Value(
        dw,
        DataSource.ESTIMATED_GEOMETRY_LOW_FIDELITY,
        f"Dw = (D-d)/2 * {FALLBACK_DW_FACTOR} (fallback genérico, sin d2/D1 en ficha)",
    )


def estimate_fill_factor(suffixes: list[SuffixMeaning]) -> float:
    factor = BASE_FILL_FACTOR
    for s in suffixes:
        if s.code == "E" and s.affects_geometry_estimation:
            factor += E_SUFFIX_FILL_BONUS
    return min(factor, 0.95)


def estimate_Z_per_row(pitch_diameter_at_row: Value, Dw: Value, fill_factor: float) -> Value:
    z = math.floor(math.pi * pitch_diameter_at_row.value / Dw.value * fill_factor)
    source = Dw.source
    return Value(
        float(z),
        source,
        f"Z_por_hilera = floor(pi*pitch_diameter_at_row/Dw*{fill_factor:.3f})",
    )


def estimate_Lw(Dw: Value, B: Value, z_row: Value, roller_pitch_radius: Value, sealed: bool = False) -> Value:
    """Limita Lw por dos restricciones físicas independientes, ambas derivadas de la
    trigonometría real de la inclinación (no de una fracción arbitraria de B): que el rodillo
    no invada z=0 (donde vive el rodillo espejo de la otra hilera) y que no asome por la cara
    física del anillo en z=±B/2. En ambos casos se usa Dw/2 (radio máximo real, en t=0) en vez
    del radio ya afilado de la punta del rodillo, como cota conservadora — así nunca se queda
    corta de margen real, ni cerca del centro ni cerca del borde.

    El tope exterior también reserva sitio para el carril sólido de la jaula (CAGE_RIM_...
    en spherical_roller.py): sin esa reserva, Lw ocupa hasta el último milímetro disponible y
    a la jaula no le queda banda libre donde cerrar su corona — cada puente entre ventanas
    queda como una cuña suelta en vez de una pieza conectada. Si el producto lleva sello
    (sealed=True) también reserva sitio para él (SEAL_AXIAL_...): el sello vive embebido justo
    en ese mismo tope exterior (ver _cut_seal_recess en spherical_roller.py), y sin esta reserva
    el rodillo asomaba dentro de su banda."""
    ideal = Dw.value * LW_DW_RATIO

    hyp = math.hypot(roller_pitch_radius.value, z_row.value)
    cos_a, sin_a = roller_pitch_radius.value / hyp, z_row.value / hyp
    margin = Dw.value * ROW_CROSSING_MARGIN_RATIO
    rim_reserve = Dw.value * CAGE_RIM_RESERVE_RATIO
    seal_reserve = B.value * (SEAL_AXIAL_RESERVE_RATIO + SEAL_AXIAL_RECESS_RESERVE_RATIO) if sealed else 0.0

    max_half_Lw_no_crossing = (z_row.value - Dw.value / 2 * sin_a - margin) / cos_a
    max_half_Lw_outer_edge = (B.value / 2 * 0.98 - rim_reserve - seal_reserve - z_row.value - Dw.value / 2 * sin_a) / cos_a

    max_available = 2 * max(0.0, min(max_half_Lw_no_crossing, max_half_Lw_outer_edge))
    lw = min(ideal, max_available)
    note = "Lw = Dw*{:.2f}".format(LW_DW_RATIO)
    if lw < ideal:
        note += f" recortado a {max_available:.2f}mm por espacio axial disponible"
    return Value(lw, Dw.source, note)


def estimate_row_center_z(B: Value) -> Value:
    z_row = B.value * ROW_CENTER_FACTOR
    return Value(z_row, DataSource.ESTIMATED_GEOMETRY, f"z_row = B*{ROW_CENTER_FACTOR}")


def estimate_R_outer(dm: Value, D1: Value | None) -> Value:
    if D1 is not None:
        r_outer = D1.value / 2
        return Value(
            r_outer,
            DataSource.ESTIMATED_GEOMETRY,
            "R_outer = D1/2 (arco por el punto (D1/2, z=0), derivado de ficha)",
        )
    r_outer = R_OUTER_FALLBACK_K * dm.value / 2
    return Value(
        r_outer,
        DataSource.ESTIMATED_GEOMETRY_LOW_FIDELITY,
        f"R_outer = {R_OUTER_FALLBACK_K} * dm/2 (fallback, sin D1 en ficha)",
    )


def estimate_crown_radius(R_outer: Value) -> Value:
    crown = R_outer.value * (1 - CROWN_CLEARANCE_RATIO)
    return Value(
        crown,
        DataSource.ESTIMATED_GEOMETRY,
        f"crown_radius = R_outer * (1 - {CROWN_CLEARANCE_RATIO}) (tangente a la pista exterior)",
    )


def estimate_contact_geometry(R_outer: Value, z_row: Value, Dw: Value) -> tuple[Value, Value]:
    """Coloca el rodillo y el fondo del surco interior tangentes a la pista exterior
    REAL en z_row (no en z=0), para que las tres piezas coincidan donde realmente están."""
    r_outer_at_zrow = math.sqrt(R_outer.value**2 - z_row.value**2)
    clearance = Dw.value * CONTACT_CLEARANCE_RATIO

    pitch_r = r_outer_at_zrow - Dw.value / 2 - clearance
    r_groove = pitch_r - Dw.value / 2 - clearance

    roller_pitch_radius = Value(
        pitch_r,
        DataSource.ESTIMATED_GEOMETRY,
        f"pitch_r = r_outer(z_row={z_row.value:.2f})={r_outer_at_zrow:.2f} - Dw/2 - holgura, tangente real en z_row",
    )
    r_groove_local = Value(
        r_groove,
        DataSource.ESTIMATED_GEOMETRY,
        "r_groove_local = pitch_r - Dw/2 - holgura, tangente al rodillo en z_row",
    )
    return roller_pitch_radius, r_groove_local


def estimate_r_rib(spec: BearingSpec, dm: Value, Dw: Value) -> Value:
    if spec.d2 is not None:
        return Value(spec.d2.value / 2, DataSource.EXACT_DATASHEET, "r_rib = d2/2 (ficha)")
    r_rib = dm.value / 2 + Dw.value * 0.1
    return Value(
        r_rib,
        DataSource.ESTIMATED_GEOMETRY_LOW_FIDELITY,
        "r_rib = dm/2 + Dw*0.1 (fallback, sin d2 en ficha)",
    )


def estimate_geometry(spec: BearingSpec) -> GeometryEstimate:
    dm = pitch_diameter(spec.d, spec.D)
    gap = radial_gap(spec.d2, spec.D1)
    Dw = estimate_Dw(spec, gap)
    R_outer = estimate_R_outer(dm, spec.D1)
    z_row = estimate_row_center_z(spec.B)
    roller_pitch_radius, r_groove_local = estimate_contact_geometry(R_outer, z_row, Dw)
    r_rib = estimate_r_rib(spec, dm, Dw)

    fill_factor = estimate_fill_factor(spec.partnumber.suffixes)
    pitch_diameter_at_row = Value(roller_pitch_radius.value * 2, roller_pitch_radius.source)
    Z_per_row = estimate_Z_per_row(pitch_diameter_at_row, Dw, fill_factor)
    Lw = estimate_Lw(Dw, spec.B, z_row, roller_pitch_radius, sealed=(spec.sealing != "none"))
    crown_radius = estimate_crown_radius(R_outer)

    notes = []
    if Dw.source == DataSource.ESTIMATED_GEOMETRY_LOW_FIDELITY:
        notes.append("Dw estimado con fallback de baja fidelidad: ficha sin d2/D1.")
    if R_outer.source == DataSource.ESTIMATED_GEOMETRY_LOW_FIDELITY:
        notes.append("R_outer estimado con fallback de baja fidelidad: ficha sin D1.")
    if spec.d2 is not None and r_groove_local.value > spec.d2.value / 2:
        notes.append(
            "r_groove_local calculado por encima del reborde (d2/2) de la ficha: "
            "revisar Dw/holguras, la geometría de contacto no es físicamente consistente."
        )

    return GeometryEstimate(
        dm=dm,
        Dw=Dw,
        Z_per_row=Z_per_row,
        Lw=Lw,
        R_outer=R_outer,
        crown_radius=crown_radius,
        hueco_radial=gap,
        z_row=z_row,
        roller_pitch_radius=roller_pitch_radius,
        r_groove_local=r_groove_local,
        r_rib=r_rib,
        fidelity_notes=notes,
    )
