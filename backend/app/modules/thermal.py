from __future__ import annotations

from typing import Any
import numpy as np
from scipy.signal import find_peaks, savgol_filter

from app.core.baseline import compute_baseline
from app.core.diagnostics import (
    detect_residual_systematics,
    layout_non_overlapping_annotations,
)
from app.core.fitting import make_multi_pv_model_and_jac, nlls_fit_with_errors
from app.core.parser import parse_tabular_bytes
from app.core.sensitivity import _build_sensitivity_summary
from app.schemas.models import (
    FitParameter,
    FitReport,
    ModuleProcessResponse,
    PlotAnnotation,
    ProvenanceStep,
    QualityWarning,
    ResidualData,
    SensitivityTrial,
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


def _process_tga(
    filename: str,
    temp: np.ndarray,
    mass_raw: np.ndarray,
    *,
    smooth_window: int = 11,
    smooth_polyorder: int = 3,
    prominence_pct: float = 8.0,
    min_distance_c: float = 25.0,
    enable_sensitivity: bool = True,
    ground_truth: dict[str, Any] | None = None,
) -> ModuleProcessResponse:
    order = np.argsort(temp)
    t_arr = temp[order].astype(float)
    m_arr = mass_raw[order].astype(float)

    # Normalize to % if raw input is absolute mg (not already ~100%)
    m0 = float(np.median(m_arr[: max(3, len(m_arr) // 50)]))
    if abs(m0 - 100.0) > 15.0 and m0 > 1e-6:
        m_pct = (m_arr / m0) * 100.0
    else:
        m_pct = m_arr.copy()

    m_sm = _apply_savgol(m_pct, smooth_window, smooth_polyorder)
    dt = np.gradient(t_arr)
    safe_dt = np.where(np.abs(dt) < 1e-6, 1e-6, dt)
    dtg = -np.gradient(m_sm) / safe_dt  # Positive peaks = mass loss rate (%/°C)
    dtg_sm = _apply_savgol(dtg, max(7, smooth_window), min(smooth_polyorder, 3))

    t_step = float(np.median(np.diff(t_arr))) if len(t_arr) > 1 else 1.0
    min_pts = max(3, int(round(float(min_distance_c) / max(t_step, 1e-6))))
    dtg_span = max(float(np.max(dtg_sm) - np.min(dtg_sm)), 1e-6)
    prom = (float(prominence_pct) / 100.0) * dtg_span
    pk_idx, _ = find_peaks(dtg_sm, prominence=prom, distance=min_pts)
    if len(pk_idx) == 0:
        pk_idx = np.asarray([int(np.argmax(dtg_sm))], dtype=int)
    pk_idx = np.sort(pk_idx[np.argsort(dtg_sm[pk_idx])[::-1][:8]])

    # Fit DTG with Multi-Peak Pseudo-Voigt for T_peak ± SE and residual plot
    n_pk = len(pk_idx)
    dtg_pos = np.maximum(dtg_sm, 0.0)
    p0: list[float] = []
    lb: list[float] = []
    ub: list[float] = []
    for pi in pk_idx:
        c0 = float(t_arr[pi])
        h0 = max(float(dtg_pos[pi]), 1e-3)
        w0 = 35.0
        p0.extend([h0 * w0 * 1.15, c0, w0, 0.25])
        lb.extend([1e-4, max(float(t_arr[0]), c0 - 40.0), 3.0, 0.0])
        ub.extend([h0 * 500.0, min(float(t_arr[-1]), c0 + 40.0), 250.0, 1.0])

    model_pv, jac_pv = make_multi_pv_model_and_jac(n_pk)
    popt, perr, r2, rmse, chi2, resid = nlls_fit_with_errors(
        model_pv, t_arr, dtg_pos, p0=p0, bounds=(lb, ub), max_nfev=2500, jac_fn=jac_pv
    )
    dtg_fit = model_pv(t_arr, *popt)

    # Extract step intervals & mass losses
    table_rows: list[dict[str, Any]] = []
    fit_params: list[FitParameter] = []
    raw_anns: list[PlotAnnotation] = []
    step_peaks: list[float] = []
    step_losses: list[float] = []

    for j in range(n_pk):
        area, c, w, _ = popt[4 * j : 4 * j + 4]
        area_se, c_se, w_se, _ = perr[4 * j : 4 * j + 4]
        t_on = max(float(t_arr[0]), c - 1.4 * w)
        t_end = min(float(t_arr[-1]), c + 1.4 * w)
        i_on = int(np.argmin(np.abs(t_arr - t_on)))
        i_end = int(np.argmin(np.abs(t_arr - t_end)))
        dm_step = float(m_sm[i_on] - m_sm[i_end])
        step_peaks.append(float(c))
        step_losses.append(dm_step)
        table_rows.append({
            "Step #": j + 1,
            "T_onset (°C)": round(t_on, 1),
            "T_peak (°C)": round(float(c), 2),
            "T_peak ±SE": round(float(c_se), 2),
            "T_end (°C)": round(t_end, 1),
            "FWHM (°C)": round(float(w), 2),
            "Mass Loss Δm (%)": round(dm_step, 2),
            "DTG Area (%)": round(float(area), 2),
        })
        fit_params.extend([
            FitParameter(name=f"step_{j+1}_tpeak", label=f"Step {j+1} T_peak", value=float(c), std_error=float(c_se), unit="°C"),
            FitParameter(name=f"step_{j+1}_dm", label=f"Step {j+1} Δm", value=float(area), std_error=float(area_se), unit="%"),
        ])
        ni = int(np.argmin(np.abs(t_arr - c)))
        raw_anns.append(PlotAnnotation(x=float(c), y=float(m_sm[ni]), text=f"{c:.1f} °C (Δm={dm_step:.1f}%)", ax_offset=(0.0, 18.0)))

    total_loss = float(m_sm[0] - m_sm[-1])
    residual_mass = float(m_sm[-1])
    fit_params.append(FitParameter(name="total_mass_loss_pct", label="Total Mass Loss", value=total_loss, std_error=0.0, unit="%"))
    fit_params.append(FitParameter(name="residual_mass_pct", label="Residual Mass", value=residual_mass, std_error=0.0, unit="%"))

    # Selection sensitivity sweep across smoothing windows on dominant step T_peak
    sensitivity = None
    if enable_sensitivity and n_pk >= 1:
        dom_j = int(np.argmax(step_losses))
        dom_c = step_peaks[dom_j]
        dom_c_se = float(perr[4 * dom_j + 1])
        dom_w = float(popt[4 * dom_j + 2])
        m1, j1 = make_multi_pv_model_and_jac(1)
        loc_m = np.abs(t_arr - dom_c) <= max(60.0, dom_w * 2.0)
        trials: list[SensitivityTrial] = []
        if int(np.sum(loc_m)) >= 12:
            for sw in (7, 11, 15, 21, 29):
                try:
                    ms_t = _apply_savgol(m_pct, sw, min(3, sw - 2))
                    dtg_t = np.maximum(-np.gradient(ms_t) / safe_dt, 0.0)
                    dtg_t = _apply_savgol(dtg_t, sw, 2)
                    xl, yl = t_arr[loc_m], dtg_t[loc_m]
                    h_t = max(float(np.max(yl)), 1e-3)
                    pt_t, pe_t, r2_t, _, _, _ = nlls_fit_with_errors(
                        m1, xl, yl,
                        p0=[h_t * dom_w * 1.1, dom_c, dom_w, 0.25],
                        bounds=([1e-4, dom_c - 25.0, 3.0, 0.0], [h_t * 500.0, dom_c + 25.0, 250.0, 1.0]),
                        max_nfev=600, jac_fn=j1,
                    )
                    if r2_t > 0.70:
                        trials.append(SensitivityTrial(
                            label=f"SG 窗口={sw}",
                            value=round(float(pt_t[1]), 2),
                            fit_se=round(float(pe_t[1]), 2),
                            r_squared=round(float(r2_t), 4),
                            params={"smooth_window": sw},
                        ))
                except Exception:
                    continue
        sensitivity = _build_sensitivity_summary(
            trials=trials,
            nominal_value=dom_c,
            fit_se=dom_c_se,
            metric_name="primary_tpeak_c",
            metric_label="主失重峰温度 T_peak",
            unit="°C",
            sweep_description=f"扫描 {len(trials)} 组 Savitzky-Golay 平滑求导窗口（7–29 点），量化主失重峰温度 T_peak 的选区误差",
            decimals=2,
        )

    q_warnings: list[QualityWarning] = []
    if float(np.max(m_sm) - m_sm[0]) > 1.5:
        q_warnings.append(
            QualityWarning(
                code="tga_mass_gain",
                severity="warning",
                title="检测到质量上升段（浮力效应或氧化增重）",
                message=f"曲线存在高于初始质量 +{float(np.max(m_sm) - m_sm[0]):.2f}% 的增重区，可能来自热浮力基线漂移或气氛氧化。",
                suggestion="建议核对空坩埚空白基线扣除或测试气氛。",
            )
        )
    sys_w = detect_residual_systematics(t_arr, resid, context="DTG 分峰拟合")
    if sys_w is not None and r2 < 0.99:
        q_warnings.append(sys_w)

    annotations, ann_w = layout_non_overlapping_annotations(
        raw_anns,
        (float(t_arr[0]), float(t_arr[-1])),
        (float(np.min(m_sm)), float(np.max(m_sm))),
        max_labels=8,
    )
    if ann_w is not None:
        q_warnings.append(ann_w)

    gt_comp = None
    if ground_truth:
        true_pks = ground_truth.get("step_peaks_c", [])
        pk_err = (
            max((min(abs(p - tp) for p in step_peaks) for tp in true_pks), default=0.0)
            if (true_pks and step_peaks)
            else 999.0
        )
        loss_true = float(ground_truth.get("total_mass_loss_pct", total_loss))
        loss_err = abs(total_loss - loss_true)
        gt_comp = {
            "passed": bool(pk_err < 2.0 and loss_err < 1.0),
            "max_tpeak_error_c": round(float(pk_err), 3),
            "total_loss_true_pct": loss_true,
            "total_loss_measured_pct": round(total_loss, 3),
            "total_loss_abs_error_pct": round(loss_err, 3),
        }

    return ModuleProcessResponse(
        module="thermal",
        sub_type="tga",
        title="TGA / DTG Thermal Decomposition Analysis",
        x_label="Temperature / (°C)",
        y_label="Mass / (%)",
        y2_label="DTG (-dm/dT) / (%/°C)",
        plot_mode="dual_y",
        series=[
            SeriesData(name=f"{filename} (TGA Mass %)", x=t_arr.tolist(), y=m_sm.tolist(), kind="processed", yaxis="y"),
            SeriesData(name="DTG (-dm/dT)", x=t_arr.tolist(), y=dtg_sm.tolist(), kind="processed", line_style="dashed", yaxis="y2"),
            SeriesData(name="DTG Multi-Peak Fit", x=t_arr.tolist(), y=dtg_fit.tolist(), kind="fit", yaxis="y2"),
        ],
        annotations=annotations,
        fit_report=FitReport(
            model_name="TGA Step Analysis + DTG Multi-Peak Pseudo-Voigt Fit",
            equation="DTG(T) = -dm/dT = Σ PseudoVoigt_i(T)",
            r_squared=r2,
            rmse=rmse,
            reduced_chi_sq=chi2,
            parameters=fit_params,
            residual=ResidualData(
                x=t_arr.tolist(),
                y=resid.tolist(),
                x_label="Temperature / (°C)",
                y_label="DTG Residual (%/°C)",
                rmse=rmse,
            ),
            summary_metrics={
                "n_steps": n_pk,
                "total_mass_loss_pct": round(total_loss, 3),
                "residual_mass_pct": round(residual_mass, 3),
                "primary_tpeak_c": round(step_peaks[int(np.argmax(step_losses))], 2) if step_peaks else 0.0,
                "r_squared": r2,
            },
        ),
        table_columns=["Step #", "T_onset (°C)", "T_peak (°C)", "T_peak ±SE", "T_end (°C)", "FWHM (°C)", "Mass Loss Δm (%)", "DTG Area (%)"],
        table_rows=table_rows,
        provenance=[
            ProvenanceStep(
                step="tga_dtg_analysis",
                parameters={
                    "smooth_window": smooth_window,
                    "smooth_polyorder": smooth_polyorder,
                    "prominence_pct": prominence_pct,
                    "min_distance_c": min_distance_c,
                    "total_mass_loss_pct": round(total_loss, 3),
                    "residual_mass_pct": round(residual_mass, 3),
                },
                empirical_defaults=["smooth_window", "prominence_pct"],
            )
        ],
        ground_truth_comparison=gt_comp,
        warnings=[f"{w.title}: {w.message}" for w in q_warnings],
        quality_warnings=q_warnings,
        sensitivity=sensitivity,
    )


def _process_dsc(
    filename: str,
    temp: np.ndarray,
    hf_raw: np.ndarray,
    *,
    heating_rate_c_min: float = 10.0,
    endo_direction: str = "down",
    baseline_method: str = "asls",
    baseline_lam: float = 1e6,
    baseline_p: float = 0.01,
    prominence_pct: float = 10.0,
    min_distance_c: float = 20.0,
    enable_sensitivity: bool = True,
    ground_truth: dict[str, Any] | None = None,
) -> ModuleProcessResponse:
    order = np.argsort(temp)
    t_arr = temp[order].astype(float)
    q_arr = hf_raw[order].astype(float)
    rate_c_s = max(float(heating_rate_c_min) / 60.0, 1e-6)

    # Orient signal so baseline is roughly flat and integrate |peak|
    bg_m = baseline_method.lower()
    if bg_m == "linear":
        bg = np.interp(t_arr, [t_arr[0], t_arr[-1]], [float(np.median(q_arr[:5])), float(np.median(q_arr[-5:]))])
    else:
        # Fit smooth baseline to outer/non-peak trend; handle downward peaks via sign flip if endo_down
        if endo_direction.lower() == "down" and bg_m == "asls":
            bg = -compute_baseline(t_arr, -q_arr, method="asls", lam=baseline_lam, p=baseline_p)
        else:
            bg = compute_baseline(t_arr, q_arr, method=bg_m, lam=baseline_lam, p=baseline_p, poly_degree=2)
    q_net = q_arr - bg

    t_step = float(np.median(np.diff(t_arr))) if len(t_arr) > 1 else 1.0
    min_pts = max(3, int(round(float(min_distance_c) / max(t_step, 1e-6))))
    mag = np.abs(q_net)
    m_span = max(float(np.max(mag)), 1e-6)
    pk_idx, _ = find_peaks(mag, prominence=(float(prominence_pct) / 100.0) * m_span, distance=min_pts)
    if len(pk_idx) == 0:
        pk_idx = np.asarray([int(np.argmax(mag))], dtype=int)
    pk_idx = np.sort(pk_idx[np.argsort(mag[pk_idx])[::-1][:6]])

    n_pk = len(pk_idx)
    p0: list[float] = []
    lb: list[float] = []
    ub: list[float] = []
    signs: list[float] = []
    for pi in pk_idx:
        c0 = float(t_arr[pi])
        sgn = 1.0 if q_net[pi] >= 0 else -1.0
        signs.append(sgn)
        h0 = max(float(abs(q_net[pi])), 1e-4)
        w0 = 15.0
        p0.extend([h0 * w0 * 1.1, c0, w0, 0.25])
        lb.extend([1e-5, max(float(t_arr[0]), c0 - 30.0), 1.5, 0.0])
        ub.extend([h0 * 400.0, min(float(t_arr[-1]), c0 + 30.0), 150.0, 1.0])

    model_mag, jac_mag = make_multi_pv_model_and_jac(n_pk)
    popt, perr, r2, rmse, chi2, resid = nlls_fit_with_errors(
        model_mag, t_arr, mag, p0=p0, bounds=(lb, ub), max_nfev=2500, jac_fn=jac_mag
    )

    # Signed reconstructed fit envelope for plotting on raw heat flow axis
    q_fit_net = np.zeros_like(t_arr)
    for j in range(n_pk):
        a, c, w, e = popt[4 * j : 4 * j + 4]
        single_m, _ = make_multi_pv_model_and_jac(1)
        q_fit_net += signs[j] * single_m(t_arr, a, c, w, e)
    q_fit_total = bg + q_fit_net

    table_rows: list[dict[str, Any]] = []
    fit_params: list[FitParameter] = []
    raw_anns: list[PlotAnnotation] = []
    enthalpies: list[float] = []
    t_peaks: list[float] = []

    for j in range(n_pk):
        a, c, w, _ = popt[4 * j : 4 * j + 4]
        a_se, c_se, w_se, _ = perr[4 * j : 4 * j + 4]
        # Integral of W/g over dT divided by heating rate (°C/s) => J/g
        dh_j_g = float(a) / rate_c_s
        dh_se_j_g = float(a_se) / rate_c_s
        is_endo = (signs[j] < 0) if endo_direction.lower() == "down" else (signs[j] > 0)
        kind_lbl = "吸热 (Endo)" if is_endo else "放热 (Exo)"
        t_onset = c - 0.85 * w
        enthalpies.append(dh_j_g)
        t_peaks.append(float(c))
        table_rows.append({
            "Peak #": j + 1,
            "Type": kind_lbl,
            "T_onset (°C)": round(t_onset, 2),
            "T_peak (°C)": round(float(c), 2),
            "T_peak ±SE": round(float(c_se), 2),
            "FWHM (°C)": round(float(w), 2),
            "ΔH (J/g)": round(dh_j_g, 2),
            "ΔH ±SE (J/g)": round(dh_se_j_g, 2),
        })
        fit_params.extend([
            FitParameter(name=f"dsc_pk{j+1}_tpeak", label=f"Peak {j+1} T_peak", value=float(c), std_error=float(c_se), unit="°C"),
            FitParameter(name=f"dsc_pk{j+1}_dh", label=f"Peak {j+1} ΔH", value=dh_j_g, std_error=dh_se_j_g, unit="J/g"),
        ])
        ni = int(np.argmin(np.abs(t_arr - c)))
        raw_anns.append(PlotAnnotation(x=float(c), y=float(q_arr[ni]), text=f"{c:.1f} °C\nΔH={dh_j_g:.1f} J/g", ax_offset=(0.0, -26.0 if signs[j] < 0 else 20.0)))

    fit_params.append(
        FitParameter(name="heating_rate_c_min", label="Heating Rate β (经验默认值)", value=float(heating_rate_c_min), std_error=0.0, unit="°C/min", is_empirical_default_input=True)
    )

    # Selection sensitivity sweep on dominant peak ΔH across baseline choices & integration window
    sensitivity = None
    if enable_sensitivity and n_pk >= 1:
        dom_j = int(np.argmax(enthalpies))
        dom_c = t_peaks[dom_j]
        dom_w = float(popt[4 * dom_j + 2])
        dom_dh = enthalpies[dom_j]
        dom_dh_se = float(perr[4 * dom_j]) / rate_c_s
        trials: list[SensitivityTrial] = []
        for lbl, mult, bm in (
            ("Linear 基线 (2.5×FWHM)", 2.5, "linear"),
            ("Linear 基线 (3.0×FWHM)", 3.0, "linear"),
            ("Linear 基线 (3.5×FWHM)", 3.5, "linear"),
            ("AsLS λ=1e5", 3.0, "asls_5"),
            ("AsLS λ=1e6", 3.0, "asls_6"),
            ("AsLS λ=1e7", 3.0, "asls_7"),
            ("Poly (deg=2)", 3.0, "poly"),
        ):
            try:
                lo_t, hi_t = dom_c - mult * dom_w, dom_c + mult * dom_w
                m = (t_arr >= lo_t) & (t_arr <= hi_t)
                if int(np.sum(m)) < 10:
                    continue
                xt, qt = t_arr[m], q_arr[m]
                if bm == "linear":
                    b_t = np.interp(xt, [xt[0], xt[-1]], [float(qt[0]), float(qt[-1])])
                elif bm == "poly":
                    b_t = compute_baseline(xt, qt, method="poly", poly_degree=2)
                else:
                    lam_v = 1e5 if bm == "asls_5" else (1e6 if bm == "asls_6" else 1e7)
                    if endo_direction.lower() == "down":
                        b_t = -compute_baseline(xt, -qt, method="asls", lam=lam_v, p=baseline_p)
                    else:
                        b_t = compute_baseline(xt, qt, method="asls", lam=lam_v, p=baseline_p)
                area_t = float(np.trapezoid(np.abs(qt - b_t), xt)) / rate_c_s
                if np.isfinite(area_t) and area_t > 0:
                    trials.append(SensitivityTrial(label=lbl, value=round(area_t, 2), fit_se=round(dom_dh_se, 2), r_squared=round(r2, 4)))
            except Exception:
                continue
        sensitivity = _build_sensitivity_summary(
            trials=trials,
            nominal_value=dom_dh,
            fit_se=dom_dh_se,
            metric_name="primary_enthalpy_j_g",
            metric_label="主峰热焓 ΔH",
            unit="J/g",
            sweep_description=f"扫描 {len(trials)} 组基线法（Linear / AsLS / Poly）与积分边界宽度，量化 DSC 热焓 ΔH 的选区误差",
            decimals=2,
        )

    q_warnings: list[QualityWarning] = []
    sys_w = detect_residual_systematics(t_arr, resid, context="DSC 峰形拟合")
    if sys_w is not None and r2 < 0.99:
        q_warnings.append(sys_w)

    annotations, ann_w = layout_non_overlapping_annotations(
        raw_anns,
        (float(t_arr[0]), float(t_arr[-1])),
        (float(np.min(q_arr)), float(np.max(q_arr))),
        max_labels=8,
    )
    if ann_w is not None:
        q_warnings.append(ann_w)

    gt_comp = None
    if ground_truth:
        tm_true = float(ground_truth.get("T_peak_c", t_peaks[0]))
        dh_true = float(ground_truth.get("enthalpy_j_g", enthalpies[0]))
        tm_err = abs(t_peaks[0] - tm_true)
        dh_rel = abs(enthalpies[0] - dh_true) / max(abs(dh_true), 1e-6)
        gt_comp = {
            "passed": bool(tm_err < 1.0 and dh_rel < 0.03),
            "T_peak_error_c": round(tm_err, 3),
            "enthalpy_true_j_g": dh_true,
            "enthalpy_measured_j_g": round(enthalpies[0], 3),
            "enthalpy_rel_error_pct": round(dh_rel * 100.0, 3),
        }

    return ModuleProcessResponse(
        module="thermal",
        sub_type="dsc",
        title="DSC Thermal Analysis & Enthalpy Integration",
        x_label="Temperature / (°C)",
        y_label=f"Heat Flow / (W/g) [Endo {'↓' if endo_direction.lower() == 'down' else '↑'}]",
        series=[
            SeriesData(name=f"{filename} (Raw DSC)", x=t_arr.tolist(), y=q_arr.tolist(), kind="raw"),
            SeriesData(name=f"{baseline_method.upper()} Baseline", x=t_arr.tolist(), y=bg.tolist(), kind="baseline", line_style="dashed"),
            SeriesData(name="Multi-Peak Fit", x=t_arr.tolist(), y=q_fit_total.tolist(), kind="fit"),
        ],
        annotations=annotations,
        fit_report=FitReport(
            model_name="DSC Baseline + Pseudo-Voigt Peak Enthalpy Fit",
            equation="ΔH = (60 / β) ∫ |q(T) - q_bg(T)| dT",
            r_squared=r2,
            rmse=rmse,
            reduced_chi_sq=chi2,
            parameters=fit_params,
            residual=ResidualData(
                x=t_arr.tolist(),
                y=resid.tolist(),
                x_label="Temperature / (°C)",
                y_label="DSC Fit Residual (W/g)",
                rmse=rmse,
            ),
            summary_metrics={
                "n_peaks": n_pk,
                "primary_tpeak_c": round(t_peaks[int(np.argmax(enthalpies))], 2) if t_peaks else 0.0,
                "primary_enthalpy_j_g": round(max(enthalpies), 2) if enthalpies else 0.0,
                "heating_rate_c_min": float(heating_rate_c_min),
                "r_squared": r2,
            },
        ),
        table_columns=["Peak #", "Type", "T_onset (°C)", "T_peak (°C)", "T_peak ±SE", "FWHM (°C)", "ΔH (J/g)", "ΔH ±SE (J/g)"],
        table_rows=table_rows,
        provenance=[
            ProvenanceStep(
                step="dsc_enthalpy_analysis",
                parameters={
                    "heating_rate_c_min": heating_rate_c_min,
                    "endo_direction": endo_direction,
                    "baseline_method": baseline_method,
                    "baseline_lam": baseline_lam,
                    "baseline_p": baseline_p,
                    "prominence_pct": prominence_pct,
                },
                empirical_defaults=["heating_rate_c_min", "baseline_method"],
            )
        ],
        ground_truth_comparison=gt_comp,
        warnings=[f"{w.title}: {w.message}" for w in q_warnings],
        quality_warnings=q_warnings,
        sensitivity=sensitivity,
    )


def process_thermal(
    files: list[tuple[str, bytes]],
    *,
    sub_type: str = "tga",
    smooth_window: int = 11,
    smooth_polyorder: int = 3,
    heating_rate_c_min: float = 10.0,
    endo_direction: str = "down",
    baseline_method: str = "asls",
    baseline_lam: float = 1e6,
    baseline_p: float = 0.01,
    prominence_pct: float = 8.0,
    min_distance_c: float = 25.0,
    enable_sensitivity: bool = True,
    skip_rows: int | None = None,
    ground_truth: dict[str, Any] | None = None,
) -> ModuleProcessResponse:
    """Unified TGA/DTG & DSC Thermal Analysis processor."""
    if not files:
        raise ValueError("No files supplied to Thermal (TGA/DSC) module.")
    pt = parse_tabular_bytes(files[0][0], files[0][1], skip_rows=skip_rows)
    temp = pt.data[:, 0]
    y_col = pt.data[:, 1]
    st = sub_type.lower()
    if st == "dsc":
        return _process_dsc(
            pt.filename,
            temp,
            y_col,
            heating_rate_c_min=heating_rate_c_min,
            endo_direction=endo_direction,
            baseline_method=baseline_method,
            baseline_lam=baseline_lam,
            baseline_p=baseline_p,
            prominence_pct=prominence_pct,
            min_distance_c=min_distance_c,
            enable_sensitivity=enable_sensitivity,
            ground_truth=ground_truth,
        )
    return _process_tga(
        pt.filename,
        temp,
        y_col,
        smooth_window=smooth_window,
        smooth_polyorder=smooth_polyorder,
        prominence_pct=prominence_pct,
        min_distance_c=min_distance_c,
        enable_sensitivity=enable_sensitivity,
        ground_truth=ground_truth,
    )
