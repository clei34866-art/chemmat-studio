from __future__ import annotations

from typing import Any
import warnings
import numpy as np
from scipy.signal import find_peaks, peak_widths, savgol_filter

from app.core.baseline import compute_baseline
from app.core.diagnostics import (
    detect_missed_peaks,
    detect_negative_net_intensity,
    detect_residual_systematics,
    layout_non_overlapping_annotations,
)
from app.core.fitting import make_multi_pv_model_and_jac, nlls_fit_with_errors, pseudo_voigt
from app.core.parser import parse_tabular_bytes
from app.core.sensitivity import sweep_xrd_baseline_sensitivity
from app.core.williamson_hall import compute_williamson_hall
from app.schemas.models import (
    FitParameter,
    FitReport,
    ModuleProcessResponse,
    PlotAnnotation,
    ProvenanceStep,
    QualityWarning,
    ResidualData,
    SeriesData,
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


def process_xrd(
    files: list[tuple[str, bytes]],
    *,
    smooth_enabled: bool = True,
    smooth_window: int = 7,
    smooth_polyorder: int = 3,
    baseline_method: str = "asls",
    baseline_lam: float = 1e6,
    baseline_p: float = 0.002,
    poly_degree: int = 3,
    snip_window: int = 25,
    display_mode: str = "overlay",
    stack_offset_pct: float = 25.0,
    prominence_pct: float = 3.0,
    min_distance_deg: float = 0.5,
    max_peaks: int = 30,
    max_annotations: int = 12,
    extra_peak_positions: list[float] | None = None,
    excluded_peak_positions: list[float] | None = None,
    wavelength_angstrom: float = 1.5406,
    k_factor: float = 0.89,
    instrumental_fwhm_deg: float = 0.0,
    instrumental_method: str = "gaussian",
    cif_reference_peaks: list[dict[str, Any]] | None = None,
    enable_sensitivity: bool = True,
    skip_rows: int | None = None,
    ground_truth: dict[str, Any] | None = None,
) -> ModuleProcessResponse:
    """Process powder XRD patterns: smoothing, baseline, peak table, Pseudo-Voigt fit, missed-peak radar, QC warnings, and Scherrer size."""
    if not files:
        raise ValueError("No files supplied to XRD module.")

    parsed = [parse_tabular_bytes(fn, content, skip_rows=skip_rows) for fn, content in files]
    series_out: list[SeriesData] = []
    q_warnings: list[QualityWarning] = []

    primary_x: np.ndarray | None = None
    primary_net: np.ndarray | None = None
    primary_bg: np.ndarray | None = None
    primary_raw: np.ndarray | None = None

    processed_patterns: list[tuple[str, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    max_span = 1.0
    for pt in parsed:
        x = pt.data[:, 0]
        y_raw = pt.data[:, 1]
        order = np.argsort(x)
        x = x[order]
        y_raw = y_raw[order]
        y_sm = _apply_savgol(y_raw, smooth_window, smooth_polyorder) if smooth_enabled else y_raw.copy()
        bg = compute_baseline(
            x,
            y_sm,
            method=baseline_method,
            lam=baseline_lam,
            p=baseline_p,
            poly_degree=poly_degree,
            snip_window=snip_window,
        )
        y_net = y_sm - bg
        max_span = max(max_span, float(np.max(y_net) - np.min(y_net)))
        processed_patterns.append((pt.filename, x, y_raw, bg, y_net))

    mode_low = display_mode.lower()
    for idx, (fname, x, y_raw, bg, y_net) in enumerate(processed_patterns):
        offset = idx * (float(stack_offset_pct) / 100.0) * max_span if mode_low == "stacked" else 0.0
        if idx == 0:
            primary_x, primary_raw, primary_bg, primary_net = x, y_raw, bg, y_net
            if mode_low == "overlay":
                series_out.append(SeriesData(name=f"{fname} (Raw)", x=x.tolist(), y=y_raw.tolist(), kind="raw"))
                if baseline_method.lower() != "none":
                    series_out.append(
                        SeriesData(name=f"{fname} (Baseline)", x=x.tolist(), y=bg.tolist(), kind="baseline", line_style="dashed")
                    )
        series_out.append(
            SeriesData(
                name=fname if len(processed_patterns) > 1 else f"{fname} (Net)",
                x=x.tolist(),
                y=(y_net + offset).tolist(),
                z=[float(idx)] * len(x) if mode_low == "waterfall_3d" else None,
                kind="processed",
            )
        )

    assert primary_x is not None and primary_net is not None and primary_raw is not None and primary_bg is not None
    primary_unsmoothed_net = primary_raw - primary_bg

    # QC 1: Negative net intensity (baseline overfitting into peak feet)
    neg_warn = detect_negative_net_intensity(primary_x, primary_unsmoothed_net, unit="°")
    if neg_warn is not None:
        q_warnings.append(neg_warn)

    y_span = float(np.max(primary_net) - np.min(primary_net)) or 1.0
    dx = float(np.median(np.diff(primary_x))) if len(primary_x) > 1 else 0.05
    min_dist_deg_clamped = max(float(min_distance_deg), dx * 2.0)
    min_dist_pts = max(2, int(round(min_dist_deg_clamped / max(dx, 1e-6))))
    prom = (float(prominence_pct) / 100.0) * y_span

    peak_idx, _ = find_peaks(primary_net, prominence=prom, distance=min_dist_pts)
    if len(peak_idx) == 0:
        peak_idx = np.asarray([int(np.argmax(primary_net))], dtype=int)

    max_pk_cap = max(1, min(int(max_peaks), 60))
    peak_idx = peak_idx[np.argsort(primary_net[peak_idx])[::-1][:max_pk_cap]]
    peak_idx_list: list[int] = sorted(int(i) for i in peak_idx)

    # Merge user-added peaks from Missed-Peak Radar
    extra_list = [float(v) for v in (extra_peak_positions or [])]
    for ex_pos in extra_list:
        ni = int(np.argmin(np.abs(primary_x - ex_pos)))
        lo_s = max(0, ni - 2)
        hi_s = min(len(primary_net), ni + 3)
        ni = lo_s + int(np.argmax(primary_net[lo_s:hi_s]))
        if all(abs(float(primary_x[ni]) - float(primary_x[pi])) > max(0.15, dx * 2.5) for pi in peak_idx_list):
            peak_idx_list.append(ni)

    # Filter user-excluded peaks if provided
    excl_list = [float(v) for v in (excluded_peak_positions or [])]
    if excl_list:
        peak_idx_list = [
            pi for pi in peak_idx_list
            if all(abs(float(primary_x[pi]) - ep) > 0.25 for ep in excl_list)
        ]
        if not peak_idx_list:
            peak_idx_list = [int(np.argmax(primary_net))]

    peak_idx = np.asarray(sorted(peak_idx_list), dtype=int)

    # Estimate local FWHM for each peak so initial guess matches narrow or broad peaks
    default_w_pts = 0.35 / max(dx, 1e-6)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            est_widths_pts, _, _, _ = peak_widths(np.maximum(primary_net, 0.0), peak_idx, rel_height=0.5)
        est_widths_pts = np.where(est_widths_pts > 0.5, est_widths_pts, default_w_pts)
    except Exception:
        est_widths_pts = np.full(len(peak_idx), default_w_pts)

    n_pk = len(peak_idx)
    peak_centers_init = [float(primary_x[pi]) for pi in peak_idx]
    p0: list[float] = []
    lb: list[float] = []
    ub: list[float] = []
    for k_i, pi in enumerate(peak_idx):
        c0 = peak_centers_init[k_i]
        h0 = max(float(primary_unsmoothed_net[pi]), float(primary_net[pi]), 1.0)
        w_est = float(est_widths_pts[k_i]) * dx
        w0 = float(np.clip(w_est, 0.08, 2.0))
        a0 = h0 * w0 * 1.15
        # Tight adaptive center bound prevents adjacent overlapping peaks from merging onto one peak
        if n_pk > 1:
            nearest_nbr = min(abs(c0 - oc) for j_o, oc in enumerate(peak_centers_init) if j_o != k_i)
            c_tol = float(np.clip(0.45 * nearest_nbr, 0.08, 0.65))
        else:
            c_tol = 0.8
        p0.extend([a0, c0, w0, 0.3])
        lb.extend([1e-3, c0 - c_tol, max(0.03, dx * 1.5), 0.0])
        ub.extend([max(h0 * 25.0, 100.0), c0 + c_tol, 5.0, 1.0])

    multi_pv, multi_pv_jac = make_multi_pv_model_and_jac(n_pk)

    max_nfev = min(4000, max(1200, n_pk * 150))
    popt, perr, r2, rmse, chi2, resid = nlls_fit_with_errors(
        multi_pv, primary_x, primary_unsmoothed_net, p0=p0, bounds=(lb, ub), max_nfev=max_nfev, jac_fn=multi_pv_jac
    )
    y_fit = multi_pv(primary_x, *popt)
    if mode_low == "overlay":
        series_out.append(SeriesData(name="Multi-Peak Pseudo-Voigt Fit", x=primary_x.tolist(), y=y_fit.tolist(), kind="fit"))

    lambda_nm = float(wavelength_angstrom) / 10.0
    max_int = max(float(np.max(primary_net)), 1e-12)
    table_columns = [
        "Peak #",
        "2θ (°)",
        "2θ ±SE",
        "d-spacing (Å)",
        "I/I0 (%)",
        "FWHM (°)",
        "FWHM ±SE",
        "D_Scherrer (nm)",
        "D ±SE (nm)",
        "质量标记",
    ]
    table_rows: list[dict[str, Any]] = []
    fit_params: list[FitParameter] = [
        FitParameter(name="k_factor", label="Scherrer K (经验默认值)", value=float(k_factor), std_error=0.0, is_empirical_default_input=True),
        FitParameter(name="wavelength_angstrom", label="X-ray λ (经验默认值)", value=float(wavelength_angstrom), std_error=0.0, unit="Å", is_empirical_default_input=True),
        FitParameter(name="instrumental_fwhm_deg", label="Instrument β_inst (经验默认值)", value=float(instrumental_fwhm_deg), std_error=0.0, unit="°", is_empirical_default_input=True),
    ]
    raw_annotations: list[PlotAnnotation] = []
    d_values: list[float] = []
    fitted_centers: list[float] = []
    fitted_fwhms: list[float] = []
    fitted_d_ses: list[float] = []

    for j in range(n_pk):
        a, c, w, eta = popt[4 * j : 4 * j + 4]
        a_se, c_se, w_se, _ = perr[4 * j : 4 * j + 4]
        fitted_centers.append(float(c))
        fitted_fwhms.append(float(w))

        theta_rad = float(np.radians(c / 2.0))
        sin_t = max(float(np.sin(theta_rad)), 1e-8)
        cos_t = max(float(np.cos(theta_rad)), 1e-8)
        d_ang = float(wavelength_angstrom) / (2.0 * sin_t)

        if instrumental_method.lower() == "linear":
            beta_corr_deg = max(float(w) - float(instrumental_fwhm_deg), 1e-4)
            beta_corr_se_deg = float(w_se)
        else:
            diff_sq = float(w) ** 2 - float(instrumental_fwhm_deg) ** 2
            beta_corr_deg = float(np.sqrt(max(diff_sq, 1e-6)))
            beta_corr_se_deg = float(w * w_se / max(beta_corr_deg, 1e-6))

        beta_corr_rad = float(np.radians(beta_corr_deg))
        d_nm = (float(k_factor) * lambda_nm) / (beta_corr_rad * cos_t)
        d_nm_se = d_nm * (beta_corr_se_deg / max(beta_corr_deg, 1e-6))
        d_values.append(d_nm)
        fitted_d_ses.append(d_nm_se)

        nearest_i = int(np.argmin(np.abs(primary_x - c)))
        rel_i = float(primary_net[nearest_i]) / max_int * 100.0

        table_rows.append({
            "Peak #": j + 1,
            "2θ (°)": round(float(c), 4),
            "2θ ±SE": round(float(c_se), 4),
            "d-spacing (Å)": round(d_ang, 4),
            "I/I0 (%)": round(rel_i, 1),
            "FWHM (°)": round(float(w), 4),
            "FWHM ±SE": round(float(w_se), 4),
            "D_Scherrer (nm)": round(float(d_nm), 2),
            "D ±SE (nm)": round(float(d_nm_se), 2),
            "质量标记": "正常",
        })

        fit_params.extend([
            FitParameter(name=f"peak_{j+1}_2theta", label=f"Peak {j+1} 2θ", value=float(c), std_error=float(c_se), unit="°"),
            FitParameter(name=f"peak_{j+1}_fwhm", label=f"Peak {j+1} FWHM", value=float(w), std_error=float(w_se), unit="°"),
            FitParameter(name=f"peak_{j+1}_D", label=f"Peak {j+1} D_Scherrer", value=float(d_nm), std_error=float(d_nm_se), unit="nm"),
        ])

        if mode_low != "waterfall_3d":
            raw_annotations.append(
                PlotAnnotation(
                    x=float(c),
                    y=float(primary_net[nearest_i]),
                    text=f"{c:.2f}° ({d_nm:.1f} nm)",
                    ax_offset=(0.0, 14.0),
                )
            )

    # Flag suspicious overlapping/broad/high-SE peaks in table and QC warnings
    median_fwhm = float(np.median(fitted_fwhms)) if fitted_fwhms else 0.3
    suspect_peaks: list[str] = []
    for j in range(n_pk):
        flags: list[str] = []
        w_j = fitted_fwhms[j]
        d_j = d_values[j]
        se_j = fitted_d_ses[j]
        if n_pk >= 3 and w_j > max(2.2 * median_fwhm, 0.8):
            flags.append("宽峰/疑似重叠")
        if d_j > 0 and se_j / d_j > 0.25:
            flags.append("误差过大")
        if n_pk > 1:
            for k_o in range(n_pk):
                if k_o != j and abs(fitted_centers[j] - fitted_centers[k_o]) < 0.75 * (w_j + fitted_fwhms[k_o]):
                    if "邻峰重叠" not in flags:
                        flags.append("邻峰重叠")
        if flags:
            table_rows[j]["质量标记"] = " / ".join(flags)
            suspect_peaks.append(f"{fitted_centers[j]:.2f}° ({d_j:.1f} nm)")

    if suspect_peaks:
        q_warnings.append(
            QualityWarning(
                code="xrd_overlapping_or_suspect_peaks",
                severity="warning",
                title="检测到重叠峰或异常展宽峰",
                message=f"以下峰存在重叠或半高宽异常，单峰 Scherrer 尺寸可信度较低：{', '.join(suspect_peaks[:5])}。",
                suggestion="建议关注峰表「质量标记」列，必要时手动拆峰或用孤立主峰计算晶粒尺寸。",
            )
        )

    # QC 2: Instrumental broadening not subtracted
    if float(instrumental_fwhm_deg) <= 1e-9:
        q_warnings.append(
            QualityWarning(
                code="xrd_no_instrumental_broadening",
                severity="info",
                title="未扣除仪器展宽 (β_inst = 0)",
                message="当前 β_inst 设为 0°，所得 Scherrer 尺寸为表观下限值；对高结晶样品可能显著偏小。",
                suggestion="建议输入 Si / LaB6 标样测得的仪器展宽 β_inst（°）后重算。",
            )
        )

    # QC 3: Large crystallite-size dispersion across peaks (possible multi-phase or microstrain)
    reliable_d = [d_values[j] for j in range(n_pk) if table_rows[j]["质量标记"] == "正常" and d_values[j] > 0]
    if len(reliable_d) >= 3:
        d_min, d_max = min(reliable_d), max(reliable_d)
        if d_max / max(d_min, 1e-6) >= 2.0:
            q_warnings.append(
                QualityWarning(
                    code="xrd_size_dispersion",
                    severity="warning",
                    title="各峰 Scherrer 尺寸分散较大",
                    message=f"各主峰尺寸跨度 {d_min:.1f}–{d_max:.1f} nm（比值 {d_max/d_min:.1f}×），可能存在多相共存、各向异性晶粒或晶格微应变。",
                    suggestion="单峰 Scherrer 忽略微应变，建议分峰/分晶面报告，或后续结合 Williamson–Hall 分析。",
                )
            )

    # QC 4: Missed-peak radar on residual (>3σ spikes)
    missed = detect_missed_peaks(
        primary_x,
        resid,
        fitted_centers,
        min_sep=max(0.35, min_dist_deg_clamped * 0.8),
        z_thresh=3.0,
        max_candidates=12,
        unit="°",
    )
    if missed:
        top_pos = ", ".join(f"{m.x:.2f}° ({m.z_score:.1f}σ)" for m in missed[:5])
        q_warnings.append(
            QualityWarning(
                code="missed_peaks_detected",
                severity="warning",
                title=f"漏峰雷达：残差中发现 {len(missed)} 个 >3σ 尖峰",
                message=f"残差中仍残留显著衍射峰：{top_pos}{' 等' if len(missed) > 5 else ''}，可能是 R² 偏低的主要原因。",
                suggestion="可在下方「漏峰雷达」中一键加入拟合，或适当调低「寻峰显著性阈值 (%)」。",
            )
        )

    # QC 5: Residual systematic structure (only when no obvious missed peaks already explain it, or still report if severe)
    res_sys_warn = detect_residual_systematics(primary_x, resid, context="XRD 多峰拟合")
    if res_sys_warn is not None and not missed:
        q_warnings.append(res_sys_warn)

    # Non-overlapping annotation layout
    annotations: list[PlotAnnotation] = []
    if raw_annotations:
        annotations, ann_warn = layout_non_overlapping_annotations(
            raw_annotations,
            (float(np.min(primary_x)), float(np.max(primary_x))),
            (float(np.min(primary_net)), float(np.max(primary_net))),
            max_labels=max(1, int(max_annotations)),
        )
        if ann_warn is not None:
            q_warnings.append(ann_warn)

    mean_d = float(np.mean(d_values)) if d_values else 0.0
    # Optional user-supplied CIF theoretical Bragg reference sticks (zero built-in cards!)
    if cif_reference_peaks and mode_low != "waterfall_3d":
        stick_x: list[float] = []
        stick_y: list[float] = []
        scale_ref = 0.35 * max_int
        for rp in cif_reference_peaks[:60]:
            try:
                tt_r = float(rp["two_theta_deg"])
                rel_r = float(rp.get("rel_intensity_pct", 50.0)) / 100.0
                if float(primary_x[0]) <= tt_r <= float(primary_x[-1]):
                    stick_x.extend([tt_r, tt_r, tt_r])
                    stick_y.extend([0.0, -scale_ref * rel_r, 0.0])
            except (KeyError, TypeError, ValueError):
                continue
        if stick_x:
            series_out.append(
                SeriesData(
                    name="User CIF Theoretical Peaks",
                    x=stick_x,
                    y=stick_y,
                    kind="reference",
                    line_style="solid",
                )
            )

    # Williamson-Hall multi-peak crystallite size & microstrain joint analysis
    wh_result = compute_williamson_hall(
        fitted_centers,
        fitted_fwhms,
        wavelength_angstrom=wavelength_angstrom,
        k_factor=k_factor,
        instrumental_fwhm_deg=instrumental_fwhm_deg,
        instrumental_method=instrumental_method,
        suspect_flags=[str(r.get("质量标记", "正常")) for r in table_rows],
    )
    summary_metrics: dict[str, Any] = {
        "n_peaks": n_pk,
        "n_missed_peaks": len(missed),
        "mean_crystallite_size_nm": round(mean_d, 3),
        "r_squared": r2,
        "rmse": rmse,
    }
    if wh_result is not None:
        summary_metrics["williamson_hall"] = wh_result

    fit_report = FitReport(
        model_name="Multi-Peak Pseudo-Voigt + Scherrer & Williamson-Hall",
        equation="D = K·λ / (β_corr · cosθ); β·cosθ = Kλ/D_WH + 4ε·sinθ",
        r_squared=r2,
        rmse=rmse,
        reduced_chi_sq=chi2,
        parameters=fit_params,
        residual=ResidualData(
            x=primary_x.tolist(),
            y=resid.tolist(),
            x_label="2θ / (°)",
            y_label="Residual (Counts)",
            rmse=rmse,
        ),
        summary_metrics=summary_metrics,
    )

    gt_comp: dict[str, Any] | None = None
    if ground_truth:
        true_peaks = ground_truth.get("peaks_2theta", [])
        detected_peaks = [r["2θ (°)"] for r in table_rows]
        max_pk_err = (
            max((min(abs(d - tp) for d in detected_peaks) for tp in true_peaks), default=0.0)
            if (true_peaks and detected_peaks)
            else 999.0
        )
        d_true = float(ground_truth.get("crystallite_size_nm", 0.0))
        d_rel_err = abs(mean_d - d_true) / d_true if d_true > 0 else 0.0
        gt_comp = {
            "passed": bool(max_pk_err < 0.05 and d_rel_err < 0.05),
            "max_peak_pos_error_deg": round(float(max_pk_err), 4),
            "crystallite_size_true_nm": d_true,
            "crystallite_size_measured_nm": round(mean_d, 3),
            "crystallite_size_rel_error_pct": round(d_rel_err * 100.0, 3),
        }

    # Selection sensitivity sweep around strongest fitted peak across feasible baselines
    sensitivity = None
    if enable_sensitivity and table_rows and primary_raw is not None:
        best_j = max(range(len(table_rows)), key=lambda idx_j: float(table_rows[idx_j]["I/I0 (%)"]))
        sensitivity = sweep_xrd_baseline_sensitivity(
            primary_x,
            primary_raw,
            peak_center=fitted_centers[best_j],
            peak_fwhm_init=fitted_fwhms[best_j],
            nominal_size_nm=d_values[best_j],
            nominal_size_se=fitted_d_ses[best_j],
            wavelength_angstrom=wavelength_angstrom,
            k_factor=k_factor,
            instrumental_fwhm_deg=instrumental_fwhm_deg,
            instrumental_method=instrumental_method,
        )

    return ModuleProcessResponse(
        module="xrd",
        sub_type=mode_low,
        title="Powder XRD Analysis & Scherrer Crystallite Size",
        x_label="2θ / (°)",
        y_label="Intensity / (counts)",
        plot_mode="waterfall_3d" if mode_low == "waterfall_3d" else "2d",
        series=series_out,
        annotations=annotations,
        fit_report=fit_report,
        table_columns=table_columns,
        table_rows=table_rows,
        provenance=[
            ProvenanceStep(
                step="xrd_processing",
                parameters={
                    "smooth_enabled": smooth_enabled,
                    "smooth_window": smooth_window,
                    "smooth_polyorder": smooth_polyorder,
                    "baseline_method": baseline_method,
                    "baseline_lam": baseline_lam,
                    "baseline_p": baseline_p,
                    "display_mode": display_mode,
                    "prominence_pct": prominence_pct,
                    "min_distance_deg": min_distance_deg,
                    "max_peaks": max_peaks,
                    "max_annotations": max_annotations,
                    "extra_peak_positions": extra_list,
                    "wavelength_angstrom": wavelength_angstrom,
                    "k_factor": k_factor,
                    "instrumental_fwhm_deg": instrumental_fwhm_deg,
                    "instrumental_method": instrumental_method,
                },
                empirical_defaults=["wavelength_angstrom", "k_factor", "instrumental_fwhm_deg"],
            )
        ],
        ground_truth_comparison=gt_comp,
        warnings=[f"{w.title}: {w.message}" for w in q_warnings],
        quality_warnings=q_warnings,
        missed_peaks=missed,
        sensitivity=sensitivity,
    )
