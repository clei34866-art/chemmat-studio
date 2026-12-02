import React, { useRef } from "react";
import {
  BookmarkPlus,
  Database,
  Download,
  FileJson,
  FileSpreadsheet,
  FlaskConical,
  Image as ImageIcon,
  LayoutGrid,
  PlusSquare,
  Puzzle,
  TrendingUp,
  Upload,
} from "lucide-react";
import type { JournalStyle, ModuleProcessResponse } from "../types";

export type AppWorkspaceMode = "workbench" | "batch" | "library" | "composer" | "plugins";

interface JournalToolbarProps {
  workspaceMode: AppWorkspaceMode;
  onWorkspaceModeChange: (m: AppWorkspaceMode) => void;
  journalStyle: JournalStyle;
  onJournalChange: (s: JournalStyle) => void;
  result: ModuleProcessResponse | null;
  exportBusy: string | null;
  composerCount: number;
  onExportFigure: (fmt: "png" | "svg" | "pdf", dpi: number) => void;
  onExportData: (fmt: "csv" | "xlsx" | "json" | "origin") => void;
  onExportRecipe: () => void;
  onImportRecipe: (file: File) => void;
  onOpenSaveToLibrary: () => void;
  onAddToComposer: () => void;
}

const STYLES: { id: JournalStyle; label: string; hint: string }[] = [
  { id: "nature", label: "Nature", hint: "Arial · 开放上右框 · NPG配色" },
  { id: "adv_mater", label: "Adv. Mater.", hint: "加粗闭合框 · 朝内主次刻度" },
  { id: "chinese_core", label: "中文核心", hint: "宋体+Times · 物理量/单位规范" },
];

export const JournalToolbar: React.FC<JournalToolbarProps> = ({
  workspaceMode,
  onWorkspaceModeChange,
  journalStyle,
  onJournalChange,
  result,
  exportBusy,
  composerCount,
  onExportFigure,
  onExportData,
  onExportRecipe,
  onImportRecipe,
  onOpenSaveToLibrary,
  onAddToComposer,
}) => {
  const recipeInputRef = useRef<HTMLInputElement | null>(null);

  return (
    <header className="flex h-14 shrink-0 items-center justify-between gap-2 overflow-x-auto border-b border-[#E2E8F0] bg-[#FFFFFF] px-3 whitespace-nowrap">
      <div className="flex shrink-0 items-center gap-2.5">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-[#1D4ED8] text-white">
            <FlaskConical className="h-4 w-4" />
          </div>
          <div>
            <div className="flex items-center gap-1.5">
              <span className="text-[13px] font-semibold tracking-tight text-[#0F172A]">
                ChemMat Studio
              </span>
              <span className="rounded bg-[#EFF6FF] px-1 py-0.5 text-[10px] font-semibold text-[#1D4ED8]">
                v0.4
              </span>
            </div>
            <p className="text-[10px] text-[#64748B]">本地优先 · 拟合+选区双误差</p>
          </div>
        </div>

        {/* Workspace Mode Switcher */}
        <div className="flex shrink-0 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-0.5 text-[11px]">
          <button
            type="button"
            onClick={() => onWorkspaceModeChange("workbench")}
            className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-2 py-1 font-medium transition ${
              workspaceMode === "workbench"
                ? "bg-[#1D4ED8] text-white"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <FlaskConical className="h-3.5 w-3.5" />
            单样工作台
          </button>
          <button
            type="button"
            onClick={() => onWorkspaceModeChange("batch")}
            className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-2 py-1 font-medium transition ${
              workspaceMode === "batch"
                ? "bg-[#1D4ED8] text-white"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <TrendingUp className="h-3.5 w-3.5" />
            批量与趋势
          </button>
          <button
            type="button"
            onClick={() => onWorkspaceModeChange("library")}
            className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-2 py-1 font-medium transition ${
              workspaceMode === "library"
                ? "bg-[#1D4ED8] text-white"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <Database className="h-3.5 w-3.5" />
            样品库
          </button>
          <button
            type="button"
            onClick={() => onWorkspaceModeChange("composer")}
            className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-2 py-1 font-medium transition ${
              workspaceMode === "composer"
                ? "bg-[#1D4ED8] text-white"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <LayoutGrid className="h-3.5 w-3.5" />
            拼图{composerCount > 0 ? `(${composerCount})` : ""}
          </button>
          <button
            type="button"
            onClick={() => onWorkspaceModeChange("plugins")}
            className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-2 py-1 font-medium transition ${
              workspaceMode === "plugins"
                ? "bg-[#1D4ED8] text-white"
                : "text-[#475569] hover:text-[#0F172A]"
            }`}
          >
            <Puzzle className="h-3.5 w-3.5" />
            插件
          </button>
        </div>
      </div>

      {/* Journal Style Selector */}
      <div className="flex shrink-0 items-center gap-1">
        <div className="flex rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-0.5">
          {STYLES.map((st) => {
            const active = journalStyle === st.id;
            return (
              <button
                key={st.id}
                type="button"
                title={st.hint}
                onClick={() => onJournalChange(st.id)}
                className={`whitespace-nowrap rounded px-2 py-1 text-[11px] font-medium transition-colors ${
                  active
                    ? "bg-[#1D4ED8] text-white shadow-xs"
                    : "text-[#475569] hover:text-[#0F172A]"
                }`}
              >
                {st.label}
              </button>
            );
          })}
        </div>
      </div>

      {/* Recipe, Sample Library & Export Actions */}
      <div className="flex shrink-0 items-center gap-1">
        {workspaceMode === "workbench" && (
          <>
            <button
              type="button"
              disabled={!result}
              onClick={onExportRecipe}
              title="将本次处理的全部参数保存为配方 JSON，便于一键复现"
              className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-1.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC] disabled:opacity-40"
            >
              <FileJson className="h-3.5 w-3.5 text-[#1D4ED8]" />
              导出配方
            </button>
            <button
              type="button"
              onClick={() => recipeInputRef.current?.click()}
              title="导入 .chemmat-recipe.json 一键还原参数并重算"
              className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-1.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
            >
              <Upload className="h-3.5 w-3.5 text-[#475569]" />
              导入配方
            </button>
            <input
              ref={recipeInputRef}
              type="file"
              accept=".json"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) onImportRecipe(f);
                e.target.value = "";
              }}
            />
            <button
              type="button"
              disabled={!result}
              onClick={onOpenSaveToLibrary}
              title="将当前原始文件、处理结果与配方存入本地样品库"
              className="inline-flex items-center gap-1 rounded border border-[#BFDBFE] bg-[#EFF6FF] px-2 py-1.5 text-[11px] font-semibold text-[#1D4ED8] hover:bg-[#DBEAFE] disabled:opacity-40"
            >
              <BookmarkPlus className="h-3.5 w-3.5" />
              存入样品库
            </button>
            <button
              type="button"
              disabled={!result}
              onClick={onAddToComposer}
              title="将当前表征图加入多表征论文拼图"
              className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-1.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC] disabled:opacity-40"
            >
              <PlusSquare className="h-3.5 w-3.5 text-[#1D4ED8]" />
              加入拼图
            </button>
            <div className="mx-1 h-4 w-px bg-[#E2E8F0]" />
            <button
              type="button"
              disabled={!result || Boolean(exportBusy)}
              onClick={() => onExportFigure("png", 300)}
              className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-white px-2 py-1.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC] disabled:opacity-40"
            >
              <ImageIcon className="h-3.5 w-3.5 text-[#1D4ED8]" />
              {exportBusy === "png-300" ? "..." : "PNG 300"}
            </button>
            <button
              type="button"
              disabled={!result || Boolean(exportBusy)}
              onClick={() => onExportFigure("svg", 300)}
              className="rounded border border-[#E2E8F0] bg-white px-2 py-1.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC] disabled:opacity-40"
            >
              SVG
            </button>
            <button
              type="button"
              disabled={!result || Boolean(exportBusy)}
              onClick={() => onExportFigure("pdf", 300)}
              className="rounded border border-[#E2E8F0] bg-white px-2 py-1.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC] disabled:opacity-40"
            >
              PDF
            </button>
            <button
              type="button"
              disabled={!result || Boolean(exportBusy)}
              onClick={() => onExportData("origin")}
              title="导出带 Long Name / Units / Comments 三行头的 OriginPro 可直接拖入 TSV"
              className="rounded border border-[#E2E8F0] bg-white px-2 py-1.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC] disabled:opacity-40"
            >
              Origin
            </button>
            <button
              type="button"
              disabled={!result || Boolean(exportBusy)}
              onClick={() => onExportData("csv")}
              className="inline-flex items-center gap-1 rounded border border-[#E2E8F0] bg-white px-2 py-1.5 text-[11px] font-medium text-[#0F172A] hover:bg-[#F8FAFC] disabled:opacity-40"
            >
              <Download className="h-3.5 w-3.5 text-[#475569]" />
              CSV
            </button>
            <button
              type="button"
              disabled={!result || Boolean(exportBusy)}
              onClick={() => onExportData("xlsx")}
              className="inline-flex items-center gap-1 rounded bg-[#1D4ED8] px-2.5 py-1.5 text-[11px] font-semibold text-white hover:bg-[#1E40AF] disabled:opacity-40"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" />
              Excel
            </button>
          </>
        )}
      </div>
    </header>
  );
};
