from __future__ import annotations

import base64
import json
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.core.cif_calc import calculate_cif_theoretical_peaks
from app.core.plugins import discover_plugins, run_plugin, run_plugin_synthetic
from app.core.williamson_hall import extract_instrumental_broadening_from_standard
from app.schemas.models import ModuleProcessResponse

stage4_router = APIRouter(prefix="/api", tags=["Stage 4: W-H Calibration, User CIF & Open Plugins"])


@stage4_router.post("/xrd/calibrate-instrument")
async def api_calibrate_instrument(
    file: UploadFile = File(...),
    prominence_pct: float = Form(default=8.0),
) -> dict[str, Any]:
    """Extract real instrumental FWHM β_inst from a user-uploaded Si / LaB6 standard XRD file."""
    fn = file.filename or "standard.csv"
    content = await file.read()
    try:
        return extract_instrumental_broadening_from_standard(fn, content, prominence_pct=prominence_pct)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@stage4_router.post("/xrd/cif-peaks")
async def api_cif_theoretical_peaks(
    file: UploadFile = File(...),
    wavelength_angstrom: float = Form(default=1.5406),
    two_theta_min: float = Form(default=10.0),
    two_theta_max: float = Form(default=80.0),
    max_peaks: int = Form(default=40),
) -> dict[str, Any]:
    """Parse a user-uploaded CIF file and compute exact theoretical Bragg peak positions & intensities."""
    fn = file.filename or "structure.cif"
    raw = await file.read()
    try:
        text = raw.decode("utf-8", errors="replace")
        return calculate_cif_theoretical_peaks(
            text,
            filename=fn,
            wavelength_angstrom=wavelength_angstrom,
            two_theta_min=two_theta_min,
            two_theta_max=two_theta_max,
            max_peaks=max_peaks,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@stage4_router.get("/plugins")
def api_list_plugins() -> list[dict[str, Any]]:
    """List locally discovered Python analysis plugins from `plugins/*.py`."""
    return discover_plugins()


@stage4_router.get("/plugins/{plugin_id}/synthetic")
def api_plugin_synthetic(plugin_id: str) -> dict[str, Any]:
    try:
        raw = run_plugin_synthetic(plugin_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    encoded_files = []
    for f in raw.get("files", []):
        fn = f["filename"]
        b64 = base64.b64encode(f["content"]).decode("ascii")
        encoded_files.append({"filename": fn, "content_base64": b64, "mime_type": "text/csv"})
    return {
        "plugin_id": plugin_id,
        "files": encoded_files,
        "ground_truth": raw.get("ground_truth"),
        "default_params": raw.get("default_params", {}),
    }


@stage4_router.post("/plugins/{plugin_id}/process", response_model=ModuleProcessResponse)
async def api_run_plugin(
    plugin_id: str,
    files: list[UploadFile] = File(...),
    params_json: str = Form(default="{}"),
) -> ModuleProcessResponse:
    try:
        params: dict[str, Any] = json.loads(params_json) if params_json else {}
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON parameters: {exc}") from exc
    file_pairs = [(uf.filename or "data.csv", await uf.read()) for uf in files]
    try:
        return run_plugin(plugin_id, file_pairs, params)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
