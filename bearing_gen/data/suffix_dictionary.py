"""
Diccionario compartido de sufijos SKF: qué significa cada code y si afecta a la
estimacion geometrica o a las cotas externas. Vive aqui (no en el scraper) porque
es bearing_gen quien decide que parte de esa semantica le importa a su propio
generador -- el origen del dato (cadScrapper) solo necesita saber si un (code,
family) ya esta catalogado o es nuevo, via el endpoint de sync.

La clave es (code, family), NO code a secas: un mismo code puede significar
cosas distintas segun la familia de rodamiento (ej. "E" es un diseño de jaula
concreto en spherical_roller_bearing, pero "Optimized Internal Design" en
spherical_roller_thrust_bearing -- ver skf_suffix_dictionary.json). En disco
esto se guarda como {code: {family: entry}}.

Cada entrada guarda una "meaning" canonica (la variante de texto mas frecuente
vista en el catalogo para ese code+family) mas el historial de variantes tal
cual llegaron, para trazabilidad. Los dos flags pueden ser null cuando el
code+family es nuevo o dudoso ("needs_review"): en ese caso `resolve` responde
con False (no afecta, opcion segura) pero avisa al caller via el ultimo valor
devuelto para que la duda no se pierda silenciosamente.
"""

import json
from pathlib import Path

_DICT_PATH = Path(__file__).parent / "skf_suffix_dictionary.json"

_SIMILARITY_STOPWORDS = {"of", "the", "on", "and", "with", "a", "in", "to", "both", "sides", "for"}
_REVIEW_SIMILARITY_THRESHOLD = 0.2


def load_dictionary() -> dict:
    if not _DICT_PATH.exists():
        return {}
    with open(_DICT_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_dictionary(dictionary: dict) -> None:
    with open(_DICT_PATH, "w", encoding="utf-8") as f:
        json.dump(dictionary, f, indent=2, ensure_ascii=False, sort_keys=True)


def resolve(code: str, family: str | None, meaning: str | None = None) -> tuple[str, bool, bool, bool]:
    """Devuelve (meaning, affects_external_dimensions, affects_geometry_estimation, unresolved).

    unresolved=True cuando el (code, family) no esta en el diccionario, o esta
    pero alguno de sus dos flags todavia es null (pendiente de revision). family
    puede ser None (ficha sin family) -- no revienta, simplemente nunca hay
    entrada que hacer match, igual que un family real que no está catalogado."""
    dictionary = load_dictionary()
    entry = dictionary.get(code.strip().upper(), {}).get((family or "").strip())

    if entry is None:
        return (meaning or ""), False, False, True

    affects_external_dimensions = entry.get("affects_external_dimensions")
    affects_geometry_estimation = entry.get("affects_geometry_estimation")
    unresolved = (
        affects_external_dimensions is None
        or affects_geometry_estimation is None
        or entry.get("needs_review", False)
    )
    resolved_meaning = entry.get("meaning") or meaning or ""

    return resolved_meaning, bool(affects_external_dimensions), bool(affects_geometry_estimation), unresolved


def _tokenize(text: str) -> set:
    words = "".join(c.lower() if c.isalnum() else " " for c in text).split()
    return {w for w in words if w not in _SIMILARITY_STOPWORDS}


def _similarity(text_a: str, text_b: str) -> float:
    tokens_a, tokens_b = _tokenize(text_a), _tokenize(text_b)
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


def upsert(entries: list[dict]) -> dict:
    """Sincroniza sufijos vistos durante el scraping/merge contra el diccionario.

    Cada entrada trae code + family (ambos obligatorios) + meaning (opcional).
    Un (code, family) nuevo se anade con los 2 flags a null, pendiente de que
    alguien los rellene. Uno ya conocido NUNCA se toca en sus flags -- solo se
    registra la variante de texto vista (para trazabilidad) y, si esa variante
    se parece poco a la meaning canonica ya guardada para esa misma family, se
    marca needs_review=true para que alguien confirme si de verdad es el mismo
    code o un cruce de datos del scraper (ya paso con "CC" en
    spherical_roller_bearing -> ver skf_suffix_dictionary.json).

    Una entrada sin code o sin family no cumple las condiciones base para
    sincronizarse: se devuelve tal cual en "incorrect", sin tocar el diccionario
    y sin frenar al resto del lote. Es distinto de needs_review: needs_review es
    un code+family bien formado pero con una meaning que no cuadra con la ya
    guardada, no un dato incompleto."""
    dictionary = load_dictionary()
    added, already_known, flagged, incorrect = [], [], [], []

    for raw in entries:
        raw_code = (raw.get("code") or "").strip()
        raw_family = (raw.get("family") or "").strip()
        if not raw_code or not raw_family:
            incorrect.append(raw)
            continue

        code = raw_code.upper()
        family = raw_family
        meaning = (raw.get("meaning") or "").strip()
        by_family = dictionary.setdefault(code, {})
        entry = by_family.get(family)

        label = f"{code}/{family}"

        if entry is None:
            by_family[family] = {
                "meaning": meaning,
                "affects_external_dimensions": None,
                "affects_geometry_estimation": None,
                "needs_review": False,
                "meaning_variants": [{"meaning": meaning, "occurrences": 1}] if meaning else [],
            }
            added.append(label)
            continue

        already_known.append(label)
        if not meaning:
            continue

        variants = entry.setdefault("meaning_variants", [])
        variant = next((v for v in variants if v["meaning"] == meaning), None)
        if variant is not None:
            variant["occurrences"] += 1
        else:
            variants.append({"meaning": meaning, "occurrences": 1})

        canonical = entry.get("meaning") or ""
        if canonical and _similarity(canonical, meaning) < _REVIEW_SIMILARITY_THRESHOLD:
            entry["needs_review"] = True
            flagged.append(label)

    save_dictionary(dictionary)
    return {"added": added, "already_known": already_known, "flagged_for_review": flagged, "incorrect": incorrect}
