import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  BookOpenText,
  CheckCircle2,
  ClipboardList,
  Copy,
  Info,
  LineChart,
  PlusCircle,
  Radar,
  Sigma,
  Table2,
  X,
} from "lucide-react";
import { generateMethodsParagraph } from "../api";
import type { JournalStyle, MethodsParagraphResponse, ModuleProcessResponse } from "../types";
import { EmpiricalBadge } from "./EmpiricalBadge";
import { MainPlotlyChart, MiniTaucChart, ResidualPlotChart, SensitivityStripChart } from "./PlotlyChart";

interface PlotWorkspaceProps {
  result: ModuleProcessResponse | null;
  journalStyle: JournalStyle;
  loading: boolean;
  extraPeakPositions?: number[];
  onAddMissedPeaks?: (positions: number[]) => void;
  onRemoveExtraPeak?: (position: number) => void;
  onSelectTaucGamma?: (gamma: number) => void;
}

type BottomTab = "fit" | "table" | "ground_truth" | "provenance" | "methods";

export const PlotWorkspace: React.FC<PlotWorkspaceProps> = ({
  result,
  journalStyle,
  loading,
  extraPeakPositions = [],
  onAddMissedPeaks,
  onRemoveExtraPeak,
  onSelectTaucGamma,
}) => {
  const [activeTab, setActiveTab] = useState<BottomTab>("fit");
  const [methodsText, setMethodsText] = useState<MethodsParagraphResponse | null>(null);
  const [methodsBusy, setMethodsBusy] = useState<boolean>(false);
  const [copiedLang, setCopiedLang] = useState<"zh" | "en" | null>(null);

  useEffect(() => {
    setMethodsText(null);
    setCopiedLang(null);
  }, [result]);

  useEffect(() => {
    if (activeTab === "methods" && result && !methodsText && !methodsBusy) {
      setMethodsBusy(true);
      generateMethodsParagraph([result])
        .then((res) => setMethodsText(res))
        .catch(() => setMethodsText(null))
        .finally(() => setMethodsBusy(false));
    }
  }, [activeTab, result, methodsText, methodsBusy]);

  const handleCopyMethods = async (lang: "zh" | "en") => {
    if (!methodsText) return;
    try {
      await navigator.clipboard.writeText(methodsText[lang]);
      setCopiedLang(lang);
      setTimeout(() => setCopiedLang(null), 1800);
    } catch {
      // Fallback ignored in headless environments
    }
  };

  if (!result) {
    return (
      <div className="flex flex-1 items-center justify-center rounded-lg border border-dashed border-[#CBD5E1] bg-white p-10 text-center">
        <div>
          <LineChart className="mx-auto mb-2 h-8 w-8 text-[#94A3B8]" />
          <p className="text-sm font-medium text-[#334155]">
            将任意实验数据文件拖入左侧，或点击「加载合成真值验证数据」开始分析
          </p>
          <p className="mt-1 text-xs text-[#64748B]">
            支持 CSV / TSV / TXT / DAT / XY / XLSX 及液滴图像 PNG / JPG
          </p>
        </div>
      </div>
    );
  }

  const fit = result.fit_report;
  const qWarnings = result.quality_warnings || [];
  const missedPeaks = result.missed_peaks || [];
  const comparisonPanels = result.comparison_panels || [];
  const urbach = result.urbach_energy || null;
  const sensitivity = result.sensitivity || null;
  const wh = (fit?.summary_metrics?.williamson_hall ?? null) as {
    n_peaks_used: number;
    crystallite_size_nm: number | null;
    crystallite_size_se_nm: number | null;
    microstrain_pct: number;
    microstrain_se_pct: number;
    r_squared: number;
    negative_intercept_warning?: boolean;
  } | null;
  const hasSeriousWarning = qWarnings.some((w) => w.severity === "warning" || w.severity === "error");

  return (
    <div className="flex min-w-0 flex-1 flex-col gap-3">
      {/* Quality Control Warning Banner (P1 质检警告栏) */}
      <div
        className={`rounded-lg border px-3 py-2 text-xs ${
          hasSeriousWarning
            ? "border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]"
            : qWarnings.length > 0
              ? "border-[#BFDBFE] bg-[#EFF6FF] text-[#1E40AF]"
              : "border-[#A7F3D0] bg-[#ECFDF5] text-[#047857]"
        }`}
      >
        {qWarnings.length === 0 ? (
          <div className="flex items-center gap-1.5 font-medium">
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
            <span>质检通过：未检测到负净强度、吸光度饱和、残差系统偏差或漏峰异常</span>
          </div>
        ) : (
          <div className="space-y-1.5">
            <div className="flex items-center justify-between font-semibold">
              <span className="inline-flex items-center gap-1.5">
                {hasSeriousWarning ? (
                  <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[#D97706]" />
                ) : (
                  <Info className="h-3.5 w-3.5 shrink-0 text-[#1D4ED8]" />
                )}
                质检警告栏（{qWarnings.length} 项提示）
              </span>
              <span className="text-[10px] font-normal opacity-80">
                自动扫描背底、饱和区、残差形状与漏峰
              </span>
            </div>
            <div className="space-y-1">
              {qWarnings.map((w, idx) => (
                <div
                  key={`${w.code}-${idx}`}
                  className={`rounded border px-2.5 py-1.5 ${
                    w.severity === "info"
                      ? "border-[#DBEAFE] bg-white/80 text-[#1E3A8A]"
                      : "border-[#FDE68A] bg-white/85 text-[#78350F]"
                  }`}
                >
                  <div className="flex flex-wrap items-center gap-1.5 font-semibold">
                    <span>{w.title}</span>
                    {w.region && (
                      <span className="font-mono-num rounded bg-[#FEF3C7] px-1.5 py-0.5 text-[10px] text-[#92400E]">
                        {w.region}
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 text-[11px] leading-snug opacity-90">{w.message}</p>
                  {w.suggestion && (
                    <p className="mt-0.5 text-[11px] font-medium text-[#1D4ED8]">
                      建议：{w.suggestion}
                    </p>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Main Figure + Synchronized Residual Plot Card (strict pure white background) */}
      <div className="relative rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-3">
        {loading && (
          <div className="absolute right-4 top-3 z-10 rounded bg-[#EFF6FF] px-2 py-0.5 text-[11px] font-medium text-[#1D4ED8]">
            计算更新中...
          </div>
        )}

        {result.plot_mode === "image" && result.annotated_image_base64 ? (
          <div className="flex flex-col items-center justify-center bg-white py-1">
            <div className="mb-1.5 text-[13px] font-semibold text-[#0F172A]">
              {result.title}
            </div>
            <img
              src={`data:image/png;base64,${result.annotated_image_base64}`}
              alt="Contact Angle Annotated Droplet"
              className="max-h-[345px] rounded border border-[#E2E8F0] object-contain"
            />
          </div>
        ) : result.annotated_image_base64 ? (
          <div className="grid grid-cols-1 items-center gap-3 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
            <div className="flex flex-col items-center justify-center rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2">
              <div className="mb-1 text-[11px] font-semibold text-[#334155]">
                颗粒分割轮廓标注图（绿框=统计颗粒 · 蓝点=质心）
              </div>
              <img
                src={`data:image/png;base64,${result.annotated_image_base64}`}
                alt="SEM Annotated Particles"
                className="max-h-[340px] w-full rounded object-contain"
              />
            </div>
            <MainPlotlyChart result={result} journalStyle={journalStyle} />
          </div>
        ) : (
          <MainPlotlyChart result={result} journalStyle={journalStyle} />
        )}

        {fit && fit.residual && fit.residual.x.length > 0 && (
          <div className="mt-2 border-t border-[#E2E8F0] pt-2">
            <ResidualPlotChart
              residual={fit.residual}
              rSquared={fit.r_squared}
              invertX={result.invert_x && result.plot_mode !== "image"}
              journalStyle={journalStyle}
            />
          </div>
        )}

        {/* Missed-Peak Radar Bar (P1 漏峰雷达) */}
        {(missedPeaks.length > 0 || extraPeakPositions.length > 0) && (
          <div className="mt-2.5 rounded-md border border-[#FDE68A] bg-[#FFFBEB] px-3 py-2 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 font-semibold text-[#92400E]">
                <Radar className="h-3.5 w-3.5 text-[#D97706]" />
                <span>
                  漏峰雷达（残差 &gt; 3σ 检出 {missedPeaks.length} 个候选峰）
                </span>
              </div>
              {missedPeaks.length > 0 && onAddMissedPeaks && (
                <button
                  type="button"
                  onClick={() => onAddMissedPeaks(missedPeaks.map((m) => m.x))}
                  className="inline-flex items-center gap-1 rounded bg-[#1D4ED8] px-2 py-1 text-[11px] font-semibold text-white hover:bg-[#1E40AF]"
                >
                  <PlusCircle className="h-3 w-3" />
                  全部一键加入拟合
                </button>
              )}
            </div>

            {missedPeaks.length > 0 && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {missedPeaks.map((m) => (
                  <button
                    key={m.x}
                    type="button"
                    onClick={() => onAddMissedPeaks?.([m.x])}
                    title={`残差高度 ${m.residual_height} (${m.z_score}σ)，点击一键加入拟合`}
                    className="font-mono-num inline-flex items-center gap-1 rounded border border-[#F59E0B] bg-white px-2 py-0.5 text-[11px] font-medium text-[#92400E] hover:bg-[#FEF3C7]"
                  >
                    <PlusCircle className="h-3 w-3 text-[#1D4ED8]" />
                    <span>
                      {m.x.toFixed(2)}
                      {m.unit}
                    </span>
                    <span className="text-[10px] text-[#B45309]">+{m.z_score.toFixed(1)}σ</span>
                  </button>
                ))}
              </div>
            )}

            {extraPeakPositions.length > 0 && (
              <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-[#FDE68A] pt-1.5">
                <span className="text-[11px] text-[#78350F]">已手动加入拟合：</span>
                {extraPeakPositions.map((pos) => (
                  <span
                    key={pos}
                    className="font-mono-num inline-flex items-center gap-1 rounded bg-[#EFF6FF] px-1.5 py-0.5 text-[11px] font-medium text-[#1D4ED8]"
                  >
                    {pos.toFixed(2)}
                    {onRemoveExtraPeak && (
                      <button
                        type="button"
                        onClick={() => onRemoveExtraPeak(pos)}
                        className="text-[#64748B] hover:text-[#B91C1C]"
                      >
                        <X className="h-3 w-3" />
                      </button>
                    )}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Selection Sensitivity Analysis Card (Stage 2 P1 核心卖点：量化人为选区误差) */}
      {sensitivity && (
        <div className="rounded-lg border border-[#BFDBFE] bg-white p-3">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-[#EFF6FF] px-1.5 py-0.5 text-[10px] font-semibold text-[#1D4ED8]">
                  选区敏感性分析
                </span>
                <h3 className="text-xs font-semibold text-[#0F172A]">
                  {sensitivity.metric_label} — 拟合误差 vs 人为选区误差量化
                </h3>
              </div>
              <p className="mt-0.5 text-[11px] text-[#64748B]">{sensitivity.sweep_description}</p>
            </div>
            <div className="font-mono-num rounded-md border border-[#BFDBFE] bg-[#EFF6FF] px-3 py-1.5 text-xs font-semibold text-[#1E3A8A]">
              {sensitivity.report_text}
            </div>
          </div>

          <div className="mt-2 grid grid-cols-2 gap-2 text-[11px] sm:grid-cols-4">
            <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5">
              <div className="text-[10px] text-[#64748B]">合成总误差 (±1σ_total)</div>
              <div className="font-mono-num font-semibold text-[#0F172A]">
                ± {sensitivity.combined_se} {sensitivity.unit}
              </div>
            </div>
            <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5">
              <div className="text-[10px] text-[#64748B]">选区 / 拟合误差比</div>
              <div className="font-mono-num font-semibold text-[#1D4ED8]">
                {sensitivity.fit_se > 1e-9
                  ? `${(sensitivity.selection_se / sensitivity.fit_se).toFixed(2)}×`
                  : sensitivity.selection_se > 0
                    ? "选区主导"
                    : "0.00×"}
              </div>
            </div>
            <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5">
              <div className="text-[10px] text-[#64748B]">四分位区间 (IQR)</div>
              <div className="font-mono-num font-semibold text-[#0F172A]">
                {sensitivity.iqr_range[0]} – {sensitivity.iqr_range[1]} {sensitivity.unit}
              </div>
            </div>
            <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5">
              <div className="text-[10px] text-[#64748B]">可行选区样本数</div>
              <div className="font-mono-num font-semibold text-[#0F172A]">
                N = {sensitivity.n_trials}（范围 {sensitivity.min_value}–{sensitivity.max_value}）
              </div>
            </div>
          </div>

          <div className="mt-2 rounded border border-[#E2E8F0] bg-white p-1">
            <SensitivityStripChart sensitivity={sensitivity} journalStyle={journalStyle} />
          </div>
        </div>
      )}

      {/* Williamson-Hall Joint Size & Microstrain Card (XRD ≥ 3 peaks) */}
      {wh && (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <span className="rounded bg-[#ECFDF5] px-1.5 py-0.5 text-[10px] font-semibold text-[#047857]">
                Williamson–Hall 联合分析
              </span>
              <span className="ml-2 font-semibold text-[#0F172A]">
                多峰解耦晶粒尺寸 D_WH 与晶格微应变 ε（β·cosθ = Kλ/D + 4ε·sinθ）
              </span>
            </div>
            <span className="font-mono-num text-[11px] text-[#475569]">
              使用 {wh.n_peaks_used} 个峰 · R² = {wh.r_squared.toFixed(4)}
            </span>
          </div>
          <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
            <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5">
              <div className="text-[10px] text-[#64748B]">W-H 晶粒尺寸 D_WH</div>
              <div className="font-mono-num font-semibold text-[#0F172A]">
                {wh.crystallite_size_nm != null
                  ? `${wh.crystallite_size_nm} ± ${wh.crystallite_size_se_nm ?? 0} nm`
                  : "截距 ≤ 0（微应变主导）"}
              </div>
            </div>
            <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5">
              <div className="text-[10px] text-[#64748B]">晶格微应变 ε</div>
              <div className="font-mono-num font-semibold text-[#1D4ED8]">
                {wh.microstrain_pct} ± {wh.microstrain_se_pct} %
              </div>
            </div>
            <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5">
              <div className="text-[10px] text-[#64748B]">物理提示</div>
              <div className="text-[11px] text-[#475569]">
                {wh.negative_intercept_warning
                  ? "截距偏负，建议先用 Si/LaB₆ 标样校准 β_inst"
                  : "已基于清洁衍射峰自动联合拟合"}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* UV-Vis Direct vs Indirect Transition Side-by-Side Comparison + Urbach Energy (P1 跃迁类型并排) */}
      {comparisonPanels.length >= 2 && (
        <div className="rounded-lg border border-[#E2E8F0] bg-[#FFFFFF] p-3">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-xs font-semibold text-[#0F172A]">
                直接跃迁 vs 间接跃迁并排对比（独立自动定位吸收边）
              </h3>
              <p className="text-[11px] text-[#64748B]">
                蓝色阴影为自动选定的线性吸收边窗口；点击「设为主图」可切换当前导出与主图跃迁类型
              </p>
            </div>
            {urbach && (
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 text-[11px]">
                <span className="text-[#475569]">Urbach 尾能 E_u：</span>
                <strong className="font-mono-num text-[#0F172A]">
                  {urbach.eu_mev.toFixed(1)} ± {urbach.eu_se_mev.toFixed(1)} meV
                </strong>
                <span className="font-mono-num ml-1.5 text-[10px] text-[#64748B]">
                  ({urbach.fit_window_ev[0]}–{urbach.fit_window_ev[1]} eV, R²={urbach.r_squared.toFixed(3)})
                </span>
              </div>
            )}
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {comparisonPanels.map((panel) => (
              <div
                key={panel.transition_type}
                className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2"
              >
                <div className="mb-1 flex items-center justify-between gap-2">
                  <div>
                    <div className="text-xs font-semibold text-[#0F172A]">{panel.label}</div>
                    <div className="font-mono-num text-[11px] text-[#475569]">
                      Eg = <strong className="text-[#1D4ED8]">{panel.eg_ev.toFixed(3)} ± {panel.eg_se_ev.toFixed(3)} eV</strong> · R² = {panel.r_squared.toFixed(4)}
                    </div>
                  </div>
                  {onSelectTaucGamma && (
                    <button
                      type="button"
                      onClick={() => onSelectTaucGamma(panel.gamma)}
                      className="rounded border border-[#1D4ED8] bg-white px-2 py-0.5 text-[11px] font-medium text-[#1D4ED8] hover:bg-[#EFF6FF]"
                    >
                      设为主图
                    </button>
                  )}
                </div>
                <div className="rounded border border-[#E2E8F0] bg-white p-1">
                  <MiniTaucChart panel={panel} journalStyle={journalStyle} />
                </div>
                <div className="font-mono-num mt-1 flex items-center justify-between text-[10px] text-[#64748B]">
                  <span>吸收边: {panel.edge_ev.toFixed(2)} eV</span>
                  <span>
                    窗口: {panel.fit_window_ev[0].toFixed(2)}–{panel.fit_window_ev[1].toFixed(2)} eV
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Bottom Analytical Tabs: Fit Parameters (±SE), Peak/Quant Table, Ground Truth Check, Provenance */}
      <div className="flex min-h-[210px] flex-col rounded-lg border border-[#E2E8F0] bg-[#FFFFFF]">
        <div className="flex items-center gap-1 border-b border-[#E2E8F0] bg-[#F8FAFC] px-3 py-1.5">
          <button
            type="button"
            onClick={() => setActiveTab("fit")}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium ${
              activeTab === "fit"
                ? "bg-white text-[#1D4ED8] shadow-2xs ring-1 ring-[#E2E8F0]"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <Sigma className="h-3.5 w-3.5" />
            拟合参数与误差 (±1σ SE)
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("table")}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium ${
              activeTab === "table"
                ? "bg-white text-[#1D4ED8] shadow-2xs ring-1 ring-[#E2E8F0]"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <Table2 className="h-3.5 w-3.5" />
            峰表 / 定量结果 ({result.table_rows.length})
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("ground_truth")}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium ${
              activeTab === "ground_truth"
                ? "bg-white text-[#047857] shadow-2xs ring-1 ring-[#E2E8F0]"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <CheckCircle2 className="h-3.5 w-3.5" />
            合成真值精度核验
            {result.ground_truth_comparison && (
              <span
                className={`ml-1 rounded px-1 py-0.5 text-[10px] font-semibold ${
                  result.ground_truth_comparison.passed
                    ? "bg-[#ECFDF5] text-[#047857]"
                    : "bg-[#FEF2F2] text-[#B91C1C]"
                }`}
              >
                {result.ground_truth_comparison.passed ? "PASS" : "CHECK"}
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("provenance")}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium ${
              activeTab === "provenance"
                ? "bg-white text-[#1D4ED8] shadow-2xs ring-1 ring-[#E2E8F0]"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <ClipboardList className="h-3.5 w-3.5" />
            处理参数溯源日志
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("methods")}
            className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 text-xs font-medium ${
              activeTab === "methods"
                ? "bg-white text-[#1D4ED8] shadow-2xs ring-1 ring-[#E2E8F0]"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <BookOpenText className="h-3.5 w-3.5" />
            方法段落（中/英）
          </button>
        </div>

        <div className="flex-1 overflow-auto p-3">
          {activeTab === "fit" && fit && (
            <div>
              <div className="mb-2 flex flex-wrap items-center gap-4 text-xs text-[#475569]">
                <span>
                  模型: <strong className="text-[#0F172A]">{fit.model_name}</strong>
                </span>
                <span className="font-mono-num">方程: {fit.equation}</span>
                <span className="font-mono-num">
                  R² = <strong className="text-[#0F172A]">{fit.r_squared.toFixed(5)}</strong>
                </span>
                <span className="font-mono-num">
                  RMSE = <strong className="text-[#0F172A]">{fit.rmse.toPrecision(4)}</strong>
                </span>
              </div>
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]">
                    <th className="px-2.5 py-1.5 font-medium">参数</th>
                    <th className="px-2.5 py-1.5 font-medium">拟合值</th>
                    <th className="px-2.5 py-1.5 font-medium">标准误差 (±1σ SE)</th>
                    <th className="px-2.5 py-1.5 font-medium">单位</th>
                    <th className="px-2.5 py-1.5 font-medium">属性说明</th>
                  </tr>
                </thead>
                <tbody>
                  {fit.parameters.map((p) => (
                    <tr key={p.name} className="border-b border-[#F1F5F9]">
                      <td className="px-2.5 py-1.5 font-medium text-[#0F172A]">{p.label}</td>
                      <td className="font-mono-num px-2.5 py-1.5 text-[#0F172A]">
                        {Math.abs(p.value) > 0 && (Math.abs(p.value) < 1e-3 || Math.abs(p.value) >= 1e5)
                          ? p.value.toExponential(4)
                          : p.value.toFixed(4)}
                      </td>
                      <td className="font-mono-num px-2.5 py-1.5 text-[#475569]">
                        {p.is_empirical_default_input && p.std_error === 0
                          ? "输入参数"
                          : `± ${
                              Math.abs(p.std_error) > 0 && (Math.abs(p.std_error) < 1e-3 || Math.abs(p.std_error) >= 1e5)
                                ? p.std_error.toExponential(3)
                                : p.std_error.toFixed(4)
                            }`}
                      </td>
                      <td className="font-mono-num px-2.5 py-1.5 text-[#64748B]">{p.unit || "-"}</td>
                      <td className="px-2.5 py-1.5">
                        {p.is_empirical_default_input ? <EmpiricalBadge /> : <span className="text-[#64748B]">回归估计值</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {activeTab === "table" && (
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]">
                  {result.table_columns.map((c) => (
                    <th key={c} className="px-2.5 py-1.5 font-medium">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {result.table_rows.map((row, idx) => (
                  <tr key={idx} className="border-b border-[#F1F5F9]">
                    {result.table_columns.map((c) => {
                      const val = String(row[c] ?? "-");
                      const isFlagged = c === "质量标记" && val !== "正常" && val !== "-";
                      return (
                        <td
                          key={c}
                          className={`font-mono-num px-2.5 py-1.5 ${
                            isFlagged ? "font-semibold text-[#B45309]" : "text-[#0F172A]"
                          }`}
                        >
                          {val}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {activeTab === "ground_truth" && (
            <div className="text-xs">
              {result.ground_truth_comparison ? (
                <div className="space-y-2">
                  <div
                    className={`inline-flex items-center gap-1.5 rounded px-2.5 py-1 font-semibold ${
                      result.ground_truth_comparison.passed
                        ? "bg-[#ECFDF5] text-[#047857]"
                        : "bg-[#FEF2F2] text-[#B91C1C]"
                    }`}
                  >
                    {result.ground_truth_comparison.passed
                      ? "✓ 合成真值精度验收通过"
                      : "⚠ 实测偏差超出阈值，请检查参数"}
                  </div>
                  <div className="grid grid-cols-2 gap-2 md:grid-cols-3">
                    {Object.entries(result.ground_truth_comparison)
                      .filter(([k]) => k !== "passed")
                      .map(([k, v]) => (
                        <div key={k} className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2">
                          <div className="text-[11px] text-[#64748B]">{k}</div>
                          <div className="font-mono-num mt-0.5 font-semibold text-[#0F172A]">
                            {typeof v === "object" ? JSON.stringify(v) : String(v)}
                          </div>
                        </div>
                      ))}
                  </div>
                </div>
              ) : (
                <p className="text-[#64748B]">
                  当前处理的是用户上传文件（无预设数学真值）；点击左侧「加载合成真值验证数据」可随时检验本模块算法精度。
                </p>
              )}
            </div>
          )}

          {activeTab === "provenance" && (
            <div className="space-y-2 text-xs">
              {result.provenance.map((step, i) => (
                <div key={i} className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
                  <div className="flex items-center justify-between">
                    <span className="font-mono-num font-semibold text-[#0F172A]">
                      #{i + 1} {step.step}
                    </span>
                    {step.empirical_defaults.length > 0 && (
                      <div className="flex items-center gap-1.5">
                        <EmpiricalBadge text={`含经验默认值: ${step.empirical_defaults.join(", ")}`} />
                      </div>
                    )}
                  </div>
                  <pre className="font-mono-num mt-1.5 overflow-x-auto text-[11px] text-[#475569]">
                    {JSON.stringify(step.parameters, null, 2)}
                  </pre>
                </div>
              ))}
            </div>
          )}

          {activeTab === "methods" && (
            <div className="space-y-3 text-xs">
              <p className="text-[11px] text-[#64748B]">
                所有数值严格提取自本次实际处理日志与拟合结果（绝不编造仪器型号或未记录参数），可直接粘贴到论文实验与数据处理章节。
              </p>
              {methodsBusy ? (
                <div className="py-4 text-center text-[#64748B]">正在根据处理日志生成中英文方法段...</div>
              ) : methodsText ? (
                <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                  <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                    <div className="mb-1.5 flex items-center justify-between">
                      <span className="font-semibold text-[#0F172A]">中文「数据处理方法」段落</span>
                      <button
                        type="button"
                        onClick={() => void handleCopyMethods("zh")}
                        className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-0.5 text-[11px] font-medium text-[#1D4ED8] hover:bg-[#EFF6FF]"
                      >
                        <Copy className="h-3 w-3" />
                        {copiedLang === "zh" ? "已复制" : "复制中文"}
                      </button>
                    </div>
                    <p className="whitespace-pre-wrap leading-relaxed text-[#334155]">
                      {methodsText.zh}
                    </p>
                  </div>
                  <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                    <div className="mb-1.5 flex items-center justify-between">
                      <span className="font-semibold text-[#0F172A]">English Data Processing Paragraph</span>
                      <button
                        type="button"
                        onClick={() => void handleCopyMethods("en")}
                        className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-0.5 text-[11px] font-medium text-[#1D4ED8] hover:bg-[#EFF6FF]"
                      >
                        <Copy className="h-3 w-3" />
                        {copiedLang === "en" ? "Copied" : "Copy EN"}
                      </button>
                    </div>
                    <p className="whitespace-pre-wrap leading-relaxed text-[#334155]">
                      {methodsText.en}
                    </p>
                  </div>
                </div>
              ) : (
                <div className="text-[#64748B]">暂无方法段输出。</div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
