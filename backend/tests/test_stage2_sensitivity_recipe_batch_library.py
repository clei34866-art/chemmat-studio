from __future__ import annotations

import io
import json
import math
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
import numpy as np

from app.core.exporter import render_publication_figure
from app.main import app
from app.modules.electrochem import process_electrochem
from app.modules.spectroscopy import process_spectroscopy
from app.modules.xps import process_xps
from app.modules.xrd import process_xrd
from app.modules.xy import process_xy

BENCHMARK_DIR = Path(__file__).parent / "journal_benchmark"


def _make_synthetic_uvvis_csv(eg_true: float, seed: int = 1) -> bytes:
    rng = np.random.default_rng(seed)
    wl = np.linspace(260.0, 620.0, 361)
    hv = 1239.84198 / wl
    alpha = np.where(hv > eg_true, 10.0 * np.sqrt(np.maximum(hv - eg_true, 0.0)) / hv, 0.0)
    alpha += 0.04 * np.exp(np.clip((hv - eg_true) / 0.07, -20.0, 0.0)) + 0.01
    abs_val = np.clip(alpha / 2.302585 + rng.normal(0.0, 0.004, size=len(wl)), 0.001, 1.85)
    lines = ["Wavelength (nm),Absorbance (a.u.)"] + [f"{w:.2f},{a:.5f}" for w, a in zip(wl, abs_val)]
    return "\n".join(lines).encode("utf-8")


def test_stage2_selection_sensitivity_synthetic_and_natcomm():
    # 1. Real Nature Communications UV-Vis TiO2
    uv_raw = (BENCHMARK_DIR / "01_natcomm2024_tio2_101_uvvis.csv").read_bytes()
    r_uv = process_spectroscopy(
        [("01_natcomm2024_tio2_101_uvvis.csv", uv_raw)],
        sub_type="uvvis",
        enable_tauc=True,
        tauc_gamma=2.0,
        enable_sensitivity=True,
    )
    assert r_uv.sensitivity is not None
    assert r_uv.sensitivity.n_trials >= 5
    assert "（拟合）" in r_uv.sensitivity.report_text and "（选区）" in r_uv.sensitivity.report_text
    assert r_uv.sensitivity.selection_se > 0.0
    assert abs(r_uv.sensitivity.combined_se - math.hypot(r_uv.sensitivity.fit_se, r_uv.sensitivity.selection_se)) < 1e-3

    # Verify enable_sensitivity=False cleanly disables it
    r_uv_off = process_spectroscopy(
        [("01_natcomm2024_tio2_101_uvvis.csv", uv_raw)],
        sub_type="uvvis",
        enable_tauc=True,
        tauc_gamma=2.0,
        enable_sensitivity=False,
    )
    assert r_uv_off.sensitivity is None

    # 2. Real Nature Communications XY Tafel, XPS C1s, EIS HER, XRD Perovskite
    r_xy = process_xy([("05.csv", (BENCHMARK_DIR / "05_natcomm2024_her_tafel_xy.csv").read_bytes())], enable_linear_fit=True)
    assert r_xy.sensitivity is not None and r_xy.sensitivity.selection_se > 0.0

    r_xps = process_xps([("08.csv", (BENCHMARK_DIR / "08_natcomm2024_pedot_xps_c1s.csv").read_bytes())])
    assert r_xps.sensitivity is not None and r_xps.sensitivity.n_trials >= 4

    r_eis = process_electrochem(
        [("06.csv", (BENCHMARK_DIR / "06_natcomm2024_her_eis.csv").read_bytes())],
        sub_type="eis",
        circuit_model="R(QR)(QR)",
    )
    assert r_eis.sensitivity is not None and r_eis.sensitivity.n_trials >= 5

    # 3. Synthetic XRD with curved background should report non-zero baseline selection SE
    rng = np.random.default_rng(77)
    x = np.linspace(15.0, 55.0, 801)
    bg = 180.0 + 260.0 * np.exp(-((x - 28.0) / 10.0) ** 2) + 1.8 * x
    peak = 1200.0 * np.exp(-0.5 * ((x - 32.0) / 0.25) ** 2)
    y = bg + peak + rng.normal(0.0, 8.0, size=len(x))
    xrd_bytes = ("2Theta (deg),Intensity\n" + "\n".join(f"{xi:.3f},{yi:.2f}" for xi, yi in zip(x, y))).encode()
    r_xrd = process_xrd([("curved_bg.csv", xrd_bytes)])
    assert r_xrd.sensitivity is not None
    assert r_xrd.sensitivity.n_trials >= 5
    assert r_xrd.sensitivity.selection_se > 0.0


def test_stage2_recipe_validate_and_exact_replay():
    client = TestClient(app)
    xrd_raw = (BENCHMARK_DIR / "03_natcomm2025_perovskite_xrd.csv").read_bytes()

    recipe_payload = {
        "schema_version": "chemmat-recipe/1.0",
        "name": "Perovskite XRD Standard",
        "module": "xrd",
        "sub_type": "overlay",
        "journal_style": "nature",
        "params": {
            "baseline_method": "asls",
            "baseline_lam": 1e6,
            "baseline_p": 0.002,
            "prominence_pct": 3.0,
            "extra_peak_positions": [14.15, 28.55],
            "unknown_bogus_key": 12345,
        },
    }
    v_res = client.post("/api/recipe/validate", json=recipe_payload)
    assert v_res.status_code == 200
    v_data = v_res.json()
    assert v_data["valid"] is True
    assert "unknown_bogus_key" in v_data["ignored_keys"]
    clean_params = v_data["recipe"]["params"]

    r1 = client.post(
        "/api/process/xrd",
        files=[("files", ("03_natcomm2025_perovskite_xrd.csv", xrd_raw, "text/csv"))],
        data={"params_json": json.dumps(clean_params)},
    )
    r2 = client.post(
        "/api/process/xrd",
        files=[("files", ("03_natcomm2025_perovskite_xrd.csv", xrd_raw, "text/csv"))],
        data={"params_json": json.dumps(clean_params)},
    )
    assert r1.status_code == 200 and r2.status_code == 200
    d1, d2 = r1.json(), r2.json()
    assert d1["fit_report"]["r_squared"] == d2["fit_report"]["r_squared"]
    assert d1["table_rows"] == d2["table_rows"]
    assert d1["sensitivity"]["report_text"] == d2["sensitivity"]["report_text"]


def test_stage2_batch_trend_synthetic_eg_vs_doping_and_white_export():
    client = TestClient(app)
    doping_levels = [0.0, 1.0, 2.0, 3.0]
    eg_trues = [3.30 - 0.08 * d for d in doping_levels]

    upload_files = []
    meta = []
    for i, (d_pct, eg_t) in enumerate(zip(doping_levels, eg_trues)):
        csv_b = _make_synthetic_uvvis_csv(eg_t, seed=10 + i)
        fn = f"ZnO_doping_{int(d_pct)}pct.csv"
        upload_files.append(("files", (fn, csv_b, "text/csv")))
        meta.append({"sample_label": f"ZnO-{int(d_pct)}%", "x_value": d_pct})

    res = client.post(
        "/api/batch/process",
        files=upload_files,
        data={
            "module": "spectroscopy",
            "params_json": json.dumps({"sub_type": "uvvis", "enable_tauc": True, "tauc_gamma": 0.5, "kubelka_munk": False}),
            "meta_json": json.dumps(meta),
            "x_axis_label": "Doping Concentration / (at.%)",
            "metric_key": "band_gap_ev",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert len(body["points"]) == 4
    assert all(p["status"] == "ok" for p in body["points"])
    assert all(p["combined_se"] >= p["fit_se"] for p in body["points"])

    fig = body["trend_figure"]
    assert fig["fit_report"] is not None
    slope = fig["fit_report"]["summary_metrics"]["trend_slope"]
    assert abs(slope - (-0.08)) < 0.015, f"Expected trend slope ~ -0.08, got {slope}"
    assert fig["series"][0]["y_err"] is not None and len(fig["series"][0]["y_err"]) == 4

    # Verify white-background publication PNG export with dual error bars
    from app.schemas.models import ModuleProcessResponse
    resp_obj = ModuleProcessResponse.model_validate(fig)
    png_bytes = render_publication_figure(resp_obj, journal_style="nature", fmt="png", dpi=150)
    with Image.open(io.BytesIO(png_bytes)) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        assert rgb.getpixel((2, 2)) == (255, 255, 255)
        assert rgb.getpixel((w - 3, h - 3)) == (255, 255, 255)


def test_stage2_local_sample_library_full_lifecycle(tmp_path, monkeypatch):
    db_file = tmp_path / "test_library.db"
    monkeypatch.setenv("CHEMMAT_LIBRARY_DB", str(db_file))
    client = TestClient(app)

    # Create 3 samples
    s_ids = []
    file_entries = []
    for idx, (code, dop, eg_t) in enumerate([("ZnO-00", 0.0, 3.30), ("ZnO-02", 2.0, 3.14), ("ZnO-04", 4.0, 2.98)]):
        c_res = client.post(
            "/api/library/samples",
            json={
                "code": code,
                "name": f"Doped ZnO {dop}%",
                "formula": "ZnO",
                "doping_value": dop,
                "doping_unit": "at.%",
                "calcination_temp_c": 500.0,
                "tags": ["ZnO", "UV-Vis"],
            },
        )
        assert c_res.status_code == 200, c_res.text
        sid = c_res.json()["id"]
        s_ids.append(sid)

        # Attach UV-Vis file
        csv_b = _make_synthetic_uvvis_csv(eg_t, seed=50 + idx)
        f_res = client.post(
            f"/api/library/samples/{sid}/files",
            files={"file": (f"{code}_uvvis.csv", csv_b, "text/csv")},
        )
        assert f_res.status_code == 200, f_res.text
        fid = f_res.json()["id"]
        assert f_res.json()["module"] == "spectroscopy"
        assert len(f_res.json()["sha256"]) == 64
        file_entries.append({"file_id": fid, "sample_label": code, "x_value": dop})

    # Duplicate code returns 409
    dup = client.post("/api/library/samples", json={"code": "ZnO-00"})
    assert dup.status_code == 409

    # Save an analysis run with recipe JSON
    run_res = client.post(
        "/api/library/runs",
        json={
            "sample_id": s_ids[0],
            "file_id": file_entries[0]["file_id"],
            "module": "spectroscopy",
            "sub_type": "uvvis",
            "recipe": {"schema_version": "chemmat-recipe/1.0", "module": "spectroscopy", "params": {"tauc_gamma": 0.5}},
            "primary_metric_name": "band_gap_ev",
            "primary_metric_value": 3.30,
            "fit_se": 0.005,
            "selection_se": 0.012,
            "r_squared": 0.999,
            "sensitivity_report": "3.300 ± 0.005（拟合）± 0.012（选区）eV",
            "warning_count": 0,
        },
    )
    assert run_res.status_code == 200

    # List & search
    l_res = client.get("/api/library/samples", params={"q": "ZnO-02"})
    assert l_res.status_code == 200 and len(l_res.json()) == 1

    # Update sample metadata
    u_res = client.patch(f"/api/library/samples/{s_ids[0]}", json={"synthesis_notes": "Sol-gel 500C 2h"})
    assert u_res.status_code == 200 and u_res.json()["synthesis_notes"] == "Sol-gel 500C 2h"

    # Download attached file round-trip
    dl_res = client.get(f"/api/library/files/{file_entries[0]['file_id']}/download")
    assert dl_res.status_code == 200 and b"Wavelength (nm)" in dl_res.content

    # Run batch trend directly from Sample Library files!
    bt_res = client.post(
        "/api/library/batch-trend",
        json={
            "module": "spectroscopy",
            "file_entries": file_entries,
            "params": {"sub_type": "uvvis", "enable_tauc": True, "tauc_gamma": 0.5},
            "x_axis_label": "Doping / (at.%)",
            "metric_key": "band_gap_ev",
        },
    )
    assert bt_res.status_code == 200, bt_res.text
    bt_slope = bt_res.json()["trend_figure"]["fit_report"]["summary_metrics"]["trend_slope"]
    assert abs(bt_slope - (-0.08)) < 0.015

    # Delete sample cascades files & cleans up local blob
    del_res = client.delete(f"/api/library/samples/{s_ids[0]}")
    assert del_res.status_code == 200
    assert client.get(f"/api/library/files/{file_entries[0]['file_id']}/download").status_code == 404
