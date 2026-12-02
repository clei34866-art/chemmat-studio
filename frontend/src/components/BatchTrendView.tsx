import React, { useEffect, useRef, useState } from "react";
import {
  Download,
  FileJson,
  FileSpreadsheet,
  Play,
  Trash2,
  TrendingUp,
  Upload,
} from "lucide-react";
import {
  downloadData,
  downloadFigure,
  processBatchTrendApi,
  runLibraryBatchTrendApi,
  validateRecipeJson,
} from "../api";
import type {
  BatchTrendResponse,
  JournalStyle,
  ModuleName,
  RecipeDocument,
} from "../types";
import { MainPlotlyChart, ResidualPlotChart } from "./PlotlyChart";

export interface LibraryBatchSeedItem {
  file_id: number;
  filename: string;
  sample_label: string;
  x_value: number;
}

interface BatchRow {
  id: string;
  file?: File;
  libraryFileId?: number;
  filename: string;
  sampleLabel: string;
  xValue: string;
}

interface BatchTrendViewProps {
  defaultModule: ModuleName;
  defaultParams: Record<string, unknown>;
  journalStyle: JournalStyle;
  librarySeed?: {
    module: ModuleName;
    xAxisLabel: string;
    items: LibraryBatchSeedItem[];
  } | null;
  onClearLibrarySeed?: () => void;
}

const MODULE_METRICS: Record<ModuleName, { value: string; label: string }[]> = {
  spectroscopy: [
    { value: "auto", label: "自动（UV-Vis 带隙 Eg / 主峰位置）" },
    { value: "band_gap_ev", label: "UV-Vis 光学带隙 Eg (eV)" },
    { value: "urbach_energy_mev", label: "Urbach 尾能 Eu (meV)" },
    { value: "primary_peak_pos", label: "Raman / FTIR 主峰位置 (cm⁻¹)" },
  ],
  xrd: [
    { value: "auto", label: "自动（主峰 Scherrer 晶粒尺寸 D）" },
    { value: "primary_crystallite_size_nm", label: "主峰 Scherrer 晶粒尺寸 D (nm)" },
    { value: "mean_crystallite_size_nm", label: "平均晶粒尺寸 D_mean (nm)" },
    { value: "primary_peak_2theta", label: "主峰衍射角 2θ (°)" },
  ],
  xps: [
    { value: "auto", label: "自动（主峰结合能 BE）" },
    { value: "primary_peak_be_ev", label: "主峰结合能 BE (eV)" },
    { value: "primary_peak_fwhm_ev", label: "主峰半高宽 FWHM (eV)" },
  ],
  xy: [
    { value: "auto", label: "自动（线性斜率 k）" },
    { value: "slope", label: "线性拟合斜率 k" },
    { value: "intercept", label: "线性拟合截距 b" },
  ],
  electrochem: [
    { value: "auto", label: "自动（EIS Rct / CV·GCD 比电容）" },
    { value: "Rct", label: "EIS 电荷转移电阻 Rct (Ω)" },
    { value: "Rs", label: "EIS 溶液电阻 Rs (Ω)" },
    { value: "specific_capacitance_F_g", label: "比电容 C_s (F/g)" },
    { value: "capacity_retention_pct", label: "循环容量保持率 (%)" },
  ],
  contact_angle: [
    { value: "auto", label: "平均接触角 θ (°)" },
  ],
  thermal: [
    { value: "auto", label: "自动（TGA 主峰温度 / DSC 热焓 ΔH）" },
    { value: "primary_tpeak_c", label: "主失重/热效应峰温度 T_peak (°C)" },
    { value: "total_mass_loss_pct", label: "TGA 总失重 Δm (%)" },
    { value: "primary_enthalpy_j_g", label: "DSC 主峰热焓 ΔH (J/g)" },
  ],
  sem: [
    { value: "auto", label: "平均等效粒径 D_mean (nm)" },
  ],
};

function guessNumericFromName(name: string, fallback: number): string {
  const m = name.match(/(-?\d+(?:\.\d+)?)/);
  return m ? m[1] : String(fallback);
}

export const BatchTrendView: React.FC<BatchTrendViewProps> = ({
  defaultModule,
  defaultParams,
  journalStyle,
  librarySeed,
  onClearLibrarySeed,
}) => {
  const [module, setModule] = useState<ModuleName>(defaultModule);
  const [metricKey, setMetricKey] = useState<string>("auto");
  const [xAxisLabel, setXAxisLabel] = useState<string>("掺杂量 / (at.%)");
  const [rows, setRows] = useState<BatchRow[]>([]);
  const [sharedParams, setSharedParams] = useState<Record<string, unknown>>(defaultParams);
  const [recipeName, setRecipeName] = useState<string>("沿用当前单样工作台参数");
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [batchRes, setBatchRes] = useState<BatchTrendResponse | null>(null);
  const [exportBusy, setExportBusy] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const recipeInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (librarySeed && librarySeed.items.length > 0) {
      setModule(librarySeed.module);
      setXAxisLabel(librarySeed.xAxisLabel || "样品自变量");
      setRows(
        librarySeed.items.map((it, idx) => ({
          id: `lib-${it.file_id}-${idx}`,
          libraryFileId: it.file_id,
          filename: it.filename,
          sampleLabel: it.sample_label,
          xValue: String(it.x_value),
        }))
      );
      setBatchRes(null);
      setError(null);
      onClearLibrarySeed?.();
    }
  }, [librarySeed, onClearLibrarySeed]);

  const handleAddFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const incoming = Array.from(fileList);
    setRows((prev) => [
      ...prev,
      ...incoming.map((f, idx) => ({
        id: `up-${Date.now()}-${idx}-${f.name}`,
        file: f,
        filename: f.name,
        sampleLabel: f.name.replace(/\.[^.]+$/, ""),
        xValue: guessNumericFromName(f.name, prev.length + idx + 1),
      })),
    ]);
  };

  const handleImportRecipe = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    try {
      const text = await file.text();
      const parsed = JSON.parse(text) as RecipeDocument;
      const checked = await validateRecipeJson(parsed);
      setModule(checked.recipe.module);
      setSharedParams(checked.recipe.params);
      setRecipeName(`${checked.recipe.name} (${file.name})`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "配方 JSON 解析失败");
    }
  };

  const handleRun = async () => {
    if (rows.length < 2) {
      setError("批量趋势分析至少需要 2 份样品文件。");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const allFromLibrary = rows.every((r) => r.libraryFileId !== undefined);
      let res: BatchTrendResponse;
      if (allFromLibrary) {
        res = await runLibraryBatchTrendApi({
          module,
          file_entries: rows.map((r, i) => ({
            file_id: r.libraryFileId!,
            sample_label: r.sampleLabel || r.filename,
            x_value: Number.isFinite(Number(r.xValue)) ? Number(r.xValue) : i + 1,
          })),
          params: sharedParams,
          x_axis_label: xAxisLabel || "Sample Variable",
          metric_key: metricKey,
        });
      } else {
        const localRows = rows.filter((r) => r.file);
        if (localRows.length < 2) {
          throw new Error("请上传至少 2 份本地文件，或全部从样品库批量送入。");
        }
        res = await processBatchTrendApi(
          module,
          localRows.map((r) => r.file!),
          sharedParams,
          localRows.map((r, i) => ({
            sample_label: r.sampleLabel || r.filename,
            x_value: Number.isFinite(Number(r.xValue)) ? Number(r.xValue) : i + 1,
          })),
          xAxisLabel || "Sample Variable",
          metricKey
        );
      }
      setBatchRes(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "批量处理失败");
    } finally {
      setBusy(false);
    }
  };

  const handleExport = async (kind: "png300" | "svg" | "pdf" | "csv") => {
    if (!batchRes) return;
    setExportBusy(kind);
    try {
      if (kind === "png300") await downloadFigure(batchRes.trend_figure, journalStyle, "png", 300);
      else if (kind === "svg") await downloadFigure(batchRes.trend_figure, journalStyle, "svg", 300);
      else if (kind === "pdf") await downloadFigure(batchRes.trend_figure, journalStyle, "pdf", 300);
      else await downloadData(batchRes.trend_figure, "csv");
    } catch (err) {
      setError(err instanceof Error ? err.message : "导出失败");
    } finally {
      setExportBusy(null);
    }
  };

  return (
    <div className="mx-auto grid max-w-[1600px] grid-cols-1 gap-4 p-4 lg:grid-cols-[420px_minmax(0,1fr)]">
      {/* Left Configuration & Sample Series Table */}
      <div className="flex flex-col gap-3 rounded-lg border border-[#E2E8F0] bg-white p-3.5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-sm font-semibold text-[#0F172A]">
            <TrendingUp className="h-4 w-4 text-[#1D4ED8]" />
            <span>批量处理与趋势图</span>
          </div>
          <span className="rounded bg-[#EFF6FF] px-2 py-0.5 text-[10px] font-medium text-[#1D4ED8]">
            同一配方 · 双误差棒
          </span>
        </div>

        <div className="grid grid-cols-2 gap-2 text-xs">
          <div>
            <label className="mb-1 block text-[11px] font-medium text-[#475569]">表征模块</label>
            <select
              value={module}
              onChange={(e) => {
                setModule(e.target.value as ModuleName);
                setMetricKey("auto");
              }}
              className="w-full rounded border border-[#CBD5E1] bg-white px-2 py-1.5 text-xs"
            >
              <option value="spectroscopy">光谱 (UV-Vis/Raman/FTIR)</option>
              <option value="xrd">XRD 衍射</option>
              <option value="xps">XPS 能谱</option>
              <option value="electrochem">电化学 (EIS/CV/GCD)</option>
              <option value="xy">万能 XY</option>
              <option value="contact_angle">接触角</option>
              <option value="thermal">热分析 TGA / DSC</option>
              <option value="sem">SEM 粒径统计</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-[#475569]">纵轴提取指标</label>
            <select
              value={metricKey}
              onChange={(e) => setMetricKey(e.target.value)}
              className="w-full rounded border border-[#CBD5E1] bg-white px-2 py-1.5 text-xs"
            >
              {MODULE_METRICS[module].map((m) => (
                <option key={m.value} value={m.value}>
                  {m.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="text-xs">
          <label className="mb-1 block text-[11px] font-medium text-[#475569]">
            横轴自变量名称（如 掺杂量 / 烧结温度 / 退火时间）
          </label>
          <input
            type="text"
            value={xAxisLabel}
            onChange={(e) => setXAxisLabel(e.target.value)}
            className="w-full rounded border border-[#CBD5E1] px-2.5 py-1.5 text-xs"
            placeholder="例如：烧结温度 / (°C)"
          />
        </div>

        {/* Shared Recipe Banner */}
        <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs">
          <div className="flex items-center justify-between gap-2">
            <div>
              <div className="text-[11px] font-semibold text-[#334155]">统一处理配方</div>
              <div className="text-[11px] text-[#64748B]">{recipeName}</div>
            </div>
            <button
              type="button"
              onClick={() => recipeInputRef.current?.click()}
              className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-1 text-[11px] font-medium text-[#334155] hover:bg-[#F1F5F9]"
            >
              <FileJson className="h-3.5 w-3.5 text-[#1D4ED8]" />
              导入配方 JSON
            </button>
            <input
              ref={recipeInputRef}
              type="file"
              accept=".json"
              className="hidden"
              onChange={(e) => {
                handleImportRecipe(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
          </div>
          {Object.keys(sharedParams).length > 0 && (
            <div className="font-mono-num mt-1.5 flex flex-wrap gap-1 border-t border-[#E2E8F0] pt-1.5 text-[10px] text-[#475569]">
              {Object.entries(sharedParams)
                .filter(([, v]) => v !== null && v !== undefined && typeof v !== "object")
                .slice(0, 8)
                .map(([k, v]) => (
                  <span key={k} className="rounded bg-white px-1.5 py-0.5 ring-1 ring-[#E2E8F0]">
                    {k}={String(v)}
                  </span>
                ))}
            </div>
          )}
        </div>

        {/* Upload Multiple Files */}
        <div>
          <div className="mb-1.5 flex items-center justify-between">
            <span className="text-[11px] font-semibold text-[#334155]">
              样品序列（{rows.length} 份）
            </span>
            <div className="flex items-center gap-2">
              {rows.length > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setRows([]);
                    setBatchRes(null);
                  }}
                  className="text-[11px] text-[#64748B] hover:text-[#DC2626]"
                >
                  清空
                </button>
              )}
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1 rounded border border-[#1D4ED8] bg-[#EFF6FF] px-2 py-1 text-[11px] font-medium text-[#1D4ED8] hover:bg-[#DBEAFE]"
              >
                <Upload className="h-3 w-3" />
                批量添加文件
              </button>
              <input
                ref={fileInputRef}
                type="file"
                multiple
                className="hidden"
                onChange={(e) => {
                  handleAddFiles(e.target.files);
                  e.target.value = "";
                }}
              />
            </div>
          </div>

          {rows.length === 0 ? (
            <div className="rounded-md border border-dashed border-[#CBD5E1] bg-[#F8FAFC] p-5 text-center text-xs text-[#64748B]">
              点击「批量添加文件」上传一组同表征数据，或在「本地样品库」勾选多个样品一键送入。
            </div>
          ) : (
            <div className="max-h-[300px] space-y-1.5 overflow-y-auto pr-1">
              {rows.map((r, idx) => (
                <div
                  key={r.id}
                  className="grid grid-cols-[1fr_82px_24px] items-center gap-1.5 rounded border border-[#E2E8F0] bg-[#F8FAFC] p-1.5 text-xs"
                >
                  <div className="min-w-0">
                    <input
                      type="text"
                      value={r.sampleLabel}
                      onChange={(e) =>
                        setRows((prev) =>
                          prev.map((x) => (x.id === r.id ? { ...x, sampleLabel: e.target.value } : x))
                        )
                      }
                      className="w-full rounded border border-[#CBD5E1] bg-white px-1.5 py-0.5 text-[11px] font-medium text-[#0F172A]"
                      placeholder={`样品 ${idx + 1}`}
                    />
                    <div className="truncate text-[10px] text-[#64748B]">{r.filename}</div>
                  </div>
                  <input
                    type="number"
                    step="any"
                    value={r.xValue}
                    onChange={(e) =>
                      setRows((prev) =>
                        prev.map((x) => (x.id === r.id ? { ...x, xValue: e.target.value } : x))
                      )
                    }
                    title="横轴自变量数值 X"
                    className="font-mono-num w-full rounded border border-[#CBD5E1] bg-white px-1.5 py-1 text-xs"
                  />
                  <button
                    type="button"
                    onClick={() => setRows((prev) => prev.filter((x) => x.id !== r.id))}
                    className="text-[#94A3B8] hover:text-[#DC2626]"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <button
          type="button"
          disabled={busy || rows.length < 2}
          onClick={handleRun}
          className="inline-flex w-full items-center justify-center gap-1.5 rounded-md bg-[#1D4ED8] px-3 py-2 text-xs font-semibold text-white hover:bg-[#1E40AF] disabled:opacity-40"
        >
          <Play className="h-3.5 w-3.5" />
          {busy ? "批量计算与选区敏感性扫描中..." : "运行批量处理并生成趋势图"}
        </button>

        {error && (
          <div className="rounded border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-2 text-xs text-[#B91C1C]">
            {error}
          </div>
        )}
      </div>

      {/* Right Trend Figure & Summary Table */}
      <div className="flex min-w-0 flex-col gap-3">
        {!batchRes ? (
          <div className="flex min-h-[460px] flex-col items-center justify-center rounded-lg border border-dashed border-[#CBD5E1] bg-white p-10 text-center">
            <TrendingUp className="mb-2 h-8 w-8 text-[#94A3B8]" />
            <p className="text-sm font-medium text-[#334155]">
              批量趋势图将在此处生成（纯白期刊底 + 拟合/选区合成误差棒）
            </p>
            <p className="mt-1 text-xs text-[#64748B]">
              所有样品使用完全一致的处理参数或导入的配方 JSON，杜绝手工逐个调参导致的系统偏差
            </p>
          </div>
        ) : (
          <>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-3">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-[#0F172A]">
                    {batchRes.trend_figure.title}
                  </h2>
                  <p className="text-[11px] text-[#64748B]">
                    误差棒表示合成总误差 ±√(σ_拟合² + σ_选区²)，论文 PNG/SVG/PDF 导出同时叠加红内杠（±拟合误差）
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <button
                    type="button"
                    disabled={!!exportBusy}
                    onClick={() => handleExport("png300")}
                    className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs font-medium text-[#334155] hover:bg-[#F8FAFC]"
                  >
                    <Download className="h-3.5 w-3.5" />
                    PNG 300
                  </button>
                  <button
                    type="button"
                    disabled={!!exportBusy}
                    onClick={() => handleExport("svg")}
                    className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs font-medium text-[#334155] hover:bg-[#F8FAFC]"
                  >
                    SVG
                  </button>
                  <button
                    type="button"
                    disabled={!!exportBusy}
                    onClick={() => handleExport("pdf")}
                    className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs font-medium text-[#334155] hover:bg-[#F8FAFC]"
                  >
                    PDF
                  </button>
                  <button
                    type="button"
                    disabled={!!exportBusy}
                    onClick={() => handleExport("csv")}
                    className="inline-flex items-center gap-1 rounded bg-[#1D4ED8] px-2.5 py-1 text-xs font-medium text-white hover:bg-[#1E40AF]"
                  >
                    <FileSpreadsheet className="h-3.5 w-3.5" />
                    导出汇总 CSV
                  </button>
                </div>
              </div>

              <MainPlotlyChart result={batchRes.trend_figure} journalStyle={journalStyle} />

              {batchRes.trend_figure.fit_report?.residual && (
                <div className="mt-2 border-t border-[#F1F5F9] pt-2">
                  <ResidualPlotChart
                    residual={batchRes.trend_figure.fit_report.residual}
                    rSquared={batchRes.trend_figure.fit_report.r_squared}
                    journalStyle={journalStyle}
                  />
                </div>
              )}
            </div>

            <div className="rounded-lg border border-[#E2E8F0] bg-white p-3">
              <h3 className="mb-2 text-xs font-semibold text-[#0F172A]">
                批量汇总表（含单样拟合误差与选区敏感性误差）
              </h3>
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-xs">
                  <thead>
                    <tr className="border-b border-[#E2E8F0] text-[#64748B]">
                      <th className="px-2 py-1.5">样品名</th>
                      <th className="px-2 py-1.5">{batchRes.x_axis_label}</th>
                      <th className="px-2 py-1.5">{batchRes.metric_label}</th>
                      <th className="px-2 py-1.5">拟合误差 (±1σ)</th>
                      <th className="px-2 py-1.5">选区误差 (±1σ)</th>
                      <th className="px-2 py-1.5">总误差 (±1σ)</th>
                      <th className="px-2 py-1.5">单样 R²</th>
                      <th className="px-2 py-1.5">敏感性报告</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#F1F5F9]">
                    {batchRes.points.map((pt) => (
                      <tr key={`${pt.filename}-${pt.x_value}`} className="hover:bg-[#F8FAFC]">
                        <td className="px-2 py-1.5 font-medium text-[#0F172A]">{pt.sample_label}</td>
                        <td className="font-mono-num px-2 py-1.5">{pt.x_value}</td>
                        <td className="font-mono-num px-2 py-1.5 font-semibold text-[#1D4ED8]">
                          {pt.status === "ok" ? pt.y_value : "失败"}
                        </td>
                        <td className="font-mono-num px-2 py-1.5">± {pt.fit_se}</td>
                        <td className="font-mono-num px-2 py-1.5">± {pt.selection_se}</td>
                        <td className="font-mono-num px-2 py-1.5 font-medium">± {pt.combined_se}</td>
                        <td className="font-mono-num px-2 py-1.5">{pt.r_squared.toFixed(4)}</td>
                        <td className="font-mono-num px-2 py-1.5 text-[11px] text-[#475569]">
                          {pt.sensitivity_report || pt.error_message || "-"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
};
