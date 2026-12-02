from __future__ import annotations

from typing import Any
import numpy as np


def generate_thermal_synthetic(sub_type: str = "tga") -> dict[str, Any]:
    """Generate synthetic ground-truth TGA (2-step mass loss) or DSC (melting enthalpy) datasets."""
    st = sub_type.lower()
    rng = np.random.default_rng(303)

    if st == "dsc":
        temp = np.linspace(40.0, 280.0, 481)
        tm_true = 165.0
        dh_true = 85.0  # J/g
        rate_c_min = 10.0
        rate_c_s = rate_c_min / 60.0
        # Area in (W/g * °C) = dh_true * rate_c_s
        area_wg_c = dh_true * rate_c_s
        sigma = 5.5
        peak = area_wg_c / (sigma * np.sqrt(2.0 * np.pi)) * np.exp(-0.5 * ((temp - tm_true) / sigma) ** 2)
        baseline = -0.12 - 0.0004 * (temp - 40.0)
        heat_flow = baseline - peak + rng.normal(0.0, 0.006, size=len(temp))

        lines = ["Temperature (C),Heat Flow (W/g)"] + [f"{t:.2f},{q:.5f}" for t, q in zip(temp, heat_flow)]
        return {
            "files": [{"filename": "synthetic_dsc_melting.csv", "content": "\n".join(lines).encode("utf-8")}],
            "ground_truth": {"T_peak_c": tm_true, "enthalpy_j_g": dh_true, "heating_rate_c_min": rate_c_min},
            "default_params": {
                "sub_type": "dsc",
                "heating_rate_c_min": rate_c_min,
                "endo_direction": "down",
                "baseline_method": "asls",
                "baseline_lam": 1e6,
                "baseline_p": 0.01,
            },
        }

    # TGA: 2-step thermal decomposition (12.0% @ 110 °C + 35.0% @ 420 °C, residual 53.0%)
    temp = np.linspace(30.0, 800.0, 771)
    from scipy.special import erf

    step1 = 12.0 * 0.5 * (1.0 + erf((temp - 110.0) / (18.0 * np.sqrt(2.0))))
    step2 = 35.0 * 0.5 * (1.0 + erf((temp - 420.0) / (28.0 * np.sqrt(2.0))))
    mass = 100.0 - step1 - step2 + rng.normal(0.0, 0.04, size=len(temp))
    lines = ["Temperature (C),Weight (%)"] + [f"{t:.2f},{m:.4f}" for t, m in zip(temp, mass)]
    return {
        "files": [{"filename": "synthetic_tga_2step.csv", "content": "\n".join(lines).encode("utf-8")}],
        "ground_truth": {"step_peaks_c": [110.0, 420.0], "total_mass_loss_pct": 47.0, "residual_mass_pct": 53.0},
        "default_params": {
            "sub_type": "tga",
            "smooth_window": 11,
            "smooth_polyorder": 3,
            "prominence_pct": 8.0,
            "min_distance_c": 25.0,
        },
    }
