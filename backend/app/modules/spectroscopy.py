from __future__ import annotations

from typing import Any
import numpy as np
from scipy.signal import find_peaks, savgol_filter

from app.core.baseline import compute_baseline
from app.core.diagnostics import (
    detect_missed_peaks,
    detect_negative_net_intensity,
    detect_residual_systematics,
    layout_non_overlapping_annotations,
)
from app.core.fitting import linear_fit_with_errors, make_multi_pv_model_and_jac, nlls_fit_with_errors, pseudo_voigt
from app.core.parser import parse_tabular_bytes
from app.core.sensitivity import sweep_tauc_sensitivity
from app.schemas.models import (
    FitParameter,
    FitReport,
    ModuleProcessResponse,
    PlotAnnotation,
    ProvenanceStep,
    QualityWarning,
    ResidualData,
    SeriesData,
    TaucComparisonPanel,
    UrbachResult,
)


def _apply_savgol(y: np.ndarray, window: int, polyorder: int) -> np.ndarray:
    n = len(y)
    if n < 5:
        return y.copy()
    w = max(5, int(window))
    if w % 2 == 0:
        w += 1
    w = min(w, n if n % 2 == 1 else n - 1)
    p = min(max(1, int(polyorder)), w - 1)
    return savgol_filter(y, window_length=w, polyorder=p)


def _format_tauc_ylabel(gamma: float, kubelka_munk: bool) -> str:
    """Format clean publication Tauc Y-axis notation like (αhν)² or (F(R)hν)^(1/2)."""
    base = "F(R)hν" if kubelka_munk else "αhν"
    if abs(gamma - 0.5) < 1e-6:
        return f"({base})²"
    if abs(gamma - 2.0) < 1e-6:
        return f"({base})^(1/2)"
    if abs(gamma - 1.5) < 1e-6:
        return f"({base})^(2/3)"
    if abs(gamma - 3.0) < 1e-6:
        return f"({base})^(1/3)"
    exp_val = 1.0 / gamma
    if abs(exp_val - round(exp_val)) < 1e-6:
        return f"({base})^{int(round(exp_val))}"
    return f"({base})^{exp_val:.2g}"


def _locate_absorption_edge(
    hv: np.ndarray,
    alpha: np.ndarray,
    tauc_y: np.ndarray,
    saturated_mask: np.ndarray,
) -> float:
    """Locate fundamental absorption edge E_edge via first derivative of absorption/Tauc curve (excluding saturated plateau)."""
    n = len(hv)
    valid = (~saturated_mask) & np.isfinite(hv) & np.isfinite(tauc_y) & np.isfinite(alpha)
    if int(np.sum(valid)) < 10:
        valid = np.isfinite(hv) & np.isfinite(tauc_y)

    hv_v = hv[valid]
    alpha_v = alpha[valid]
    tauc_v = tauc_y[valid]
    nv = len(hv_v)
    if nv < 6:
        return float(hv[n // 2])

    w = max(5, min(15, (nv // 12) * 2 + 1))
    alpha_sm = _apply_savgol(alpha_v, w, 2)
    tauc_sm = _apply_savgol(tauc_v, w, 2)

    dhv_grad = np.gradient(hv_v)
    safe_dhv = np.where(np.abs(dhv_grad) < 1e-6, 1e-6, dhv_grad)
    da_de = np.gradient(alpha_sm) / safe_dhv
    dt_de = np.gradient(tauc_sm) / safe_dhv

    # Focus on the rising edge above baseline noise and below flat saturation
    a_min, a_max = float(np.min(alpha_sm)), float(np.max(alpha_sm))
    a_span = max(a_max - a_min, 1e-12)
    t_min, t_max = float(np.min(tauc_sm)), float(np.max(tauc_sm))
    t_span = max(t_max - t_min, 1e-12)

    dt_pos_all = np.maximum(dt_de, 0.0)
    pos_vals = dt_pos_all[dt_pos_all > 0]
    ref_slope = float(np.percentile(pos_vals, 85)) if len(pos_vals) > 0 else 0.0

    # Estimate sub-bandgap baseline floor from lowest-energy 25% of valid spectrum
    low_n = max(5, nv // 4)
    low_y = tauc_sm[:low_n]
    base_med = float(np.median(low_y))
    base_mad = float(np.median(np.abs(low_y - base_med)))
    base_sig = max(1.4826 * base_mad, 1e-5 * t_span)
    onset_thresh = base_med + max(8.0 * base_sig, 0.08 * t_span)
    slope_thresh = max(0.25 * ref_slope, 1e-9)

    # Step 1: Find the fundamental absorption onset E_onset (first sustained rise above Urbach tail & baseline floor)
    above_mask = (tauc_sm >= onset_thresh) & (dt_pos_all >= slope_thresh)
    e_onset: float | None = None
    run_len = 0
    for idx_i, flag in enumerate(above_mask):
        if flag:
            run_len += 1
            if run_len >= 3:
                e_onset = float(hv_v[idx_i - 2])
                break
        else:
            run_len = 0

    if e_onset is not None:
        # Restrict edge search strictly to the first 0.45 eV above fundamental onset (blocks high-energy secondary bands!)
        band_mask = (hv_v >= e_onset) & (hv_v <= e_onset + 0.45) & (tauc_sm <= t_min + 0.88 * t_span)
        band_idx = np.where(band_mask)[0]
        if len(band_idx) >= 5:
            dt_band = np.where(band_mask, dt_pos_all, 0.0)
            max_band = float(np.max(dt_band))
            pks_b, _ = find_peaks(dt_band, height=0.45 * max_band, prominence=0.12 * max_band)
            if len(pks_b) > 0:
                return float(hv_v[pks_b[0]])
            # Flat/linear rising onset (e.g. indirect TiO2): anchor at midpoint of the first rising band
            return float(hv_v[band_idx[len(band_idx) // 2]])

    # Step 2: Fallback to first derivative peak on full valid curve
    dt_pos = np.where(
        (tauc_sm >= t_min + 0.06 * t_span) & (tauc_sm <= t_min + 0.85 * t_span),
        dt_pos_all,
        0.0,
    )
    max_dt = float(np.max(dt_pos))
    if max_dt > 1e-12:
        pks_t, _ = find_peaks(dt_pos, height=0.22 * max_dt, prominence=0.10 * max_dt)
        if len(pks_t) > 0:
            return float(hv_v[pks_t[0]])
        return float(hv_v[int(np.argmax(dt_pos))])

    da_pos = np.where(
        (alpha_sm >= a_min + 0.06 * a_span) & (alpha_sm <= a_min + 0.85 * a_span),
        np.maximum(da_de, 0.0),
        0.0,
    )
    if float(np.max(da_pos)) > 1e-12:
        return float(hv_v[int(np.argmax(da_pos))])
    return float(hv_v[nv // 2])


def _auto_tauc_window(
    hv: np.ndarray,
    alpha: np.ndarray,
    tauc_y: np.ndarray,
    saturated_mask: np.ndarray,
) -> tuple[float, float, float]:
    """Locate absorption edge E_edge and select best non-arched linear segment in its neighborhood."""
    edge_ev = _locate_absorption_edge(hv, alpha, tauc_y, saturated_mask)

    valid = (~saturated_mask) & np.isfinite(hv) & np.isfinite(tauc_y)
    if int(np.sum(valid)) < 8:
        valid = np.isfinite(hv) & np.isfinite(tauc_y)

    idx_valid = np.where(valid)[0]
    hv_v = hv[idx_valid]
    ty_v = tauc_y[idx_valid]
    y_max = float(np.max(ty_v)) or 1.0

    # Restrict search strictly to the absorption edge neighborhood (avoids plateau & high-energy interband drift)
    local_mask = (hv_v >= edge_ev - 0.30) & (hv_v <= edge_ev + 0.26) & (ty_v >= 0.015 * y_max) & (ty_v <= 0.94 * y_max)
    local_idx = np.where(local_mask)[0]
    if len(local_idx) < 8:
        local_idx = np.where((hv_v >= edge_ev - 0.40) & (hv_v <= edge_ev + 0.45) & (ty_v >= 0.015 * y_max) & (ty_v <= 0.95 * y_max))[0]
    if len(local_idx) < 8:
        local_idx = np.where((ty_v >= 0.06 * y_max) & (ty_v <= 0.92 * y_max))[0]
    if len(local_idx) < 6:
        s0 = max(0, len(hv_v) // 2)
        return float(hv_v[s0]), float(hv_v[-1]), edge_ev

    start_0 = int(local_idx[0])
    end_0 = int(local_idx[-1])
    span_pts = end_0 - start_0 + 1

    # Estimate local max slope for normalization
    dhv = np.maximum(np.diff(hv_v[start_0 : end_0 + 1]), 1e-6)
    max_slope = max(float(np.percentile(np.maximum(np.diff(ty_v[start_0 : end_0 + 1]) / dhv, 0.0), 95)), 1e-9)

    # Multi-scale window lengths: narrow enough to stay off ZnO plateau, wide enough (>=10 pts when available) for stable SE
    min_w = min(10, span_pts) if span_pts >= 10 else max(5, span_pts)
    max_w = min(30, span_pts)
    win_sizes = sorted({w for w in [min_w, int(min_w * 1.4), int((min_w + max_w) / 2), int(max_w * 0.75), max_w] if min_w <= w <= span_pts})

    best_score = -1.0
    best_range = (float(hv_v[start_0]), float(hv_v[end_0]))

    for wl in win_sizes:
        step = max(1, (end_0 - start_0 - wl + 1) // 25)
        for s in range(start_0, end_0 - wl + 2, step):
            e = s + wl - 1
            seg_x = hv_v[s : e + 1]
            seg_y = ty_v[s : e + 1]
            width_ev = float(seg_x[-1] - seg_x[0])
            if width_ev < 0.04 or width_ev > 0.55:
                continue
            fit = linear_fit_with_errors(seg_x, seg_y)
            k = fit["slope"]
            b = fit["intercept"]
            if k <= 0:
                continue
            eg_cand = -b / k
            if not (0.1 <= eg_cand < float(seg_x[-1])):
                continue
            r2 = max(fit["r_squared"], 0.0)
            if r2 < 0.85:
                continue

            # Penalize arched/curved residuals (prevents dragging window onto saturation plateau)
            res = fit["residual"]
            rc = res - float(np.mean(res))
            ss_c = float(np.sum(rc ** 2))
            r2_quad = 0.0
            if ss_c > 1e-18 and len(seg_x) >= 6:
                xn = 2.0 * (seg_x - seg_x[0]) / max(width_ev, 1e-9) - 1.0
                pred_q = np.polyval(np.polyfit(xn, rc, 2), xn)
                r2_quad = max(0.0, 1.0 - float(np.sum((rc - pred_q) ** 2)) / ss_c)

            center_ev = 0.5 * (float(seg_x[0]) + float(seg_x[-1]))
            prox = float(np.exp(-(((center_ev - edge_ev) / 0.22) ** 2)))
            arch_penalty = (1.0 - min(r2_quad, 0.85)) ** 1.6
            slope_norm = min(k / max_slope, 2.0) ** 0.45
            width_bonus = 1.0 + 0.12 * float(np.log(max(len(seg_x), 2)))

            score = (r2 ** 14) * slope_norm * arch_penalty * prox * width_bonus
            if score > best_score:
                best_score = score
                best_range = (float(seg_x[0]), float(seg_x[-1]))

    return best_range[0], best_range[1], edge_ev


def _compute_urbach_energy(hv: np.ndarray, alpha: np.ndarray, edge_ev: float, eg_ev: float) -> UrbachResult | None:
    """Estimate Urbach tail energy Eu = (d ln(alpha) / d hv)^-1 in the sub-bandgap exponential tail."""
    a_max = float(np.max(alpha))
    if a_max <= 1e-12:
        return None
    hi_cut = min(edge_ev, max(eg_ev + 0.05, edge_ev - 0.02))
    lo_cut = max(float(hv[0]), hi_cut - 0.45)
    mask = (hv >= lo_cut) & (hv <= hi_cut) & (alpha > 0.008 * a_max) & (alpha < 0.65 * a_max)
    if int(np.sum(mask)) < 6:
        # Fallback: take 10 positive points just below edge_ev
        below = np.where((hv <= edge_ev) & (alpha > 0.005 * a_max))[0]
        if len(below) < 6:
            return None
        sel = below[-min(14, len(below)) :]
        hv_u = hv[sel]
        ln_a = np.log(alpha[sel])
    else:
        hv_u = hv[mask]
        ln_a = np.log(alpha[mask])

    if len(hv_u) < 6 or float(hv_u[-1] - hv_u[0]) < 0.03:
        return None

    fit = linear_fit_with_errors(hv_u, ln_a)
    k = fit["slope"]
    k_se = fit["slope_se"]
    if k <= 0.1:
        return None
    eu_mev = 1000.0 / k
    eu_se_mev = 1000.0 * k_se / (k ** 2)
    if eu_mev <= 1.0 or eu_mev > 5000.0:
        return None

    return UrbachResult(
        eu_mev=round(float(eu_mev), 2),
        eu_se_mev=round(float(eu_se_mev), 2),
        fit_window_ev=(round(float(hv_u[0]), 3), round(float(hv_u[-1]), 3)),
        r_squared=round(float(fit["r_squared"]), 5),
        rmse=round(float(fit["rmse"]), 5),
        residual=ResidualData(
            x=hv_u.tolist(),
            y=fit["residual"].tolist(),
            x_label="Photon Energy hν / (eV)",
            y_label="ln(α) Residual",
            rmse=float(fit["rmse"]),
        ),
    )


def _run_single_tauc(
    hv: np.ndarray,
    raw_ord: np.ndarray,
    alpha: np.ndarray,
    gamma: float,
    kubelka_munk: bool,
    filename: str,
    tauc_emin: float | None = None,
    tauc_emax: float | None = None,
) -> dict[str, Any]:
    """Compute one Tauc curve, absorption edge, fit window, Eg ± SE, residual, and QC warnings."""
    gamma_val = max(float(gamma), 0.1)
    tauc_y = np.power(np.maximum(alpha * hv, 0.0), 1.0 / gamma_val)
    saturated_mask = np.zeros(len(raw_ord), dtype=bool) if kubelka_munk else (raw_ord > 2.0)

    auto_lo, auto_hi, edge_ev = _auto_tauc_window(hv, alpha, tauc_y, saturated_mask)
    is_manual = tauc_emin is not None and tauc_emax is not None and float(tauc_emax) > float(tauc_emin)
    if is_manual:
        e_lo, e_hi = float(tauc_emin), float(tauc_emax)
    else:
        e_lo, e_hi = auto_lo, auto_hi

    mask = (hv >= e_lo) & (hv <= e_hi)
    if int(np.sum(mask)) < 4:
        mask = np.arange(len(hv)) >= max(0, len(hv) - 15)
        e_lo, e_hi = float(hv[mask][0]), float(hv[mask][-1])

    hv_fit = hv[mask]
    ty_fit = tauc_y[mask]
    lin = linear_fit_with_errors(hv_fit, ty_fit)
    k = lin["slope"]
    k_se = lin["slope_se"]
    b = lin["intercept"]
    b_se = lin["intercept_se"]

    if abs(k) <= 1e-12:
        raise ValueError("Selected Tauc region has near-zero slope; cannot extrapolate Eg.")

    eg = -b / k
    eg_se = float(np.sqrt((b_se / k) ** 2 + (b * k_se / (k ** 2)) ** 2))

    x_extrap = np.linspace(min(eg, float(hv_fit[0])), float(hv_fit[-1]), 60)
    y_extrap = k * x_extrap + b
    y_tauc_label = _format_tauc_ylabel(gamma_val, kubelka_munk)

    panel_warnings: list[QualityWarning] = []
    # 1. Absorbance saturation warning (A > 2.0)
    if np.any(saturated_mask):
        sat_ev = float(hv[np.where(saturated_mask)[0][0]])
        in_window = bool(np.any(saturated_mask[mask]))
        panel_warnings.append(
            QualityWarning(
                code="absorbance_saturation",
                severity="warning",
                title="吸光度可能饱和 (A > 2.0)",
                message=(
                    f"在 hν ≥ {sat_ev:.2f} eV 处吸光度超过 2.0（最大 {float(np.max(raw_ord)):.2f}），"
                    + ("当前拟合窗口已包含饱和点，结果可能偏低。" if in_window else "自动寻窗已尽量避开该平台区，但仍建议核查稀释或改测漫反射。")
                ),
                region=f"≥ {sat_ev:.2f} eV",
                suggestion="溶液样品建议稀释使 A < 1.5；粉末样品建议测漫反射并开启 Kubelka-Munk F(R)。",
            )
        )

    # 2. Possible reflectance input while kubelka_munk is False
    if not kubelka_munk and float(np.max(raw_ord)) > 5.0 and float(np.min(raw_ord)) >= 0.0:
        panel_warnings.append(
            QualityWarning(
                code="possible_reflectance_input",
                severity="warning",
                title="纵轴数值偏大，疑似漫反射 (%R) 或透过率 (%T)",
                message=f"原始 Y 轴最大值达 {float(np.max(raw_ord)):.1f}，若为粉末漫反射谱，不宜直接按吸光度 A 计算 α。",
                suggestion="请在右侧面板开启「漫反射 Kubelka-Munk F(R)」开关。",
            )
        )

    # 3. Window far from absorption edge warning
    win_center = 0.5 * (e_lo + e_hi)
    if abs(win_center - edge_ev) > 0.28:
        panel_warnings.append(
            QualityWarning(
                code="tauc_window_far_from_edge",
                severity="warning",
                title="拟合窗口偏离主吸收边",
                message=(
                    f"当前拟合区间 {e_lo:.2f}–{e_hi:.2f} eV（中心 {win_center:.2f} eV）"
                    f"偏离一阶导数定位的主吸收边 {edge_ev:.2f} eV（偏移 {abs(win_center - edge_ev):.2f} eV），"
                    "即使 R² 很高也可能拟合到了高能带间区或平台区。"
                ),
                region=f"{e_lo:.2f}–{e_hi:.2f} eV",
                suggestion=f"建议将窗口调整至吸收边 {max(hv[0], edge_ev - 0.15):.2f}–{edge_ev + 0.15:.2f} eV 附近重新核验。",
            )
        )

    # 4. Systematic residual shape (e.g. arched residual on ZnO plateau)
    sys_warn = detect_residual_systematics(hv_fit, lin["residual"], context="Tauc 线性区")
    if sys_warn is not None:
        panel_warnings.append(sys_warn)

    return {
        "gamma": gamma_val,
        "eg": eg,
        "eg_se": eg_se,
        "k": k,
        "k_se": k_se,
        "e_lo": e_lo,
        "e_hi": e_hi,
        "edge_ev": edge_ev,
        "lin": lin,
        "hv_fit": hv_fit,
        "tauc_y": tauc_y,
        "x_extrap": x_extrap,
        "y_extrap": y_extrap,
        "y_tauc_label": y_tauc_label,
        "warnings": panel_warnings,
        "series": [
            SeriesData(name=f"{filename} (Tauc Curve)", x=hv.tolist(), y=tauc_y.tolist(), kind="processed"),
            SeriesData(name=f"Linear Extrapolation (Eg={eg:.3f} eV)", x=x_extrap.tolist(), y=y_extrap.tolist(), kind="fit", line_style="dashed"),
        ],
        "residual": ResidualData(
            x=hv_fit.tolist(),
            y=lin["residual"].tolist(),
            x_label="Photon Energy hν / (eV)",
            y_label="Tauc Fit Residual",
            rmse=float(lin["rmse"]),
        ),
    }


def process_spectroscopy(
    files: list[tuple[str, bytes]],
    *,
    sub_type: str = "uvvis",
    smooth_enabled: bool = True,
    smooth_window: int = 11,
    smooth_polyorder: int = 3,
    baseline_method: str = "asls",
    baseline_lam: float = 1e5,
    baseline_p: float = 0.01,
    poly_degree: int = 2,
    prominence_pct: float = 8.0,
    min_distance: float = 15.0,
    max_annotations: int = 12,
    extra_peak_positions: list[float] | None = None,
    ftir_mode: str = "absorbance",
    enable_tauc: bool = True,
    tauc_gamma: float = 0.5,
    compare_transitions: bool = True,
    path_length_cm: float = 1.0,
    kubelka_munk: bool = False,
    tauc_emin: float | None = None,
    tauc_emax: float | None = None,
    enable_sensitivity: bool = True,
    skip_rows: int | None = None,
    ground_truth: dict[str, Any] | None = None,
) -> ModuleProcessResponse:
    """Process UV-Vis (auto absorption-edge Tauc + direct/indirect comparison + Urbach energy), FTIR, and Raman spectra."""
    if not files:
        raise ValueError("No files supplied to Spectroscopy module.")

    pt = parse_tabular_bytes(files[0][0], files[0][1], skip_rows=skip_rows)
    x_raw = pt.data[:, 0]
    y_raw = pt.data[:, 1]
    st = sub_type.lower()

    # Branch 1: UV-Vis Tauc Plot for Optical Band Gap Eg
    if st == "uvvis" and enable_tauc:
        # Support either wavelength (nm, typically > 100) or already-converted photon energy (eV, typically < 15)
        if float(np.median(x_raw)) > 20.0:
            hv = 1239.84198 / np.maximum(x_raw, 1.0)
        else:
            hv = x_raw.astype(float)
        order = np.argsort(hv)
        hv = hv[order]
        y_ord = y_raw[order]

        if kubelka_munk:
            r_frac = y_ord / 100.0 if float(np.max(y_ord)) > 1.5 else y_ord
            r_frac = np.clip(r_frac, 1e-4, 0.9999)
            alpha = ((1.0 - r_frac) ** 2) / (2.0 * r_frac)
        else:
            alpha = 2.302585 * np.maximum(y_ord, 0.0) / max(float(path_length_cm), 1e-6)

        primary = _run_single_tauc(
            hv, y_ord, alpha, tauc_gamma, kubelka_munk, pt.filename, tauc_emin=tauc_emin, tauc_emax=tauc_emax
        )

        # Build side-by-side Direct (γ=0.5) & Indirect (γ=2.0) comparison panels
        comparison_panels: list[TaucComparisonPanel] = []
        if compare_transitions:
            for t_type, g_val, label in (
                ("direct", 0.5, "直接允许跃迁 (γ = 0.5)"),
                ("indirect", 2.0, "间接允许跃迁 (γ = 2.0)"),
            ):
                try:
                    use_manual = abs(float(tauc_gamma) - g_val) < 1e-6
                    res_p = primary if use_manual else _run_single_tauc(
                        hv, y_ord, alpha, g_val, kubelka_munk, pt.filename, tauc_emin=None, tauc_emax=None
                    )
                    comparison_panels.append(
                        TaucComparisonPanel(
                            transition_type=t_type,
                            label=label,
                            gamma=g_val,
                            eg_ev=round(float(res_p["eg"]), 4),
                            eg_se_ev=round(float(res_p["eg_se"]), 4),
                            r_squared=round(float(res_p["lin"]["r_squared"]), 5),
                            rmse=round(float(res_p["lin"]["rmse"]), 5),
                            fit_window_ev=(round(float(res_p["e_lo"]), 3), round(float(res_p["e_hi"]), 3)),
                            edge_ev=round(float(res_p["edge_ev"]), 3),
                            x_label="Photon Energy hν / (eV)",
                            y_label=f"{res_p['y_tauc_label']} / (a.u.)",
                            series=res_p["series"],
                            residual=res_p["residual"],
                            warnings=res_p["warnings"],
                        )
                    )
                except Exception:
                    continue

        urbach = _compute_urbach_energy(hv, alpha, primary["edge_ev"], primary["eg"])

        eg = float(primary["eg"])
        eg_se = float(primary["eg_se"])
        e_lo, e_hi = float(primary["e_lo"]), float(primary["e_hi"])
        edge_ev = float(primary["edge_ev"])
        lin = primary["lin"]
        q_warnings: list[QualityWarning] = list(primary["warnings"])
        sat_mask_primary = np.zeros(len(y_ord), dtype=bool) if kubelka_munk else (y_ord > 2.0)
        sensitivity = (
            sweep_tauc_sensitivity(
                hv,
                primary["tauc_y"],
                sat_mask_primary,
                e_lo=e_lo,
                e_hi=e_hi,
                nominal_eg=eg,
                nominal_fit_se=eg_se,
                nominal_r2=float(lin["r_squared"]),
            )
            if enable_sensitivity
            else None
        )

        gt_comp = None
        if ground_truth and "band_gap_ev" in ground_truth:
            eg_true = float(ground_truth["band_gap_ev"])
            eg_err = abs(eg - eg_true)
            gt_comp = {
                "passed": bool(eg_err < 0.05),
                "Eg_true_eV": eg_true,
                "Eg_measured_eV": round(eg, 4),
                "Eg_abs_error_eV": round(eg_err, 4),
            }

        fit_params = [
            FitParameter(name="Eg_eV", label="Optical Band Gap Eg", value=eg, std_error=eg_se, unit="eV"),
            FitParameter(name="slope", label="Linear Slope k", value=float(primary["k"]), std_error=float(primary["k_se"])),
            FitParameter(name="edge_ev", label="Detected Absorption Edge", value=edge_ev, std_error=0.0, unit="eV"),
            FitParameter(name="tauc_gamma", label="Transition Exponent γ (经验默认值)", value=float(primary["gamma"]), std_error=0.0, is_empirical_default_input=True),
            FitParameter(name="path_length_cm", label="Optical Path Length (经验默认值)", value=float(path_length_cm), std_error=0.0, unit="cm", is_empirical_default_input=True),
        ]
        table_rows: list[dict[str, Any]] = [
            {"Metric": "Band Gap Eg", "Value": round(eg, 4), "Std Error (±1σ)": round(eg_se, 4), "Unit": "eV"},
            {"Metric": "Detected Edge (dY/dE max)", "Value": round(edge_ev, 3), "Std Error (±1σ)": "-", "Unit": "eV"},
            {"Metric": "Fit Window", "Value": f"{e_lo:.2f} – {e_hi:.2f}", "Std Error (±1σ)": "-", "Unit": "eV"},
            {"Metric": "R² (Linear Region)", "Value": round(float(lin["r_squared"]), 6), "Std Error (±1σ)": "-", "Unit": ""},
        ]
        if urbach is not None:
            fit_params.append(
                FitParameter(name="urbach_eu_mev", label="Urbach Tail Energy Eu", value=urbach.eu_mev, std_error=urbach.eu_se_mev, unit="meV")
            )
            table_rows.append(
                {"Metric": "Urbach Energy Eu", "Value": urbach.eu_mev, "Std Error (±1σ)": urbach.eu_se_mev, "Unit": "meV"}
            )

        summary_metrics: dict[str, Any] = {
            "band_gap_ev": round(eg, 4),
            "band_gap_se_ev": round(eg_se, 4),
            "absorption_edge_ev": round(edge_ev, 3),
            "fit_window_ev": [round(e_lo, 3), round(e_hi, 3)],
        }
        if urbach is not None:
            summary_metrics["urbach_energy_mev"] = urbach.eu_mev
            summary_metrics["urbach_energy_se_mev"] = urbach.eu_se_mev

        return ModuleProcessResponse(
            module="spectroscopy",
            sub_type="uvvis",
            title=f"UV-Vis Tauc Plot Band Gap Analysis (Eg = {eg:.3f} ± {eg_se:.3f} eV)",
            x_label="Photon Energy hν / (eV)",
            y_label=f"{primary['y_tauc_label']} / (a.u.)",
            series=primary["series"],
            annotations=[
                PlotAnnotation(x=float(eg), y=0.0, text=f"Eg = {eg:.3f} ± {eg_se:.3f} eV", ax_offset=(28.0, 24.0))
            ],
            fit_report=FitReport(
                model_name="Tauc Linear Edge Extrapolation",
                equation=f"{primary['y_tauc_label']} = k·(hν - Eg)",
                r_squared=float(lin["r_squared"]),
                rmse=float(lin["rmse"]),
                parameters=fit_params,
                residual=primary["residual"],
                summary_metrics=summary_metrics,
            ),
            table_columns=["Metric", "Value", "Std Error (±1σ)", "Unit"],
            table_rows=table_rows,
            provenance=[
                ProvenanceStep(
                    step="uvvis_tauc",
                    parameters={
                        "tauc_gamma": float(primary["gamma"]),
                        "path_length_cm": path_length_cm,
                        "kubelka_munk": kubelka_munk,
                        "compare_transitions": compare_transitions,
                        "absorption_edge_ev": round(edge_ev, 4),
                        "fit_emin": round(e_lo, 4),
                        "fit_emax": round(e_hi, 4),
                    },
                    empirical_defaults=["tauc_gamma", "path_length_cm"],
                )
            ],
            ground_truth_comparison=gt_comp,
            warnings=[f"{w.title}: {w.message}" for w in q_warnings],
            quality_warnings=q_warnings,
            comparison_panels=comparison_panels,
            urbach_energy=urbach,
            sensitivity=sensitivity,
        )

    # Branch 2: Raman / FTIR / UV-Vis Absorption Peak & Baseline Processing
    order = np.argsort(x_raw)
    x_asc = x_raw[order]
    y_ord = y_raw[order]
    q_warnings = []

    is_transmittance = st == "ftir" and (ftir_mode.lower() == "absorbance") and float(np.max(y_ord)) > 2.0
    if is_transmittance:
        y_sig = -np.log10(np.clip(y_ord / 100.0, 1e-4, 1.0))
        y_label = "Absorbance / (a.u.)"
    elif st == "ftir":
        y_sig = y_ord.copy()
        y_label = "Transmittance / (%)"
    elif st == "uvvis":
        y_sig = y_ord.copy()
        y_label = "Absorbance / (a.u.)"
    else:
        y_sig = y_ord.copy()
        y_label = "Raman Intensity / (counts)"

    y_sm = _apply_savgol(y_sig, smooth_window, smooth_polyorder) if smooth_enabled else y_sig.copy()
    bg = compute_baseline(x_asc, y_sm, method=baseline_method, lam=baseline_lam, p=baseline_p, poly_degree=poly_degree)
    y_net = y_sm - bg

    unit_str = " cm⁻¹" if st in {"ftir", "raman"} else " nm"
    neg_warn = detect_negative_net_intensity(x_asc, y_net, unit=unit_str)
    if neg_warn is not None:
        q_warnings.append(neg_warn)

    y_span = float(np.max(y_net) - np.min(y_net)) or 1.0
    dx = float(np.median(np.diff(x_asc))) if len(x_asc) > 1 else 2.0
    min_pts = max(2, int(round(float(min_distance) / max(dx, 1e-6))))
    prom = (float(prominence_pct) / 100.0) * y_span
    pk_idx, _ = find_peaks(y_net, prominence=prom, distance=min_pts)
    if len(pk_idx) == 0:
        pk_idx = np.asarray([int(np.argmax(y_net))], dtype=int)
    pk_list = sorted(int(i) for i in pk_idx[np.argsort(y_net[pk_idx])[::-1][:16]])

    extra_list = [float(v) for v in (extra_peak_positions or [])]
    for ex_pos in extra_list:
        ni = int(np.argmin(np.abs(x_asc - ex_pos)))
        if all(abs(float(x_asc[ni]) - float(x_asc[pi])) > max(dx * 2.5, 2.0) for pi in pk_list):
            pk_list.append(ni)
    pk_idx = np.asarray(sorted(pk_list), dtype=int)

    # Multi-peak Pseudo-Voigt fit for SE and residual plot
    n_pk = len(pk_idx)
    p0: list[float] = []
    lb: list[float] = []
    ub: list[float] = []
    w0 = max(dx * 6.0, 12.0 if st != "uvvis" else 8.0)
    for pi in pk_idx:
        c0 = float(x_asc[pi])
        h0 = max(float(y_net[pi]), 1e-3)
        p0.extend([h0 * w0 * 1.15, c0, w0, 0.25])
        lb.extend([1e-5, c0 - max(25.0, w0), max(dx * 2.0, 1.0), 0.0])
        ub.extend([h0 * w0 * 25.0, c0 + max(25.0, w0), max(w0 * 8.0, 200.0), 1.0])

    multi_spec_pv, multi_spec_jac = make_multi_pv_model_and_jac(n_pk)

    popt, perr, r2, rmse, chi2, resid = nlls_fit_with_errors(
        multi_spec_pv, x_asc, y_net, p0=p0, bounds=(lb, ub), max_nfev=min(4000, max(1500, n_pk * 150)), jac_fn=multi_spec_jac
    )
    y_fit = multi_spec_pv(x_asc, *popt)

    disp = slice(None, None, -1) if st == "ftir" else slice(None)
    x_disp = x_asc[disp]
    x_label = "Wavenumber / (cm^-1)" if st == "ftir" else ("Raman Shift / (cm^-1)" if st == "raman" else "Wavelength / (nm)")

    max_net = max(float(np.max(y_net)), 1e-12)
    table_rows = []
    fit_params = []
    raw_annotations: list[PlotAnnotation] = []
    fitted_centers: list[float] = []
    for j in range(n_pk):
        a, c, w, _ = popt[4 * j : 4 * j + 4]
        _, c_se, w_se, _ = perr[4 * j : 4 * j + 4]
        fitted_centers.append(float(c))
        ni = int(np.argmin(np.abs(x_asc - c)))
        rel_i = float(y_net[ni]) / max_net * 100.0
        table_rows.append({
            "Peak #": j + 1,
            "Position": round(float(c), 2),
            "Position ±SE": round(float(c_se), 3),
            "FWHM": round(float(w), 2),
            "FWHM ±SE": round(float(w_se), 3),
            "Rel Intensity (%)": round(rel_i, 1),
        })
        fit_params.extend([
            FitParameter(name=f"pk{j+1}_pos", label=f"Peak {j+1} Pos", value=float(c), std_error=float(c_se)),
            FitParameter(name=f"pk{j+1}_fwhm", label=f"Peak {j+1} FWHM", value=float(w), std_error=float(w_se)),
        ])
        raw_annotations.append(PlotAnnotation(x=float(c), y=float(y_net[ni]), text=f"{c:.1f}", ax_offset=(0.0, 12.0)))

    missed = detect_missed_peaks(
        x_asc,
        resid,
        fitted_centers,
        min_sep=max(float(min_distance) * 0.6, dx * 3.0),
        z_thresh=3.0,
        max_candidates=10,
        unit=unit_str,
    )
    if missed:
        top_pos = ", ".join(f"{m.x:.1f}{unit_str} ({m.z_score:.1f}σ)" for m in missed[:4])
        q_warnings.append(
            QualityWarning(
                code="missed_peaks_detected",
                severity="warning",
                title=f"漏峰雷达：残差中发现 {len(missed)} 个 >3σ 尖峰",
                message=f"残差中存在未拟合光谱峰：{top_pos}。",
                suggestion="可在下方「漏峰雷达」一键加入拟合，或调低寻峰阈值。",
            )
        )

    sys_warn = detect_residual_systematics(x_asc, resid, context=f"{st.upper()} 多峰拟合")
    if sys_warn is not None and not missed:
        q_warnings.append(sys_warn)

    annotations, ann_warn = layout_non_overlapping_annotations(
        raw_annotations,
        (float(np.min(x_asc)), float(np.max(x_asc))),
        (float(np.min(y_net)), float(np.max(y_net))),
        max_labels=max(1, int(max_annotations)),
    )
    if ann_warn is not None:
        q_warnings.append(ann_warn)

    gt_comp = None
    if ground_truth and "peaks_cm1" in ground_truth:
        true_pks = ground_truth["peaks_cm1"]
        det_pks = [r["Position"] for r in table_rows]
        max_err = max((min(abs(d - tp) for d in det_pks) for tp in true_pks), default=999.0)
        tol = 2.0 if st == "raman" else 4.0
        gt_comp = {
            "passed": bool(max_err < tol),
            "max_peak_error_cm1": round(float(max_err), 3),
            "tolerance_cm1": tol,
        }

    return ModuleProcessResponse(
        module="spectroscopy",
        sub_type=st,
        title=f"{st.upper()} Baseline Correction & Peak Analysis",
        x_label=x_label,
        y_label=y_label,
        invert_x=(st == "ftir"),
        series=[
            SeriesData(name="Processed Raw", x=x_disp.tolist(), y=y_sig[disp].tolist(), kind="raw"),
            SeriesData(name=f"Baseline ({baseline_method})", x=x_disp.tolist(), y=bg[disp].tolist(), kind="baseline", line_style="dashed"),
            SeriesData(name="Baseline Corrected", x=x_disp.tolist(), y=y_net[disp].tolist(), kind="processed"),
            SeriesData(name="Pseudo-Voigt Fit", x=x_disp.tolist(), y=y_fit[disp].tolist(), kind="fit"),
        ],
        annotations=annotations,
        fit_report=FitReport(
            model_name="Multi-Peak Pseudo-Voigt Spectrum Fit",
            equation="I(x) = Σ PV(x; A_i, x_i, FWHM_i, η_i)",
            r_squared=r2,
            rmse=rmse,
            reduced_chi_sq=chi2,
            parameters=fit_params,
            residual=ResidualData(x=x_disp.tolist(), y=resid[disp].tolist(), x_label=x_label, y_label="Residual", rmse=rmse),
            summary_metrics={"n_peaks": n_pk, "n_missed_peaks": len(missed), "r_squared": r2, "rmse": rmse},
        ),
        table_columns=["Peak #", "Position", "Position ±SE", "FWHM", "FWHM ±SE", "Rel Intensity (%)"],
        table_rows=table_rows,
        provenance=[
            ProvenanceStep(
                step="spectroscopy_processing",
                parameters={
                    "sub_type": st,
                    "smooth_enabled": smooth_enabled,
                    "smooth_window": smooth_window,
                    "baseline_method": baseline_method,
                    "baseline_lam": baseline_lam,
                    "baseline_p": baseline_p,
                    "prominence_pct": prominence_pct,
                    "extra_peak_positions": extra_list,
                    "ftir_mode": ftir_mode,
                },
                empirical_defaults=[],
            )
        ],
        ground_truth_comparison=gt_comp,
        warnings=[f"{w.title}: {w.message}" for w in q_warnings],
        quality_warnings=q_warnings,
        missed_peaks=missed,
    )
