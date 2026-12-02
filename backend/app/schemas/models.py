from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

ModuleName = Literal[
    "xy",
    "xrd",
    "xps",
    "contact_angle",
    "electrochem",
    "spectroscopy",
    "thermal",
    "sem",
]

JournalStyle = Literal["nature", "adv_mater", "chinese_core"]


class SeriesData(BaseModel):
    name: str
    x: list[float]
    y: list[float]
    z: list[float] | None = None
    y2: list[float] | None = None
    y_err: list[float] | None = None
    y_err_secondary: list[float] | None = None
    kind: Literal["raw", "processed", "baseline", "fit", "component", "reference"] = "processed"
    line_style: Literal["solid", "dashed", "dotted"] = "solid"
    show_markers: bool = False
    yaxis: Literal["y", "y2"] = "y"


class ResidualData(BaseModel):
    x: list[float]
    y: list[float]
    y_imag: list[float] | None = None
    x_label: str = "X"
    y_label: str = "Residual"
    rmse: float = 0.0


class FitParameter(BaseModel):
    name: str
    label: str
    value: float
    std_error: float
    unit: str = ""
    is_empirical_default_input: bool = False


class FitReport(BaseModel):
    model_name: str
    equation: str
    r_squared: float
    rmse: float
    reduced_chi_sq: float | None = None
    parameters: list[FitParameter] = Field(default_factory=list)
    residual: ResidualData
    summary_metrics: dict[str, Any] = Field(default_factory=dict)


class PlotAnnotation(BaseModel):
    x: float
    y: float
    text: str
    ax_offset: tuple[float, float] = (0.0, 14.0)


class ProvenanceStep(BaseModel):
    step: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    empirical_defaults: list[str] = Field(default_factory=list)


class QualityWarning(BaseModel):
    code: str
    severity: Literal["info", "warning", "error"] = "warning"
    title: str
    message: str
    region: str | None = None
    suggestion: str | None = None


class MissedPeakCandidate(BaseModel):
    x: float
    residual_height: float
    z_score: float
    suggested_fwhm: float | None = None
    unit: str = ""


class UrbachResult(BaseModel):
    eu_mev: float
    eu_se_mev: float
    fit_window_ev: tuple[float, float]
    r_squared: float
    rmse: float
    residual: ResidualData | None = None


class TaucComparisonPanel(BaseModel):
    transition_type: Literal["direct", "indirect"]
    label: str
    gamma: float
    eg_ev: float
    eg_se_ev: float
    r_squared: float
    rmse: float
    fit_window_ev: tuple[float, float]
    edge_ev: float
    x_label: str
    y_label: str
    series: list[SeriesData] = Field(default_factory=list)
    residual: ResidualData
    warnings: list[QualityWarning] = Field(default_factory=list)


class SensitivityTrial(BaseModel):
    label: str
    value: float
    fit_se: float = 0.0
    r_squared: float = 0.0
    params: dict[str, Any] = Field(default_factory=dict)


class SensitivityAnalysis(BaseModel):
    metric_name: str
    metric_label: str
    unit: str = ""
    nominal_value: float
    fit_se: float
    selection_se: float
    combined_se: float
    median_value: float
    iqr_range: tuple[float, float]
    min_value: float
    max_value: float
    n_trials: int
    report_text: str
    sweep_description: str
    trials: list[SensitivityTrial] = Field(default_factory=list)


class ModuleProcessResponse(BaseModel):
    module: ModuleName
    sub_type: str | None = None
    title: str
    x_label: str
    y_label: str
    y2_label: str | None = None
    invert_x: bool = False
    equal_aspect: bool = False
    plot_mode: Literal["2d", "dual_y", "waterfall_3d", "image"] = "2d"
    series: list[SeriesData] = Field(default_factory=list)
    annotations: list[PlotAnnotation] = Field(default_factory=list)
    annotated_image_base64: str | None = None
    fit_report: FitReport | None = None
    table_columns: list[str] = Field(default_factory=list)
    table_rows: list[dict[str, Any]] = Field(default_factory=list)
    provenance: list[ProvenanceStep] = Field(default_factory=list)
    ground_truth_comparison: dict[str, Any] | None = None
    warnings: list[str] = Field(default_factory=list)
    quality_warnings: list[QualityWarning] = Field(default_factory=list)
    missed_peaks: list[MissedPeakCandidate] = Field(default_factory=list)
    comparison_panels: list[TaucComparisonPanel] = Field(default_factory=list)
    urbach_energy: UrbachResult | None = None
    sensitivity: SensitivityAnalysis | None = None


class RecipeFileRef(BaseModel):
    filename: str
    sha256: str = ""


class RecipeDocument(BaseModel):
    schema_version: str = "chemmat-recipe/1.0"
    name: str = "Untitled Recipe"
    created_at: str = ""
    module: ModuleName
    sub_type: str | None = None
    journal_style: JournalStyle = "nature"
    params: dict[str, Any] = Field(default_factory=dict)
    input_files: list[RecipeFileRef] = Field(default_factory=list)
    summary_snapshot: dict[str, Any] = Field(default_factory=dict)


class BatchPointResult(BaseModel):
    filename: str
    sample_label: str
    x_value: float
    y_value: float
    fit_se: float
    selection_se: float
    combined_se: float
    r_squared: float
    warning_count: int
    sensitivity_report: str | None = None
    status: Literal["ok", "error"] = "ok"
    error_message: str | None = None


class BatchTrendResponse(BaseModel):
    module: ModuleName
    metric_key: str
    metric_label: str
    metric_unit: str
    x_axis_label: str
    recipe_params: dict[str, Any] = Field(default_factory=dict)
    points: list[BatchPointResult] = Field(default_factory=list)
    trend_figure: ModuleProcessResponse


class SampleCreate(BaseModel):
    code: str
    name: str = ""
    formula: str = ""
    doping_value: float | None = None
    doping_unit: str = "at.%"
    calcination_temp_c: float | None = None
    variable_name: str = ""
    variable_value: float | None = None
    synthesis_notes: str = ""
    tags: list[str] = Field(default_factory=list)


class SampleUpdate(BaseModel):
    code: str | None = None
    name: str | None = None
    formula: str | None = None
    doping_value: float | None = None
    doping_unit: str | None = None
    calcination_temp_c: float | None = None
    variable_name: str | None = None
    variable_value: float | None = None
    synthesis_notes: str | None = None
    tags: list[str] | None = None


class SampleFileRecord(BaseModel):
    id: int
    sample_id: int
    filename: str
    sha256: str
    module: str
    sub_type: str | None = None
    size_bytes: int
    uploaded_at: str


class AnalysisRunCreate(BaseModel):
    sample_id: int
    file_id: int | None = None
    module: ModuleName
    sub_type: str | None = None
    recipe: dict[str, Any] = Field(default_factory=dict)
    primary_metric_name: str = ""
    primary_metric_value: float | None = None
    fit_se: float | None = None
    selection_se: float | None = None
    r_squared: float | None = None
    sensitivity_report: str = ""
    warning_count: int = 0


class AnalysisRunRecord(BaseModel):
    id: int
    sample_id: int
    file_id: int | None = None
    module: str
    sub_type: str | None = None
    recipe: dict[str, Any] = Field(default_factory=dict)
    primary_metric_name: str = ""
    primary_metric_value: float | None = None
    fit_se: float | None = None
    selection_se: float | None = None
    r_squared: float | None = None
    sensitivity_report: str = ""
    warning_count: int = 0
    created_at: str


class SampleDetail(BaseModel):
    id: int
    code: str
    name: str = ""
    formula: str = ""
    doping_value: float | None = None
    doping_unit: str = "at.%"
    calcination_temp_c: float | None = None
    variable_name: str = ""
    variable_value: float | None = None
    synthesis_notes: str = ""
    tags: list[str] = Field(default_factory=list)
    created_at: str
    updated_at: str
    files: list[SampleFileRecord] = Field(default_factory=list)
    runs: list[AnalysisRunRecord] = Field(default_factory=list)


class DetectResponse(BaseModel):
    module: ModuleName
    sub_type: str | None = None
    confidence: float
    reason: str
    is_image: bool = False
    columns: list[str] = Field(default_factory=list)
    preview_rows: list[list[Any]] = Field(default_factory=list)
    suggested_params: dict[str, Any] = Field(default_factory=dict)
