from __future__ import annotations

import io
import json
import math
from pathlib import Path

from PIL import Image
import pytest

from app.core.detector import detect_file_type
from app.core.exporter import render_publication_figure
from app.modules.electrochem import process_electrochem
from app.modules.spectroscopy import process_spectroscopy
from app.modules.xps import process_xps
from app.modules.xrd import process_xrd
from app.modules.xy import process_xy


BENCHMARK_DIR = Path(__file__).parent / "journal_benchmark"
REAL_DATA_DIR = Path(__file__).parent / "real_data"


def _assert_white_png_export(resp) -> None:
    png_bytes = render_publication_figure(resp, journal_style="nature", fmt="png", dpi=150)
    with Image.open(io.BytesIO(png_bytes)) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        assert w > 300 and h > 200
        for px in (rgb.getpixel((2, 2)), rgb.getpixel((w - 3, 2)), rgb.getpixel((2, h - 3)), rgb.getpixel((w - 3, h - 3))):
            assert px == (255, 255, 255), f"Expected pure white corner pixel, got {px}"


def _assert_finite_fit_report(resp) -> None:
    assert resp.fit_report is not None
    assert math.isfinite(resp.fit_report.r_squared)
    assert math.isfinite(resp.fit_report.rmse)
    assert len(resp.fit_report.parameters) > 0
    for p in resp.fit_report.parameters:
        assert math.isfinite(p.value)
        assert math.isfinite(p.std_error) and p.std_error >= 0.0
    assert resp.fit_report.residual is not None
    assert len(resp.fit_report.residual.x) >= 4
    assert len(resp.fit_report.residual.x) == len(resp.fit_report.residual.y)


def test_journal_benchmark_manifest_integrity():
    manifest_path = BENCHMARK_DIR / "manifest.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert "CC-BY 4.0" in manifest["license"]
    assert len(manifest["datasets"]) == 10
    for item in manifest["datasets"]:
        assert item["doi"].startswith("10.1038/")
        assert (BENCHMARK_DIR / item["file"]).exists()
        assert item["rows"] >= 20


def test_natcomm_01_tio2_uvvis_tauc_and_direct_indirect_compare():
    """DOI 10.1038/s41467-024-48866-1 Fig. 3a: Pd/TiO2-{101} UV-Vis DRS."""
    fn = "01_natcomm2024_tio2_101_uvvis.csv"
    raw = (BENCHMARK_DIR / fn).read_bytes()
    det = detect_file_type(fn, raw)
    assert det.module == "spectroscopy" and det.sub_type == "uvvis"

    resp = process_spectroscopy(
        [(fn, raw)],
        sub_type="uvvis",
        enable_tauc=True,
        tauc_gamma=2.0,
        kubelka_munk=False,
        compare_transitions=True,
    )
    _assert_finite_fit_report(resp)
    assert "(αhν)^(1/2)" in resp.y_label
    edge_ev = resp.fit_report.summary_metrics["absorption_edge_ev"]
    assert 3.10 <= edge_ev <= 3.60, f"Unexpected TiO2 absorption edge: {edge_ev}"
    assert resp.fit_report.r_squared > 0.99
    assert len(resp.comparison_panels) == 2
    assert {p.transition_type for p in resp.comparison_panels} == {"direct", "indirect"}
    _assert_white_png_export(resp)


def test_natcomm_02_pd_tio2_xps_pd3d_safe_charge_skip():
    """DOI 10.1038/s41467-024-48866-1 Fig. 1f: Pd 3d XPS narrow scan."""
    fn = "02_natcomm2024_pd_tio2_xps_pd3d.csv"
    raw = (BENCHMARK_DIR / fn).read_bytes()
    det = detect_file_type(fn, raw)
    assert det.module == "xps"

    resp = process_xps([(fn, raw)])
    _assert_finite_fit_report(resp)
    # Non-C 1s region (330.7-347.0 eV) must NOT be falsely shifted by -50 eV to 284.8 eV
    assert resp.fit_report.summary_metrics["charge_shift_ev"] == 0.0
    assert any(w.code == "xps_charge_window_out_of_range" for w in resp.quality_warnings)
    assert resp.fit_report.r_squared > 0.98


def test_natcomm_03_perovskite_xrd_missed_peak_radar_improves_fit():
    """DOI 10.1038/s41467-025-59896-8 Fig. 2a: PyAA-Br Perovskite XRD (2467 pts)."""
    fn = "03_natcomm2025_perovskite_xrd.csv"
    raw = (BENCHMARK_DIR / fn).read_bytes()
    det = detect_file_type(fn, raw)
    assert det.module == "xrd"

    resp1 = process_xrd([(fn, raw)], display_mode="overlay")
    _assert_finite_fit_report(resp1)
    assert len(resp1.missed_peaks) >= 3
    codes = {w.code for w in resp1.quality_warnings}
    assert "xrd_no_instrumental_broadening" in codes
    assert "missed_peaks_detected" in codes

    extra_pos = [m.x for m in resp1.missed_peaks[:6]]
    resp2 = process_xrd([(fn, raw)], display_mode="overlay", extra_peak_positions=extra_pos)
    _assert_finite_fit_report(resp2)
    assert len(resp2.table_rows) > len(resp1.table_rows)
    assert resp2.fit_report.r_squared > resp1.fit_report.r_squared + 0.30
    assert resp2.fit_report.r_squared > 0.96
    _assert_white_png_export(resp2)


def test_natcomm_04_perovskite_raman_peaks_and_qc():
    """DOI 10.1038/s41467-025-59896-8 Fig. 2c: PyAA Perovskite Raman."""
    fn = "04_natcomm2025_perovskite_raman.csv"
    raw = (BENCHMARK_DIR / fn).read_bytes()
    det = detect_file_type(fn, raw)
    assert det.module == "spectroscopy" and det.sub_type == "raman"

    resp = process_spectroscopy([(fn, raw)], sub_type="raman")
    _assert_finite_fit_report(resp)
    assert len(resp.table_rows) >= 2
    assert resp.fit_report.r_squared > 0.75


def test_natcomm_05_her_tafel_xy_linear_fit_and_residual_qc():
    """DOI 10.1038/s41467-024-52499-9 Fig. 1B: HER 25 C Tafel plot."""
    fn = "05_natcomm2024_her_tafel_xy.csv"
    raw = (BENCHMARK_DIR / fn).read_bytes()

    resp = process_xy([(fn, raw)], enable_linear_fit=True)
    _assert_finite_fit_report(resp)
    assert resp.fit_report.r_squared > 0.95
    slope = next(p.value for p in resp.fit_report.parameters if p.name == "slope")
    tafel_mv_dec = 1.0 / slope
    assert 60.0 <= tafel_mv_dec <= 140.0
    assert any(w.code == "residual_systematic_shape" for w in resp.quality_warnings)


def test_natcomm_06_her_eis_inductive_warning_and_two_time_constant_fit():
    """DOI 10.1038/s41467-024-52499-9 SI Fig. 3-6: HER EIS with real high-freq inductive tail."""
    fn = "06_natcomm2024_her_eis.csv"
    raw = (BENCHMARK_DIR / fn).read_bytes()
    det = detect_file_type(fn, raw)
    assert det.module == "electrochem" and det.sub_type == "eis"

    resp = process_electrochem([(fn, raw)], sub_type="eis", circuit_model="R(QR)(QR)")
    _assert_finite_fit_report(resp)
    assert any(w.code == "eis_inductive_points" for w in resp.quality_warnings)
    assert resp.fit_report.r_squared > 0.995
    _assert_white_png_export(resp)


def test_natcomm_07_pedot_ftir_transmittance_high_to_low():
    """DOI 10.1038/s41467-024-54862-2 Fig. 2a: PEDOT FTIR (4000-550 cm-1, 3451 pts)."""
    fn = "07_natcomm2024_pedot_ftir.csv"
    raw = (BENCHMARK_DIR / fn).read_bytes()
    det = detect_file_type(fn, raw)
    assert det.module == "spectroscopy" and det.sub_type == "ftir"

    resp = process_spectroscopy([(fn, raw)], sub_type="ftir")
    _assert_finite_fit_report(resp)
    assert resp.invert_x is True
    assert resp.fit_report.r_squared > 0.90
    assert len(resp.table_rows) >= 5


def test_natcomm_08_pedot_xps_c1s_deconvolution():
    """DOI 10.1038/s41467-024-54862-2 Fig. 2f: PEDOT C 1s XPS."""
    fn = "08_natcomm2024_pedot_xps_c1s.csv"
    raw = (BENCHMARK_DIR / fn).read_bytes()
    det = detect_file_type(fn, raw)
    assert det.module == "xps"

    resp = process_xps([(fn, raw)])
    _assert_finite_fit_report(resp)
    assert resp.invert_x is True
    assert resp.fit_report.r_squared > 0.995
    assert len(resp.table_rows) >= 3


def test_natcomm_09_pedot_cv_loop():
    """DOI 10.1038/s41467-024-54862-2 Fig. 3b: PEDOT CV (1599 pts)."""
    fn = "09_natcomm2024_pedot_cv.csv"
    raw = (BENCHMARK_DIR / fn).read_bytes()
    det = detect_file_type(fn, raw)
    assert det.module == "electrochem" and det.sub_type == "cv"

    resp = process_electrochem([(fn, raw)], sub_type="cv")
    _assert_finite_fit_report(resp)
    assert resp.fit_report.r_squared > 0.98
    assert resp.fit_report.summary_metrics["delta_Ep_V"] > 0.1


def test_natcomm_10_pedot_gcd_and_ce_qc_warning():
    """DOI 10.1038/s41467-024-54862-2 Fig. 3c: PEDOT GCD."""
    fn = "10_natcomm2024_pedot_gcd.csv"
    raw = (BENCHMARK_DIR / fn).read_bytes()
    det = detect_file_type(fn, raw)
    assert det.module == "electrochem" and det.sub_type == "gcd"

    resp = process_electrochem([(fn, raw)], sub_type="gcd")
    _assert_finite_fit_report(resp)
    assert resp.fit_report.summary_metrics["specific_capacitance_F_g"] > 1.0
    assert resp.fit_report.summary_metrics["ir_drop_V"] >= 0.0
    assert any(w.code == "gcd_abnormal_ce" for w in resp.quality_warnings)


def test_optional_local_unpublished_real_data_directory():
    """Auto-discover any private lab files placed in backend/tests/real_data/ (gitignored)."""
    if not REAL_DATA_DIR.exists():
        pytest.skip("No local real_data directory")
    data_files = [
        p for p in REAL_DATA_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in {".csv", ".txt", ".tsv", ".xy", ".dat", ".xlsx"}
    ]
    if not data_files:
        pytest.skip("No local unpublished real lab data placed in backend/tests/real_data/")
    for p in data_files:
        raw = p.read_bytes()
        det = detect_file_type(p.name, raw)
        assert det.module in {"xy", "xrd", "xps", "electrochem", "spectroscopy", "contact_angle"}
