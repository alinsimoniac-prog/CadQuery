"""
API para generar el CAD de un rodamiento a partir del partnumber y la ficha técnica
enviados en el propio request, sin depender de bearing_specs.json.

Arranque: uvicorn bearing_gen.api.main:app --reload
"""

import shutil
import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from bearing_gen.api.schemas import BearingRecordIn
from bearing_gen.export.glb import export_glb
from bearing_gen.pipeline import generate_assembly

app = FastAPI(title="bearing-gen API")


@app.post("/bearings/{partnumber}/cad")
def generate_cad(partnumber: str, record: BearingRecordIn) -> FileResponse:
    try:
        assembly, _spec, _geom = generate_assembly(partnumber, record.model_dump())
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    tmp_dir = Path(tempfile.mkdtemp(prefix="bearing_gen_"))
    safe_name = partnumber.replace("/", "-")
    output_path = tmp_dir / f"{safe_name}.glb"
    export_glb(assembly, str(output_path))

    return FileResponse(
        output_path,
        media_type="model/gltf-binary",
        filename=f"{safe_name}.glb",
        background=BackgroundTask(shutil.rmtree, tmp_dir, ignore_errors=True),
    )
