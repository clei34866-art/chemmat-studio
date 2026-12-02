from __future__ import annotations

import base64
import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app.core.composer import compose_multi_panel_figure
from app.core.detector import detect_file_type
from app.core.exporter import render_publication_figure
from app.core.methods_writer import generate_combined_methods
from app.main import app
from app.modules.sem import process_sem
from app.modules.spectroscopy import process_spectroscopy
from app.modules.thermal import process_thermal
from app.modules.xrd import process_xrd
from app.synthetic.gen_sem import generate_sem_synthetic
from app.synthetic.gen_thermal import generate_thermal_synthetic

BENCHMARK_DIR = Path(__file__).parent / "journal_benchmark"


def _assert_white_png(png_bytes: bytes) -> None:
    with Image.open(io.BytesIO(png_bytes)) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        assert w > 300 and h > 200
        for px in (rgb.getpixel((2, 2)), rgb.getpixel((w - 3, 2)), rgb.getpixel((2, h - 3)), rgb.getpixel((w - 3, h - 3))):
            assert px == (255, 255, 255), f"Expected white corner, got {px}"


def test_stage3_tga_and_dsc_synthetic_ground_truth_and_export():
    # 1. TGA 2-step decomposition
    tga = generate_thermal_synthetic("tga")
    fn = tga["files"][0]["filename"]
    raw = tga["files"][0]["content"]
    det = detect_file_type(fn, raw)
    assert det.module == "thermal" and det.sub_type == "tga"

    r_tga = process_thermal([(fn, raw)], **tga["default_params"], ground_truth=tga["ground_truth"])
    assert r_tga.ground_truth_comparison is not None
    assert r_tga.ground_truth_comparison["passed"] is True
    assert r_tga.ground_truth_comparison["max_tpeak_error_c"] < 1.0
    assert r_tga.ground_truth_comparison["total_loss_abs_error_pct"] < 0.5
    assert r_tga.fit_report is not None and r_tga.fit_report.residual is not None
    assert r_tga.sensitivity is not None and "（选区）" in r_tga.sensitivity.report_text
    _assert_white_png(render_publication_figure(r_tga, journal_style="nature", fmt="png", dpi=150))

    # 2. DSC melting peak enthalpy
    dsc = generate_thermal_synthetic("dsc")
    fn_d = dsc["files"][0]["filename"]
    raw_d = dsc["files"][0]["content"]
    det_d = detect_file_type(fn_d, raw_d)
    assert det_d.module == "thermal" and det_d.sub_type == "dsc"

    r_dsc = process_thermal([(fn_d, raw_d)], **dsc["default_params"], ground_truth=dsc["ground_truth"])
    assert r_dsc.ground_truth_comparison is not None
    assert r_dsc.ground_truth_comparison["passed"] is True
    assert r_dsc.ground_truth_comparison["T_peak_error_c"] < 0.5
    assert r_dsc.ground_truth_comparison["enthalpy_rel_error_pct"] < 2.0
    assert r_dsc.sensitivity is not None and r_dsc.sensitivity.selection_se > 0.0
    _assert_white_png(render_publication_figure(r_dsc, journal_style="adv_mater", fmt="png", dpi=150))


def test_stage3_sem_particle_size_synthetic_ground_truth_and_sensitivity():
    sem = generate_sem_synthetic(50.0)
    fn = sem["files"][0]["filename"]
    raw = sem["files"][0]["content"]
    det = detect_file_type(fn, raw)
    assert det.module == "sem" and det.is_image is True

    r_sem = process_sem(raw, filename=fn, **sem["default_params"], ground_truth=sem["ground_truth"])
    assert r_sem.ground_truth_comparison is not None
    assert r_sem.ground_truth_comparison["passed"] is True
    assert r_sem.ground_truth_comparison["D_rel_error_pct"] < 3.0
    assert r_sem.ground_truth_comparison["N_detected"] >= 50
    assert r_sem.annotated_image_base64 is not None and len(r_sem.annotated_image_base64) > 1000
    assert r_sem.fit_report is not None and r_sem.fit_report.residual is not None
    assert r_sem.sensitivity is not None and r_sem.sensitivity.n_trials >= 5
    _assert_white_png(render_publication_figure(r_sem, journal_style="nature", fmt="png", dpi=150))


def test_stage3_multi_panel_composer_and_bilingual_methods_api():
    client = TestClient(app)

    # Mix real Nature Communications XRD + UV-Vis + synthetic SEM + TGA into a 4-panel Figure 1(a)(b)(c)(d)!
    r_xrd = process_xrd([("03_natcomm2025_perovskite_xrd.csv", (BENCHMARK_DIR / "03_natcomm2025_perovskite_xrd.csv").read_bytes())])
    r_uv = process_spectroscopy(
        [("01_natcomm2024_tio2_101_uvvis.csv", (BENCHMARK_DIR / "01_natcomm2024_tio2_101_uvvis.csv").read_bytes())],
        sub_type="uvvis",
        enable_tauc=True,
        tauc_gamma=2.0,
    )
    sem = generate_sem_synthetic(50.0)
    r_sem = process_sem(sem["files"][0]["content"], filename=sem["files"][0]["filename"], **sem["default_params"])
    tga = generate_thermal_synthetic("tga")
    r_tga = process_thermal([(tga["files"][0]["filename"], tga["files"][0]["content"])], **tga["default_params"])

    # 1. Direct bilingual methods generation checks exact provenance numbers (no fabrication)
    methods = generate_combined_methods([r_xrd, r_uv, r_sem, r_tga], sample_name="Sample-242")
    assert "Sample-242" in methods["zh"] and "Sample-242" in methods["en"]
    assert "1.5406" in methods["zh"] and "1.5406" in methods["en"]
    assert "2.686" in methods["zh"] and "2.686" in methods["en"]
    assert "49.5" in methods["zh"] and "49.5" in methods["en"]
    assert "46.9" in methods["zh"] and "46.9" in methods["en"]

    # 2. Compose 2x2 publication figure via API (preview JSON + PNG download + SVG download)
    payload = {
        "panels": [
            {"result": r_xrd.model_dump(), "label": "(a)", "view": "curve"},
            {"result": r_uv.model_dump(), "label": "(b)", "view": "curve"},
            {"result": r_sem.model_dump(), "label": "(c)", "view": "image"},
            {"result": r_tga.model_dump(), "label": "(d)", "view": "curve"},
        ],
        "layout": "2x2",
        "journal_style": "nature",
        "fmt": "png",
        "dpi": 180,
        "sample_name": "Sample-242",
        "preview_json": True,
    }
    prev_res = client.post("/api/compose/figure", json=payload)
    assert prev_res.status_code == 200, prev_res.text
    prev_data = prev_res.json()
    _assert_white_png(base64.b64decode(prev_data["preview_base64"]))
    assert "Sample-242" in prev_data["methods"]["zh"]

    payload["preview_json"] = False
    png_res = client.post("/api/compose/figure", json=payload)
    assert png_res.status_code == 200
    _assert_white_png(png_res.content)

    payload["fmt"] = "svg"
    svg_res = client.post("/api/compose/figure", json=payload)
    assert svg_res.status_code == 200 and b"<svg" in svg_res.content

    # 3. Also test /api/methods/generate directly
    m_res = client.post("/api/methods/generate", json={"results": [r_uv.model_dump()], "sample_name": "TiO2-101"})
    assert m_res.status_code == 200
    assert "TiO2-101" in m_res.json()["zh"]
    assert "TiO2-101" in m_res.json()["en"]
