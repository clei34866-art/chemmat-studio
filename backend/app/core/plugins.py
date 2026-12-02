from __future__ import annotations

import importlib.util
import os
from pathlib import Path
from typing import Any

from app.schemas.models import ModuleProcessResponse


def get_plugins_dir() -> Path:
    env_dir = os.getenv("CHEMMAT_PLUGINS_DIR", "").strip()
    if env_dir:
        return Path(env_dir).resolve()
    return Path(__file__).resolve().parents[3] / "plugins"


def discover_plugins() -> list[dict[str, Any]]:
    """Discover local Python analysis plugins in `plugins/*.py` declaring PLUGIN_META and process()."""
    pdir = get_plugins_dir()
    if not pdir.exists():
        return []

    found: list[dict[str, Any]] = []
    for py_file in sorted(pdir.glob("*.py")):
        if py_file.name.startswith("_"):
            continue
        try:
            mod = _load_plugin_module(py_file)
            meta = getattr(mod, "PLUGIN_META", None)
            fn = getattr(mod, "process", None)
            if isinstance(meta, dict) and callable(fn) and meta.get("id"):
                found.append({
                    "id": str(meta["id"]),
                    "name": str(meta.get("name", meta["id"])),
                    "version": str(meta.get("version", "0.1.0")),
                    "author": str(meta.get("author", "Local Plugin")),
                    "description": str(meta.get("description", "")),
                    "parameters": list(meta.get("parameters", [])),
                    "has_synthetic": callable(getattr(mod, "generate_synthetic", None)),
                    "source_file": py_file.name,
                })
        except Exception:
            continue
    return found


def _load_plugin_module(py_file: Path):
    spec = importlib.util.spec_from_file_location(f"chemmat_plugin_{py_file.stem}", str(py_file))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load plugin {py_file}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _find_plugin_module(plugin_id: str):
    pdir = get_plugins_dir()
    if not pdir.exists():
        raise FileNotFoundError(f"Plugins directory not found: {pdir}")
    for py_file in sorted(pdir.glob("*.py")):
        if py_file.name.startswith("_"):
            continue
        try:
            mod = _load_plugin_module(py_file)
            meta = getattr(mod, "PLUGIN_META", None)
            if isinstance(meta, dict) and str(meta.get("id")) == plugin_id:
                return mod
        except Exception:
            continue
    raise KeyError(f"Plugin '{plugin_id}' not found in {pdir}")


def run_plugin(
    plugin_id: str,
    files: list[tuple[str, bytes]],
    params: dict[str, Any],
) -> ModuleProcessResponse:
    mod = _find_plugin_module(plugin_id)
    fn = getattr(mod, "process", None)
    if not callable(fn):
        raise ValueError(f"Plugin '{plugin_id}' does not expose callable process(files, params).")
    res = fn(files, params)
    if isinstance(res, ModuleProcessResponse):
        return res
    return ModuleProcessResponse.model_validate(res)


def run_plugin_synthetic(plugin_id: str) -> dict[str, Any]:
    mod = _find_plugin_module(plugin_id)
    gen = getattr(mod, "generate_synthetic", None)
    if not callable(gen):
        raise ValueError(f"Plugin '{plugin_id}' does not provide generate_synthetic().")
    return gen()
