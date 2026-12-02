from __future__ import annotations

from typing import Any, Callable
import numpy as np

from app.core.baseline import compute_baseline
from app.core.fitting import (
    cnls_fit_with_errors,
    linear_fit_with_errors,
    make_multi_pv_model_and_jac,
    nlls_fit_with_errors,
)
from app.schemas.models import SensitivityAnalysis, SensitivityTrial


def _build_sensitivity_summary(
    *,
    trials: list[SensitivityTrial],
    nominal_value: float,
    fit_se: float,
    metric_name: str,
    metric_label: str,
    unit: str,
    sweep_description: str,
    decimals: int = 3,
) -> SensitivityAnalysis | None:
    valid = [t for t in trials if np.isfinite(t.value)]
    if len(valid) < 2:
        return None

    vals = np.asarray([t.value for t in valid], dtype=float)
    q25, q75 = float(np.percentile(vals, 25)), float(np.percentile(vals, 75))
    iqr = q75 - q25
    # Guard against isolated numerical-divergence trials while preserving real selection spread
    if len(valid) >= 6 and iqr > 1e-12:
        lo_f, hi_f = q25 - 4.0 * iqr, q75 + 4.0 * iqr
        filtered = [t for t in valid if lo_f <= t.value <= hi_f]
        if len(filtered) >= 3:
            valid = filtered
            vals = np.asarray([t.value for t in valid], dtype=float)
            q25, q75 = float(np.percentile(vals, 25)), float(np.percentile(vals, 75))

    sel_se = float(np.std(vals, ddof=1)) if len(vals) >= 2 else 0.0
    fit_se_safe = max(float(fit_se), 0.0) if np.isfinite(fit_se) else 0.0
    comb_se = float(np.hypot(fit_se_safe, sel_se))
    med = float(np.median(vals))
    unit_suffix = f"{unit}" if unit else ""
    fmt = f".{decimals}f"
    report = (
        f"{nominal_value:{fmt}} ± {fit_se_safe:{fmt}}（拟合）± {sel_se:{fmt}}（选区）{unit_suffix}"
    ).strip()

    return SensitivityAnalysis(
        metric_name=metric_name,
        metric_label=metric_label,
        unit=unit,
        nominal_value=round(float(nominal_value), decimals + 1),
        fit_se=round(fit_se_safe, decimals + 1),
        selection_se=round(sel_se, decimals + 1),
        combined_se=round(comb_se, decimals + 1),
        median_value=round(med, decimals + 1),
        iqr_range=(round(q25, decimals + 1), round(q75, decimals + 1)),
        min_value=round(float(np.min(vals)), decimals + 1),
        max_value=round(float(np.max(vals)), decimals + 1),
        n_trials=len(valid),
        report_text=report,
        sweep_description=sweep_description,
        trials=valid,
    )


def sweep_tauc_sensitivity(
    hv: np.ndarray,
    tauc_y: np.ndarray,
    saturated_mask: np.ndarray,
    *,
    e_lo: float,
    e_hi: float,
    nominal_eg: float,
    nominal_fit_se: float,
    nominal_r2: float,
) -> SensitivityAnalysis | None:
    """Sweep feasible Tauc linear fitting windows around [e_lo, e_hi] to quantify selection uncertainty on Eg."""
    span = max(float(e_hi - e_lo), 0.08)
    step = float(np.clip(span * 0.22, 0.02, 0.06))
    deltas = [-2.0 * step, -step, 0.0, step, 2.0 * step]

    valid_mask = (~saturated_mask) & np.isfinite(hv) & np.isfinite(tauc_y)
    r2_floor = max(0.90, min(0.97, float(nominal_r2) - 0.03))

    trials: list[SensitivityTrial] = []
    seen: set[tuple[float, float]] = set()
    for d_lo in deltas:
        for d_hi in deltas:
            lo = float(e_lo + d_lo)
            hi = float(e_hi + d_hi)
            if hi - lo < max(0.05, span * 0.45) or hi - lo > max(0.55, span * 2.0):
                continue
            key = (round(lo, 4), round(hi, 4))
            if key in seen:
                continue
            seen.add(key)

            m = valid_mask & (hv >= lo) & (hv <= hi)
            if int(np.sum(m)) < 5:
                continue
            seg_x = hv[m]
            seg_y = tauc_y[m]
            try:
                fit = linear_fit_with_errors(seg_x, seg_y)
            except Exception:
                continue
            k = fit["slope"]
            b = fit["intercept"]
            if k <= 1e-9 or fit["r_squared"] < r2_floor:
                continue
            eg = -b / k
            if not (0.05 <= eg < float(seg_x[-1])):
                continue
            eg_se = float(
                np.sqrt(
                    (fit["intercept_se"] / k) ** 2
                    + ((b * fit["slope_se"]) / (k ** 2)) ** 2
                )
            )
            trials.append(
                SensitivityTrial(
                    label=f"[{seg_x[0]:.2f}, {seg_x[-1]:.2f}] eV",
                    value=round(float(eg), 4),
                    fit_se=round(eg_se, 4),
                    r_squared=round(float(fit["r_squared"]), 5),
                    params={"e_min": round(float(seg_x[0]), 3), "e_max": round(float(seg_x[-1]), 3)},
                )
            )

    return _build_sensitivity_summary(
        trials=trials,
        nominal_value=nominal_eg,
        fit_se=nominal_fit_se,
        metric_name="band_gap_ev",
        metric_label="光学带隙 Eg",
        unit="eV",
        sweep_description=(
            f"围绕当前窗口 [{e_lo:.2f}, {e_hi:.2f}] eV 按 ±{step:.2f}/±{2*step:.2f} eV 扫描 "
            f"{len(trials)} 组可行线性区间（排除 A>2 饱和点，R²≥{r2_floor:.2f}）"
        ),
        decimals=3,
    )


def sweep_xrd_baseline_sensitivity(
    primary_x: np.ndarray,
    primary_y: np.ndarray,
    *,
    peak_center: float,
    peak_fwhm_init: float,
    nominal_size_nm: float,
    nominal_size_se: float,
    wavelength_angstrom: float,
    k_factor: float,
    instrumental_fwhm_deg: float,
    instrumental_method: str,
) -> SensitivityAnalysis | None:
    """Sweep feasible XRD baseline methods/parameters around the dominant peak to quantify Scherrer size selection SE."""
    if not np.isfinite(nominal_size_nm) or nominal_size_nm <= 0:
        return None

    # Crop generous local region so baseline estimation reflects local peak feet without heavy full-scan overhead
    bg_win = (primary_x >= peak_center - 8.0) & (primary_x <= peak_center + 8.0)
    if int(np.sum(bg_win)) < 40:
        x_bg, y_bg = primary_x, primary_y
    else:
        x_bg, y_bg = primary_x[bg_win], primary_y[bg_win]

    dx = float(np.median(np.diff(x_bg))) if len(x_bg) > 1 else 0.02
    fit_half = max(1.8, float(peak_fwhm_init) * 4.5)
    fit_mask = (x_bg >= peak_center - fit_half) & (x_bg <= peak_center + fit_half)
    if int(np.sum(fit_mask)) < 12:
        return None

    candidates: list[tuple[str, str, dict[str, Any]]] = [
        ("AsLS (λ=1e5, p=0.002)", "asls", {"lam": 1e5, "p": 0.002}),
        ("AsLS (λ=1e6, p=0.002)", "asls", {"lam": 1e6, "p": 0.002}),
        ("AsLS (λ=1e7, p=0.002)", "asls", {"lam": 1e7, "p": 0.002}),
        ("AsLS (λ=1e6, p=0.005)", "asls", {"lam": 1e6, "p": 0.005}),
        ("AsLS (λ=1e6, p=0.001)", "asls", {"lam": 1e6, "p": 0.001}),
        ("SNIP 背底", "snip", {}),
        ("Rubberband 凸包", "rubberband", {}),
        ("Poly (deg=3)", "poly", {"poly_degree": 3}),
    ]

    model_1, jac_1 = make_multi_pv_model_and_jac(1)
    lambda_nm = float(wavelength_angstrom) / 10.0
    x_loc = x_bg[fit_mask]
    trials: list[SensitivityTrial] = []

    for label, method, kwargs in candidates:
        try:
            bg = compute_baseline(x_bg, y_bg, method=method, **kwargs)
            y_net_loc = y_bg[fit_mask] - bg[fit_mask]
            idx_p = int(np.argmin(np.abs(x_loc - peak_center)))
            h0 = max(float(y_net_loc[idx_p]), 1.0)
            w0 = float(np.clip(peak_fwhm_init, 0.08, 2.0))
            p0 = [h0 * w0 * 1.15, peak_center, w0, 0.3]
            lb = [1e-3, peak_center - 0.5, max(0.03, dx * 1.5), 0.0]
            ub = [max(h0 * 25.0, 100.0), peak_center + 0.5, 5.0, 1.0]
            popt, perr, r2, _, _, _ = nlls_fit_with_errors(
                model_1, x_loc, y_net_loc, p0=p0, bounds=(lb, ub), max_nfev=600, jac_fn=jac_1
            )
            c_fit, w_fit = float(popt[1]), float(popt[2])
            w_se = float(perr[2])
            if instrumental_method.lower() == "linear":
                beta_deg = max(w_fit - instrumental_fwhm_deg, 1e-4)
                beta_se_deg = w_se
            else:
                diff_sq = w_fit ** 2 - instrumental_fwhm_deg ** 2
                beta_deg = float(np.sqrt(max(diff_sq, 1e-6)))
                beta_se_deg = (w_fit / beta_deg) * w_se if diff_sq > 1e-6 else w_se
            beta_rad = float(np.deg2rad(beta_deg))
            beta_se_rad = float(np.deg2rad(beta_se_deg))
            cos_t = max(float(np.cos(np.deg2rad(c_fit / 2.0))), 1e-4)
            d_nm = float(k_factor) * lambda_nm / (beta_rad * cos_t)
            d_se = d_nm * (beta_se_rad / beta_rad)
            if 1.0 <= d_nm <= 5000.0 and r2 > 0.70:
                trials.append(
                    SensitivityTrial(
                        label=label,
                        value=round(d_nm, 2),
                        fit_se=round(d_se, 2),
                        r_squared=round(float(r2), 4),
                        params={"baseline_method": method, **kwargs},
                    )
                )
        except Exception:
            continue

    return _build_sensitivity_summary(
        trials=trials,
        nominal_value=nominal_size_nm,
        fit_se=nominal_size_se,
        metric_name="primary_crystallite_size_nm",
        metric_label=f"主峰 ({peak_center:.2f}°) Scherrer 晶粒尺寸 D",
        unit="nm",
        sweep_description=f"围绕主峰 {peak_center:.2f}° 扫描 {len(trials)} 种可行背底方案（AsLS λ/p 组合、SNIP、Rubberband、多项式）重算晶粒尺寸",
        decimals=1,
    )


def sweep_xps_sensitivity(
    be_roi: np.ndarray,
    y_roi: np.ndarray,
    *,
    primary_center: float,
    primary_fwhm: float,
    nominal_be: float,
    nominal_be_se: float,
    fwhm_min: float,
    fwhm_max: float,
    eta_fixed: float | None,
) -> SensitivityAnalysis | None:
    """Sweep feasible XPS background algorithms and ROI window trims around the primary peak."""
    e_lo, e_hi = float(be_roi[0]), float(be_roi[-1])
    span = e_hi - e_lo
    if span < 2.0 or len(be_roi) < 20:
        return None

    configs: list[tuple[str, str, float, float]] = [
        ("Shirley (原 ROI)", "shirley", 0.0, 0.0),
        ("Shirley (两端收窄 0.5 eV)", "shirley", 0.5, 0.5),
        ("Shirley (两端收窄 1.0 eV)", "shirley", 1.0, 1.0),
        ("Shirley (低能端 +0.8 eV)", "shirley", 0.8, 0.0),
        ("Shirley (高能端 -0.8 eV)", "shirley", 0.0, 0.8),
        ("Linear/Poly 背底", "poly", 0.0, 0.0),
        ("AsLS 背底", "asls", 0.0, 0.0),
    ]

    model_1, jac_1 = make_multi_pv_model_and_jac(1, eta_fixed=eta_fixed)
    stride = 3 if eta_fixed is not None else 4
    trials: list[SensitivityTrial] = []

    for label, bg_m, trim_l, trim_r in configs:
        m = (be_roi >= e_lo + trim_l) & (be_roi <= e_hi - trim_r)
        if int(np.sum(m)) < 15:
            continue
        bx = be_roi[m]
        by = y_roi[m]
        if not (float(bx[0]) + 0.3 < primary_center < float(bx[-1]) - 0.3):
            continue
        try:
            bg = compute_baseline(bx, by, method=bg_m, poly_degree=1 if bg_m == "poly" else 2)
            ynet = by - bg
            loc = np.abs(bx - primary_center) <= max(1.8, primary_fwhm * 1.6)
            if int(np.sum(loc)) < 8:
                continue
            xl, yl = bx[loc], ynet[loc]
            h0 = max(float(np.max(yl)), 10.0)
            w0 = float(np.clip(primary_fwhm, fwhm_min, fwhm_max))
            if stride == 3:
                p0 = [h0 * w0 * 1.1, primary_center, w0]
                lb = [0.1, primary_center - 0.8, fwhm_min]
                ub = [h0 * 40.0, primary_center + 0.8, fwhm_max]
            else:
                p0 = [h0 * w0 * 1.1, primary_center, w0, 0.25]
                lb = [0.1, primary_center - 0.8, fwhm_min, 0.0]
                ub = [h0 * 40.0, primary_center + 0.8, fwhm_max, 1.0]
            popt, perr, r2, _, _, _ = nlls_fit_with_errors(
                model_1, xl, yl, p0=p0, bounds=(lb, ub), max_nfev=500, jac_fn=jac_1
            )
            c_fit, c_se = float(popt[1]), float(perr[1])
            if r2 > 0.70:
                trials.append(
                    SensitivityTrial(
                        label=label,
                        value=round(c_fit, 4),
                        fit_se=round(c_se, 4),
                        r_squared=round(float(r2), 4),
                        params={"bg_method": bg_m, "trim_lo": trim_l, "trim_hi": trim_r},
                    )
                )
        except Exception:
            continue

    return _build_sensitivity_summary(
        trials=trials,
        nominal_value=nominal_be,
        fit_se=nominal_be_se,
        metric_name="primary_peak_be_ev",
        metric_label="主峰结合能 BE",
        unit="eV",
        sweep_description=f"扫描 {len(trials)} 种背底（Shirley / 线性 / AsLS）与 ROI 边界微调组合，量化主峰结合能的选区敏感性",
        decimals=3,
    )


def sweep_xy_linear_sensitivity(
    x_fit: np.ndarray,
    y_fit: np.ndarray,
    *,
    nominal_slope: float,
    nominal_slope_se: float,
) -> SensitivityAnalysis | None:
    """Sweep feasible sub-range endpoint trimmings to quantify linear slope selection uncertainty."""
    n = len(x_fit)
    if n < 8:
        return None
    order = np.argsort(x_fit)
    xs = x_fit[order]
    ys = y_fit[order]

    trims = [0.0, 0.05, 0.10, 0.15]
    trials: list[SensitivityTrial] = []
    seen: set[tuple[int, int]] = set()
    for tl in trims:
        for tr in trims:
            i0 = int(round(tl * n))
            i1 = n - int(round(tr * n))
            if i1 - i0 < max(4, int(0.6 * n)):
                continue
            if (i0, i1) in seen:
                continue
            seen.add((i0, i1))
            try:
                fit = linear_fit_with_errors(xs[i0:i1], ys[i0:i1])
                trials.append(
                    SensitivityTrial(
                        label=f"[{xs[i0]:.3g}, {xs[i1-1]:.3g}]",
                        value=float(fit["slope"]),
                        fit_se=float(fit["slope_se"]),
                        r_squared=round(float(fit["r_squared"]), 5),
                        params={"xmin": float(xs[i0]), "xmax": float(xs[i1 - 1])},
                    )
                )
            except Exception:
                continue

    return _build_sensitivity_summary(
        trials=trials,
        nominal_value=nominal_slope,
        fit_se=nominal_slope_se,
        metric_name="slope",
        metric_label="线性拟合斜率 k",
        unit="",
        sweep_description=f"对当前拟合区间两端分别裁切 0%–15% 扫描 {len(trials)} 组可行子区间，量化斜率选区误差",
        decimals=4,
    )


def sweep_eis_sensitivity(
    freq: np.ndarray,
    z_re: np.ndarray,
    z_im: np.ndarray,
    *,
    circuit_model: str,
    circuit_eval_fn: Callable[..., np.ndarray],
    nominal_popt: np.ndarray,
    bounds: tuple[list[float], list[float]],
    rct_index: int,
    rct_label: str,
    nominal_rct: float,
    nominal_rct_se: float,
) -> SensitivityAnalysis | None:
    """Sweep high/low frequency trims & inductive-point exclusion to quantify EIS Rct selection SE."""
    n = len(freq)
    if n < 12:
        return None
    # Sort descending frequency (standard EIS sweep order)
    order = np.argsort(freq)[::-1]
    f_s = freq[order]
    zr_s = z_re[order]
    zi_s = z_im[order]

    masks: list[tuple[str, np.ndarray]] = [
        ("全频段", np.ones(n, dtype=bool)),
        ("去高频 1 点", np.arange(n) >= 1),
        ("去高频 2 点", np.arange(n) >= 2),
        ("去高频 3 点", np.arange(n) >= 3),
        ("去低频 1 点", np.arange(n) < n - 1),
        ("去低频 2 点", np.arange(n) < n - 2),
        ("去高低频各 2 点", (np.arange(n) >= 2) & (np.arange(n) < n - 2)),
    ]
    cap_mask = (-zi_s) >= -0.02
    if int(np.sum(~cap_mask)) >= 1 and int(np.sum(cap_mask)) >= 10:
        masks.append(("剔除高频感抗点", cap_mask))

    trials: list[SensitivityTrial] = []
    for label, m in masks:
        if int(np.sum(m)) < 10:
            continue
        try:
            popt, perr, r2, _, _, _, _ = cnls_fit_with_errors(
                lambda f, *p: circuit_eval_fn(circuit_model, f, *p),
                f_s[m],
                zr_s[m],
                zi_s[m],
                p0=nominal_popt,
                bounds=bounds,
                max_nfev=1500,
            )
            val = float(popt[rct_index])
            se = float(perr[rct_index])
            if np.isfinite(val) and val > 0 and r2 > 0.5:
                trials.append(
                    SensitivityTrial(
                        label=label,
                        value=round(val, 4),
                        fit_se=round(se, 4),
                        r_squared=round(float(r2), 4),
                        params={"n_points": int(np.sum(m))},
                    )
                )
        except Exception:
            continue

    return _build_sensitivity_summary(
        trials=trials,
        nominal_value=nominal_rct,
        fit_se=nominal_rct_se,
        metric_name=rct_label,
        metric_label=f"电荷转移电阻 {rct_label}",
        unit="Ω",
        sweep_description=f"扫描 {len(trials)} 组高频/低频截断及感抗剔除方案，量化等效电路 {rct_label} 的选区误差",
        decimals=2,
    )
