from __future__ import annotations

import json
import sqlite3
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core.detector import detect_file_type
from app.core.library import (
    attach_sample_file,
    create_analysis_run,
    create_sample,
    delete_analysis_run,
    delete_sample,
    delete_sample_file,
    get_sample,
    list_samples,
    read_sample_file,
    update_sample,
)
from app.modules.batch import MODULE_ALLOWED_PARAMS, process_batch_trend
from app.schemas.models import (
    AnalysisRunCreate,
    AnalysisRunRecord,
    BatchTrendResponse,
    ModuleName,
    RecipeDocument,
    SampleCreate,
    SampleDetail,
    SampleFileRecord,
    SampleUpdate,
)

stage2_router = APIRouter(prefix="/api", tags=["Stage 2: Sensitivity, Recipe, Batch & Sample Library"])


@stage2_router.post("/recipe/validate")
def validate_recipe(recipe: RecipeDocument) -> dict[str, Any]:
    """Validate and sanitize a ChemMat Studio Recipe JSON for one-click reproducible replay."""
    allowed = MODULE_ALLOWED_PARAMS.get(recipe.module, set())
    sanitized = {k: v for k, v in recipe.params.items() if k in allowed}
    ignored = sorted(set(recipe.params.keys()) - set(sanitized.keys()))
    return {
        "valid": True,
        "recipe": recipe.model_copy(update={"params": sanitized}).model_dump(),
        "ignored_keys": ignored,
    }


@stage2_router.post("/batch/process", response_model=BatchTrendResponse)
async def batch_process_endpoint(
    module: ModuleName = Form(...),
    files: list[UploadFile] = File(...),
    params_json: str = Form(default="{}"),
    meta_json: str = Form(default="[]"),
    x_axis_label: str = Form(default="Sample Variable"),
    metric_key: str = Form(default="auto"),
) -> BatchTrendResponse:
    """Process multiple files using one shared parameter/recipe set and return dual-error-bar trend figure."""
    try:
        params: dict[str, Any] = json.loads(params_json) if params_json else {}
        meta_list: list[dict[str, Any]] = json.loads(meta_json) if meta_json else []
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON input: {exc}") from exc

    # Support dropping a full RecipeDocument JSON directly into params_json
    if "schema_version" in params and isinstance(params.get("params"), dict):
        params = dict(params["params"])

    items: list[tuple[str, bytes, str, float]] = []
    for idx, uf in enumerate(files):
        fn = uf.filename or f"sample_{idx + 1}.csv"
        content = await uf.read()
        meta = meta_list[idx] if idx < len(meta_list) else {}
        label = str(meta.get("sample_label") or fn)
        try:
            x_val = float(meta.get("x_value", idx + 1))
        except (TypeError, ValueError):
            x_val = float(idx + 1)
        items.append((fn, content, label, x_val))

    try:
        return process_batch_trend(
            items,
            module=module,
            params=params,
            x_axis_label=x_axis_label,
            metric_key=metric_key,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- Local-First Sample Library API (SQLite in backend/data/, gitignored) ---


@stage2_router.get("/library/samples", response_model=list[SampleDetail])
def api_list_samples(
    q: str | None = Query(default=None),
    tag: str | None = Query(default=None),
) -> list[SampleDetail]:
    return list_samples(query=q, tag=tag)


@stage2_router.post("/library/samples", response_model=SampleDetail)
def api_create_sample(payload: SampleCreate) -> SampleDetail:
    try:
        return create_sample(payload)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail=f"样品编号 '{payload.code}' 已存在，请使用唯一编号。") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@stage2_router.get("/library/samples/{sample_id}", response_model=SampleDetail)
def api_get_sample(sample_id: int) -> SampleDetail:
    sample = get_sample(sample_id)
    if sample is None:
        raise HTTPException(status_code=404, detail="Sample not found.")
    return sample


@stage2_router.patch("/library/samples/{sample_id}", response_model=SampleDetail)
def api_update_sample(sample_id: int, payload: SampleUpdate) -> SampleDetail:
    try:
        updated = update_sample(sample_id, payload)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="样品编号重复。") from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="Sample not found.")
    return updated


@stage2_router.delete("/library/samples/{sample_id}")
def api_delete_sample(sample_id: int) -> dict[str, Any]:
    if not delete_sample(sample_id):
        raise HTTPException(status_code=404, detail="Sample not found.")
    return {"deleted": True, "sample_id": sample_id}


@stage2_router.post("/library/samples/{sample_id}/files", response_model=SampleFileRecord)
async def api_attach_file(
    sample_id: int,
    file: UploadFile = File(...),
    module: str | None = Form(default=None),
    sub_type: str | None = Form(default=None),
) -> SampleFileRecord:
    fn = file.filename or "data.csv"
    content = await file.read()
    mod = module
    st = sub_type
    if not mod:
        try:
            det = detect_file_type(fn, content)
            mod = det.module
            st = st or det.sub_type
        except Exception:
            mod = "xy"
    try:
        return attach_sample_file(sample_id, filename=fn, content=content, module=mod, sub_type=st)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@stage2_router.get("/library/files/{file_id}/download")
def api_download_file(file_id: int) -> Response:
    found = read_sample_file(file_id)
    if found is None:
        raise HTTPException(status_code=404, detail="File not found.")
    rec, content = found
    media = "image/png" if rec.filename.lower().endswith(".png") else "application/octet-stream"
    return Response(
        content=content,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="{rec.filename}"',
            "X-ChemMat-Module": rec.module,
            "X-ChemMat-SubType": rec.sub_type or "",
        },
    )


@stage2_router.delete("/library/files/{file_id}")
def api_delete_file(file_id: int) -> dict[str, Any]:
    if not delete_sample_file(file_id):
        raise HTTPException(status_code=404, detail="File not found.")
    return {"deleted": True, "file_id": file_id}


@stage2_router.post("/library/runs", response_model=AnalysisRunRecord)
def api_create_run(payload: AnalysisRunCreate) -> AnalysisRunRecord:
    try:
        return create_analysis_run(payload)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@stage2_router.delete("/library/runs/{run_id}")
def api_delete_run(run_id: int) -> dict[str, Any]:
    if not delete_analysis_run(run_id):
        raise HTTPException(status_code=404, detail="Analysis run not found.")
    return {"deleted": True, "run_id": run_id}


class LibraryBatchRequest(BaseModel):
    module: ModuleName
    file_entries: list[dict[str, Any]] = Field(default_factory=list)
    params: dict[str, Any] = Field(default_factory=dict)
    x_axis_label: str = "Sample Variable"
    metric_key: str = "auto"


@stage2_router.post("/library/batch-trend", response_model=BatchTrendResponse)
def api_library_batch_trend(req: LibraryBatchRequest) -> BatchTrendResponse:
    """Run batch trend directly on files already stored in the local Sample Library."""
    items: list[tuple[str, bytes, str, float]] = []
    for idx, entry in enumerate(req.file_entries):
        fid = int(entry["file_id"])
        found = read_sample_file(fid)
        if found is None:
            raise HTTPException(status_code=404, detail=f"Library file id={fid} not found.")
        rec, content = found
        label = str(entry.get("sample_label") or rec.filename)
        x_val = float(entry.get("x_value", idx + 1))
        items.append((rec.filename, content, label, x_val))
    try:
        return process_batch_trend(
            items,
            module=req.module,
            params=req.params,
            x_axis_label=req.x_axis_label,
            metric_key=req.metric_key,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
