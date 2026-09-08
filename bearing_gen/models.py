"""
Estructuras de datos compartidas entre parser, estimación geométrica y generador CAD.

Toda cifra que no viene directamente de la ficha técnica o de una regla determinista
de nomenclatura (ISO 15 / DIN 616) se envuelve en `Value` con su `DataSource`, para que
nunca se pierda la distinción entre dato exacto y dato estimado a lo largo del pipeline.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class DataSource(Enum):
    EXACT_RULE = "exact_rule"
    EXACT_DATASHEET = "exact_datasheet"
    ESTIMATED_GEOMETRY = "estimated_geometry"
    ESTIMATED_GEOMETRY_LOW_FIDELITY = "estimated_geometry_low_fidelity"
    ESTIMATED_LLM = "estimated_llm"

    @property
    def is_exact(self):
        return self in (DataSource.EXACT_RULE, DataSource.EXACT_DATASHEET)


@dataclass
class Value:
    value: float
    source: DataSource
    note: str = ""

    def __repr__(self):
        tag = "exact" if self.source.is_exact else "estimado"
        suffix = f" ({self.note})" if self.note else ""
        return f"{self.value:.3f}[{tag}:{self.source.value}]{suffix}"


@dataclass
class SuffixMeaning:
    code: str
    meaning: str
    affects_external_dimensions: bool
    affects_geometry_estimation: bool
    source: DataSource = DataSource.EXACT_RULE


@dataclass
class ParsedPartNumber:
    raw: str
    manufacturer: str
    family: Optional[str]
    series_code: str
    bore_code: str
    bore_mm: Value
    suffixes: list[SuffixMeaning] = field(default_factory=list)
    recognized: bool = True
    unresolved_suffixes: list[str] = field(default_factory=list)


@dataclass
class BearingSpec:
    """Combina lo derivado del partnumber con las cotas reales de la ficha técnica."""

    partnumber: ParsedPartNumber
    d: Value
    D: Value
    B: Value
    d2: Optional[Value] = None
    D1: Optional[Value] = None
    b: Optional[Value] = None
    K: Optional[Value] = None
    r1_2: Optional[Value] = None
    rows: Optional[int] = 2
    cage_type: str = "steel"
    sealing: Optional[str] = "none"
    bore_type: Optional[str] = "cylindrical"

    @property
    def has_gap_data(self) -> bool:
        return self.d2 is not None and self.D1 is not None


@dataclass
class GeometryEstimate:
    dm: Value
    Dw: Value
    Z_per_row: Value
    Lw: Value
    R_outer: Value
    crown_radius: Value
    z_row: Optional[Value] = None
    roller_pitch_radius: Optional[Value] = None
    r_groove_local: Optional[Value] = None
    r_rib: Optional[Value] = None
    hueco_radial: Optional[Value] = None
    fidelity_notes: list[str] = field(default_factory=list)

    @property
    def Z_total(self) -> int:
        return int(self.Z_per_row.value) * 2
