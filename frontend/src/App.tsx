import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  Atom,
  CheckCircle2,
  Droplets,
  FileText,
  Flame,
  Layers,
  Microscope,
  Sparkles,
  Trash2,
  UploadCloud,
  Waves,
  X,
} from "lucide-react";
import {
  attachLibraryFile,
  createLibrarySample,
  detectFile,
  downloadData,
  downloadFigure,
  downloadRecipeJson,
  fetchSyntheticDataset,
  listLibrarySamples,
  processModuleData,
  saveLibraryAnalysisRun,
  sha256Hex,
  validateRecipeJson,
} from "./api";
import { BatchTrendView, type LibraryBatchSeedItem } from "./components/BatchTrendView";
import { FigureComposerView } from "./components/FigureComposerView";
import { JournalToolbar, type AppWorkspaceMode } from "./components/JournalToolbar";
import { ManualContactAngle } from "./components/ManualContactAngle";
import { ParameterInspector } from "./components/ParameterInspector";
import { PlotWorkspace } from "./components/PlotWorkspace";
import { PluginsView } from "./components/PluginsView";
import { SampleLibraryView } from "./components/SampleLibraryView";
import type {
  ComposerPanelItem,
  DetectResponse,
  JournalStyle,
  ModuleName,
  ModuleProcessResponse,
  RecipeDocument,
  SampleDetail,
} from "./types";

const MODULE_META: {
  id: ModuleName;
  label: string;
  desc: string;
  icon: React.FC<{ className?: string }>;
}[] = [
  { id: "xy", label: "1. 万能 XY", desc: "多列叠加 · 线性拟合", icon: Activity },
  { id: "xrd", label: "2. XRD 衍射", desc: "扣背底 · 寻峰 · Scherrer", icon: Layers },
  { id: "xps", label: "3. XPS 能谱", desc: "荷电校正 · Shirley · 分峰", icon: Atom },
  { id: "contact_angle", label: "4. 接触角", desc: "液滴轮廓 · 左右角标注", icon: Droplets },
  { id: "electrochem", label: "5. 电化学", desc: "CV · GCD · EIS · 长循环", icon: Sparkles },
  { id: "spectroscopy", label: "6. 光谱分析", desc: "UV-Vis Tauc · FTIR · Raman", icon: Waves },
  { id: "thermal", label: "7. 热分析 TGA/DSC", desc: "失重台阶 · DTG · 热焓积分", icon: Flame },
  { id: "sem", label: "8. SEM 粒径", desc: "颗粒分割 · 分布拟合 · PDI", icon: Microscope },
];

export function App() {
  const [workspaceMode, setWorkspaceMode] = useState<AppWorkspaceMode>("workbench");
  const [activeModule, setActiveModule] = useState<ModuleName>("xy");
  const [journalStyle, setJournalStyle] = useState<JournalStyle>("nature");
  const [files, setFiles] = useState<File[]>([]);
  const [detectInfo, setDetectInfo] = useState<DetectResponse | null>(null);
  const [params, setParams] = useState<Record<string, unknown>>({});
  const [groundTruth, setGroundTruth] = useState<Record<string, unknown> | null>(null);
  const [result, setResult] = useState<ModuleProcessResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [statusBanner, setStatusBanner] = useState<string | null>(null);
  const [exportBusy, setExportBusy] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState<boolean>(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Stage 2: Sample Library seed -> Batch Trend
  const [libraryBatchSeed, setLibraryBatchSeed] = useState<{
    module: ModuleName;
    xAxisLabel: string;
    items: LibraryBatchSeedItem[];
  } | null>(null);

  // Stage 3: Multi-Panel Publication Composer basket
  const [composerPanels, setComposerPanels] = useState<ComposerPanelItem[]>([]);

  // Stage 2: Save-to-Library Modal
  const [saveModalOpen, setSaveModalOpen] = useState<boolean>(false);
  const [libSamples, setLibSamples] = useState<SampleDetail[]>([]);
  const [targetSampleId, setTargetSampleId] = useState<string>("new");
  const [newSampleCode, setNewSampleCode] = useState<string>("");
  const [newSampleFormula, setNewSampleFormula] = useState<string>("");
  const [newSampleDoping, setNewSampleDoping] = useState<string>("");
  const [newSampleTemp, setNewSampleTemp] = useState<string>("");
  const [saveBusy, setSaveBusy] = useState<boolean>(false);

  const runProcessing = useCallback(
    async (
      mod: ModuleName,
      targetFiles: File[],
      targetParams: Record<string, unknown>,
      gt: Record<string, unknown> | null
    ) => {
      if (targetFiles.length === 0) return;
      setLoading(true);
      setErrorMsg(null);
      try {
        const res = await processModuleData(mod, targetFiles, targetParams, gt);
        setResult(res);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : String(err));
      } finally {
        setLoading(false);
      }
    },
    []
  );

  const loadSynthetic = useCallback(
    async (mod: ModuleName, opts?: { sub_type?: string; angle_deg?: number }) => {
      setLoading(true);
      setErrorMsg(null);
      setStatusBanner(null);
      try {
        const syn = await fetchSyntheticDataset(mod, opts);
        setActiveModule(mod);
        setFiles(syn.files);
        setParams(syn.defaultParams);
        setGroundTruth(syn.groundTruth);
        const det = await detectFile(syn.files[0]);
        setDetectInfo(det);
        const res = await processModuleData(mod, syn.files, syn.defaultParams, syn.groundTruth);
        setResult(res);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : String(err));
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    void loadSynthetic("xy");
  }, [loadSynthetic]);

  const handleIncomingFiles = async (incoming: FileList | File[]) => {
    const arr = Array.from(incoming);
    if (arr.length === 0) return;
    setLoading(true);
    setErrorMsg(null);
    setStatusBanner(null);
    try {
      const det = await detectFile(arr[0]);
      const nextParams = { ...det.suggested_params };
      setDetectInfo(det);
      setActiveModule(det.module);
      setFiles(arr);
      setParams(nextParams);
      setGroundTruth(null);
      const res = await processModuleData(det.module, arr, nextParams, null);
      setResult(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleSelectModule = (mod: ModuleName) => {
    if (mod !== activeModule) {
      void loadSynthetic(mod);
    }
  };

  const handleExportFigure = async (fmt: "png" | "svg" | "pdf", dpi: number) => {
    if (!result) return;
    const tag = `${fmt}-${dpi}`;
    setExportBusy(tag);
    try {
      await downloadFigure(result, journalStyle, fmt, dpi);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setExportBusy(null);
    }
  };

  const handleExportData = async (fmt: "csv" | "xlsx" | "json" | "origin") => {
    if (!result) return;
    setExportBusy(fmt);
    try {
      await downloadData(result, fmt);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setExportBusy(null);
    }
  };

  const buildCurrentRecipe = async (): Promise<RecipeDocument> => {
    const refs = await Promise.all(
      files.map(async (f) => ({ filename: f.name, sha256: await sha256Hex(f) }))
    );
    const mergedParams: Record<string, unknown> = {
      ...(result?.provenance?.[0]?.parameters || {}),
      ...params,
    };
    return {
      schema_version: "chemmat-recipe/1.0",
      name: `${activeModule}_${files[0]?.name?.replace(/\.[^.]+$/, "") || "recipe"}`,
      created_at: new Date().toISOString(),
      module: activeModule,
      sub_type: result?.sub_type ?? null,
      journal_style: journalStyle,
      params: mergedParams,
      input_files: refs,
      summary_snapshot: {
        r_squared: result?.fit_report?.r_squared ?? null,
        sensitivity_report: result?.sensitivity?.report_text ?? null,
      },
    };
  };

  const handleExportRecipe = async () => {
    if (!result) return;
    try {
      const recipe = await buildCurrentRecipe();
      downloadRecipeJson(recipe);
      setStatusBanner(`已导出处理配方：${recipe.name}.chemmat-recipe.json（含全部参数与输入 SHA-256 指纹）`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "配方导出失败");
    }
  };

  const handleImportRecipe = async (file: File) => {
    setErrorMsg(null);
    try {
      const parsed = JSON.parse(await file.text()) as RecipeDocument;
      const checked = await validateRecipeJson(parsed);
      const rec = checked.recipe;
      setActiveModule(rec.module);
      setJournalStyle(rec.journal_style || "nature");
      setParams(rec.params);
      setStatusBanner(`已导入配方「${rec.name}」（模块 ${rec.module.toUpperCase()}），已还原全部参数`);
      if (files.length > 0) {
        await runProcessing(rec.module, files, rec.params, null);
      }
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "导入配方 JSON 失败");
    }
  };

  const handleOpenSaveToLibrary = async () => {
    if (!result) return;
    setErrorMsg(null);
    try {
      const list = await listLibrarySamples();
      setLibSamples(list);
      setTargetSampleId(list.length > 0 ? String(list[0].id) : "new");
      setNewSampleCode(files[0]?.name?.replace(/\.[^.]+$/, "") || `Sample_${Date.now() % 10000}`);
      setNewSampleFormula("");
      setNewSampleDoping("");
      setNewSampleTemp("");
      setSaveModalOpen(true);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "无法读取本地样品库");
    }
  };

  const handleConfirmSaveToLibrary = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!result) return;
    setSaveBusy(true);
    setErrorMsg(null);
    try {
      let sid: number;
      if (targetSampleId === "new") {
        const created = await createLibrarySample({
          code: newSampleCode.trim(),
          formula: newSampleFormula.trim(),
          doping_value: newSampleDoping === "" ? null : Number(newSampleDoping),
          calcination_temp_c: newSampleTemp === "" ? null : Number(newSampleTemp),
          tags: [activeModule.toUpperCase()],
        });
        sid = created.id;
      } else {
        sid = Number(targetSampleId);
      }

      let attachedFileId: number | null = null;
      if (files.length > 0) {
        const rec = await attachLibraryFile(sid, files[0], activeModule, result.sub_type || undefined);
        attachedFileId = rec.id;
      }

      const recipe = await buildCurrentRecipe();
      const sens = result.sensitivity;
      await saveLibraryAnalysisRun({
        sample_id: sid,
        file_id: attachedFileId,
        module: activeModule,
        sub_type: result.sub_type ?? null,
        recipe: recipe as unknown as Record<string, unknown>,
        primary_metric_name: sens?.metric_name || result.fit_report?.parameters?.[0]?.name || activeModule,
        primary_metric_value: sens?.nominal_value ?? result.fit_report?.parameters?.[0]?.value ?? null,
        fit_se: sens?.fit_se ?? result.fit_report?.parameters?.[0]?.std_error ?? null,
        selection_se: sens?.selection_se ?? null,
        r_squared: result.fit_report?.r_squared ?? null,
        sensitivity_report: sens?.report_text || "",
        warning_count: result.quality_warnings?.length || 0,
      });

      setSaveModalOpen(false);
      setStatusBanner("已成功存入本地样品库（原始文件、拟合/选区误差与配方 JSON 已关联归档）");
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "存入样品库失败");
    } finally {
      setSaveBusy(false);
    }
  };

  const handleOpenFromLibrary = async (
    file: File,
    mod: ModuleName,
    savedRecipe?: Record<string, unknown>
  ) => {
    setWorkspaceMode("workbench");
    setLoading(true);
    setErrorMsg(null);
    try {
      const det = await detectFile(file);
      const recipeParams =
        savedRecipe && typeof savedRecipe.params === "object" && savedRecipe.params !== null
          ? (savedRecipe.params as Record<string, unknown>)
          : { ...det.suggested_params };
      setDetectInfo(det);
      setActiveModule(mod);
      setFiles([file]);
      setParams(recipeParams);
      setGroundTruth(null);
      if (savedRecipe && typeof savedRecipe.journal_style === "string") {
        setJournalStyle(savedRecipe.journal_style as JournalStyle);
      }
      const res = await processModuleData(mod, [file], recipeParams, null);
      setResult(res);
      setStatusBanner(
        savedRecipe
          ? `已从本地样品库加载「${file.name}」并按历史配方完全复现`
          : `已从本地样品库打开「${file.name}」`
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex h-screen min-w-[1180px] flex-col overflow-hidden bg-[#F8FAFC] text-[#0F172A]">
      <JournalToolbar
        workspaceMode={workspaceMode}
        onWorkspaceModeChange={setWorkspaceMode}
        journalStyle={journalStyle}
        onJournalChange={setJournalStyle}
        result={result}
        exportBusy={exportBusy}
        composerCount={composerPanels.length}
        onExportFigure={handleExportFigure}
        onExportData={handleExportData}
        onExportRecipe={() => void handleExportRecipe()}
        onImportRecipe={(f) => void handleImportRecipe(f)}
        onOpenSaveToLibrary={() => void handleOpenSaveToLibrary()}
        onAddToComposer={() => {
          if (!result) return;
          const nextIdx = composerPanels.length;
          const label = `(${String.fromCharCode(97 + nextIdx)})`;
          setComposerPanels((prev) => [
            ...prev,
            {
              id: `panel-${Date.now()}-${prev.length}`,
              result,
              label,
              view: result.plot_mode === "image" ? "image" : "auto",
              sourceTitle: `${result.module.toUpperCase()} · ${files[0]?.name || result.title}`,
            },
          ]);
          setStatusBanner(`已将当前图加入「论文拼图」子图 ${label}（共 ${nextIdx + 1} 张，可切换顶栏「论文拼图」排版导出）`);
        }}
      />

      {workspaceMode === "plugins" ? (
        <div className="min-h-0 flex-1 overflow-y-auto">
          <PluginsView journalStyle={journalStyle} />
        </div>
      ) : workspaceMode === "composer" ? (
        <div className="min-h-0 flex-1 overflow-y-auto">
          <FigureComposerView
            panels={composerPanels}
            onPanelsChange={setComposerPanels}
            journalStyle={journalStyle}
          />
        </div>
      ) : workspaceMode === "batch" ? (
        <div className="min-h-0 flex-1 overflow-y-auto">
          <BatchTrendView
            defaultModule={activeModule}
            defaultParams={params}
            journalStyle={journalStyle}
            librarySeed={libraryBatchSeed}
            onClearLibrarySeed={() => setLibraryBatchSeed(null)}
          />
        </div>
      ) : workspaceMode === "library" ? (
        <div className="min-h-0 flex-1 overflow-y-auto">
          <SampleLibraryView
            onOpenFileInWorkbench={(f, m, rec) => void handleOpenFromLibrary(f, m, rec)}
            onSendToBatch={(seed) => {
              setLibraryBatchSeed(seed);
              setWorkspaceMode("batch");
            }}
          />
        </div>
      ) : (
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {/* Left Navigation & DropZone Rail */}
          <aside className="flex w-[272px] shrink-0 flex-col border-r border-[#E2E8F0] bg-[#FFFFFF]">
            <div className="border-b border-[#E2E8F0] p-3">
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOver(false);
                  void handleIncomingFiles(e.dataTransfer.files);
                }}
                onClick={() => fileInputRef.current?.click()}
                className={`cursor-pointer rounded-lg border-2 border-dashed p-3.5 text-center transition-colors ${
                  dragOver
                    ? "border-[#1D4ED8] bg-[#EFF6FF]"
                    : "border-[#CBD5E1] bg-[#F8FAFC] hover:border-[#1D4ED8]"
                }`}
              >
                <UploadCloud className="mx-auto mb-1.5 h-6 w-6 text-[#1D4ED8]" />
                <div className="text-xs font-semibold text-[#0F172A]">
                  拖拽原始实验文件到此处
                </div>
                <div className="mt-0.5 text-[10px] text-[#64748B]">
                  自动识别类型 · 支持 CSV / TXT / XY / XLSX / PNG / JPG
                </div>
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    if (e.target.files) void handleIncomingFiles(e.target.files);
                  }}
                />
              </div>

              <button
                type="button"
                onClick={() => void loadSynthetic(activeModule)}
                className="mt-2 w-full rounded-md border border-[#1D4ED8] bg-[#EFF6FF] py-1.5 text-xs font-semibold text-[#1D4ED8] hover:bg-[#DBEAFE]"
              >
                加载合成真值验证数据
              </button>
            </div>

            {/* Auto-Detection Rationale Banner */}
            {detectInfo && (
              <div className="border-b border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-[11px]">
                <div className="flex items-center justify-between font-semibold text-[#0F172A]">
                  <span>自动识别: {detectInfo.module.toUpperCase()}</span>
                  <span className="font-mono-num text-[#1D4ED8]">
                    {Math.round(detectInfo.confidence * 100)}%
                  </span>
                </div>
                <p className="mt-0.5 leading-snug text-[#475569]">{detectInfo.reason}</p>
              </div>
            )}

            {/* 6 Module Switcher */}
            <div className="flex-1 overflow-y-auto p-2.5">
              <div className="mb-1.5 px-1 text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
                实验数据处理模块
              </div>
              <div className="space-y-1">
                {MODULE_META.map((m) => {
                  const Icon = m.icon;
                  const active = activeModule === m.id;
                  return (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => handleSelectModule(m.id)}
                      className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-left transition-colors ${
                        active
                          ? "bg-[#EFF6FF] text-[#1D4ED8] ring-1 ring-[#BFDBFE]"
                          : "text-[#334155] hover:bg-[#F8FAFC]"
                      }`}
                    >
                      <Icon className="h-4 w-4 shrink-0" />
                      <div className="min-w-0">
                        <div className="text-xs font-semibold">{m.label}</div>
                        <div className="truncate text-[10px] text-[#64748B]">{m.desc}</div>
                      </div>
                    </button>
                  );
                })}
              </div>

              {files.length > 0 && (
                <div className="mt-4 border-t border-[#E2E8F0] pt-3">
                  <div className="mb-1.5 flex items-center justify-between px-1 text-[10px] font-semibold uppercase tracking-wider text-[#64748B]">
                    <span>当前数据文件 ({files.length})</span>
                    <button
                      type="button"
                      onClick={() => {
                        setFiles([]);
                        setResult(null);
                        setDetectInfo(null);
                      }}
                      className="text-[#64748B] hover:text-[#B91C1C]"
                    >
                      清空
                    </button>
                  </div>
                  <div className="space-y-1">
                    {files.map((f, idx) => (
                      <div
                        key={`${f.name}-${idx}`}
                        className="flex items-center justify-between rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 text-[11px]"
                      >
                        <span className="flex min-w-0 items-center gap-1.5 truncate text-[#0F172A]">
                          <FileText className="h-3 w-3 shrink-0 text-[#64748B]" />
                          <span className="truncate">{f.name}</span>
                        </span>
                        {files.length > 1 && (
                          <button
                            type="button"
                            onClick={() => {
                              const next = files.filter((_, i) => i !== idx);
                              setFiles(next);
                              void runProcessing(activeModule, next, params, groundTruth);
                            }}
                            className="ml-1 text-[#94A3B8] hover:text-[#B91C1C]"
                          >
                            <Trash2 className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </aside>

          {/* Center Analytical Stage */}
          <main className="flex min-w-0 flex-1 flex-col overflow-y-auto p-3.5">
            {statusBanner && (
              <div className="mb-2.5 flex items-center justify-between rounded border border-[#A7F3D0] bg-[#ECFDF5] px-3 py-2 text-xs text-[#047857]">
                <span className="inline-flex items-center gap-1.5 font-medium">
                  <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                  {statusBanner}
                </span>
                <button
                  type="button"
                  onClick={() => setStatusBanner(null)}
                  className="text-[#047857] hover:opacity-70"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            )}
            {errorMsg && (
              <div className="mb-2.5 rounded border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs text-[#B91C1C]">
                处理提示: {errorMsg}
              </div>
            )}
            <PlotWorkspace
              result={result}
              journalStyle={journalStyle}
              loading={loading}
              extraPeakPositions={
                Array.isArray(params.extra_peak_positions)
                  ? (params.extra_peak_positions as number[])
                  : []
              }
              onAddMissedPeaks={(positions) => {
                const cur = Array.isArray(params.extra_peak_positions)
                  ? (params.extra_peak_positions as number[])
                  : [];
                const merged = [...cur];
                for (const pos of positions) {
                  if (!merged.some((v) => Math.abs(v - pos) < 0.05)) merged.push(pos);
                }
                const nextParams = { ...params, extra_peak_positions: merged };
                setParams(nextParams);
                void runProcessing(activeModule, files, nextParams, groundTruth);
              }}
              onRemoveExtraPeak={(pos) => {
                const cur = Array.isArray(params.extra_peak_positions)
                  ? (params.extra_peak_positions as number[])
                  : [];
                const nextList = cur.filter((v) => Math.abs(v - pos) >= 0.05);
                const nextParams = { ...params, extra_peak_positions: nextList };
                setParams(nextParams);
                void runProcessing(activeModule, files, nextParams, groundTruth);
              }}
              onSelectTaucGamma={(gammaVal) => {
                const nextParams = {
                  ...params,
                  tauc_gamma: gammaVal,
                  tauc_emin: null,
                  tauc_emax: null,
                };
                setParams(nextParams);
                void runProcessing(activeModule, files, nextParams, groundTruth);
              }}
            />
            {activeModule === "contact_angle" && <ManualContactAngle />}
          </main>

          {/* Right Transparent Parameter Inspector */}
          <ParameterInspector
            module={activeModule}
            params={params}
            columns={detectInfo?.columns || []}
            onChange={setParams}
            onApply={() => void runProcessing(activeModule, files, params, groundTruth)}
            onSubTypeQuickLoad={(sub) => void loadSynthetic(activeModule, { sub_type: sub })}
            onContactAnglePreset={(deg) => void loadSynthetic("contact_angle", { angle_deg: deg })}
            disabled={files.length === 0 || loading}
          />
        </div>
      )}

      {/* Save Current Run & File to Local Sample Library Modal */}
      {saveModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <form
            onSubmit={handleConfirmSaveToLibrary}
            className="w-full max-w-md space-y-3 rounded-lg border border-[#E2E8F0] bg-white p-4 text-xs shadow-lg"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-[#0F172A]">存入本地样品库</h3>
              <button
                type="button"
                onClick={() => setSaveModalOpen(false)}
                className="text-[#64748B] hover:text-[#0F172A]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="text-[11px] text-[#64748B]">
              将关联当前数据文件（{files[0]?.name || "无"}）、选区敏感性结果与完整处理配方 JSON 至本地 SQLite 数据库。
            </p>
            <div>
              <label className="mb-1 block font-medium text-[#334155]">归属样品</label>
              <select
                value={targetSampleId}
                onChange={(e) => setTargetSampleId(e.target.value)}
                className="w-full rounded border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-xs"
              >
                <option value="new">+ 新建样品条目</option>
                {libSamples.map((s) => (
                  <option key={s.id} value={String(s.id)}>
                    {s.code} {s.formula ? `(${s.formula})` : ""}
                  </option>
                ))}
              </select>
            </div>
            {targetSampleId === "new" && (
              <div className="space-y-2 rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
                <div className="grid grid-cols-2 gap-2">
                  <input
                    required
                    value={newSampleCode}
                    onChange={(e) => setNewSampleCode(e.target.value)}
                    placeholder="样品编号*"
                    className="rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
                  />
                  <input
                    value={newSampleFormula}
                    onChange={(e) => setNewSampleFormula(e.target.value)}
                    placeholder="化学式/体系"
                    className="rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
                  />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="number"
                    step="any"
                    value={newSampleDoping}
                    onChange={(e) => setNewSampleDoping(e.target.value)}
                    placeholder="掺杂量 (at.%)"
                    className="font-mono-num rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
                  />
                  <input
                    type="number"
                    step="any"
                    value={newSampleTemp}
                    onChange={(e) => setNewSampleTemp(e.target.value)}
                    placeholder="烧结温度 (°C)"
                    className="font-mono-num rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
                  />
                </div>
              </div>
            )}
            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setSaveModalOpen(false)}
                className="rounded border border-[#CBD5E1] bg-white px-3 py-1.5 text-xs text-[#475569]"
              >
                取消
              </button>
              <button
                type="submit"
                disabled={saveBusy}
                className="rounded bg-[#1D4ED8] px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-[#1E40AF] disabled:opacity-40"
              >
                {saveBusy ? "保存中..." : "确认存入"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export default App;
