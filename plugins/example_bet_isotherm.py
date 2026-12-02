"""ChemMat Studio Official Example Plugin: BET Specific Surface Area (N2 Adsorption Isotherm).

Drop any `.py` file into `plugins/` exporting `PLUGIN_META` and `process(files, params)`
to extend ChemMat Studio without modifying core code.
"""
from __future__ import annotations

from typing import Any
import numpy as np

from app.core.diagnostics import detect_residual_systematics
from app.core.fitting import linear_fit_with_errors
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

PLUGIN_META: dict[str, Any] = {
    "id": "bet_surface_area",
    "name": "BET 比表面积（多点线性拟合）",
    "version": "1.0.0",
    "author": "ChemMat Studio Official Example Plugin",
    "description": "输入 N₂ 吸附等温线 (P/P0 vs V_ads cm³/g STP)，执行 Brunauer-Emmett-Teller 多点线性拟合，输出 S_BET ± 1σ、C 常数、残差与 P/P0 窗口选区敏感性。",
    "parameters": [
        {"name": "p_min", "label": "线性区起点 P/P0 (经验默认)", "type": "number", "default": 0.05, "step": 0.01},
        {"name": "p_max", "label": "线性区终点 P/P0 (经验默认)", "type": "number", "default": 0.30, "step": 0.01},
        {"name": "cross_section_nm2", "label": "吸附质分子截面积 σ (nm², N₂=0.162 经验默认)", "type": "number", "default": 0.162, "step": 0.001},
    ],
}

_AVOGADRO = 6.02214076e23
_MOLAR_VOL_STP_CM3 = 22414.0


def generate_synthetic() -> dict[str, Any]:
    """Generate synthetic N2 Type-II isotherm with exact ground-truth S_BET = 250.0 m²/g and C = 120."""
    rng = np.random.default_rng(707)
    s_true = 250.0
    c_true = 120.0
    vm_true = s_true * _MOLAR_VOL_STP_CM3 / (_AVOGADRO * 0.162e-18)  # cm3/g STP

    p_rel = np.linspace(0.02, 0.45, 36)
    v_ideal = (vm_true * c_true * p_rel) / ((1.0 - p_rel) * (1.0 + (c_true - 1.0) * p_rel))
    v_obs = v_ideal + rng.normal(0.0, 0.25, size=len(p_rel))
    lines = ["Relative Pressure (P/P0),Volume Adsorbed (cm3/g STP)"] + [
        f"{p:.4f},{v:.4f}" for p, v in zip(p_rel, v_obs)
    ]
    return {
        "files": [{"filename": "synthetic_bet_250m2g.csv", "content": "\n".join(lines).encode("utf-8")}],
        "ground_truth": {"S_BET_m2_g": s_true, "C_const": c_true},
        "default_params": {"p_min": 0.05, "p_max": 0.30, "cross_section_nm2": 0.162},
    }


def _bet_from_window(p: np.ndarray, v: np.ndarray, sigma_nm2: float) -> tuple[float, float, float, float, dict[str, Any]]:
    bet_y = p / (v * (1.0 - p))
    fit = linear_fit_with_errors(p, bet_y)
    s = float(fit["slope"])
    i = float(fit["intercept"])
    s_se = float(fit["slope_se"])
    i_se = float(fit["intercept_se"])
    denom = s + i
    if denom <= 1e-12:
        raise ValueError("BET 线性拟合斜率与截距之和非正。")
    vm = 1.0 / denom
    vm_se = float(np.hypot(s_se, i_se)) / (denom ** 2)
    factor = (_AVOGADRO * (sigma_nm2 * 1e-18)) / _MOLAR_VOL_STP_CM3
    s_bet = vm * factor
    s_bet_se = vm_se * factor
    c_val = (s / i + 1.0) if abs(i) > 1e-12 else float("inf")
    return s_bet, s_bet_se, c_val, vm, fit


def process(files: list[tuple[str, bytes]], params: dict[str, Any]) -> ModuleProcessResponse:
    if not files:
        raise ValueError("请上传 BET 吸附等温线数据文件 (P/P0 vs V_ads)。")
    pt = parse_tabular_bytes(files[0][0], files[0][1])
    p_all = pt.data[:, 0].astype(float)
    v_all = pt.data[:, 1].astype(float)
    order = np.argsort(p_all)
    p_all, v_all = p_all[order], v_all[order]

    p_min = float(params.get("p_min", 0.05))
    p_max = float(params.get("p_max", 0.30))
    sigma_nm2 = float(params.get("cross_section_nm2", 0.162))

    mask = (p_all >= p_min) & (p_all <= p_max) & (p_all > 0.0) & (p_all < 0.99) & (v_all > 0.0)
    if int(np.sum(mask)) < 4:
        raise ValueError(f"在 [{p_min}, {p_max}] 区间内有效点数不足 4 个，请调整 P/P0 范围。")

    p_fit = p_all[mask]
    v_fit = v_all[mask]
    bet_y_fit = p_fit / (v_fit * (1.0 - p_fit))
    s_bet, s_bet_se, c_val, vm, fit = _bet_from_window(p_fit, v_fit, sigma_nm2)

    # Selection sensitivity across feasible P/P0 windows
    trials: list[SensitivityTrial] = []
    for lo_t in (0.04, 0.05, 0.07, 0.09):
        for hi_t in (0.22, 0.26, 0.30, 0.34):
            if hi_t - lo_t < 0.12:
                continue
            mt = (p_all >= lo_t) & (p_all <= hi_t) & (p_all > 0.0) & (p_all < 0.99) & (v_all > 0.0)
            if int(np.sum(mt)) < 4:
                continue
            try:
                sb_t, se_t, c_t, _, f_t = _bet_from_window(p_all[mt], v_all[mt], sigma_nm2)
                if c_t > 0 and f_t["r_squared"] > 0.98:
                    trials.append(SensitivityTrial(
                        label=f"[{lo_t:.2f}, {hi_t:.2f}]",
                        value=round(sb_t, 2),
                        fit_se=round(se_t, 2),
                        r_squared=round(float(f_t["r_squared"]), 5),
                    ))
            except Exception:
                continue

    sensitivity = _build_sensitivity_summary(
        trials=trials,
        nominal_value=s_bet,
        fit_se=s_bet_se,
        metric_name="S_BET_m2_g",
        metric_label="BET 比表面积 S_BET",
        unit="m²/g",
        sweep_description=f"扫描 {len(trials)} 组可行 P/P0 线性窗口（0.04–0.34），量化 S_BET 的选区误差",
        decimals=2,
    )

    q_warnings: list[QualityWarning] = []
    if c_val <= 0:
        q_warnings.append(
            QualityWarning(
                code="bet_negative_c",
                severity="warning",
                title="BET C 常数出现负值（违背 Rouquerol 判据）",
                message=f"当前窗口 [{p_min}, {p_max}] 拟合截距为负（C = {c_val:.2f}），常见于微孔材料在过高 P/P0 区拟合。",
                suggestion="建议降低 P/P0 上限（如 0.01–0.10）直至截距与 C 常数均为正。",
            )
        )
    sys_w = detect_residual_systematics(p_fit, fit["residual"], context="BET 线性区")
    if sys_w is not None and fit["r_squared"] < 0.999:
        q_warnings.append(sys_w)

    return ModuleProcessResponse(
        module="xy",
        sub_type="bet_plugin",
        title=f"BET Multi-Point Surface Area (S_BET = {s_bet:.2f} ± {s_bet_se:.2f} m²/g)",
        x_label="Relative Pressure P/P0",
        y_label="P / [V·(P0 - P)] / (g/cm³)",
        series=[
            SeriesData(name=f"{pt.filename} (BET Transform)", x=p_fit.tolist(), y=bet_y_fit.tolist(), kind="raw", show_markers=True),
            SeriesData(name=f"BET Linear Fit (R²={fit['r_squared']:.5f})", x=p_fit.tolist(), y=fit["y_hat"].tolist(), kind="fit"),
        ],
        annotations=[
            PlotAnnotation(
                x=float(p_fit[len(p_fit) // 2]),
                y=float(fit["y_hat"][len(p_fit) // 2]),
                text=f"S_BET = {s_bet:.2f} ± {s_bet_se:.2f} m²/g\nC = {c_val:.1f}",
                ax_offset=(0.0, 22.0),
            )
        ],
        fit_report=FitReport(
            model_name="BET Multi-Point Linear Regression (Plugin)",
            equation="P / [V(P0 - P)] = 1/(V_m·C) + ((C - 1)/(V_m·C)) · (P/P0)",
            r_squared=float(fit["r_squared"]),
            rmse=float(fit["rmse"]),
            reduced_chi_sq=float(fit["reduced_chi_sq"]),
            parameters=[
                FitParameter(name="S_BET_m2_g", label="BET Surface Area S_BET", value=s_bet, std_error=s_bet_se, unit="m²/g"),
                FitParameter(name="V_m", label="Monolayer Capacity V_m", value=vm, std_error=0.0, unit="cm³/g STP"),
                FitParameter(name="C_const", label="BET C Constant", value=c_val, std_error=0.0, unit=""),
                FitParameter(name="cross_section_nm2", label="Molecular Cross-Section σ (经验默认值)", value=sigma_nm2, std_error=0.0, unit="nm²", is_empirical_default_input=True),
            ],
            residual=ResidualData(
                x=p_fit.tolist(),
                y=fit["residual"].tolist(),
                x_label="Relative Pressure P/P0",
                y_label="BET Fit Residual",
                rmse=float(fit["rmse"]),
            ),
            summary_metrics={
                "S_BET_m2_g": round(s_bet, 3),
                "S_BET_se_m2_g": round(s_bet_se, 3),
                "C_const": round(c_val, 2),
                "V_m_cm3_g": round(vm, 3),
                "r_squared": round(float(fit["r_squared"]), 6),
            },
        ),
        table_columns=["Metric", "Value", "Std Error (±1σ)", "Unit"],
        table_rows=[
            {"Metric": "BET Surface Area S_BET", "Value": round(s_bet, 2), "Std Error (±1σ)": round(s_bet_se, 2), "Unit": "m²/g"},
            {"Metric": "Monolayer Volume V_m", "Value": round(vm, 3), "Std Error (±1σ)": "-", "Unit": "cm³/g STP"},
            {"Metric": "BET C Constant", "Value": round(c_val, 2), "Std Error (±1σ)": "-", "Unit": ""},
            {"Metric": "R² (BET Window)", "Value": round(float(fit["r_squared"]), 6), "Std Error (±1σ)": "-", "Unit": ""},
        ],
        provenance=[
            ProvenanceStep(
                step="plugin_bet_surface_area",
                parameters={"p_min": p_min, "p_max": p_max, "cross_section_nm2": sigma_nm2},
                empirical_defaults=["p_min", "p_max", "cross_section_nm2"],
            )
        ],
        warnings=[f"{w.title}: {w.message}" for w in q_warnings],
        quality_warnings=q_warnings,
        sensitivity=sensitivity,
    )
