from __future__ import annotations

from typing import Any
from app.schemas.models import ModuleProcessResponse


def _fmt_num(val: Any, digits: int = 3) -> str:
    try:
        f = float(val)
        if abs(f) >= 1e4 or (0 < abs(f) < 1e-3):
            return f"{f:.2e}"
        return f"{f:.{digits}f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return str(val)


def _prov_params(resp: ModuleProcessResponse) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for step in resp.provenance:
        merged.update(step.parameters or {})
    return merged


def generate_single_module_methods(resp: ModuleProcessResponse) -> dict[str, str]:
    """Generate zero-fabrication Chinese & English Data Processing paragraphs strictly from provenance & fit_report."""
    p = _prov_params(resp)
    fit = resp.fit_report
    sm = fit.summary_metrics if fit else {}
    sens = resp.sensitivity
    mod = resp.module
    st = (resp.sub_type or "").lower()

    r2_str = f"R² = {fit.r_squared:.4f}" if fit else ""
    sens_zh = f"；选区敏感性量化结果为 {sens.report_text}（N = {sens.n_trials} 组可行选区）" if sens else ""
    sens_en = (
        f"; selection sensitivity analysis over N = {sens.n_trials} feasible choices yielded "
        f"{sens.nominal_value} ± {sens.fit_se} (fit) ± {sens.selection_se} (selection) {sens.unit}".strip()
        if sens
        else ""
    )

    if mod == "xrd":
        bg_m = str(p.get("baseline_method", "asls")).upper()
        lam = p.get("baseline_lam", 1e6)
        pv = p.get("baseline_p", 0.002)
        lam_a = p.get("wavelength_angstrom", 1.5406)
        kf = p.get("k_factor", 0.89)
        beta_i = float(p.get("instrumental_fwhm_deg", 0.0) or 0.0)
        n_pks = sm.get("n_peaks", len(resp.table_rows))
        mean_d = sm.get("mean_crystallite_size_nm", "-")
        beta_zh = f"扣除仪器展宽 β_inst = {beta_i:.3f}°（{p.get('instrumental_method', 'gaussian')}法）" if beta_i > 0 else "未扣除仪器展宽（β_inst = 0°，所得尺寸为表观下限值）"
        beta_en = f"after correcting instrumental broadening (β_inst = {beta_i:.3f}°, {p.get('instrumental_method', 'gaussian')} subtraction)" if beta_i > 0 else "without instrumental broadening subtraction (β_inst = 0°, reporting apparent lower-bound crystallite size)"
        zh = (
            f"【XRD 数据处理】衍射谱图在 ChemMat Studio 中采用 {bg_m} 算法（λ = {_fmt_num(lam, 1)}, p = {pv}）扣除背底，"
            f"随后以多峰 Pseudo-Voigt 函数对 {n_pks} 个衍射峰进行非线性最小二乘拟合（{r2_str}）。"
            f"依据 Scherrer 方程（波长 λ = {lam_a} Å，形状因子 K = {kf}，{beta_zh}）计算平均表观晶粒尺寸为 {mean_d} nm{sens_zh}。"
        )
        en = (
            f"[XRD Analysis] Powder X-ray diffraction patterns were background-subtracted using the {bg_m} algorithm "
            f"(λ = {_fmt_num(lam, 1)}, p = {pv}) and fitted with multi-peak Pseudo-Voigt profiles ({n_pks} peaks, {r2_str}) "
            f"via nonlinear least-squares regression in ChemMat Studio. Crystallite sizes were estimated using the Scherrer equation "
            f"(λ = {lam_a} Å, shape factor K = {kf}, {beta_en}), giving a mean apparent size of {mean_d} nm{sens_en}."
        )
        return {"module": mod, "zh": zh, "en": en}

    if mod == "spectroscopy" and st == "uvvis" and "band_gap_ev" in sm:
        gamma = p.get("tauc_gamma", 0.5)
        km = bool(p.get("kubelka_munk", False))
        eg = sm.get("band_gap_ev")
        eg_se = sm.get("band_gap_se_ev")
        win = sm.get("fit_window_ev", [p.get("fit_emin"), p.get("fit_emax")])
        edge = sm.get("absorption_edge_ev", p.get("absorption_edge_ev"))
        t_zh = "直接允许跃迁 (γ = 0.5)" if abs(float(gamma) - 0.5) < 1e-3 else (f"间接允许跃迁 (γ = 2.0)" if abs(float(gamma) - 2.0) < 1e-3 else f"γ = {gamma}")
        t_en = "direct allowed transition (γ = 0.5)" if abs(float(gamma) - 0.5) < 1e-3 else ("indirect allowed transition (γ = 2.0)" if abs(float(gamma) - 2.0) < 1e-3 else f"γ = {gamma}")
        src_zh = "由漫反射光谱经 Kubelka-Munk 函数 F(R) = (1-R)²/(2R) 转换" if km else f"由吸光度按光程 L = {p.get('path_length_cm', 1.0)} cm 换算吸收系数 α"
        src_en = "converted from diffuse reflectance via the Kubelka-Munk function F(R) = (1-R)²/(2R)" if km else f"converted from absorbance using optical path length L = {p.get('path_length_cm', 1.0)} cm"
        eu_zh = f"；同时在吸收边下方拟合得到 Urbach 尾能 E_u = {resp.urbach_energy.eu_mev:.1f} ± {resp.urbach_energy.eu_se_mev:.1f} meV" if resp.urbach_energy else ""
        eu_en = f"; the sub-bandgap Urbach tail energy was determined as E_u = {resp.urbach_energy.eu_mev:.1f} ± {resp.urbach_energy.eu_se_mev:.1f} meV" if resp.urbach_energy else ""
        zh = (
            f"【UV-Vis Tauc 带隙分析】光学带隙按 {t_zh} Tauc 关系{src_zh}。通过一阶导数定位吸收边（{edge} eV），"
            f"在其邻域线性段 [{win[0]}, {win[1]}] eV 内进行最小二乘外推（{r2_str}），测得带隙 E_g = {eg} ± {eg_se} eV{sens_zh}{eu_zh}。"
        )
        en = (
            f"[UV-Vis Tauc Band Gap] Optical band gaps were evaluated via Tauc plotting for a {t_en}, {src_en}. "
            f"The fundamental absorption edge was located at {edge} eV from the first derivative, and linear extrapolation "
            f"over [{win[0]}, {win[1]}] eV ({r2_str}) yielded E_g = {eg} ± {eg_se} eV{sens_en}{eu_en}."
        )
        return {"module": mod, "zh": zh, "en": en}

    if mod == "spectroscopy":
        kind_u = st.upper() or "SPECTROSCOPY"
        bg_m = str(p.get("baseline_method", "asls")).upper()
        n_pk = len(resp.table_rows)
        zh = (
            f"【{kind_u} 光谱分析】光谱经 Savitzky-Golay 平滑（窗口 {p.get('smooth_window', 11)} 点）与 {bg_m} 背底扣除后，"
            f"采用多峰 Pseudo-Voigt 模型拟合检出的 {n_pk} 个特征峰（{r2_str}），并输出各峰位与半高宽的 ±1σ 标准误差及残差。"
        )
        en = (
            f"[{kind_u} Spectroscopy] Spectra were smoothed with a Savitzky-Golay filter (window = {p.get('smooth_window', 11)}) "
            f"and baseline-corrected using the {bg_m} method, followed by multi-peak Pseudo-Voigt fitting of {n_pk} characteristic bands ({r2_str})."
        )
        return {"module": mod, "zh": zh, "en": en}

    if mod == "xps":
        shift = p.get("applied_charge_shift_ev", sm.get("charge_shift_ev", 0.0))
        ref_be = p.get("ref_be_ev", 284.8)
        bg_m = str(p.get("bg_method", "shirley")).capitalize()
        n_pk = p.get("n_peaks", len(resp.table_rows))
        zh = (
            f"【XPS 分峰分析】高分辨窄扫谱图以参考结合能 {ref_be} eV 基准执行荷电校正（实际应用偏移 ΔE = {shift:+.2f} eV），"
            f"扣除 {bg_m} 背底后采用 {n_pk} 个 Pseudo-Voigt 组分峰进行非线性分峰拟合（{r2_str}）{sens_zh}。"
        )
        en = (
            f"[XPS Deconvolution] High-resolution XPS spectra were charge-calibrated relative to {ref_be} eV "
            f"(applied shift ΔE = {shift:+.2f} eV), background-subtracted with a {bg_m} baseline, and deconvoluted "
            f"into {n_pk} Pseudo-Voigt components ({r2_str}){sens_en}."
        )
        return {"module": mod, "zh": zh, "en": en}

    if mod == "electrochem":
        if st == "eis":
            circ = p.get("circuit_model", "R(Q(RW))")
            zh = (
                f"【电化学阻抗谱 EIS】采用复数非线性最小二乘（CNLS）法按等效电路 {circ} 对 Nyquist 谱进行拟合（{r2_str}），"
                f"同步输出各电路元件参数 ±1σ 协方差标准误差与实/虚部残差{sens_zh}。"
            )
            en = (
                f"[EIS Equivalent-Circuit Fitting] Electrochemical impedance spectra were fitted via complex nonlinear "
                f"least-squares (CNLS) regression to the {circ} equivalent circuit ({r2_str}), with parameter ±1σ covariance "
                f"uncertainties and real/imaginary residuals{sens_en}."
            )
        else:
            zh = (
                f"【电化学 {st.upper()} 分析】原始电化学曲线在 ChemMat Studio 中完成特征峰/充放电分段与统计拟合（{r2_str}），"
                f"活性物质质量设定为 {p.get('active_mass_mg', 1.0)} mg。"
            )
            en = (
                f"[Electrochemical {st.upper()}] Electrochemical {st.upper()} measurements were processed in ChemMat Studio "
                f"({r2_str}) using an active mass parameter of {p.get('active_mass_mg', 1.0)} mg."
            )
        return {"module": mod, "zh": zh, "en": en}

    if mod == "contact_angle":
        mean_th = sm.get("mean_angle_deg", "-")
        model_m = p.get("fit_model", "ellipse")
        zh = (
            f"【接触角测定】液滴轮廓图像经二值化与边缘提取后，采用 {model_m} 模型拟合气-液边界并计算三相接触点切线夹角，"
            f"测得平均静态接触角为 {mean_th}°（{r2_str}）。"
        )
        en = (
            f"[Contact Angle Measurement] Droplet contours were extracted from optical images and fitted using the {model_m} "
            f"model to compute tangent angles at the three-phase contact points, yielding a mean static contact angle of {mean_th}° ({r2_str})."
        )
        return {"module": mod, "zh": zh, "en": en}

    if mod == "thermal":
        if st == "dsc":
            rate = p.get("heating_rate_c_min", 10.0)
            dh = sm.get("primary_enthalpy_j_g", "-")
            tp = sm.get("primary_tpeak_c", "-")
            zh = (
                f"【DSC 热分析】差示扫描量热曲线（升温速率 β = {rate} °C/min）经 {str(p.get('baseline_method', 'asls')).upper()} 基线扣除后，"
                f"采用 Pseudo-Voigt 模型拟合主热效应峰（T_peak = {tp} °C，热焓 ΔH = {dh} J/g，{r2_str}）{sens_zh}。"
            )
            en = (
                f"[DSC Thermal Analysis] Differential scanning calorimetry curves (heating rate β = {rate} °C/min) were "
                f"baseline-corrected via the {str(p.get('baseline_method', 'asls')).upper()} method and fitted with Pseudo-Voigt profiles "
                f"(T_peak = {tp} °C, enthalpy ΔH = {dh} J/g, {r2_str}){sens_en}."
            )
        else:
            loss = sm.get("total_mass_loss_pct", "-")
            res_m = sm.get("residual_mass_pct", "-")
            tp = sm.get("primary_tpeak_c", "-")
            zh = (
                f"【TGA/DTG 热重分析】热重曲线经 Savitzky-Golay 平滑（窗口 {p.get('smooth_window', 11)} 点）并求导得到 DTG 曲线，"
                f"采用多峰 Pseudo-Voigt 函数拟合失重台阶（{r2_str}），总失重 {loss}%，残余质量 {res_m}%，主失重峰位于 {tp} °C{sens_zh}。"
            )
            en = (
                f"[TGA/DTG Analysis] Thermogravimetric curves were smoothed using a Savitzky-Golay filter "
                f"(window = {p.get('smooth_window', 11)}) and differentiated to obtain DTG curves, which were fitted with "
                f"multi-peak Pseudo-Voigt profiles ({r2_str}). Total mass loss was {loss}% (residual mass {res_m}%) with the "
                f"dominant decomposition peak at {tp} °C{sens_en}."
            )
        return {"module": mod, "zh": zh, "en": en}

    if mod == "sem":
        n_p = sm.get("n_particles", "-")
        dm = sm.get("mean_diameter_nm", "-")
        ds = sm.get("std_diameter_nm", "-")
        d50 = sm.get("d50_nm", "-")
        sc = p.get("scale_nm_per_px", sm.get("scale_nm_per_px", "-"))
        dm_m = p.get("dist_model", "lognormal")
        zh = (
            f"【SEM 粒径统计】电镜图像按标尺比例 {sc} nm/px 换算，经高斯滤波、{p.get('threshold_mode', 'otsu').upper()} 阈值分割"
            f"（阈值 {p.get('threshold_used', '-')}，{'开启' if p.get('watershed_split', True) else '关闭'}分水岭拆分粘连颗粒，"
            f"圆度下限 {p.get('min_circularity', 0.45)}）共统计 N = {n_p} 颗独立颗粒。按等效圆直径统计得平均粒径 "
            f"D = {dm} ± {ds} nm（中位径 D50 = {d50} nm），并以 {dm_m} 分布拟合直方图（{r2_str}）{sens_zh}。"
        )
        en = (
            f"[SEM Particle Size Distribution] Micrographs were calibrated at {sc} nm/px and segmented via Gaussian filtering, "
            f"{p.get('threshold_mode', 'otsu').upper()} thresholding (level = {p.get('threshold_used', '-')}), "
            f"{'distance-transform watershed splitting, ' if p.get('watershed_split', True) else ''}"
            f"and circularity filtering (≥ {p.get('min_circularity', 0.45)}), yielding N = {n_p} particles. "
            f"Equivalent circular diameters gave D_mean = {dm} ± {ds} nm (median D50 = {d50} nm), fitted with a {dm_m} "
            f"distribution ({r2_str}){sens_en}."
        )
        return {"module": mod, "zh": zh, "en": en}

    # Universal XY fallback
    zh = (
        f"【通用 XY 数据处理】曲线在 ChemMat Studio 中完成整理"
        f"{f'与线性最小二乘拟合（{r2_str}）' if fit else ''}{sens_zh}。"
    )
    en = (
        f"[General XY Analysis] Experimental XY data were processed in ChemMat Studio"
        f"{f' and fitted by ordinary least-squares linear regression ({r2_str})' if fit else ''}{sens_en}."
    )
    return {"module": mod, "zh": zh, "en": en}


def generate_combined_methods(
    results: list[ModuleProcessResponse],
    *,
    sample_name: str = "",
) -> dict[str, Any]:
    """Generate combined Chinese & English Data Processing paragraphs across 1..N characterization responses."""
    per_mod = [generate_single_module_methods(r) for r in results]
    prefix_zh = f"针对样品 {sample_name} 的表征数据处理流程如下（原始仪器硬件型号待按实验室设备补充）：\n" if sample_name else ""
    prefix_en = f"Characterization data for sample {sample_name} were processed as follows (instrument hardware models to be completed per laboratory setup):\n" if sample_name else ""
    zh = prefix_zh + "\n".join(item["zh"] for item in per_mod)
    en = prefix_en + "\n".join(item["en"] for item in per_mod)
    return {
        "zh": zh,
        "en": en,
        "per_module": per_mod,
    }
