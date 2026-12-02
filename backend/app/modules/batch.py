from __future__ import annotations

from typing import Any
import numpy as np

from app.core.diagnostics import detect_residual_systematics
from app.core.fitting import linear_fit_with_errors
from app.modules.contact_angle import process_contact_angle
from app.modules.electrochem import process_electrochem
from app.modules.sem import process_sem
from app.modules.spectroscopy import process_spectroscopy
from app.modules.thermal import process_thermal
from app.modules.xps import process_xps
from app.modules.xrd import process_xrd
from app.modules.xy import process_xy
from app.schemas.models import (
    BatchPointResult,
    BatchTrendResponse,
    FitParameter,
    FitReport,
    ModuleName,
    ModuleProcessResponse,
    PlotAnnotation,
    ProvenanceStep,
    QualityWarning,
    ResidualData,
    SeriesData,
)


MODULE_ALLOWED_PARAMS: dict[str, set[str]] = {
    "xy": {
        "x_col", "y_col", "normalize", "y_offset_step", "enable_linear_fit",
        "fit_xmin", "fit_xmax", "fit_series_index", "x_label_override",
        "y_label_override", "enable_sensitivity", "skip_rows", "delimiter",
    },
    "xrd": {
        "smooth_enabled", "smooth_window", "smooth_polyorder", "baseline_method",
        "baseline_lam", "baseline_p", "poly_degree", "snip_window", "display_mode",
        "stack_offset_pct", "prominence_pct", "min_distance_deg", "max_peaks",
        "max_annotations", "extra_peak_positions", "excluded_peak_positions",
        "wavelength_angstrom", "k_factor", "instrumental_fwhm_deg", "instrumental_method",
        "enable_sensitivity", "skip_rows",
    },
    "xps": {
        "auto_charge_correct", "ref_be_ev", "manual_shift_ev", "charge_search_min",
        "charge_search_max", "bg_method", "bg_emin", "bg_emax", "shirley_tol",
        "shirley_max_iter", "n_peaks", "peak_specs", "extra_peak_positions",
        "max_annotations", "fwhm_min", "fwhm_max", "eta_fixed", "rsf_entries",
        "enable_sensitivity", "skip_rows",
    },
    "contact_angle": {
        "threshold_mode", "manual_threshold", "blur_kernel", "auto_baseline",
        "baseline_y", "baseline_tilt_deg", "fit_model", "poly_order", "edge_band_px",
    },
    "electrochem": {
        "sub_type", "active_mass_mg", "current_ma", "scan_rate_mv_s",
        "potential_window_v", "cv_prominence_pct", "circuit_model",
        "initial_params", "bounds_override", "enable_sensitivity", "skip_rows",
    },
    "spectroscopy": {
        "sub_type", "smooth_enabled", "smooth_window", "smooth_polyorder",
        "baseline_method", "baseline_lam", "baseline_p", "poly_degree",
        "prominence_pct", "min_distance", "max_annotations", "extra_peak_positions",
        "ftir_mode", "enable_tauc", "tauc_gamma", "compare_transitions",
        "path_length_cm", "kubelka_munk", "tauc_emin", "tauc_emax",
        "enable_sensitivity", "skip_rows",
    },
    "thermal": {
        "sub_type", "smooth_window", "smooth_polyorder", "heating_rate_c_min",
        "endo_direction", "baseline_method", "baseline_lam", "baseline_p",
        "prominence_pct", "min_distance_c", "enable_sensitivity", "skip_rows",
    },
    "sem": {
        "scale_nm_per_px", "scale_bar_nm", "scale_bar_px", "particle_polarity",
        "threshold_mode", "manual_threshold", "blur_kernel", "watershed_split",
        "watershed_min_dist_px", "min_diam_px", "max_diam_px", "min_circularity",
        "exclude_bottom_pct", "dist_model", "n_bins", "enable_sensitivity",
    },
}


def run_single_module(module: ModuleName, filename: str, content: bytes, params: dict[str, Any]) -> ModuleProcessResponse:
    allowed = MODULE_ALLOWED_PARAMS.get(module, set())
    filtered = {k: v for k, v in params.items() if k in allowed}
    if module == "xy":
        return process_xy([(filename, content)], **filtered)
    if module == "xrd":
        return process_xrd([(filename, content)], **filtered)
    if module == "xps":
        return process_xps([(filename, content)], **filtered)
    if module == "contact_angle":
        return process_contact_angle(content, filename=filename, **filtered)
    if module == "electrochem":
        return process_electrochem([(filename, content)], **filtered)
    if module == "spectroscopy":
        return process_spectroscopy([(filename, content)], **filtered)
    if module == "thermal":
        return process_thermal([(filename, content)], **filtered)
    if module == "sem":
        return process_sem(content, filename=filename, **filtered)
    raise ValueError(f"Unsupported module: {module}")


def extract_primary_metric(
    resp: ModuleProcessResponse,
    metric_key: str = "auto",
) -> tuple[str, str, str, float, float, float]:
    """Return (metric_key, metric_label, unit, value, fit_se, selection_se)."""
    key = (metric_key or "auto").strip()
    fit = resp.fit_report
    sm = fit.summary_metrics if fit else {}
    sens = resp.sensitivity

    def _sens_se(expected_key: str) -> float:
        if sens is not None and (sens.metric_name == expected_key or expected_key == "auto"):
            return float(sens.selection_se)
        return 0.0

    mod = resp.module
    if mod == "spectroscopy":
        if (key in {"auto", "band_gap_ev"}) and "band_gap_ev" in sm:
            val = float(sm["band_gap_ev"])
            fse = float(sm.get("band_gap_se_ev", 0.0))
            return "band_gap_ev", "光学带隙 Eg", "eV", val, fse, _sens_se("band_gap_ev")
        if key == "urbach_energy_mev" and resp.urbach_energy is not None:
            return "urbach_energy_mev", "Urbach 尾能 Eu", "meV", float(resp.urbach_energy.eu_mev), float(resp.urbach_energy.eu_se_mev), 0.0
        if resp.table_rows:
            best = max(resp.table_rows, key=lambda r: float(r.get("Rel Intensity (%)", 0.0)))
            return (
                "primary_peak_pos",
                "主峰位置",
                "cm⁻¹" if resp.sub_type in {"raman", "ftir"} else "nm",
                float(best["Position"]),
                float(best.get("Position ±SE", 0.0) or 0.0),
                0.0,
            )

    if mod == "xrd":
        if resp.table_rows:
            best = max(resp.table_rows, key=lambda r: float(r.get("I/I0 (%)", 0.0)))
            if key in {"auto", "primary_crystallite_size_nm"}:
                return (
                    "primary_crystallite_size_nm",
                    "主峰 Scherrer 晶粒尺寸 D",
                    "nm",
                    float(best["D_Scherrer (nm)"]),
                    float(best.get("D ±SE (nm)", 0.0) or 0.0),
                    _sens_se("primary_crystallite_size_nm"),
                )
            if key == "primary_peak_2theta":
                return (
                    "primary_peak_2theta",
                    "主峰衍射角 2θ",
                    "°",
                    float(best["2θ (°)"]),
                    float(best.get("2θ ±SE", 0.0) or 0.0),
                    0.0,
                )
            if key == "mean_crystallite_size_nm" and "mean_crystallite_size_nm" in sm:
                return (
                    "mean_crystallite_size_nm",
                    "平均 Scherrer 晶粒尺寸 D_mean",
                    "nm",
                    float(sm["mean_crystallite_size_nm"]),
                    0.0,
                    _sens_se("primary_crystallite_size_nm"),
                )

    if mod == "xps":
        if resp.table_rows:
            best = max(resp.table_rows, key=lambda r: float(r.get("Area (%)", r.get("Area", 0.0)) or 0.0))
            if key in {"auto", "primary_peak_be_ev"}:
                return (
                    "primary_peak_be_ev",
                    "主峰结合能 BE",
                    "eV",
                    float(best["Position (eV)"]),
                    float(best.get("Pos ±SE", 0.0) or 0.0),
                    _sens_se("primary_peak_be_ev"),
                )
            if key == "primary_peak_fwhm_ev":
                return (
                    "primary_peak_fwhm_ev",
                    "主峰半高宽 FWHM",
                    "eV",
                    float(best["FWHM (eV)"]),
                    float(best.get("FWHM ±SE", 0.0) or 0.0),
                    0.0,
                )

    if mod == "xy":
        if key in {"auto", "slope"} and "slope" in sm:
            return "slope", "线性拟合斜率 k", "", float(sm["slope"]), float(sm.get("slope_se", 0.0)), _sens_se("slope")
        if key == "intercept" and "intercept" in sm:
            return "intercept", "线性拟合截距 b", "", float(sm["intercept"]), float(sm.get("intercept_se", 0.0)), 0.0

    if mod == "electrochem":
        if resp.sub_type == "eis" and fit:
            target = key if (key != "auto" and key in sm) else ("Rct" if "Rct" in sm else ("R2" if "R2" in sm else "Rs"))
            p_match = next((p for p in fit.parameters if p.name == target), None)
            val = float(sm.get(target, p_match.value if p_match else 0.0))
            fse = float(p_match.std_error) if p_match else 0.0
            return target, f"等效电路元件 {target}", p_match.unit if p_match else "Ω", val, fse, _sens_se(target)
        if "specific_capacitance_F_g" in sm:
            return "specific_capacitance_F_g", "比电容 C_s", "F/g", float(sm["specific_capacitance_F_g"]), 0.0, 0.0
        if "capacity_retention_pct" in sm:
            return "capacity_retention_pct", "容量保持率", "%", float(sm["capacity_retention_pct"]), 0.0, 0.0

    if mod == "contact_angle":
        if "mean_angle_deg" in sm:
            return "contact_angle_mean_deg", "平均接触角 θ", "°", float(sm["mean_angle_deg"]), float(sm.get("mean_angle_se_deg", 0.0)), 0.0
        if fit and fit.parameters:
            p0 = fit.parameters[0]
            return "contact_angle_mean_deg", "接触角 θ", "°", float(p0.value), float(p0.std_error), 0.0

    if mod == "thermal":
        if resp.sub_type == "dsc":
            if key in {"auto", "primary_enthalpy_j_g"} and "primary_enthalpy_j_g" in sm:
                p_dh = next((p for p in (fit.parameters if fit else []) if p.name.endswith("_dh")), None)
                return "primary_enthalpy_j_g", "主峰热焓 ΔH", "J/g", float(sm["primary_enthalpy_j_g"]), float(p_dh.std_error) if p_dh else 0.0, _sens_se("primary_enthalpy_j_g")
            if "primary_tpeak_c" in sm:
                return "primary_tpeak_c", "主峰温度 T_peak", "°C", float(sm["primary_tpeak_c"]), 0.0, 0.0
        else:
            if key == "total_mass_loss_pct" and "total_mass_loss_pct" in sm:
                return "total_mass_loss_pct", "总失重 Δm", "%", float(sm["total_mass_loss_pct"]), 0.0, 0.0
            if "primary_tpeak_c" in sm:
                p_tp = next((p for p in (fit.parameters if fit else []) if p.name.endswith("_tpeak")), None)
                return "primary_tpeak_c", "主失重峰温度 T_peak", "°C", float(sm["primary_tpeak_c"]), float(p_tp.std_error) if p_tp else 0.0, _sens_se("primary_tpeak_c")

    if mod == "sem":
        if "mean_diameter_nm" in sm:
            return (
                "mean_diameter_nm",
                "平均等效粒径 D_mean",
                "nm",
                float(sm["mean_diameter_nm"]),
                float(sm.get("mean_diameter_se_nm", 0.0)),
                _sens_se("mean_diameter_nm"),
            )

    # Generic fallback from first fit parameter
    if fit and fit.parameters:
        p0 = fit.parameters[0]
        return p0.name, p0.label, p0.unit, float(p0.value), float(p0.std_error), float(sens.selection_se) if sens else 0.0

    raise ValueError(f"Could not extract metric '{metric_key}' from module '{mod}' response.")


def process_batch_trend(
    items: list[tuple[str, bytes, str, float]],
    *,
    module: ModuleName,
    params: dict[str, Any],
    x_axis_label: str = "Sample Variable",
    metric_key: str = "auto",
) -> BatchTrendResponse:
    """Process a batch of files with one unified parameter set and build a dual-error-bar trend figure."""
    if len(items) < 2:
        raise ValueError("批量趋势分析至少需要 2 份样品数据。")

    # Ensure sensitivity is enabled so both fitting SE and selection SE populate error bars
    run_params = {"enable_sensitivity": True, **params}

    points: list[BatchPointResult] = []
    resolved_key = metric_key
    resolved_label = "Metric"
    resolved_unit = ""

    for filename, content, sample_label, x_val in items:
        try:
            resp = run_single_module(module, filename, content, run_params)
            m_key, m_label, m_unit, y_val, fit_se, sel_se = extract_primary_metric(resp, metric_key=metric_key)
            resolved_key, resolved_label, resolved_unit = m_key, m_label, m_unit
            comb_se = float(np.hypot(fit_se, sel_se))
            points.append(
                BatchPointResult(
                    filename=filename,
                    sample_label=sample_label or filename,
                    x_value=float(x_val),
                    y_value=round(y_val, 5),
                    fit_se=round(fit_se, 5),
                    selection_se=round(sel_se, 5),
                    combined_se=round(comb_se, 5),
                    r_squared=round(float(resp.fit_report.r_squared), 5) if resp.fit_report else 0.0,
                    warning_count=len(resp.quality_warnings),
                    sensitivity_report=resp.sensitivity.report_text if resp.sensitivity else None,
                    status="ok",
                )
            )
        except Exception as exc:
            points.append(
                BatchPointResult(
                    filename=filename,
                    sample_label=sample_label or filename,
                    x_value=float(x_val),
                    y_value=0.0,
                    fit_se=0.0,
                    selection_se=0.0,
                    combined_se=0.0,
                    r_squared=0.0,
                    warning_count=1,
                    status="error",
                    error_message=str(exc),
                )
            )

    ok_pts = sorted([p for p in points if p.status == "ok"], key=lambda p: p.x_value)
    if len(ok_pts) < 2:
        err_msgs = "; ".join(f"{p.sample_label}: {p.error_message}" for p in points if p.status == "error")
        raise ValueError(f"批量处理有效样品不足 2 个（{err_msgs}）。")

    xs = np.asarray([p.x_value for p in ok_pts], dtype=float)
    ys = np.asarray([p.y_value for p in ok_pts], dtype=float)
    comb_errs = [p.combined_se for p in ok_pts]
    fit_errs = [p.fit_se for p in ok_pts]

    y_axis_label = f"{resolved_label} / ({resolved_unit})" if resolved_unit else resolved_label
    series: list[SeriesData] = [
        SeriesData(
            name=f"{resolved_label} (±总误差: 拟合+选区)",
            x=xs.tolist(),
            y=ys.tolist(),
            y_err=comb_errs,
            y_err_secondary=fit_errs,
            kind="processed",
            show_markers=True,
        )
    ]

    fit_report: FitReport | None = None
    q_warnings: list[QualityWarning] = []
    annotations: list[PlotAnnotation] = []

    if len(ok_pts) >= 3 and float(np.ptp(xs)) > 1e-12:
        lin = linear_fit_with_errors(xs, ys)
        series.append(
            SeriesData(
                name=f"Linear Trend (R²={lin['r_squared']:.4f})",
                x=xs.tolist(),
                y=lin["y_hat"].tolist(),
                kind="fit",
                line_style="dashed",
            )
        )
        fit_report = FitReport(
            model_name="Batch Trend Linear Regression",
            equation="y = k·x + b",
            r_squared=float(lin["r_squared"]),
            rmse=float(lin["rmse"]),
            reduced_chi_sq=float(lin["reduced_chi_sq"]),
            parameters=[
                FitParameter(name="trend_slope", label="Trend Slope (k)", value=float(lin["slope"]), std_error=float(lin["slope_se"])),
                FitParameter(name="trend_intercept", label="Trend Intercept (b)", value=float(lin["intercept"]), std_error=float(lin["intercept_se"])),
            ],
            residual=ResidualData(
                x=xs.tolist(),
                y=lin["residual"].tolist(),
                x_label=x_axis_label,
                y_label=f"Trend Residual ({resolved_unit or 'y'})",
                rmse=float(lin["rmse"]),
            ),
            summary_metrics={
                "n_samples": len(ok_pts),
                "trend_slope": round(float(lin["slope"]), 6),
                "trend_slope_se": round(float(lin["slope_se"]), 6),
                "r_squared": round(float(lin["r_squared"]), 5),
            },
        )
        sys_w = detect_residual_systematics(xs, lin["residual"], context="批量趋势线性拟合")
        if sys_w is not None:
            q_warnings.append(sys_w)
        mid_i = len(xs) // 2
        annotations.append(
            PlotAnnotation(
                x=float(xs[mid_i]),
                y=float(lin["y_hat"][mid_i]),
                text=f"k = {lin['slope']:.4g} ± {lin['slope_se']:.2g} (R²={lin['r_squared']:.3f})",
                ax_offset=(0.0, 18.0),
            )
        )

    warn_samples = [p.sample_label for p in ok_pts if p.warning_count > 0]
    if warn_samples:
        q_warnings.append(
            QualityWarning(
                code="batch_sample_warnings",
                severity="info",
                title=f"{len(warn_samples)}/{len(ok_pts)} 个样品含单项质检提示",
                message=f"样品 {', '.join(warn_samples[:5])} 在单样处理中触发了质检提醒，误差棒已自动纳入选区敏感性误差。",
                suggestion="可在单样工作台打开对应文件检查残差与背底。",
            )
        )

    table_columns = [
        "样品名",
        x_axis_label,
        resolved_label,
        "拟合误差 (±1σ)",
        "选区误差 (±1σ)",
        "总误差 (±1σ)",
        "单样 R²",
        "质检提示数",
    ]
    table_rows = [
        {
            "样品名": p.sample_label,
            x_axis_label: p.x_value,
            resolved_label: p.y_value,
            "拟合误差 (±1σ)": p.fit_se,
            "选区误差 (±1σ)": p.selection_se,
            "总误差 (±1σ)": p.combined_se,
            "单样 R²": p.r_squared,
            "质检提示数": p.warning_count,
        }
        for p in ok_pts
    ]

    trend_figure = ModuleProcessResponse(
        module=module,
        sub_type="batch_trend",
        title=f"Batch Trend: {resolved_label} vs {x_axis_label}",
        x_label=x_axis_label,
        y_label=y_axis_label,
        series=series,
        annotations=annotations,
        fit_report=fit_report,
        table_columns=table_columns,
        table_rows=table_rows,
        provenance=[
            ProvenanceStep(
                step="batch_trend_processing",
                parameters={
                    "module": module,
                    "metric_key": resolved_key,
                    "x_axis_label": x_axis_label,
                    "n_files": len(items),
                    "n_succeeded": len(ok_pts),
                    "shared_recipe_params": run_params,
                },
                empirical_defaults=[],
            )
        ],
        warnings=[f"{w.title}: {w.message}" for w in q_warnings],
        quality_warnings=q_warnings,
    )

    return BatchTrendResponse(
        module=module,
        metric_key=resolved_key,
        metric_label=resolved_label,
        metric_unit=resolved_unit,
        x_axis_label=x_axis_label,
        recipe_params=run_params,
        points=points,
        trend_figure=trend_figure,
    )
