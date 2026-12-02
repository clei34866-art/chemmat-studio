from __future__ import annotations

import numpy as np
from scipy.signal import find_peaks, peak_widths

from app.schemas.models import MissedPeakCandidate, PlotAnnotation, QualityWarning


def robust_sigma(values: np.ndarray) -> float:
    """Estimate noise standard deviation via Median Absolute Deviation (MAD)."""
    arr = np.asarray(values, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) < 3:
        return float(np.std(arr)) if len(arr) > 0 else 0.0
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    sigma = 1.4826 * mad
    if sigma <= 1e-12:
        sigma = float(np.std(arr))
    return sigma


def detect_residual_systematics(
    x: np.ndarray,
    residual: np.ndarray,
    *,
    context: str = "",
) -> QualityWarning | None:
    """Detect systematic arch/wave structure in fit residuals using Durbin-Watson, runs test, and quadratic R^2."""
    x_arr = np.asarray(x, dtype=float)
    r_arr = np.asarray(residual, dtype=float)
    valid = np.isfinite(x_arr) & np.isfinite(r_arr)
    x_arr = x_arr[valid]
    r_arr = r_arr[valid]
    n = len(r_arr)
    if n < 10:
        return None

    # Sort by x so spatial autocorrelation is evaluated in order
    order = np.argsort(x_arr)
    x_arr = x_arr[order]
    r_arr = r_arr[order]

    ss_tot = float(np.sum(r_arr ** 2))
    if ss_tot <= 1e-18:
        return None

    # 1. Durbin-Watson statistic (~2.0 for white noise; <1.15 means strong positive autocorrelation)
    dw = float(np.sum(np.diff(r_arr) ** 2) / ss_tot)

    # 2. Wald-Wolfowitz runs test around zero/median
    signs = np.sign(r_arr)
    nz = signs[signs != 0]
    z_runs = 0.0
    if len(nz) >= 8:
        n_pos = int(np.sum(nz > 0))
        n_neg = int(np.sum(nz < 0))
        if n_pos >= 2 and n_neg >= 2:
            runs = 1 + int(np.sum(nz[1:] != nz[:-1]))
            n_tot = n_pos + n_neg
            expected = 1.0 + (2.0 * n_pos * n_neg) / n_tot
            var_runs = (2.0 * n_pos * n_neg * (2.0 * n_pos * n_neg - n_tot)) / (
                (n_tot ** 2) * max(n_tot - 1, 1)
            )
            if var_runs > 1e-12:
                z_runs = (runs - expected) / float(np.sqrt(var_runs))

    # 3. Quadratic arch fraction on residual (catches arched Tauc / curved XY residuals)
    x_span = float(x_arr[-1] - x_arr[0]) or 1.0
    xn = 2.0 * (x_arr - x_arr[0]) / x_span - 1.0
    r_centered = r_arr - float(np.mean(r_arr))
    ss_c = float(np.sum(r_centered ** 2))
    r2_quad = 0.0
    if ss_c > 1e-18:
        coeffs = np.polyfit(xn, r_centered, 2)
        pred = np.polyval(coeffs, xn)
        r2_quad = max(0.0, 1.0 - float(np.sum((r_centered - pred) ** 2)) / ss_c)

    is_arched = r2_quad >= 0.42 and z_runs <= -1.8
    is_autocorr = dw <= 1.10 and z_runs <= -2.3
    if not (is_arched or is_autocorr):
        return None

    shape_desc = "拱形/弯曲系统偏差" if is_arched else "连续正相关波动（非随机白噪声）"
    prefix = f"{context}：" if context else ""
    return QualityWarning(
        code="residual_systematic_shape",
        severity="warning",
        title="残差呈系统形状",
        message=(
            f"{prefix}残差存在{shape_desc}（DW={dw:.2f}, z_runs={z_runs:.2f}, R²_quad={r2_quad:.2f}），"
            "±1σ 仅反映随机噪声，可能低估窗口/模型选择带来的系统误差。"
        ),
        suggestion="请检查拟合区间是否拖入平台/非线性区、是否存在漏峰，或切换更合适的物理模型。",
    )


def detect_negative_net_intensity(
    x: np.ndarray,
    y_net: np.ndarray,
    *,
    unit: str = "°",
) -> QualityWarning | None:
    """Detect baseline overfitting where baseline cuts into peak feet causing significant negative net intensity."""
    x_arr = np.asarray(x, dtype=float)
    y_arr = np.asarray(y_net, dtype=float)
    if len(y_arr) < 10:
        return None

    order = np.argsort(x_arr)
    x_arr = x_arr[order]
    y_arr = y_arr[order]

    y_span = float(np.max(y_arr) - np.min(y_arr))
    if y_span <= 1e-12:
        return None

    # Estimate noise floor from near-baseline lower half of data
    q60 = float(np.percentile(y_arr, 60))
    quiet = y_arr[y_arr <= q60]
    sigma_bg = robust_sigma(quiet) if len(quiet) >= 5 else robust_sigma(y_arr)
    thresh = -max(3.5 * sigma_bg, 0.025 * y_span)

    neg_mask = y_arr < thresh
    if not np.any(neg_mask):
        return None

    # Find contiguous negative segments with >= 3 points or deep dip (< -0.05 * y_span)
    idx = np.where(neg_mask)[0]
    splits = np.where(np.diff(idx) > 1)[0] + 1
    segments = np.split(idx, splits)
    bad_segs = [
        seg for seg in segments
        if len(seg) >= 3 or float(np.min(y_arr[seg])) < -0.05 * y_span
    ]
    if not bad_segs:
        return None

    worst = min(bad_segs, key=lambda s: float(np.min(y_arr[s])))
    min_val = float(np.min(y_arr[worst]))
    min_pct = abs(min_val) / y_span * 100.0
    x_lo, x_hi = float(x_arr[worst[0]]), float(x_arr[worst[-1]])
    region = f"{x_lo:.2f}–{x_hi:.2f}{unit}" if x_hi > x_lo else f"{x_lo:.2f}{unit}"

    return QualityWarning(
        code="negative_net_intensity",
        severity="warning",
        title="背底过拟合（净强度为负）",
        message=(
            f"在 {region} 检测到显著负净强度（最低 {min_val:.1f}，占峰幅 {min_pct:.1f}%），"
            "说明背底已切入峰脚，会导致半高宽偏小、晶粒尺寸或峰面积失真。"
        ),
        region=region,
        suggestion="建议增大 AsLS 平滑因子 λ（如 1e6–1e7）、调小 p（如 0.001–0.002），或切换 SNIP / Rubberband 背底。",
    )


def detect_missed_peaks(
    x: np.ndarray,
    residual: np.ndarray,
    existing_centers: list[float],
    *,
    min_sep: float = 0.5,
    z_thresh: float = 3.0,
    max_candidates: int = 12,
    unit: str = "°",
) -> list[MissedPeakCandidate]:
    """Missed-peak radar: find positive spikes > z_thresh * sigma_MAD left in fit residuals."""
    x_arr = np.asarray(x, dtype=float)
    r_arr = np.asarray(residual, dtype=float)
    if len(x_arr) < 10:
        return []

    order = np.argsort(x_arr)
    x_arr = x_arr[order]
    r_arr = r_arr[order]

    med = float(np.median(r_arr))
    r_pos = r_arr - med
    sigma = robust_sigma(r_arr)
    if sigma <= 1e-12:
        return []

    r_span = float(np.max(r_pos) - np.min(r_pos)) or 1.0
    dx = float(np.median(np.diff(x_arr))) if len(x_arr) > 1 else 0.05
    min_pts = max(2, int(round(max(min_sep * 0.6, dx * 2.0) / max(dx, 1e-6))))
    height_thr = z_thresh * sigma
    prom_thr = max(2.5 * sigma, 0.02 * r_span)

    pk_idx, props = find_peaks(r_pos, height=height_thr, prominence=prom_thr, distance=min_pts)
    if len(pk_idx) == 0:
        return []

    try:
        widths_pts, _, _, _ = peak_widths(r_pos, pk_idx, rel_height=0.5)
    except Exception:
        widths_pts = np.full(len(pk_idx), 4.0)

    candidates: list[MissedPeakCandidate] = []
    for k_i, pi in enumerate(pk_idx):
        cx = float(x_arr[pi])
        h = float(r_pos[pi])
        z = h / sigma
        # Filter peaks too close to already fitted centers (allow distinct shoulder if z > 6 and offset >= 0.35*min_sep)
        if existing_centers:
            nearest = min(abs(cx - ec) for ec in existing_centers)
            if nearest < 0.70 * min_sep and not (z >= 6.0 and nearest >= 0.35 * min_sep):
                continue
        fwhm_est = max(float(widths_pts[k_i]) * dx, dx * 2.0)
        candidates.append(
            MissedPeakCandidate(
                x=round(cx, 4),
                residual_height=round(h, 3),
                z_score=round(float(z), 2),
                suggested_fwhm=round(fwhm_est, 4),
                unit=unit,
            )
        )

    candidates.sort(key=lambda c: c.z_score, reverse=True)
    return candidates[:max_candidates]


def layout_non_overlapping_annotations(
    annotations: list[PlotAnnotation],
    x_range: tuple[float, float],
    y_range: tuple[float, float],
    *,
    max_labels: int = 12,
) -> tuple[list[PlotAnnotation], QualityWarning | None]:
    """Adjust annotation offsets to avoid overlapping text boxes in both Plotly and Matplotlib exports."""
    if not annotations:
        return [], None

    x_lo, x_hi = x_range
    y_lo, y_hi = y_range
    x_span = max(abs(x_hi - x_lo), 1e-9)
    y_span = max(abs(y_hi - y_lo), 1e-9)

    truncated = False
    selected = list(annotations)
    if max_labels > 0 and len(selected) > max_labels:
        # Keep highest-intensity peaks so major features remain labeled without clutter
        selected = sorted(selected, key=lambda a: a.y, reverse=True)[:max_labels]
        truncated = True
    selected.sort(key=lambda a: a.x)

    # Candidate (dx_pt, dy_pt) tiers converted approximately into normalized plot coordinates
    # Typical figure width ~480pt, height ~260pt
    pt_to_nx = 1.0 / 480.0
    pt_to_ny = 1.0 / 260.0
    tiers: list[tuple[float, float]] = [
        (0.0, 14.0),
        (0.0, 30.0),
        (-28.0, 22.0),
        (28.0, 22.0),
        (0.0, 46.0),
        (-38.0, 38.0),
        (38.0, 38.0),
        (0.0, 62.0),
        (-46.0, 54.0),
        (46.0, 54.0),
    ]

    placed_boxes: list[tuple[float, float, float, float]] = []
    laid_out: list[PlotAnnotation] = []
    residual_overlaps = 0

    def _overlaps(b1: tuple[float, float, float, float], b2: tuple[float, float, float, float]) -> bool:
        return not (b1[2] <= b2[0] or b1[0] >= b2[2] or b1[3] <= b2[1] or b1[1] >= b2[3])

    for ann in selected:
        nx = (ann.x - x_lo) / x_span
        ny = (ann.y - y_lo) / y_span
        lines = ann.text.split("\n")
        max_chars = max(len(ln) for ln in lines)
        bw = max(0.06, max_chars * 0.0085 + 0.025)
        bh = max(0.048, len(lines) * 0.046 + 0.012)

        chosen_offset = tiers[0]
        chosen_box: tuple[float, float, float, float] | None = None
        for dx_pt, dy_pt in tiers:
            cx = nx + dx_pt * pt_to_nx
            cy = ny + dy_pt * pt_to_ny
            box = (cx - bw / 2.0, cy, cx + bw / 2.0, cy + bh)
            if not any(_overlaps(box, pb) for pb in placed_boxes):
                chosen_offset = (dx_pt, dy_pt)
                chosen_box = box
                break

        if chosen_box is None:
            residual_overlaps += 1
            chosen_offset = tiers[-1]
            cx = nx + chosen_offset[0] * pt_to_nx
            cy = ny + chosen_offset[1] * pt_to_ny
            chosen_box = (cx - bw / 2.0, cy, cx + bw / 2.0, cy + bh)

        placed_boxes.append(chosen_box)
        laid_out.append(
            PlotAnnotation(
                x=ann.x,
                y=ann.y,
                text=ann.text,
                ax_offset=chosen_offset,
            )
        )

    warn: QualityWarning | None = None
    if residual_overlaps > 0:
        warn = QualityWarning(
            code="annotation_overlap",
            severity="warning",
            title="部分峰标注较密集",
            message=f"自动避让后仍有 {residual_overlaps} 处标注区域偏挤，导出论文图前建议适当调低「最多标注峰数」。",
            suggestion="可在右侧参数面板调小「图面最多标注峰数」（如 6–10 个强峰）以获得更干净的论文版面。",
        )
    elif truncated:
        warn = QualityWarning(
            code="annotations_trimmed",
            severity="info",
            title="已自动仅标注主要强峰",
            message=f"共拟合 {len(annotations)} 个峰，为避免文字压叠，图面仅标注最强的 {len(laid_out)} 个峰（完整结果见下方峰表）。",
            suggestion="如需增减图面标注数，可在参数面板调整「图面最多标注峰数」。",
        )

    return laid_out, warn
