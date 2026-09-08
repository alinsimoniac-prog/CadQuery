"""
Modelos Pydantic que espejan la forma de una entrada de bearing_specs.json
(characteristics + partnumber_info), para validar el body del endpoint de generación.
"""

from typing import Optional

from pydantic import BaseModel


class SuffixIn(BaseModel):
    """meaning es opcional: solo se usa como fallback si el code todavía no está
    catalogado en skf_suffix_dictionary.json. Si el code ya está catalogado, la
    meaning y los flags de afectación se resuelven ahí, no aquí."""

    code: str
    meaning: Optional[str] = None


class SuffixSyncIn(BaseModel):
    """family es obligatoria: un mismo code puede significar cosas distintas
    segun la familia de rodamiento (ver bearing_gen.data.suffix_dictionary),
    así que el diccionario se indexa por (code, family), nunca por code solo.

    code y family son Optional aquí (no str a secas) a propósito: una entrada
    sin alguno de los dos no debe tumbar la validación de todo el array de golpe
    (eso pasaría si fueran obligatorios a nivel de Pydantic). En vez de eso, el
    endpoint las deja pasar, las detecta como incorrectas y las reporta una a una
    en IncorrectSuffixes, sin tocar el diccionario ni descartar el resto del lote."""

    code: Optional[str] = None
    family: Optional[str] = None
    meaning: Optional[str] = None


class SuffixSyncReport(BaseModel):
    added: list[str]
    already_known: list[str]
    flagged_for_review: list[str]


class SuffixSyncOut(BaseModel):
    """Respuesta de /suffixes/sync. HttpResponse es solo el código HTTP (siempre 200
    aquí: un lote con entradas incorrectas no hace fallar la respuesta, se reportan
    en IncorrectSuffixes). SyncReport es el resultado del upsert contra el diccionario.
    IncorrectSuffixes NO incluye los code+family marcados needs_review (eso son datos
    válidos con una meaning dudosa, siguen en SyncReport.flagged_for_review) -- solo
    las entradas que no cumplen las condiciones base del endpoint: sin code, o sin
    family."""

    HttpResponse: int
    SyncReport: SuffixSyncReport
    IncorrectSuffixes: list[SuffixSyncIn]


class PartnumberInfoIn(BaseModel):
    manufacturer: str
    family: str
    suffixes: list[SuffixIn] = []


class CharacteristicsIn(BaseModel):
    """rows, sealing y bore_type son Optional sin default "razonable": son justo los
    campos que deciden qué rama de generación aplica (ver
    bearing_gen.cad.spherical_roller.check_supported), así que si el cliente no los manda
    no se debe asumir en su lugar un valor cualquiera -- eso escondería un dato real que
    falta detrás de uno inventado que "funciona por casualidad". Quedan como None y el
    check los trata igual que cualquier otro valor no soportado, sin caso especial.
    cage_type no entra en esa lista porque no afecta a la forma generada, solo al color."""

    d: float
    D: float
    B: float
    d2: Optional[float] = None
    D1: Optional[float] = None
    b: Optional[float] = None
    K: Optional[float] = None
    r1_2: Optional[float] = None
    rows: Optional[int] = None
    cage_type: str = "steel"
    sealing: Optional[str] = None
    bore_type: Optional[str] = None


class BearingRecordIn(BaseModel):
    characteristics: CharacteristicsIn
    partnumber_info: PartnumberInfoIn
