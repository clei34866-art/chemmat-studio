from __future__ import annotations

import base64
import io
from typing import Any

import cv2
import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt, label as nd_label, maximum_filter

from app.core.diagnostics import detect_residual_systematics
from app.core.fitting import nlls_fit_with_errors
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


def _segment_particles(
    gray: np.ndarray,
    *,
    particle_polarity: str,
    threshold_mode: str,
    manual_threshold: int,
    blur_kernel: int,
    watershed_split: bool,
    watershed_min_dist_px: int,
    min_diam_px: float,
    max_diam_px: float,
    min_circularity: float,
    exclude_bottom_pct: float,
) -> tuple[list[dict[str, Any]], int, int]:
    """Segment particles transparently and return list of {cx, cy, area_px, diam_px, circularity, contour}."""
    h, w = gray.shape
    roi_h = max(20, int(round(h * (1.0 - np.clip(exclude_bottom_pct, 0.0, 40.0) / 100.0))))
    roi = gray[:roi_h, :]

    k = max(1, int(blur_kernel))
    if k % 2 == 0:
        k += 1
    blurred = cv2.GaussianBlur(roi, (k, k), 0) if k >= 3 else roi.copy()

    work = blurred if particle_polarity.lower() == "bright" else (255 - blurred)
    if threshold_mode.lower() == "manual":
        thr_val = int(np.clip(manual_threshold, 1, 254))
        _, binary = cv2.threshold(work, thr_val, 255, cv2.THRESH_BINARY)
    else:
        thr_val_f, binary = cv2.threshold(work, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        thr_val = int(round(thr_val_f))

    clean = binary

    _, cc_map = cv2.connectedComponents(clean)
    if watershed_split:
        dist = distance_transform_edt(clean > 0)
        d_max = float(np.max(dist))
        if d_max > 2.0:
            win_sz = max(3, int(watershed_min_dist_px) * 2 + 1)
            local_max = (dist == maximum_filter(dist, size=win_sz)) & (dist >= max(2.0, 0.25 * d_max))
            seed_map, n_mark = nd_label(local_max)
            # Only split connected components that actually contain >=2 distinct particle peaks
            label_map = np.zeros_like(cc_map, dtype=np.int32)
            next_id = 1
            clean_bgr = cv2.cvtColor(clean, cv2.COLOR_GRAY2BGR)
            for cid in range(1, int(cc_map.max()) + 1):
                comp_mask = cc_map == cid
                comp_seeds = np.unique(seed_map[comp_mask])
                comp_seeds = comp_seeds[comp_seeds > 0]
                if len(comp_seeds) <= 1:
                    label_map[comp_mask] = next_id
                    next_id += 1
                else:
                    markers = np.zeros_like(cc_map, dtype=np.int32)
                    markers[~comp_mask] = 1
                    for k_s, sid in enumerate(comp_seeds, start=2):
                        markers[seed_map == sid] = k_s
                    cv2.watershed(clean_bgr, markers)
                    for k_s in range(2, 2 + len(comp_seeds)):
                        sub_m = (markers == k_s) & comp_mask
                        if np.any(sub_m):
                            label_map[sub_m] = next_id
                            next_id += 1
            label_ids = list(range(1, next_id))
        else:
            label_map = cc_map
            label_ids = [int(lid) for lid in range(1, int(label_map.max()) + 1)]
    else:
        label_map = cc_map
        label_ids = [int(lid) for lid in range(1, int(label_map.max()) + 1)]

    min_area = np.pi * (float(min_diam_px) / 2.0) ** 2
    max_area = np.pi * (float(max_diam_px) / 2.0) ** 2

    particles: list[dict[str, Any]] = []
    for lid in label_ids:
        mask_i = (label_map == lid).astype(np.uint8) * 255
        cnts, _ = cv2.findContours(mask_i, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        cnt = max(cnts, key=cv2.contourArea)
        area = float(np.count_nonzero(label_map == lid))
        if area < min_area or area > max_area:
            continue
        perim = float(cv2.arcLength(cnt, True))
        if perim <= 1e-6:
            continue
        circ = float(4.0 * np.pi * area / (perim ** 2))
        if circ < float(min_circularity):
            continue
        m_mom = cv2.moments(cnt)
        if m_mom["m00"] <= 1e-6:
            continue
        cx = float(m_mom["m10"] / m_mom["m00"])
        cy = float(m_mom["m01"] / m_mom["m00"])
        diam_px = float(2.0 * np.sqrt(area / np.pi))
        particles.append({
            "cx": cx,
            "cy": cy,
            "area_px": area,
            "diam_px": diam_px,
            "circularity": circ,
            "contour": cnt,
        })

    return particles, thr_val, roi_h


def _lognormal_hist(x: np.ndarray, amp: float, mu_ln: float, sig_ln: float) -> np.ndarray:
    xs = np.maximum(x, 1e-6)
    s = max(float(sig_ln), 1e-4)
    return float(amp) / (xs * s * np.sqrt(2.0 * np.pi)) * np.exp(-0.5 * ((np.log(xs) - float(mu_ln)) / s) ** 2)


def _gaussian_hist(x: np.ndarray, amp: float, mu: float, sig: float) -> np.ndarray:
    s = max(float(sig), 1e-4)
    return float(amp) / (s * np.sqrt(2.0 * np.pi)) * np.exp(-0.5 * ((x - float(mu)) / s) ** 2)


def process_sem(
    image_bytes: bytes,
    *,
    filename: str = "sem_image.png",
    scale_nm_per_px: float = 2.0,
    scale_bar_nm: float | None = None,
    scale_bar_px: float | None = None,
    particle_polarity: str = "bright",
    threshold_mode: str = "otsu",
    manual_threshold: int = 128,
    blur_kernel: int = 3,
    watershed_split: bool = True,
    watershed_min_dist_px: int = 6,
    min_diam_px: float = 6.0,
    max_diam_px: float = 220.0,
    min_circularity: float = 0.45,
    exclude_bottom_pct: float = 10.0,
    dist_model: str = "lognormal",
    n_bins: int = 14,
    enable_sensitivity: bool = True,
    ground_truth: dict[str, Any] | None = None,
) -> ModuleProcessResponse:
    """SEM/TEM nanoparticle size distribution: transparent segmentation, calibrated diameters, lognormal/Gaussian fit + SE + residual."""
    with Image.open(io.BytesIO(image_bytes)) as im:
        rgb = np.asarray(im.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

    # Resolve explicit scale calibration
    if scale_bar_nm is not None and scale_bar_px is not None and float(scale_bar_px) > 0:
        nm_per_px = float(scale_bar_nm) / float(scale_bar_px)
        scale_empirical = False
    else:
        nm_per_px = max(float(scale_nm_per_px), 1e-6)
        scale_empirical = True

    particles, used_thr, roi_h = _segment_particles(
        gray,
        particle_polarity=particle_polarity,
        threshold_mode=threshold_mode,
        manual_threshold=manual_threshold,
        blur_kernel=blur_kernel,
        watershed_split=watershed_split,
        watershed_min_dist_px=watershed_min_dist_px,
        min_diam_px=min_diam_px,
        max_diam_px=max_diam_px,
        min_circularity=min_circularity,
        exclude_bottom_pct=exclude_bottom_pct,
    )
    if len(particles) < 3:
        raise ValueError(
            f"仅检出 {len(particles)} 个有效颗粒（需 ≥3）。请检查颗粒极性（亮/暗）、手动阈值或最小像素直径。"
        )

    diams_nm = np.asarray([p["diam_px"] * nm_per_px for p in particles], dtype=float)
    n_part = len(diams_nm)
    d_mean_emp = float(np.mean(diams_nm))
    d_std_emp = float(np.std(diams_nm, ddof=1)) if n_part > 1 else 0.0
    d_se_emp = d_std_emp / np.sqrt(max(n_part, 1))
    d10, d50, d90 = (float(np.percentile(diams_nm, q)) for q in (10, 50, 90))
    pdi = (d_std_emp / max(d_mean_emp, 1e-9)) ** 2

    # Build diameter histogram & fit Lognormal or Gaussian distribution for ±1σ SE & residual plot
    nb = max(6, min(int(n_bins), 30))
    counts, edges = np.histogram(diams_nm, bins=nb)
    centers = 0.5 * (edges[:-1] + edges[1:])
    bin_w = float(edges[1] - edges[0]) if len(edges) > 1 else 1.0
    area_init = float(np.sum(counts) * bin_w)

    use_log = dist_model.lower() != "gaussian"
    if use_log:
        log_d = np.log(np.maximum(diams_nm, 1e-6))
        mu0 = float(np.mean(log_d))
        sig0 = max(float(np.std(log_d)), 0.08)
        popt, perr, r2, rmse, chi2, resid = nlls_fit_with_errors(
            _lognormal_hist,
            centers,
            counts.astype(float),
            p0=[area_init, mu0, sig0],
            bounds=([1e-3, -5.0, 0.02], [area_init * 20.0, 12.0, 2.5]),
            max_nfev=2500,
        )
        amp_f, mu_f, sig_f = float(popt[0]), float(popt[1]), float(popt[2])
        _, mu_se, sig_se = float(perr[0]), float(perr[1]), float(perr[2])
        d_fit_mean = float(np.exp(mu_f + 0.5 * sig_f ** 2))
        d_fit_se = float(d_fit_mean * np.sqrt(mu_se ** 2 + (sig_f * sig_se) ** 2))
        d_fit_med = float(np.exp(mu_f))
        x_curve = np.linspace(max(float(edges[0]) * 0.85, 1e-3), float(edges[-1]) * 1.1, 160)
        y_curve = _lognormal_hist(x_curve, amp_f, mu_f, sig_f)
        model_name = "Log-Normal Particle Size Distribution Fit"
        eq_str = "f(D) = A / (D·σ·√(2π)) · exp(-(ln D - μ)² / (2σ²))"
        fit_params = [
            FitParameter(name="D_mean_fit", label="Fitted Mean Diameter D_mean", value=d_fit_mean, std_error=d_fit_se, unit="nm"),
            FitParameter(name="D_median_fit", label="Log-Normal Median D50", value=d_fit_med, std_error=d_fit_med * mu_se, unit="nm"),
            FitParameter(name="sigma_ln", label="Log-Normal Shape σ_ln", value=sig_f, std_error=sig_se, unit=""),
            FitParameter(name="scale_nm_per_px", label="Scale Factor (经验默认值)" if scale_empirical else "Calibrated Scale Factor", value=nm_per_px, std_error=0.0, unit="nm/px", is_empirical_default_input=scale_empirical),
        ]
    else:
        popt, perr, r2, rmse, chi2, resid = nlls_fit_with_errors(
            _gaussian_hist,
            centers,
            counts.astype(float),
            p0=[area_init, d_mean_emp, max(d_std_emp, 1.0)],
            bounds=([1e-3, 1e-3, 0.1], [area_init * 20.0, float(np.max(diams_nm)) * 2.0, float(np.max(diams_nm))]),
            max_nfev=2500,
        )
        amp_f, mu_f, sig_f = float(popt[0]), float(popt[1]), float(popt[2])
        _, mu_se, sig_se = float(perr[0]), float(perr[1]), float(perr[2])
        d_fit_mean, d_fit_se = mu_f, mu_se
        x_curve = np.linspace(max(float(edges[0]) * 0.85, 1e-3), float(edges[-1]) * 1.1, 160)
        y_curve = _gaussian_hist(x_curve, amp_f, mu_f, sig_f)
        model_name = "Gaussian Particle Size Distribution Fit"
        eq_str = "f(D) = A / (σ·√(2π)) · exp(-(D - μ)² / (2σ²))"
        fit_params = [
            FitParameter(name="D_mean_fit", label="Fitted Mean Diameter μ", value=mu_f, std_error=mu_se, unit="nm"),
            FitParameter(name="sigma_nm", label="Distribution Std σ", value=sig_f, std_error=sig_se, unit="nm"),
            FitParameter(name="scale_nm_per_px", label="Scale Factor (经验默认值)" if scale_empirical else "Calibrated Scale Factor", value=nm_per_px, std_error=0.0, unit="nm/px", is_empirical_default_input=scale_empirical),
        ]

    # Render annotated particle overlay image
    overlay = rgb.copy()
    if roi_h < overlay.shape[0]:
        cv2.line(overlay, (0, roi_h), (overlay.shape[1] - 1, roi_h), (217, 119, 6), 1, cv2.LINE_AA)
    for idx_p, p in enumerate(particles):
        cv2.drawContours(overlay, [p["contour"]], -1, (16, 185, 129), 1, cv2.LINE_AA)
        cv2.circle(overlay, (int(round(p["cx"])), int(round(p["cy"]))), 2, (29, 78, 216), -1)
        if idx_p < 40:
            cv2.putText(
                overlay,
                str(idx_p + 1),
                (int(round(p["cx"])) + 3, int(round(p["cy"])) - 2),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.32,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )
    buf = io.BytesIO()
    Image.fromarray(overlay).save(buf, format="PNG")
    overlay_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    # Selection sensitivity sweep: threshold ±10% and circularity filter
    sensitivity = None
    if enable_sensitivity:
        trials: list[SensitivityTrial] = []
        for lbl, t_off, c_min in (
            ("阈值 -10%", -max(4, int(round(used_thr * 0.10))), min_circularity),
            ("阈值 -5%", -max(2, int(round(used_thr * 0.05))), min_circularity),
            ("当前阈值", 0, min_circularity),
            ("阈值 +5%", max(2, int(round(used_thr * 0.05))), min_circularity),
            ("阈值 +10%", max(4, int(round(used_thr * 0.10))), min_circularity),
            ("圆度下限 -0.10", 0, max(0.2, min_circularity - 0.10)),
            ("圆度下限 +0.10", 0, min(0.85, min_circularity + 0.10)),
        ):
            try:
                pts_t, _, _ = _segment_particles(
                    gray,
                    particle_polarity=particle_polarity,
                    threshold_mode="manual",
                    manual_threshold=int(np.clip(used_thr + t_off, 5, 250)),
                    blur_kernel=blur_kernel,
                    watershed_split=watershed_split,
                    watershed_min_dist_px=watershed_min_dist_px,
                    min_diam_px=min_diam_px,
                    max_diam_px=max_diam_px,
                    min_circularity=c_min,
                    exclude_bottom_pct=exclude_bottom_pct,
                )
                if len(pts_t) >= 3:
                    d_t = float(np.mean([x["diam_px"] * nm_per_px for x in pts_t]))
                    trials.append(
                        SensitivityTrial(
                            label=f"{lbl} (N={len(pts_t)})",
                            value=round(d_t, 2),
                            fit_se=round(d_se_emp, 2),
                            r_squared=round(r2, 4),
                            params={"threshold": used_thr + t_off, "min_circularity": c_min, "n_particles": len(pts_t)},
                        )
                    )
            except Exception:
                continue
        sensitivity = _build_sensitivity_summary(
            trials=trials,
            nominal_value=d_mean_emp,
            fit_se=d_se_emp,
            metric_name="mean_diameter_nm",
            metric_label="平均等效粒径 D_mean",
            unit="nm",
            sweep_description=f"扫描 {len(trials)} 组二值化阈值偏移（±5%/±10%）与圆度阈值，量化 SEM 粒径分割的人为选区误差",
            decimals=2,
        )

    q_warnings: list[QualityWarning] = []
    if scale_empirical:
        q_warnings.append(
            QualityWarning(
                code="sem_empirical_scale",
                severity="info",
                title="当前使用经验默认比例尺（请按标尺校准）",
                message=f"当前按 {nm_per_px:.3f} nm/px 换算粒径，若与您电镜标尺不符将引起线性偏差。",
                suggestion="请在右侧参数栏输入图像标尺实际长度 (nm) 与标尺像素宽 (px) 完成精确标定。",
            )
        )
    if n_part < 30:
        q_warnings.append(
            QualityWarning(
                code="sem_low_particle_count",
                severity="warning",
                title=f"统计颗粒数偏少（N = {n_part} < 30）",
                message="粒径分布统计建议至少包含 50–100 个独立颗粒，样本量偏少会导致分布尾部与 PDI 波动较大。",
                suggestion="可调整阈值/分水岭间距，或合并多视野 SEM 图像后统计。",
            )
        )
    if pdi > 0.25:
        q_warnings.append(
            QualityWarning(
                code="sem_high_polydispersity",
                severity="warning",
                title=f"粒径多分散度较高（PDI = {pdi:.2f}）",
                message="颗粒尺寸跨度较大，可能存在团聚体未完全拆开或双峰分布。",
                suggestion="建议检查标注叠加图中粘连颗粒，必要时开启分水岭分割并微调最小圆度。",
            )
        )
    sys_w = detect_residual_systematics(centers, resid, context="粒径分布拟合")
    if sys_w is not None and r2 < 0.90:
        q_warnings.append(sys_w)

    table_rows = [
        {"Metric": "Detected Particles (N)", "Value": n_part, "Std Error (±1σ)": "-", "Unit": "count"},
        {"Metric": "Empirical Mean D_mean", "Value": round(d_mean_emp, 2), "Std Error (±1σ)": round(d_se_emp, 2), "Unit": "nm"},
        {"Metric": "Empirical Std Dev σ", "Value": round(d_std_emp, 2), "Std Error (±1σ)": "-", "Unit": "nm"},
        {"Metric": "Fitted Distribution Mean", "Value": round(d_fit_mean, 2), "Std Error (±1σ)": round(d_fit_se, 2), "Unit": "nm"},
        {"Metric": "D10 / D50 / D90", "Value": f"{d10:.1f} / {d50:.1f} / {d90:.1f}", "Std Error (±1σ)": "-", "Unit": "nm"},
        {"Metric": "Polydispersity Index (PDI)", "Value": round(pdi, 4), "Std Error (±1σ)": "-", "Unit": ""},
        {"Metric": "Threshold Used", "Value": used_thr, "Std Error (±1σ)": "-", "Unit": "0–255"},
    ]

    gt_comp = None
    if ground_truth and "mean_diameter_nm" in ground_truth:
        d_true = float(ground_truth["mean_diameter_nm"])
        rel_err = abs(d_mean_emp - d_true) / max(d_true, 1e-6)
        n_true = int(ground_truth.get("n_particles", n_part))
        gt_comp = {
            "passed": bool(rel_err < 0.06 and n_part >= int(0.75 * n_true)),
            "D_true_nm": d_true,
            "D_measured_nm": round(d_mean_emp, 2),
            "D_rel_error_pct": round(rel_err * 100.0, 2),
            "N_true": n_true,
            "N_detected": n_part,
        }

    return ModuleProcessResponse(
        module="sem",
        sub_type="particle_size",
        title=f"SEM Nanoparticle Size Distribution (N={n_part}, D={d_mean_emp:.1f} ± {d_std_emp:.1f} nm)",
        x_label="Equivalent Diameter D / (nm)",
        y_label="Particle Count / (N)",
        plot_mode="2d",
        annotated_image_base64=overlay_b64,
        series=[
            SeriesData(name=f"Histogram (N={n_part})", x=centers.tolist(), y=counts.astype(float).tolist(), kind="processed", show_markers=True),
            SeriesData(name=f"{'Log-Normal' if use_log else 'Gaussian'} Fit (R²={r2:.3f})", x=x_curve.tolist(), y=y_curve.tolist(), kind="fit"),
        ],
        annotations=[
            PlotAnnotation(
                x=d_mean_emp,
                y=float(np.max(counts)),
                text=f"D = {d_mean_emp:.1f} ± {d_std_emp:.1f} nm\nD50 = {d50:.1f} nm (N={n_part})",
                ax_offset=(24.0, -10.0),
            )
        ],
        fit_report=FitReport(
            model_name=model_name,
            equation=eq_str,
            r_squared=r2,
            rmse=rmse,
            reduced_chi_sq=chi2,
            parameters=fit_params,
            residual=ResidualData(
                x=centers.tolist(),
                y=resid.tolist(),
                x_label="Equivalent Diameter D / (nm)",
                y_label="Count Residual",
                rmse=rmse,
            ),
            summary_metrics={
                "n_particles": n_part,
                "mean_diameter_nm": round(d_mean_emp, 2),
                "mean_diameter_se_nm": round(d_se_emp, 2),
                "std_diameter_nm": round(d_std_emp, 2),
                "d10_nm": round(d10, 2),
                "d50_nm": round(d50, 2),
                "d90_nm": round(d90, 2),
                "pdi": round(pdi, 4),
                "scale_nm_per_px": round(nm_per_px, 4),
                "r_squared": r2,
            },
        ),
        table_columns=["Metric", "Value", "Std Error (±1σ)", "Unit"],
        table_rows=table_rows,
        provenance=[
            ProvenanceStep(
                step="sem_particle_size_analysis",
                parameters={
                    "scale_nm_per_px": round(nm_per_px, 4),
                    "particle_polarity": particle_polarity,
                    "threshold_mode": threshold_mode,
                    "threshold_used": used_thr,
                    "blur_kernel": blur_kernel,
                    "watershed_split": watershed_split,
                    "watershed_min_dist_px": watershed_min_dist_px,
                    "min_diam_px": min_diam_px,
                    "max_diam_px": max_diam_px,
                    "min_circularity": min_circularity,
                    "exclude_bottom_pct": exclude_bottom_pct,
                    "dist_model": dist_model,
                    "n_particles": n_part,
                },
                empirical_defaults=["scale_nm_per_px", "min_circularity", "exclude_bottom_pct"] if scale_empirical else ["min_circularity"],
            )
        ],
        ground_truth_comparison=gt_comp,
        warnings=[f"{w.title}: {w.message}" for w in q_warnings],
        quality_warnings=q_warnings,
        sensitivity=sensitivity,
    )
