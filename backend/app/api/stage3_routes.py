from __future__ import annotations

import base64
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core.composer import compose_multi_panel_figure
from app.core.methods_writer import generate_combined_methods
from app.schemas.models import JournalStyle, ModuleProcessResponse

stage3_router = APIRouter(prefix="/api", tags=["Stage 3: Multi-Panel Composer & Methods Writer"])


class MethodsGenerateRequest(BaseModel):
    results: list[ModuleProcessResponse] = Field(default_factory=list)
    sample_name: str = ""


class ComposePanelSpec(BaseModel):
    result: ModuleProcessResponse
    label: str | None = None
    view: Literal["auto", "curve", "image"] = "auto"


class ComposeFigureRequest(BaseModel):
    panels: list[ComposePanelSpec] = Field(default_factory=list)
    layout: Literal["auto", "1x2", "1x3", "2x1", "2x2", "2x3"] = "auto"
    journal_style: JournalStyle = "nature"
    fmt: Literal["png", "svg", "pdf"] = "png"
    dpi: int = 300
    sample_name: str = ""
    preview_json: bool = False


@stage3_router.post("/methods/generate")
def api_generate_methods(req: MethodsGenerateRequest) -> dict[str, Any]:
    if not req.results:
        raise HTTPException(status_code=400, detail="请至少提供 1 条处理结果以生成方法段。")
    return generate_combined_methods(req.results, sample_name=req.sample_name)


@stage3_router.post("/compose/figure")
def api_compose_figure(req: ComposeFigureRequest) -> Any:
    if not req.panels:
        raise HTTPException(status_code=400, detail="请至少添加 1 个子图面板。")
    try:
        panel_dicts = [
            {"result": p.result, "label": p.label, "view": p.view}
            for p in req.panels
        ]
        raw = compose_multi_panel_figure(
            panel_dicts,
            layout=req.layout,
            journal_style=req.journal_style,
            fmt="png" if req.preview_json else req.fmt,
            dpi=160 if req.preview_json else req.dpi,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"拼图渲染失败: {exc}") from exc

    if req.preview_json:
        methods = generate_combined_methods([p.result for p in req.panels], sample_name=req.sample_name)
        return {
            "preview_base64": base64.b64encode(raw).decode("ascii"),
            "methods": methods,
        }

    media_map = {"png": "image/png", "svg": "image/svg+xml", "pdf": "application/pdf"}
    return Response(
        content=raw,
        media_type=media_map[req.fmt],
        headers={"Content-Disposition": f'attachment; filename="chemmat_figure_{req.journal_style}.{req.fmt}"'},
    )
