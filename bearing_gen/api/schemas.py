"""
Modelos Pydantic que espejan la forma de una entrada de bearing_specs.json
(characteristics + partnumber_info), para validar el body del endpoint de generación.
"""

from typing import Optional

from pydantic import BaseModel


class SuffixIn(BaseModel):
    code: str
    meaning: Optional[str] = None
    affects_external_dimensions: Optional[bool] = None
    affects_geometry_estimation: Optional[bool] = None


class PartnumberInfoIn(BaseModel):
    manufacturer: str
    family: str
    suffixes: list[SuffixIn] = []


class CharacteristicsIn(BaseModel):
    d: float
    D: float
    B: float
    d2: Optional[float] = None
    D1: Optional[float] = None
    b: Optional[float] = None
    K: Optional[float] = None
    r1_2: Optional[float] = None
    rows: int = 2
    cage_type: str = "steel"
    sealing: str = "none"
    bore_type: str = "cylindrical"


class BearingRecordIn(BaseModel):
    characteristics: CharacteristicsIn
    partnumber_info: PartnumberInfoIn
