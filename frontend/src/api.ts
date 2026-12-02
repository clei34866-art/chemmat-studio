import type {
  AnalysisRunRecord,
  BatchTrendResponse,
  ComposerPanelItem,
  DetectResponse,
  JournalStyle,
  MethodsParagraphResponse,
  ModuleName,
  ModuleProcessResponse,
  RecipeDocument,
  SampleDetail,
  SampleFileRecord,
  SyntheticDatasetResponse,
} from "./types";

export async function detectFile(file: File): Promise<DetectResponse> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch("/api/detect", { method: "POST", body: fd });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "文件自动识别失败");
  }
  return res.json();
}

export async function fetchSyntheticDataset(
  module: ModuleName,
  opts?: { sub_type?: string; angle_deg?: number }
): Promise<{
  files: File[];
  groundTruth: Record<string, unknown>;
  defaultParams: Record<string, unknown>;
}> {
  const qs = new URLSearchParams();
  if (opts?.sub_type) qs.set("sub_type", opts.sub_type);
  if (opts?.angle_deg !== undefined) qs.set("angle_deg", String(opts.angle_deg));
  const query = qs.toString() ? `?${qs.toString()}` : "";
  const res = await fetch(`/api/synthetic/${module}${query}`);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "合成数据生成失败");
  }
  const payload: SyntheticDatasetResponse = await res.json();
  const files = payload.files.map((item) => {
    const binStr = atob(item.content_base64);
    const bytes = new Uint8Array(binStr.length);
    for (let i = 0; i < binStr.length; i++) {
      bytes[i] = binStr.charCodeAt(i);
    }
    return new File([bytes], item.filename, { type: item.mime_type });
  });
  return {
    files,
    groundTruth: payload.ground_truth,
    defaultParams: payload.default_params,
  };
}

export async function processModuleData(
  module: ModuleName,
  files: File[],
  params: Record<string, unknown>,
  groundTruth?: Record<string, unknown> | null
): Promise<ModuleProcessResponse> {
  const fd = new FormData();
  for (const f of files) {
    fd.append("files", f);
  }
  fd.append("params_json", JSON.stringify(params));
  if (groundTruth) {
    fd.append("ground_truth_json", JSON.stringify(groundTruth));
  }
  const res = await fetch(`/api/process/${module}`, { method: "POST", body: fd });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "数据处理失败");
  }
  return res.json();
}

export async function downloadFigure(
  result: ModuleProcessResponse,
  journalStyle: JournalStyle,
  fmt: "png" | "svg" | "pdf",
  dpi: number
): Promise<void> {
  const res = await fetch("/api/export/figure", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ result, journal_style: journalStyle, fmt, dpi }),
  });
  if (!res.ok) {
    throw new Error("图表导出失败");
  }
  const blob = await res.blob();
  triggerBlobDownload(blob, `chemmat_${result.module}_${journalStyle}.${fmt}`);
}

export async function downloadData(
  result: ModuleProcessResponse,
  fmt: "csv" | "xlsx" | "json" | "origin"
): Promise<void> {
  const res = await fetch("/api/export/data", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ result, fmt }),
  });
  if (!res.ok) {
    throw new Error("数据导出失败");
  }
  const blob = await res.blob();
  const ext = fmt === "origin" ? "tsv" : fmt;
  const suffix = fmt === "origin" ? "origin" : "processed";
  triggerBlobDownload(blob, `chemmat_${result.module}_${suffix}.${ext}`);
}

function triggerBlobDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export interface ManualAngleResult {
  theta_left_deg: number;
  theta_right_deg: number;
  theta_mean_deg: number;
  contact_left: [number, number];
  contact_right: [number, number];
  circle_center?: [number, number];
  circle_radius?: number;
  image_width: number;
  image_height: number;
  annotated_image_base64: string;
}

export async function measureManualContactAngle(
  file: File,
  lines:
    | { baseline: number[]; tangent_left: number[]; tangent_right: number[] }
    | { baseline: number[]; arc_points: number[] }
): Promise<ManualAngleResult> {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("lines_json", JSON.stringify(lines));
  const res = await fetch("/api/contact-angle/manual", { method: "POST", body: fd });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "手动测角失败");
  }
  return res.json();
}

// --- Stage 2: Recipe JSON, Batch Trend & Local Sample Library ---

export async function sha256Hex(file: File): Promise<string> {
  const buf = await file.arrayBuffer();
  if (typeof crypto !== "undefined" && crypto.subtle) {
    const hash = await crypto.subtle.digest("SHA-256", buf);
    return Array.from(new Uint8Array(hash))
      .map((b) => b.toString(16).padStart(2, "0"))
      .join("");
  }
  return "";
}

export function downloadRecipeJson(recipe: RecipeDocument): void {
  const blob = new Blob([JSON.stringify(recipe, null, 2)], { type: "application/json" });
  const safeName = (recipe.name || `chemmat_${recipe.module}_recipe`).replace(/[^A-Za-z0-9_\u4e00-\u9fa5-]+/g, "_");
  triggerBlobDownload(blob, `${safeName}.chemmat-recipe.json`);
}

export async function validateRecipeJson(
  recipe: RecipeDocument
): Promise<{ valid: boolean; recipe: RecipeDocument; ignored_keys: string[] }> {
  const res = await fetch("/api/recipe/validate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(recipe),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "配方 JSON 校验失败");
  }
  return res.json();
}

export async function processBatchTrendApi(
  module: ModuleName,
  files: File[],
  params: Record<string, unknown>,
  meta: { sample_label: string; x_value: number }[],
  xAxisLabel: string,
  metricKey: string
): Promise<BatchTrendResponse> {
  const fd = new FormData();
  fd.append("module", module);
  for (const f of files) {
    fd.append("files", f);
  }
  fd.append("params_json", JSON.stringify(params));
  fd.append("meta_json", JSON.stringify(meta));
  fd.append("x_axis_label", xAxisLabel);
  fd.append("metric_key", metricKey);
  const res = await fetch("/api/batch/process", { method: "POST", body: fd });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "批量趋势处理失败");
  }
  return res.json();
}

export async function runLibraryBatchTrendApi(payload: {
  module: ModuleName;
  file_entries: { file_id: number; sample_label: string; x_value: number }[];
  params: Record<string, unknown>;
  x_axis_label: string;
  metric_key: string;
}): Promise<BatchTrendResponse> {
  const res = await fetch("/api/library/batch-trend", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "样品库批量趋势处理失败");
  }
  return res.json();
}

export async function listLibrarySamples(q?: string, tag?: string): Promise<SampleDetail[]> {
  const qs = new URLSearchParams();
  if (q) qs.set("q", q);
  if (tag) qs.set("tag", tag);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  const res = await fetch(`/api/library/samples${suffix}`);
  if (!res.ok) throw new Error("读取本地样品库失败");
  return res.json();
}

export async function createLibrarySample(payload: {
  code: string;
  name?: string;
  formula?: string;
  doping_value?: number | null;
  doping_unit?: string;
  calcination_temp_c?: number | null;
  variable_name?: string;
  variable_value?: number | null;
  synthesis_notes?: string;
  tags?: string[];
}): Promise<SampleDetail> {
  const res = await fetch("/api/library/samples", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "创建样品失败");
  }
  return res.json();
}

export async function updateLibrarySample(
  sampleId: number,
  payload: Record<string, unknown>
): Promise<SampleDetail> {
  const res = await fetch(`/api/library/samples/${sampleId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "更新样品失败");
  }
  return res.json();
}

export async function deleteLibrarySample(sampleId: number): Promise<void> {
  const res = await fetch(`/api/library/samples/${sampleId}`, { method: "DELETE" });
  if (!res.ok) throw new Error("删除样品失败");
}

export async function attachLibraryFile(
  sampleId: number,
  file: File,
  module?: string,
  subType?: string
): Promise<SampleFileRecord> {
  const fd = new FormData();
  fd.append("file", file);
  if (module) fd.append("module", module);
  if (subType) fd.append("sub_type", subType);
  const res = await fetch(`/api/library/samples/${sampleId}/files`, { method: "POST", body: fd });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "关联文件失败");
  }
  return res.json();
}

export async function fetchLibraryFileAsFile(fileRec: SampleFileRecord): Promise<File> {
  const res = await fetch(`/api/library/files/${fileRec.id}/download`);
  if (!res.ok) throw new Error("读取样品文件失败");
  const blob = await res.blob();
  return new File([blob], fileRec.filename, { type: blob.type || "text/csv" });
}

export async function deleteLibraryFile(fileId: number): Promise<void> {
  const res = await fetch(`/api/library/files/${fileId}`, { method: "DELETE" });
  if (!res.ok) throw new Error("删除文件失败");
}

export async function saveLibraryAnalysisRun(payload: {
  sample_id: number;
  file_id?: number | null;
  module: ModuleName;
  sub_type?: string | null;
  recipe: Record<string, unknown>;
  primary_metric_name: string;
  primary_metric_value?: number | null;
  fit_se?: number | null;
  selection_se?: number | null;
  r_squared?: number | null;
  sensitivity_report?: string;
  warning_count?: number;
}): Promise<AnalysisRunRecord> {
  const res = await fetch("/api/library/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "保存分析记录失败");
  }
  return res.json();
}

export async function deleteLibraryAnalysisRun(runId: number): Promise<void> {
  const res = await fetch(`/api/library/runs/${runId}`, { method: "DELETE" });
  if (!res.ok) throw new Error("删除分析记录失败");
}

// --- Stage 3: Bilingual Methods Writer & Multi-Panel Publication Composer ---

export async function generateMethodsParagraph(
  results: ModuleProcessResponse[],
  sampleName = ""
): Promise<MethodsParagraphResponse> {
  const res = await fetch("/api/methods/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ results, sample_name: sampleName }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "方法段生成失败");
  }
  return res.json();
}

export async function composeFigurePreview(
  panels: ComposerPanelItem[],
  layout: "auto" | "1x2" | "1x3" | "2x1" | "2x2" | "2x3",
  journalStyle: JournalStyle,
  sampleName = ""
): Promise<{ preview_base64: string; methods: MethodsParagraphResponse }> {
  const res = await fetch("/api/compose/figure", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      panels: panels.map((p) => ({ result: p.result, label: p.label, view: p.view })),
      layout,
      journal_style: journalStyle,
      fmt: "png",
      dpi: 160,
      sample_name: sampleName,
      preview_json: true,
    }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "多表征拼图渲染失败");
  }
  return res.json();
}

export async function downloadComposedFigure(
  panels: ComposerPanelItem[],
  layout: "auto" | "1x2" | "1x3" | "2x1" | "2x2" | "2x3",
  journalStyle: JournalStyle,
  fmt: "png" | "svg" | "pdf",
  dpi: number
): Promise<void> {
  const res = await fetch("/api/compose/figure", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      panels: panels.map((p) => ({ result: p.result, label: p.label, view: p.view })),
      layout,
      journal_style: journalStyle,
      fmt,
      dpi,
      preview_json: false,
    }),
  });
  if (!res.ok) throw new Error("拼图导出失败");
  const blob = await res.blob();
  triggerBlobDownload(blob, `chemmat_figure_${layout}_${journalStyle}.${fmt}`);
}

// --- Stage 4: XRD Si/LaB6 Calibration, User CIF Bragg Overlay & Open Plugins ---

export async function calibrateXrdInstrumentApi(file: File): Promise<{
  filename: string;
  n_peaks: number;
  recommended_beta_inst_deg: number;
  beta_inst_std_deg: number;
  caglioti: { U: number; V: number; W: number } | null;
}> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch("/api/xrd/calibrate-instrument", { method: "POST", body: fd });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "标样仪器展宽提取失败");
  }
  return res.json();
}

export async function parseUserCifPeaksApi(
  file: File,
  wavelengthAngstrom = 1.5406
): Promise<{
  filename: string;
  formula: string;
  space_group: string;
  n_peaks: number;
  peaks: { two_theta_deg: number; d_angstrom: number; hkl: string; rel_intensity_pct: number }[];
}> {
  const fd = new FormData();
  fd.append("file", file);
  fd.append("wavelength_angstrom", String(wavelengthAngstrom));
  const res = await fetch("/api/xrd/cif-peaks", { method: "POST", body: fd });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "CIF 解析失败");
  }
  return res.json();
}

export interface PluginDescriptor {
  id: string;
  name: string;
  version: string;
  author: string;
  description: string;
  parameters: { name: string; label: string; type: string; default: unknown; step?: number }[];
  has_synthetic: boolean;
  source_file: string;
}

export async function listLocalPlugins(): Promise<PluginDescriptor[]> {
  const res = await fetch("/api/plugins");
  if (!res.ok) throw new Error("获取本地插件列表失败");
  return res.json();
}

export async function fetchPluginSyntheticData(pluginId: string): Promise<{
  files: File[];
  defaultParams: Record<string, unknown>;
}> {
  const res = await fetch(`/api/plugins/${pluginId}/synthetic`);
  if (!res.ok) throw new Error("插件合成数据加载失败");
  const payload = await res.json();
  const files = (payload.files || []).map((item: { filename: string; content_base64: string; mime_type: string }) => {
    const binStr = atob(item.content_base64);
    const bytes = new Uint8Array(binStr.length);
    for (let i = 0; i < binStr.length; i++) bytes[i] = binStr.charCodeAt(i);
    return new File([bytes], item.filename, { type: item.mime_type || "text/csv" });
  });
  return { files, defaultParams: payload.default_params || {} };
}

export async function runLocalPlugin(
  pluginId: string,
  files: File[],
  params: Record<string, unknown>
): Promise<ModuleProcessResponse> {
  const fd = new FormData();
  for (const f of files) fd.append("files", f);
  fd.append("params_json", JSON.stringify(params));
  const res = await fetch(`/api/plugins/${pluginId}/process`, { method: "POST", body: fd });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "插件运行失败");
  }
  return res.json();
}
