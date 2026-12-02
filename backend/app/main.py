from __future__ import annotations

import os
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.api.stage2_routes import stage2_router
from app.api.stage3_routes import stage3_router
from app.api.stage4_routes import stage4_router

DEFAULT_LOCAL_ORIGINS = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5173",
    "http://localhost:5173",
]


def _get_allowed_origins() -> list[str]:
    extra = os.getenv("CHEMMAT_CORS_ORIGINS", "")
    origins = list(DEFAULT_LOCAL_ORIGINS)
    for item in extra.split(","):
        o = item.strip()
        if o and o != "*" and o not in origins:
            origins.append(o)
    return origins


app = FastAPI(
    title="ChemMat Studio",
    description="One-stop Chemistry & Materials Science Experimental Data Processing Workbench",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
app.include_router(stage2_router)
app.include_router(stage3_router)
app.include_router(stage4_router)

def _resolve_frontend_dist() -> Path:
    env_dist = os.getenv("CHEMMAT_FRONTEND_DIST", "").strip()
    if env_dist:
        return Path(env_dist).resolve()
    return Path(__file__).resolve().parents[2] / "frontend" / "dist"


FRONTEND_DIST = _resolve_frontend_dist()
if (FRONTEND_DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")


@app.get("/{full_path:path}")
def serve_spa(full_path: str) -> FileResponse:
    if full_path.startswith("api"):
        raise HTTPException(status_code=404, detail="API endpoint not found")
    if FRONTEND_DIST.exists():
        target = FRONTEND_DIST / full_path
        if full_path and target.exists() and target.is_file():
            return FileResponse(str(target))
        index_file = FRONTEND_DIST / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
    raise HTTPException(status_code=404, detail="Frontend bundle not built yet (run npm run build in frontend/).")
