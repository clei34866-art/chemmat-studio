from __future__ import annotations

from typing import Any
import numpy as np
from scipy.signal import find_peaks

from app.core.baseline import compute_baseline
from app.core.fitting import linear_fit_with_errors, make_multi_pv_model_and_jac, nlls_fit_with_errors
from app.core.parser import parse_tabular_bytes
from app.schemas.models import ResidualData


def compute_williamson_hall(
    peaks_2theta_deg: list[float],
    fwhm_deg: list[float],
    *,
    wavelength_angstrom: float = 1.5406,
    k_factor: float = 0.89,
    instrumental_fwhm_deg: float = 0.0,
    instrumental_method: str = "gaussian",
    suspect_flags: list[str] | None = None,
) -> dict[str, Any] | None:
    """Compute Williamson-Hall crystallite size D_WH and microstrain ε via β_corr·cosθ = Kλ/D + 4ε·sinθ."""
    n = min(len(peaks_2theta_deg), len(fwhm_deg))
    if n < 3:
        return None

    lambda_nm = float(wavelength_angstrom) / 10.0
    xs: list[float] = []
    ys: list[float] = []
    used_2theta: list[float] = []

    # Prefer clean non-suspect peaks when >= 3 exist; fall back to all peaks otherwise
    indices = list(range(n))
    if suspect_flags and len(suspect_flags) == n:
        clean_idx = [i for i in indices if suspect_flags[i] == "正常"]
        if len(clean_idx) >= 3:
            indices = clean_idx

    for i in indices:
        tt = float(peaks_2theta_deg[i])
        w = float(fwhm_deg[i])
        if w <= 1e-4 or not (2.0 < tt < 170.0):
            continue
        if instrumental_method.lower() == "linear":
            beta_deg = max(w - instrumental_fwhm_deg, 1e-4)
        else:
            beta_deg = float(np.sqrt(max(w ** 2 - instrumental_fwhm_deg ** 2, 1e-6)))
        beta_rad = float(np.radians(beta_deg))
        theta_rad = float(np.radians(tt / 2.0))
        x_val = 4.0 * float(np.sin(theta_rad))
        y_val = beta_rad * float(np.cos(theta_rad))
        xs.append(x_val)
        ys.append(y_val)
        used_2theta.append(tt)

    if len(xs) < 3:
        return None

    x_arr = np.asarray(xs, dtype=float)
    y_arr = np.asarray(ys, dtype=float)
    if float(np.ptp(x_arr)) < 1e-4:
        return None

    order = np.argsort(x_arr)
    x_arr = x_arr[order]
    y_arr = y_arr[order]
    used_2theta = [used_2theta[int(i)] for i in order]

    fit = linear_fit_with_errors(x_arr, y_arr)
    strain = float(fit["slope"])
    strain_se = float(fit["slope_se"])
    intercept = float(fit["intercept"])
    intercept_se = float(fit["intercept_se"])

    if intercept > 1e-6:
        d_wh_nm = (float(k_factor) * lambda_nm) / intercept
        d_wh_se_nm = d_wh_nm * (intercept_se / intercept)
    else:
        d_wh_nm = None
        d_wh_se_nm = None

    return {
        "n_peaks_used": len(xs),
        "peaks_2theta": [round(t, 2) for t in used_2theta],
        "x_4sintheta": [round(float(v), 5) for v in x_arr],
        "y_betacostheta": [round(float(v), 6) for v in y_arr],
        "y_fit": [round(float(v), 6) for v in fit["y_hat"]],
        "crystallite_size_nm": round(d_wh_nm, 2) if d_wh_nm is not None else None,
        "crystallite_size_se_nm": round(d_wh_se_nm, 2) if d_wh_se_nm is not None else None,
        "microstrain": round(strain, 6),
        "microstrain_se": round(strain_se, 6),
        "microstrain_pct": round(strain * 100.0, 4),
        "microstrain_se_pct": round(strain_se * 100.0, 4),
        "intercept": round(intercept, 6),
        "intercept_se": round(intercept_se, 6),
        "r_squared": round(float(fit["r_squared"]), 5),
        "rmse": round(float(fit["rmse"]), 6),
        "negative_intercept_warning": intercept <= 1e-6,
        "residual": ResidualData(
            x=[round(float(v), 5) for v in x_arr],
            y=[round(float(v), 6) for v in fit["residual"]],
            x_label="4 sin(θ)",
            y_label="β·cos(θ) Residual (rad)",
            rmse=float(fit["rmse"]),
        ).model_dump(),
    }


def extract_instrumental_broadening_from_standard(
    filename: str,
    content: bytes,
    *,
    prominence_pct: float = 8.0,
) -> dict[str, Any]:
    """Extract real instrumental FWHM β_inst(2θ) from a user-uploaded Si / LaB6 standard XRD scan (zero fabrication)."""
    pt = parse_tabular_bytes(filename, content)
    x = pt.data[:, 0].astype(float)
    y = pt.data[:, 1].astype(float)
    order = np.argsort(x)
    x, y = x[order], y[order]

    bg = compute_baseline(x, y, method="asls", lam=1e6, p=0.002)
    y_net = y - bg
    dx = float(np.median(np.diff(x))) if len(x) > 1 else 0.02
    span = max(float(np.max(y_net) - np.min(y_net)), 1e-6)
    pks, _ = find_peaks(y_net, prominence=(float(prominence_pct) / 100.0) * span, distance=max(5, int(round(1.0 / max(dx, 1e-6)))))
    if len(pks) == 0:
        raise ValueError("未在标样 XRD 文件中检测到显著衍射峰，请检查文件格式。")
    pks = np.sort(pks[np.argsort(y_net[pks])[::-1][:10]])

    model_1, jac_1 = make_multi_pv_model_and_jac(1)
    peak_rows: list[dict[str, float]] = []
    for pi in pks:
        c0 = float(x[pi])
        mask = np.abs(x - c0) <= 1.2
        if int(np.sum(mask)) < 8:
            continue
        xl, yl = x[mask], y_net[mask]
        h0 = max(float(np.max(yl)), 1.0)
        try:
            popt, perr, r2, _, _, _ = nlls_fit_with_errors(
                model_1,
                xl,
                yl,
                p0=[h0 * 0.12, c0, 0.10, 0.3],
                bounds=([1e-3, c0 - 0.3, max(0.015, dx * 1.2), 0.0], [h0 * 25.0, c0 + 0.3, 1.5, 1.0]),
                max_nfev=800,
                jac_fn=jac_1,
            )
            if r2 > 0.85:
                peak_rows.append({
                    "two_theta_deg": round(float(popt[1]), 3),
                    "fwhm_deg": round(float(popt[2]), 4),
                    "fwhm_se_deg": round(float(perr[2]), 4),
                    "r_squared": round(float(r2), 4),
                })
        except Exception:
            continue

    if not peak_rows:
        raise ValueError("标样衍射峰拟合未能收敛，请检查数据质量。")

    fwhms = np.asarray([r["fwhm_deg"] for r in peak_rows], dtype=float)
    mean_beta = float(np.mean(fwhms))
    std_beta = float(np.std(fwhms, ddof=1)) if len(fwhms) > 1 else 0.0

    # Optional Caglioti U, V, W fit when >= 4 peaks span a reasonable 2θ range
    caglioti = None
    if len(peak_rows) >= 4:
        tan_t = np.tan(np.radians(np.asarray([r["two_theta_deg"] / 2.0 for r in peak_rows], dtype=float)))
        if float(np.ptp(tan_t)) > 0.15:
            A = np.column_stack([tan_t ** 2, tan_t, np.ones_like(tan_t)])
            coef, _, _, _ = np.linalg.lstsq(A, fwhms ** 2, rcond=None)
            caglioti = {"U": round(float(coef[0]), 5), "V": round(float(coef[1]), 5), "W": round(float(coef[2]), 5)}

    return {
        "filename": filename,
        "n_peaks": len(peak_rows),
        "recommended_beta_inst_deg": round(mean_beta, 4),
        "beta_inst_std_deg": round(std_beta, 4),
        "caglioti": caglioti,
        "peaks": peak_rows,
    }
