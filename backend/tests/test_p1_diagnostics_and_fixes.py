from __future__ import annotations

import numpy as np
from fastapi.testclient import TestClient

from app.core.fitting import pseudo_voigt
from app.main import app
from app.modules.spectroscopy import process_spectroscopy
from app.modules.xrd import process_xrd
from app.modules.xy import process_xy


def test_cors_restricted_to_local_origins():
    client = TestClient(app)
    r_local = client.options(
        "/api/health",
        headers={
            "Origin": "http://127.0.0.1:8000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert r_local.headers.get("access-control-allow-origin") == "http://127.0.0.1:8000"

    r_ext = client.options(
        "/api/health",
        headers={
            "Origin": "https://malicious.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert r_ext.headers.get("access-control-allow-origin") is None


def test_xrd_missed_peak_radar_one_click_add_and_qc_warnings():
    """Reproduce 242-1 XRD failure modes: dense multi-peak spectrum, missed peaks >3sigma, and annotation non-overlap."""
    rng = np.random.default_rng(242)
    x = np.linspace(10.0, 80.0, 2200)
    bg_true = 220.0 + 180.0 * np.exp(-((x - 24.0) / 14.0) ** 2) + 0.5 * (80.0 - x)

    # 16 peaks including closely spaced doublets (35.76/36.40, 44.79/46.36) and weaker peaks (16.4, 29.3, 40.4, 73.0)
    peaks = [
        (16.4, 520, 0.28), (20.8, 1900, 0.24), (25.45, 1650, 0.25),
        (29.3, 460, 0.26), (31.47, 2300, 0.30), (33.09, 3200, 0.25),
        (35.76, 1500, 0.26), (36.40, 1200, 0.28), (38.81, 1400, 0.26),
        (40.4, 480, 0.28), (44.79, 2500, 0.25), (46.36, 2600, 0.26),
        (49.53, 850, 0.30), (51.91, 1750, 0.28), (68.47, 1150, 0.30),
        (73.0, 420, 0.32),
    ]
    y = bg_true.copy()
    for c, h, w in peaks:
        y += pseudo_voigt(x, h * w * 1.12, c, w, 0.3)
    y += rng.normal(0.0, 14.0, size=len(x))
    csv_bytes = ("2Theta (deg),Intensity (counts)\n" + "\n".join(f"{xv:.4f},{yv:.2f}" for xv, yv in zip(x, y))).encode("utf-8")

    # 1. Force high threshold so weak peaks are missed -> Missed-Peak Radar MUST detect them (>3 sigma)
    r_miss = process_xrd(
        [("sample_242_like.csv", csv_bytes)],
        prominence_pct=15.0,
        max_peaks=10,
        instrumental_fwhm_deg=0.0,
    )
    assert len(r_miss.missed_peaks) >= 3
    codes = {w.code for w in r_miss.quality_warnings}
    assert "missed_peaks_detected" in codes
    assert "xrd_no_instrumental_broadening" in codes

    # 2. One-click add all missed peaks into fit -> R^2 must jump significantly
    added_positions = [m.x for m in r_miss.missed_peaks]
    r_fixed = process_xrd(
        [("sample_242_like.csv", csv_bytes)],
        prominence_pct=15.0,
        max_peaks=10,
        extra_peak_positions=added_positions,
        instrumental_fwhm_deg=0.08,
    )
    assert r_fixed.fit_report is not None and r_miss.fit_report is not None
    assert r_fixed.fit_report.r_squared > r_miss.fit_report.r_squared + 0.03
    assert len(r_fixed.table_rows) >= len(r_miss.table_rows) + 3
    # Verify non-overlapping layout staggered annotations (not all stuck at identical (0, 14))
    offsets = {ann.ax_offset for ann in r_fixed.annotations}
    assert len(offsets) >= 2


def test_tauc_zno_saturation_plateau_avoidance_and_qc_warnings():
    """Reproduce ZnO-1 Tauc diagnosis: steep absorption edge at 3.20-3.28 eV + saturated plateau A>2 above 3.32 eV."""
    rng = np.random.default_rng(101)
    wl = np.linspace(220.0, 650.0, 431)
    hv = 1239.84198 / wl
    eg_true = 3.20
    # Direct transition rising steeply above 3.20 eV, saturating at A ~ 2.45 (>2.0) above 3.35 eV
    raw_alpha = np.where(hv > eg_true, 28.0 * np.sqrt(np.maximum(hv - eg_true, 0.0)) / hv, 0.0)
    urbach_tail = 0.14 * np.exp(np.clip((hv - eg_true) / 0.065, -20.0, 0.5)) * (hv <= eg_true + 0.04)
    abs_ideal = (raw_alpha + urbach_tail) / 2.302585
    # Soft saturation ceiling mimicking detector saturation A > 2.0
    abs_sat = 2.45 * np.tanh(abs_ideal / 2.45) + 0.015 + rng.normal(0.0, 0.004, size=len(wl))
    abs_sat = np.clip(abs_sat, 0.001, None)

    csv_bytes = ("Wavelength (nm),Absorbance (a.u.)\n" + "\n".join(f"{w:.2f},{a:.5f}" for w, a in zip(wl, abs_sat))).encode("utf-8")

    resp = process_spectroscopy(
        [("ZnO_sat_like.csv", csv_bytes)],
        sub_type="uvvis",
        enable_tauc=True,
        tauc_gamma=0.5,
        compare_transitions=True,
    )
    assert resp.fit_report is not None
    # Proper publication axis label (never "(α·hν)^(1/0.5)")
    assert "(αhν)²" in resp.y_label
    assert "1/0.5" not in resp.y_label

    # Must warn about absorbance saturation A > 2.0
    codes = {w.code for w in resp.quality_warnings}
    assert "absorbance_saturation" in codes

    # Auto-selected window must stay near absorption edge (~3.20-3.35 eV) and avoid dragging deep into plateau (>3.6 eV)
    win = resp.fit_report.summary_metrics["fit_window_ev"]
    assert win[1] <= 3.50
    eg_meas = resp.fit_report.summary_metrics["band_gap_ev"]
    assert abs(eg_meas - eg_true) < 0.12

    # Side-by-side direct & indirect panels + Urbach energy must be populated
    assert len(resp.comparison_panels) == 2
    assert {p.transition_type for p in resp.comparison_panels} == {"direct", "indirect"}
    assert resp.urbach_energy is not None
    assert 20.0 <= resp.urbach_energy.eu_mev <= 300.0


def test_tauc_tio2_indirect_edge_km_label_and_far_window_alarm():
    """Reproduce TiO2-1 Tauc diagnosis: indirect edge 3.20 eV, high-energy steeper rise 3.8-4.2 eV, KM label, far-window warning."""
    rng = np.random.default_rng(202)
    wl = np.linspace(250.0, 650.0, 401)
    hv = 1239.84198 / wl
    eg_true = 3.20
    # Indirect allowed F(R)*hv ~ (hv - Eg)^2 above 3.20 eV, plus secondary higher-energy absorption above 3.85 eV
    fr_ideal = np.where(hv > eg_true, 2.2 * (np.maximum(hv - eg_true, 0.0) ** 2) / hv, 0.0)
    fr_ideal += np.where(hv > 3.85, 6.0 * (np.maximum(hv - 3.85, 0.0) ** 1.5) / hv, 0.0)
    fr_ideal += 0.02 * np.exp(np.clip((hv - eg_true) / 0.09, -20.0, 0.0)) + 0.005
    # Convert F(R) back to diffuse reflectance R in [0, 100]% via R = 1 + F - sqrt(F^2 + 2F)
    r_frac = 1.0 + fr_ideal - np.sqrt(fr_ideal ** 2 + 2.0 * fr_ideal)
    r_pct = np.clip(r_frac * 100.0 + rng.normal(0.0, 0.08, size=len(wl)), 0.5, 99.5)

    csv_bytes = ("Wavelength (nm),Reflectance (%)\n" + "\n".join(f"{w:.2f},{r:.4f}" for w, r in zip(wl, r_pct))).encode("utf-8")

    # 1. Auto indirect Tauc with Kubelka-Munk enabled
    resp = process_spectroscopy(
        [("TiO2_drs_like.csv", csv_bytes)],
        sub_type="uvvis",
        enable_tauc=True,
        tauc_gamma=2.0,
        kubelka_munk=True,
        compare_transitions=True,
    )
    assert "(F(R)hν)^(1/2)" in resp.y_label
    assert resp.fit_report is not None
    eg_meas = resp.fit_report.summary_metrics["band_gap_ev"]
    assert abs(eg_meas - eg_true) < 0.10

    # 2. Manual bad high-energy window (4.10-4.60 eV) must trigger far-from-edge QC warning
    resp_far = process_spectroscopy(
        [("TiO2_drs_like.csv", csv_bytes)],
        sub_type="uvvis",
        enable_tauc=True,
        tauc_gamma=2.0,
        kubelka_munk=True,
        tauc_emin=4.10,
        tauc_emax=4.60,
    )
    far_codes = {w.code for w in resp_far.quality_warnings}
    assert "tauc_window_far_from_edge" in far_codes


def test_xy_systematic_arched_residual_warning():
    """Forcing a linear fit onto a quadratic curve must light up the systematic residual QC warning."""
    x = np.linspace(0.0, 10.0, 60)
    y = 0.8 * x ** 2 + 2.0 * x + 1.0
    csv_bytes = ("x,y\n" + "\n".join(f"{xv:.3f},{yv:.4f}" for xv, yv in zip(x, y))).encode("utf-8")
    resp = process_xy([("curved.csv", csv_bytes)], enable_linear_fit=True)
    codes = {w.code for w in resp.quality_warnings}
    assert "residual_systematic_shape" in codes
