"""
API para generar el CAD de un rodamiento a partir del partnumber y la ficha técnica
enviados en el propio request, sin depender de bearing_specs.json.

Arranque: uvicorn bearing_gen.api.main:app --reload
"""

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from bearing_gen.api.schemas import BearingRecordIn, SuffixSyncIn, SuffixSyncOut, SuffixSyncReport
from bearing_gen.cad.spherical_roller import check_supported
from bearing_gen.data.suffix_dictionary import upsert as upsert_suffixes
from bearing_gen.export.glb import export_glb
from bearing_gen.pipeline import build_spec_from_record, generate_assembly_from_spec

app = FastAPI(title="bearing-gen API")

OUTPUT_DIR = Path(__file__).resolve().parent.parent.parent / "output"


@app.post("/bearings/{partnumber}/cad")
def generate_cad(partnumber: str, record: BearingRecordIn):
    """Devuelve el .glb como cuerpo binario (con los 4 campos de la respuesta en
    cabeceras: X-Http-Response, X-Responde-Cad, X-Attributes-Error, X-Partial) cuando
    la generación es posible -- total o parcial (con heurística en algún campo, ver
    X-Partial). Cuando el producto no pasa check_supported() (family/rows/bore_type/
    sealing fuera de lo que este generador sabe construir hoy) no hay binario que
    devolver: el cuerpo entero pasa a ser el JSON con AttributesError relleno y
    RespondeCad a null. HttpResponse siempre es 200 en ambos casos -- un producto no
    soportado no es un error de request, es un resultado válido y esperado."""
    try:
        spec = build_spec_from_record(partnumber, record.model_dump())
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    attributes_error = check_supported(spec)
    if attributes_error:
        return JSONResponse(
            content={
                "HttpResponse": 200,
                "RespondeCad": None,
                "AttributesError": attributes_error,
                "Partial": [],
            }
        )

    try:
        assembly, geom = generate_assembly_from_spec(spec)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    OUTPUT_DIR.mkdir(exist_ok=True)
    safe_name = partnumber.replace("/", "-")
    filename = f"{safe_name}.glb"
    output_path = OUTPUT_DIR / filename
    export_glb(assembly, str(output_path))

    partial = [True, "; ".join(geom.fidelity_notes)] if geom.fidelity_notes else []

    headers = {
        "X-Http-Response": "200",
        "X-Responde-Cad": filename,
        "X-Attributes-Error": json.dumps([]),
        "X-Partial": json.dumps(partial),
    }
    if spec.partnumber.unresolved_suffixes:
        headers["X-Unresolved-Suffixes"] = ",".join(spec.partnumber.unresolved_suffixes)

    return FileResponse(
        output_path,
        media_type="model/gltf-binary",
        filename=filename,
        headers=headers,
    )


@app.post("/suffixes/sync", response_model=SuffixSyncOut)
def sync_suffixes(suffixes: list[SuffixSyncIn]) -> SuffixSyncOut:
    """Pensado para que el pipeline de scraping/merge registre aquí cada sufijo
    que se encuentre. Un code nuevo se añade con sus flags a null, pendiente de
    revisión manual; un code ya conocido no se toca (ver
    bearing_gen.data.suffix_dictionary.upsert). Las entradas sin code o sin
    family no se guardan y se reportan en IncorrectSuffixes en vez de tumbar
    la validación de todo el lote."""
    report = upsert_suffixes([s.model_dump() for s in suffixes])
    incorrect = report.pop("incorrect")
    return SuffixSyncOut(
        HttpResponse=200,
        SyncReport=SuffixSyncReport(**report),
        IncorrectSuffixes=incorrect,
    )
