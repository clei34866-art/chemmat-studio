from __future__ import annotations

import importlib.util
from pathlib import Path

from fastapi.testclient import TestClient
import numpy as np

from app.core.cif_calc import calculate_cif_theoretical_peaks
from app.core.exporter import export_processed_data
from app.core.fitting import pseudo_voigt
from app.main import app
from app.modules.xrd import process_xrd


def _make_wh_synthetic_xrd(d_true_nm: float = 25.0, strain_true: float = 0.0025, beta_inst_deg: float = 0.08) -> bytes:
    """Synthetic XRD with exact Williamson-Hall broadening β_sample = Kλ/(D cosθ) + 4ε tanθ."""
    rng = np.random.default_rng(808)
    x = np.linspace(18.0, 78.0, 3001)
    y = 45.0 + 0.15 * x + rng.normal(0.0, 2.0, size=len(x))
    lam_nm = 0.15406
    k = 0.89
    peaks = [(25.3, 1800.0), (37.8, 1200.0), (48.0, 1500.0), (55.1, 1000.0), (62.7, 900.0), (70.3, 850.0)]
    for tt, area in peaks:
        th = np.radians(tt / 2.0)
        beta_rad = (k * lam_nm) / (d_true_nm * np.cos(th)) + 4.0 * strain_true * np.tan(th)
        beta_sample_deg = float(np.degrees(beta_rad))
        fwhm_obs = float(np.sqrt(beta_sample_deg ** 2 + beta_inst_deg ** 2))
        y += pseudo_voigt(x, area, tt, fwhm_obs, 0.25)
    lines = ["2Theta (deg),Intensity (counts)"] + [f"{xi:.3f},{yi:.2f}" for xi, yi in zip(x, y)]
    return "\n".join(lines).encode("utf-8")


def _make_si_standard_xrd(beta_inst_deg: float = 0.080) -> bytes:
    """Synthetic Si standard XRD with pure instrumental broadening FWHM = 0.080 deg."""
    rng = np.random.default_rng(909)
    x = np.linspace(24.0, 72.0, 2401)
    y = 30.0 + rng.normal(0.0, 1.5, size=len(x))
    for tt, area in [(28.44, 1500.0), (47.30, 950.0), (56.12, 650.0), (69.13, 400.0)]:
        y += pseudo_voigt(x, area, tt, beta_inst_deg, 0.3)
    lines = ["2Theta (deg),Intensity (counts)"] + [f"{xi:.3f},{yi:.2f}" for xi, yi in zip(x, y)]
    return "\n".join(lines).encode("utf-8")


SILICON_CIF = """data_Si_diamond
_chemical_formula_sum 'Si'
_symmetry_space_group_name_H-M 'F d -3 m'
_cell_length_a 5.4310(2)
_cell_length_b 5.4310(2)
_cell_length_c 5.4310(2)
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
Si1 Si 0.0 0.0 0.0 1.0
Si2 Si 0.25 0.25 0.25 1.0
"""


def test_stage4_williamson_hall_and_si_standard_calibration():
    client = TestClient(app)

    # 1. Calibrate instrumental broadening β_inst from uploaded Si standard
    si_bytes = _make_si_standard_xrd(beta_inst_deg=0.080)
    cal_res = client.post(
        "/api/xrd/calibrate-instrument",
        files={"file": ("Si_SRM640_like.csv", si_bytes, "text/csv")},
    )
    assert cal_res.status_code == 200, cal_res.text
    cal_data = cal_res.json()
    assert cal_data["n_peaks"] == 4
    beta_meas = cal_data["recommended_beta_inst_deg"]
    assert abs(beta_meas - 0.080) < 0.005, f"Expected β_inst ~ 0.080, got {beta_meas}"
    assert cal_data["caglioti"] is not None

    # 2. Williamson-Hall joint size + microstrain on synthetic XRD using calibrated β_inst
    wh_bytes = _make_wh_synthetic_xrd(d_true_nm=25.0, strain_true=0.0025, beta_inst_deg=0.080)
    resp = process_xrd(
        [("wh_sample.csv", wh_bytes)],
        instrumental_fwhm_deg=beta_meas,
        instrumental_method="gaussian",
        enable_sensitivity=False,
    )
    assert resp.fit_report is not None
    wh = resp.fit_report.summary_metrics.get("williamson_hall")
    assert wh is not None
    assert wh["n_peaks_used"] >= 5
    assert wh["r_squared"] > 0.98
    assert abs(wh["crystallite_size_nm"] - 25.0) / 25.0 < 0.06, f"W-H size mismatch: {wh}"
    assert abs(wh["microstrain"] - 0.0025) / 0.0025 < 0.12, f"W-H strain mismatch: {wh}"
    assert len(wh["residual"]["x"]) == wh["n_peaks_used"]


def test_stage4_user_cif_exact_bragg_peaks_and_xrd_overlay():
    client = TestClient(app)
    res = client.post(
        "/api/xrd/cif-peaks",
        files={"file": ("silicon_diamond.cif", SILICON_CIF.encode("utf-8"), "text/plain")},
        data={"wavelength_angstrom": "1.5406", "two_theta_min": "20", "two_theta_max": "75"},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["n_atoms_expanded"] == 8  # Diamond cubic Si has 8 atoms/cell
    tts = [p["two_theta_deg"] for p in data["peaks"]]
    # Known exact Si (Cu Kα 1.5406 Å): (111)=28.44°, (220)=47.30°, (311)=56.12°, (400)=69.13°
    for expected in (28.44, 47.30, 56.12, 69.13):
        nearest = min(tts, key=lambda t: abs(t - expected))
        assert abs(nearest - expected) < 0.03, f"CIF peak {expected}° not matched cleanly (nearest={nearest}°)"
    # Forbidden FCC diamond reflection (200) at ~32.96° must be extinguished!
    assert all(abs(t - 32.96) > 0.5 for t in tts)

    # Verify XRD overlay integrates user CIF reference sticks cleanly
    si_bytes = _make_si_standard_xrd()
    r_xrd = process_xrd([("si.csv", si_bytes)], cif_reference_peaks=data["peaks"], enable_sensitivity=False)
    assert any(s.kind == "reference" for s in r_xrd.series)


def test_stage4_origin_compatible_export():
    client = TestClient(app)
    si_bytes = _make_si_standard_xrd()
    r_xrd = process_xrd([("si.csv", si_bytes)], enable_sensitivity=False)

    raw_origin = export_processed_data(r_xrd, fmt="origin")
    text = raw_origin.decode("utf-8-sig")
    lines = text.splitlines()
    assert len(lines) > 20
    # 3-row OriginLab header: Long Name, Units, Comments
    assert "\t" in lines[0] and "\t" in lines[1] and "\t" in lines[2]
    assert "2θ" in lines[0] and "°" in lines[1]

    api_res = client.post("/api/export/data", json={"result": r_xrd.model_dump(), "fmt": "origin"})
    assert api_res.status_code == 200
    assert "chemmat_xrd_origin.tsv" in api_res.headers.get("content-disposition", "")


def test_stage4_open_plugin_system_and_bet_ground_truth():
    client = TestClient(app)
    list_res = client.get("/api/plugins")
    assert list_res.status_code == 200
    plugins = list_res.json()
    assert any(p["id"] == "bet_surface_area" for p in plugins)

    syn_res = client.get("/api/plugins/bet_surface_area/synthetic")
    assert syn_res.status_code == 200
    syn = syn_res.json()
    import base64
    raw_csv = base64.b64decode(syn["files"][0]["content_base64"])

    run_res = client.post(
        "/api/plugins/bet_surface_area/process",
        files=[("files", ("synthetic_bet_250m2g.csv", raw_csv, "text/csv"))],
        data={"params_json": '{"p_min": 0.05, "p_max": 0.30, "cross_section_nm2": 0.162}'},
    )
    assert run_res.status_code == 200, run_res.text
    body = run_res.json()
    s_bet = body["fit_report"]["summary_metrics"]["S_BET_m2_g"]
    assert abs(s_bet - 250.0) / 250.0 < 0.015, f"Expected S_BET ~ 250.0, got {s_bet}"
    assert body["sensitivity"] is not None and "（选区）" in body["sensitivity"]["report_text"]


def test_stage4_windows_packaging_launcher_helpers():
    launcher_path = Path(__file__).resolve().parents[2] / "packaging" / "launcher.py"
    assert launcher_path.exists()
    spec = importlib.util.spec_from_file_location("chemmat_launcher", str(launcher_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    paths = mod.resolve_runtime_paths()
    assert paths["data_dir"].exists()
    assert paths["plugins_dir"].exists()
    port = mod.find_free_local_port(18900)
    assert 1024 <= port <= 65535
    assert mod.parse_launcher_options(["--no-browser"], {"CHEMMAT_PORT": "18765"}) == (18765, False)
    assert mod.parse_launcher_options([], {}) == (8000, True)


def test_stage4_windows_installer_helpers(tmp_path: Path):
    import zipfile
    import pytest

    installer_path = Path(__file__).resolve().parents[2] / "packaging" / "installer_gui.py"
    assert installer_path.exists()
    spec = importlib.util.spec_from_file_location("chemmat_installer", str(installer_path))
    assert spec is not None and spec.loader is not None
    inst = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(inst)

    opts = inst.parse_installer_args(["--silent", "--install-dir", str(tmp_path / "app"), "--no-shortcuts", "--no-register", "--no-launch"])
    assert opts["silent"] is True
    assert opts["create_shortcuts"] is False
    assert opts["register_uninstall"] is False
    assert opts["launch_after"] is False
    assert opts["install_dir"] == tmp_path / "app"

    # Build a synthetic portable zip and verify prefix stripping, uninstaller generation & data preservation
    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("ChemMatStudio/ChemMatStudio.exe", b"MZ-dummy-exe")
        zf.writestr("ChemMatStudio/_internal/mod.txt", b"ok")
        zf.writestr("ChemMatStudio/plugins/example_bet_isotherm.py", b"# bet plugin")
        zf.writestr("ChemMatStudio/data/chemmat_library.db", b"should-not-overwrite")

    target_dir = tmp_path / "target_install"
    existing_db = target_dir / "data" / "chemmat_library.db"
    existing_db.parent.mkdir(parents=True, exist_ok=True)
    existing_db.write_bytes(b"real-user-db")

    exe_out = inst.extract_portable_zip(good_zip, target_dir)
    assert exe_out == (target_dir / "ChemMatStudio.exe").resolve()
    assert exe_out.read_bytes() == b"MZ-dummy-exe"
    assert (target_dir / "_internal" / "mod.txt").read_bytes() == b"ok"
    assert (target_dir / "plugins" / "example_bet_isotherm.py").exists()
    assert (target_dir / "Uninstall-ChemMatStudio.ps1").exists()
    assert (target_dir / "卸载 ChemMat Studio.bat").exists()
    assert existing_db.read_bytes() == b"real-user-db"

    # Reject unsafe zip path traversal
    bad_zip = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../../evil.txt", b"bad")
    with pytest.raises(ValueError, match="Unsafe archive member path"):
        inst.extract_portable_zip(bad_zip, tmp_path / "bad_target")
