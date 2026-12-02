import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Database,
  FileJson,
  FolderOpen,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
  TrendingUp,
  Upload,
} from "lucide-react";
import {
  attachLibraryFile,
  createLibrarySample,
  deleteLibraryAnalysisRun,
  deleteLibraryFile,
  deleteLibrarySample,
  fetchLibraryFileAsFile,
  listLibrarySamples,
  updateLibrarySample,
} from "../api";
import type { AnalysisRunRecord, ModuleName, SampleDetail, SampleFileRecord } from "../types";
import type { LibraryBatchSeedItem } from "./BatchTrendView";

interface SampleLibraryViewProps {
  onOpenFileInWorkbench: (file: File, module: ModuleName, recipe?: Record<string, unknown>) => void;
  onSendToBatch: (payload: {
    module: ModuleName;
    xAxisLabel: string;
    items: LibraryBatchSeedItem[];
  }) => void;
}

export const SampleLibraryView: React.FC<SampleLibraryViewProps> = ({
  onOpenFileInWorkbench,
  onSendToBatch,
}) => {
  const [samples, setSamples] = useState<SampleDetail[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [checkedIds, setCheckedIds] = useState<number[]>([]);
  const [query, setQuery] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Create form state
  const [showCreate, setShowCreate] = useState<boolean>(false);
  const [newCode, setNewCode] = useState<string>("");
  const [newName, setNewName] = useState<string>("");
  const [newFormula, setNewFormula] = useState<string>("");
  const [newDoping, setNewDoping] = useState<string>("");
  const [newTemp, setNewTemp] = useState<string>("");
  const [newNotes, setNewNotes] = useState<string>("");
  const [newTags, setNewTags] = useState<string>("");

  // Batch send selector
  const [batchMod, setBatchMod] = useState<ModuleName>("spectroscopy");
  const [batchVar, setBatchVar] = useState<"doping" | "temp">("doping");

  const attachInputRef = useRef<HTMLInputElement | null>(null);

  const refresh = useCallback(async (qStr?: string) => {
    setLoading(true);
    setError(null);
    try {
      const list = await listLibrarySamples(qStr);
      setSamples(list);
      setSelectedId((prev) =>
        prev && list.some((s) => s.id === prev) ? prev : list[0]?.id ?? null
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载样品库失败");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const selected = samples.find((s) => s.id === selectedId) ?? null;

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCode.trim()) {
      setError("请填写唯一样品编号（如 242-1 或 ZnO-2%）");
      return;
    }
    setError(null);
    try {
      const created = await createLibrarySample({
        code: newCode.trim(),
        name: newName.trim(),
        formula: newFormula.trim(),
        doping_value: newDoping === "" ? null : Number(newDoping),
        calcination_temp_c: newTemp === "" ? null : Number(newTemp),
        synthesis_notes: newNotes.trim(),
        tags: newTags
          .split(/[,，\s]+/)
          .map((t) => t.trim())
          .filter(Boolean),
      });
      setShowCreate(false);
      setNewCode("");
      setNewName("");
      setNewFormula("");
      setNewDoping("");
      setNewTemp("");
      setNewNotes("");
      setNewTags("");
      await refresh(query);
      setSelectedId(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "创建样品失败");
    }
  };

  const handleAttach = async (files: FileList | null) => {
    if (!selected || !files || files.length === 0) return;
    setError(null);
    try {
      for (const f of Array.from(files)) {
        await attachLibraryFile(selected.id, f);
      }
      await refresh(query);
    } catch (err) {
      setError(err instanceof Error ? err.message : "关联表征文件失败");
    }
  };

  const handleOpenFile = async (fRec: SampleFileRecord, runRecipe?: Record<string, unknown>) => {
    setError(null);
    try {
      const file = await fetchLibraryFileAsFile(fRec);
      onOpenFileInWorkbench(file, (fRec.module as ModuleName) || "xy", runRecipe);
    } catch (err) {
      setError(err instanceof Error ? err.message : "打开文件失败");
    }
  };

  const handleReplayRun = async (run: AnalysisRunRecord) => {
    if (!selected) return;
    const targetFile =
      selected.files.find((f) => f.id === run.file_id) ||
      selected.files.find((f) => f.module === run.module) ||
      selected.files[0];
    if (!targetFile) {
      setError("该样品尚未关联原始数据文件，请先上传表征文件后再复现配方。");
      return;
    }
    await handleOpenFile(targetFile, run.recipe);
  };

  const handleSendCheckedToBatch = () => {
    const picked = samples.filter((s) => checkedIds.includes(s.id));
    const items: LibraryBatchSeedItem[] = [];
    for (let i = 0; i < picked.length; i++) {
      const s = picked[i];
      const f = s.files.find((x) => x.module === batchMod);
      if (!f) continue;
      const xVal =
        batchVar === "temp"
          ? (s.calcination_temp_c ?? i + 1)
          : (s.doping_value ?? s.variable_value ?? i + 1);
      items.push({
        file_id: f.id,
        filename: f.filename,
        sample_label: s.code,
        x_value: xVal,
      });
    }
    if (items.length < 2) {
      setError(`已勾选样品中，含「${batchMod}」模块文件的样品不足 2 个，无法生成批量趋势图。`);
      return;
    }
    onSendToBatch({
      module: batchMod,
      xAxisLabel: batchVar === "temp" ? "烧结温度 / (°C)" : "掺杂量 / (at.%)",
      items,
    });
  };

  return (
    <div className="mx-auto grid max-w-[1600px] grid-cols-1 gap-4 p-4 lg:grid-cols-[380px_minmax(0,1fr)]">
      {/* Left: Sample List & Search */}
      <div className="flex flex-col gap-3 rounded-lg border border-[#E2E8F0] bg-white p-3.5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-sm font-semibold text-[#0F172A]">
            <Database className="h-4 w-4 text-[#1D4ED8]" />
            <span>本地样品库（{samples.length}）</span>
          </div>
          <button
            type="button"
            onClick={() => setShowCreate((v) => !v)}
            className="inline-flex items-center gap-1 rounded bg-[#1D4ED8] px-2.5 py-1 text-xs font-medium text-white hover:bg-[#1E40AF]"
          >
            <Plus className="h-3.5 w-3.5" />
            新建样品
          </button>
        </div>

        <div className="flex items-center gap-1.5 rounded border border-[#A7F3D0] bg-[#ECFDF5] px-2.5 py-1.5 text-[11px] text-[#047857]">
          <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
          <span>本地 SQLite 持久化（backend/data/ 已加入 .gitignore，绝不上云）</span>
        </div>

        {/* Search */}
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[#94A3B8]" />
          <input
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              refresh(e.target.value);
            }}
            placeholder="搜索编号 / 组分 / 标签 / 备注..."
            className="w-full rounded border border-[#CBD5E1] py-1.5 pl-8 pr-2.5 text-xs"
          />
        </div>

        {/* Create Sample Inline Form */}
        {showCreate && (
          <form
            onSubmit={handleCreate}
            className="space-y-2 rounded-md border border-[#BFDBFE] bg-[#EFF6FF]/60 p-2.5 text-xs"
          >
            <div className="font-semibold text-[#1E3A8A]">新增实验样品</div>
            <div className="grid grid-cols-2 gap-2">
              <input
                required
                value={newCode}
                onChange={(e) => setNewCode(e.target.value)}
                placeholder="样品编号* (如 242-1)"
                className="rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
              />
              <input
                value={newFormula}
                onChange={(e) => setNewFormula(e.target.value)}
                placeholder="化学式/体系 (如 TiO2)"
                className="rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
              />
            </div>
            <input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="样品名称 / 描述"
              className="w-full rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
            />
            <div className="grid grid-cols-2 gap-2">
              <input
                type="number"
                step="any"
                value={newDoping}
                onChange={(e) => setNewDoping(e.target.value)}
                placeholder="掺杂量 (at.%)"
                className="font-mono-num rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
              />
              <input
                type="number"
                step="any"
                value={newTemp}
                onChange={(e) => setNewTemp(e.target.value)}
                placeholder="烧结温度 (°C)"
                className="font-mono-num rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
              />
            </div>
            <input
              value={newTags}
              onChange={(e) => setNewTags(e.target.value)}
              placeholder="标签（逗号分隔，如 溶胶凝胶, 锐钛矿）"
              className="w-full rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
            />
            <textarea
              rows={2}
              value={newNotes}
              onChange={(e) => setNewNotes(e.target.value)}
              placeholder="合成配比、气氛、保温时间等备注"
              className="w-full rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs text-[#475569]"
              >
                取消
              </button>
              <button
                type="submit"
                className="rounded bg-[#1D4ED8] px-3 py-1 text-xs font-semibold text-white hover:bg-[#1E40AF]"
              >
                保存样品
              </button>
            </div>
          </form>
        )}

        {/* Batch Send Toolbar */}
        {checkedIds.length >= 2 && (
          <div className="space-y-1.5 rounded border border-[#FDE68A] bg-[#FFFBEB] p-2 text-xs">
            <div className="font-semibold text-[#92400E]">
              已勾选 {checkedIds.length} 个样品 — 一键送入批量趋势图
            </div>
            <div className="grid grid-cols-2 gap-1.5">
              <select
                value={batchMod}
                onChange={(e) => setBatchMod(e.target.value as ModuleName)}
                className="rounded border border-[#CBD5E1] bg-white px-1.5 py-1 text-[11px]"
              >
                <option value="spectroscopy">光谱 (UV-Vis/Raman/FTIR)</option>
                <option value="xrd">XRD</option>
                <option value="xps">XPS</option>
                <option value="electrochem">电化学</option>
                <option value="xy">XY</option>
                <option value="thermal">热分析 TGA/DSC</option>
                <option value="sem">SEM 粒径</option>
              </select>
              <select
                value={batchVar}
                onChange={(e) => setBatchVar(e.target.value as "doping" | "temp")}
                className="rounded border border-[#CBD5E1] bg-white px-1.5 py-1 text-[11px]"
              >
                <option value="doping">横轴：掺杂量</option>
                <option value="temp">横轴：烧结温度</option>
              </select>
            </div>
            <button
              type="button"
              onClick={handleSendCheckedToBatch}
              className="inline-flex w-full items-center justify-center gap-1 rounded bg-[#1D4ED8] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#1E40AF]"
            >
              <TrendingUp className="h-3.5 w-3.5" />
              送入批量趋势分析
            </button>
          </div>
        )}

        {/* Sample Cards */}
        <div className="max-h-[540px] space-y-1.5 overflow-y-auto pr-1">
          {loading && samples.length === 0 ? (
            <div className="py-8 text-center text-xs text-[#64748B]">加载中...</div>
          ) : samples.length === 0 ? (
            <div className="rounded border border-dashed border-[#CBD5E1] bg-[#F8FAFC] p-6 text-center text-xs text-[#64748B]">
              暂无样品记录。点击上方「新建样品」，或在单样工作台点击「存入样品库」自动建档。
            </div>
          ) : (
            samples.map((s) => {
              const isSel = s.id === selectedId;
              const isChk = checkedIds.includes(s.id);
              return (
                <div
                  key={s.id}
                  onClick={() => setSelectedId(s.id)}
                  className={`cursor-pointer rounded-md border p-2.5 text-xs transition ${
                    isSel
                      ? "border-[#1D4ED8] bg-[#EFF6FF]/70"
                      : "border-[#E2E8F0] bg-white hover:bg-[#F8FAFC]"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={isChk}
                        onClick={(e) => e.stopPropagation()}
                        onChange={(e) =>
                          setCheckedIds((prev) =>
                            e.target.checked ? [...prev, s.id] : prev.filter((id) => id !== s.id)
                          )
                        }
                      />
                      <div>
                        <span className="font-mono-num font-semibold text-[#0F172A]">{s.code}</span>
                        {s.formula && (
                          <span className="ml-1.5 text-[11px] text-[#475569]">{s.formula}</span>
                        )}
                      </div>
                    </div>
                    <span className="font-mono-num text-[10px] text-[#64748B]">
                      {s.files.length} 文件 · {s.runs.length} 记录
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-1.5 text-[10px] text-[#475569]">
                    {s.doping_value != null && (
                      <span className="font-mono-num rounded bg-[#F1F5F9] px-1.5 py-0.5">
                        掺杂 {s.doping_value} {s.doping_unit}
                      </span>
                    )}
                    {s.calcination_temp_c != null && (
                      <span className="font-mono-num rounded bg-[#F1F5F9] px-1.5 py-0.5">
                        {s.calcination_temp_c} °C
                      </span>
                    )}
                    {s.tags.map((t) => (
                      <span
                        key={t}
                        className="rounded bg-[#EFF6FF] px-1.5 py-0.5 text-[#1D4ED8]"
                      >
                        #{t}
                      </span>
                    ))}
                  </div>
                </div>
              );
            })
          )}
        </div>

        {error && (
          <div className="rounded border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-2 text-xs text-[#B91C1C]">
            {error}
          </div>
        )}
      </div>

      {/* Right: Selected Sample Detail (Metadata + Files + Runs) */}
      <div className="flex min-w-0 flex-col gap-3">
        {!selected ? (
          <div className="flex min-h-[460px] flex-col items-center justify-center rounded-lg border border-dashed border-[#CBD5E1] bg-white p-10 text-center">
            <Database className="mb-2 h-8 w-8 text-[#94A3B8]" />
            <p className="text-sm font-medium text-[#334155]">请选择或新建一个样品以查看其元数据与关联表征</p>
          </div>
        ) : (
          <>
            {/* Metadata Card */}
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div>
                  <h2 className="text-base font-semibold text-[#0F172A]">
                    <span className="font-mono-num">{selected.code}</span>
                    {selected.name && <span className="ml-2 text-sm font-normal text-[#475569]">{selected.name}</span>}
                  </h2>
                  <p className="mt-0.5 text-xs text-[#64748B]">
                    组分：{selected.formula || "未填写"} · 掺杂：
                    {selected.doping_value != null ? `${selected.doping_value} ${selected.doping_unit}` : "-"} · 烧结温度：
                    {selected.calcination_temp_c != null ? `${selected.calcination_temp_c} °C` : "-"}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={async () => {
                    await deleteLibrarySample(selected.id);
                    await refresh(query);
                  }}
                  className="inline-flex items-center gap-1 rounded border border-[#FECACA] bg-white px-2.5 py-1 text-xs text-[#B91C1C] hover:bg-[#FEF2F2]"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  删除样品
                </button>
              </div>
              <div className="mt-3">
                <label className="mb-1 block text-[11px] font-medium text-[#475569]">合成备注（失去焦点自动保存）</label>
                <textarea
                  key={selected.id}
                  rows={2}
                  defaultValue={selected.synthesis_notes}
                  onBlur={async (e) => {
                    if (e.target.value !== selected.synthesis_notes) {
                      await updateLibrarySample(selected.id, { synthesis_notes: e.target.value });
                      await refresh(query);
                    }
                  }}
                  className="w-full rounded border border-[#CBD5E1] bg-[#F8FAFC] px-2.5 py-1.5 text-xs"
                  placeholder="记录原料配比、水热/煅烧温度与保温时间..."
                />
              </div>
            </div>

            {/* Attached Characterization Files */}
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="mb-2.5 flex items-center justify-between">
                <h3 className="text-xs font-semibold text-[#0F172A]">
                  关联原始表征文件（{selected.files.length}）
                </h3>
                <button
                  type="button"
                  onClick={() => attachInputRef.current?.click()}
                  className="inline-flex items-center gap-1 rounded border border-[#1D4ED8] bg-[#EFF6FF] px-2.5 py-1 text-xs font-medium text-[#1D4ED8] hover:bg-[#DBEAFE]"
                >
                  <Upload className="h-3.5 w-3.5" />
                  关联表征文件
                </button>
                <input
                  ref={attachInputRef}
                  type="file"
                  multiple
                  className="hidden"
                  onChange={(e) => {
                    handleAttach(e.target.files);
                    e.target.value = "";
                  }}
                />
              </div>
              {selected.files.length === 0 ? (
                <p className="text-xs text-[#64748B]">尚未关联表征文件（支持 XRD、UV-Vis、XPS、EIS、CV、接触角等）。</p>
              ) : (
                <div className="divide-y divide-[#F1F5F9]">
                  {selected.files.map((f) => (
                    <div key={f.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs">
                      <div>
                        <span className="font-medium text-[#0F172A]">{f.filename}</span>
                        <span className="ml-2 rounded bg-[#F1F5F9] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-[#334155]">
                          {f.module}
                          {f.sub_type ? ` / ${f.sub_type}` : ""}
                        </span>
                        <span className="font-mono-num ml-2 text-[10px] text-[#94A3B8]">
                          SHA256:{f.sha256.slice(0, 10)} · {(f.size_bytes / 1024).toFixed(1)} KB
                        </span>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => handleOpenFile(f)}
                          className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-1 text-[11px] font-medium text-[#1D4ED8] hover:bg-[#EFF6FF]"
                        >
                          <FolderOpen className="h-3 w-3" />
                          在工作台打开
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            await deleteLibraryFile(f.id);
                            await refresh(query);
                          }}
                          className="rounded p-1 text-[#94A3B8] hover:text-[#DC2626]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Saved Analysis Runs & Recipes */}
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <h3 className="mb-2.5 text-xs font-semibold text-[#0F172A]">
                已存分析记录与可复现配方（{selected.runs.length}）
              </h3>
              {selected.runs.length === 0 ? (
                <p className="text-xs text-[#64748B]">
                  暂无历史分析记录。在单样工作台完成处理后点击顶部「存入样品库」即可记录本次结果与配方 JSON。
                </p>
              ) : (
                <div className="space-y-2">
                  {selected.runs.map((run) => (
                    <div
                      key={run.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs"
                    >
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="rounded bg-[#EFF6FF] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-[#1D4ED8]">
                            {run.module}
                            {run.sub_type ? ` / ${run.sub_type}` : ""}
                          </span>
                          <span className="font-mono-num font-semibold text-[#0F172A]">
                            {run.sensitivity_report ||
                              `${run.primary_metric_name}: ${run.primary_metric_value ?? "-"}`}
                          </span>
                          {run.r_squared != null && (
                            <span className="font-mono-num text-[11px] text-[#475569]">
                              R² = {run.r_squared.toFixed(4)}
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 text-[10px] text-[#94A3B8]">{run.created_at}</div>
                      </div>
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => handleReplayRun(run)}
                          className="inline-flex items-center gap-1 rounded border border-[#1D4ED8] bg-white px-2 py-1 text-[11px] font-medium text-[#1D4ED8] hover:bg-[#EFF6FF]"
                        >
                          <FileJson className="h-3 w-3" />
                          加载配方复现
                        </button>
                        <button
                          type="button"
                          onClick={async () => {
                            await deleteLibraryAnalysisRun(run.id);
                            await refresh(query);
                          }}
                          className="rounded p-1 text-[#94A3B8] hover:text-[#DC2626]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
};
