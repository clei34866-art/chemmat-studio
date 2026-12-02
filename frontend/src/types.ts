export type ModuleName =
  | "xy"
  | "xrd"
  | "xps"
  | "contact_angle"
  | "electrochem"
  | "spectroscopy"
  | "thermal"
  | "sem";

export type JournalStyle = "nature" | "adv_mater" | "chinese_core";

export interface SeriesData {
  name: string;
  x: number[];
  y: number[];
  z?: number[] | null;
  y2?: number[] | null;
  y_err?: number[] | null;
  y_err_secondary?: number[] | null;
  kind: "raw" | "processed" | "baseline" | "fit" | "component" | "reference";
  line_style: "solid" | "dashed" | "dotted";
  show_markers: boolean;
  yaxis: "y" | "y2";
}

export interface ResidualData {
  x: number[];
  y: number[];
  y_imag?: number[] | null;
  x_label: string;
  y_label: string;
  rmse: number;
}

export interface FitParameter {
  name: string;
  label: string;
  value: number;
  std_error: number;
  unit: string;
  is_empirical_default_input: boolean;
}

export interface FitReport {
  model_name: string;
  equation: string;
  r_squared: number;
  rmse: number;
  reduced_chi_sq?: number | null;
  parameters: FitParameter[];
  residual: ResidualData;
  summary_metrics: Record<string, unknown>;
}

export interface PlotAnnotation {
  x: number;
  y: number;
  text: string;
  ax_offset: [number, number];
}

export interface ProvenanceStep {
  step: string;
  parameters: Record<string, unknown>;
  empirical_defaults: string[];
}

export interface QualityWarning {
  code: string;
  severity: "info" | "warning" | "error";
  title: string;
  message: string;
  region?: string | null;
  suggestion?: string | null;
}

export interface MissedPeakCandidate {
  x: number;
  residual_height: number;
  z_score: number;
  suggested_fwhm?: number | null;
  unit: string;
}

export interface UrbachResult {
  eu_mev: number;
  eu_se_mev: number;
  fit_window_ev: [number, number];
  r_squared: number;
  rmse: number;
  residual?: ResidualData | null;
}

export interface TaucComparisonPanel {
  transition_type: "direct" | "indirect";
  label: string;
  gamma: number;
  eg_ev: number;
  eg_se_ev: number;
  r_squared: number;
  rmse: number;
  fit_window_ev: [number, number];
  edge_ev: number;
  x_label: string;
  y_label: string;
  series: SeriesData[];
  residual: ResidualData;
  warnings: QualityWarning[];
}

export interface SensitivityTrial {
  label: string;
  value: number;
  fit_se: number;
  r_squared: number;
  params: Record<string, unknown>;
}

export interface SensitivityAnalysis {
  metric_name: string;
  metric_label: string;
  unit: string;
  nominal_value: number;
  fit_se: number;
  selection_se: number;
  combined_se: number;
  median_value: number;
  iqr_range: [number, number];
  min_value: number;
  max_value: number;
  n_trials: number;
  report_text: string;
  sweep_description: string;
  trials: SensitivityTrial[];
}

export interface ModuleProcessResponse {
  module: ModuleName;
  sub_type?: string | null;
  title: string;
  x_label: string;
  y_label: string;
  y2_label?: string | null;
  invert_x: boolean;
  equal_aspect: boolean;
  plot_mode: "2d" | "dual_y" | "waterfall_3d" | "image";
  series: SeriesData[];
  annotations: PlotAnnotation[];
  annotated_image_base64?: string | null;
  fit_report?: FitReport | null;
  table_columns: string[];
  table_rows: Record<string, unknown>[];
  provenance: ProvenanceStep[];
  ground_truth_comparison?: Record<string, unknown> | null;
  warnings: string[];
  quality_warnings?: QualityWarning[];
  missed_peaks?: MissedPeakCandidate[];
  comparison_panels?: TaucComparisonPanel[];
  urbach_energy?: UrbachResult | null;
  sensitivity?: SensitivityAnalysis | null;
}

export interface RecipeDocument {
  schema_version: string;
  name: string;
  created_at: string;
  module: ModuleName;
  sub_type?: string | null;
  journal_style: JournalStyle;
  params: Record<string, unknown>;
  input_files: { filename: string; sha256: string }[];
  summary_snapshot: Record<string, unknown>;
}

export interface BatchPointResult {
  filename: string;
  sample_label: string;
  x_value: number;
  y_value: number;
  fit_se: number;
  selection_se: number;
  combined_se: number;
  r_squared: number;
  warning_count: number;
  sensitivity_report?: string | null;
  status: "ok" | "error";
  error_message?: string | null;
}

export interface BatchTrendResponse {
  module: ModuleName;
  metric_key: string;
  metric_label: string;
  metric_unit: string;
  x_axis_label: string;
  recipe_params: Record<string, unknown>;
  points: BatchPointResult[];
  trend_figure: ModuleProcessResponse;
}

export interface SampleFileRecord {
  id: number;
  sample_id: number;
  filename: string;
  sha256: string;
  module: string;
  sub_type?: string | null;
  size_bytes: number;
  uploaded_at: string;
}

export interface AnalysisRunRecord {
  id: number;
  sample_id: number;
  file_id?: number | null;
  module: string;
  sub_type?: string | null;
  recipe: Record<string, unknown>;
  primary_metric_name: string;
  primary_metric_value?: number | null;
  fit_se?: number | null;
  selection_se?: number | null;
  r_squared?: number | null;
  sensitivity_report: string;
  warning_count: number;
  created_at: string;
}

export interface SampleDetail {
  id: number;
  code: string;
  name: string;
  formula: string;
  doping_value?: number | null;
  doping_unit: string;
  calcination_temp_c?: number | null;
  variable_name: string;
  variable_value?: number | null;
  synthesis_notes: string;
  tags: string[];
  created_at: string;
  updated_at: string;
  files: SampleFileRecord[];
  runs: AnalysisRunRecord[];
}

export interface DetectResponse {
  module: ModuleName;
  sub_type?: string | null;
  confidence: number;
  reason: string;
  is_image: boolean;
  columns: string[];
  preview_rows: unknown[][];
  suggested_params: Record<string, unknown>;
}

export interface UploadedEntry {
  id: string;
  file: File;
}

export interface SyntheticDatasetResponse {
  module: ModuleName;
  files: { filename: string; content_base64: string; mime_type: string }[];
  ground_truth: Record<string, unknown>;
  default_params: Record<string, unknown>;
}

export interface MethodsParagraphResponse {
  zh: string;
  en: string;
  per_module: { module: string; zh: string; en: string }[];
}

export interface ComposerPanelItem {
  id: string;
  result: ModuleProcessResponse;
  label: string;
  view: "auto" | "curve" | "image";
  sourceTitle: string;
}
