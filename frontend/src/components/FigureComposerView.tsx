import React, { useCallback, useEffect, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Copy,
  Download,
  LayoutGrid,
  Sparkles,
  Trash2,
} from "lucide-react";
import {
  composeFigurePreview,
  downloadComposedFigure,
  fetchSyntheticDataset,
  processModuleData,
} from "../api";
import type {
  ComposerPanelItem,
  JournalStyle,
  MethodsParagraphResponse,
} from "../types";

interface FigureComposerViewProps {
  panels: ComposerPanelItem[];
  onPanelsChange: React.Dispatch<React.SetStateAction<ComposerPanelItem[]>>;
  journalStyle: JournalStyle;
}

export const FigureComposerView: React.FC<FigureComposerViewProps> = ({
  panels,
  onPanelsChange,
  journalStyle,
}) => {
  const [layout, setLayout] = useState<"auto" | "1x2" | "1x3" | "2x1" | "2x2" | "2x3">("auto");
  const [sampleName, setSampleName] = useState<string>("Sample-01");
  const [previewB64, setPreviewB64] = useState<string | null>(null);
  const [methods, setMethods] = useState<MethodsParagraphResponse | null>(null);
  const [busy, setBusy] = useState<boolean>(false);
  const [exportBusy, setExportBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copiedLang, setCopiedLang] = useState<"zh" | "en" | null>(null);

  const renderPreview = useCallback(
    async (targetPanels: ComposerPanelItem[]) => {
      if (targetPanels.length === 0) {
        setPreviewB64(null);
        setMethods(null);
        return;
      }
      setBusy(true);
      setError(null);
      try {
        const res = await composeFigurePreview(targetPanels, layout, journalStyle, sampleName);
        setPreviewB64(res.preview_base64);
        setMethods(res.methods);
      } catch (err) {
        setError(err instanceof Error ? err.message : "拼图预览生成失败");
      } finally {
        setBusy(false);
      }
    },
    [layout, journalStyle, sampleName]
  );

  useEffect(() => {
    void renderPreview(panels);
  }, [panels, renderPreview]);

  const movePanel = (idx: number, dir: -1 | 1) => {
    const nextIdx = idx + dir;
    if (nextIdx < 0 || nextIdx >= panels.length) return;
    onPanelsChange((prev) => {
      const copy = [...prev];
      const [moved] = copy.splice(idx, 1);
      copy.splice(nextIdx, 0, moved);
      return copy.map((it, i) => ({ ...it, label: `(${String.fromCharCode(97 + i)})` }));
    });
  };

  const handleLoadDemo4Panels = async () => {
    setBusy(true);
    setError(null);
    try {
      const specs: { mod: "xrd" | "spectroscopy" | "sem" | "thermal"; view: "curve" | "image"; title: string; opts?: { sub_type?: string } }[] = [
        { mod: "xrd", view: "curve", title: "XRD 衍射图谱" },
        { mod: "spectroscopy", view: "curve", title: "UV-Vis Tauc 带隙", opts: { sub_type: "uvvis" } },
        { mod: "sem", view: "image", title: "SEM 颗粒标注图" },
        { mod: "thermal", view: "curve", title: "TGA / DTG 热重曲线", opts: { sub_type: "tga" } },
      ];
      const built: ComposerPanelItem[] = [];
      for (let i = 0; i < specs.length; i++) {
        const sp = specs[i];
        const syn = await fetchSyntheticDataset(sp.mod, sp.opts);
        const resp = await processModuleData(sp.mod, syn.files, syn.defaultParams, syn.groundTruth);
        built.push({
          id: `demo-${sp.mod}-${Date.now()}-${i}`,
          result: resp,
          label: `(${String.fromCharCode(97 + i)})`,
          view: sp.view,
          sourceTitle: sp.title,
        });
      }
      setLayout("2x2");
      onPanelsChange(built);
    } catch (err) {
      setError(err instanceof Error ? err.message : "加载 4 图示例失败");
    } finally {
      setBusy(false);
    }
  };

  const handleExport = async (fmt: "png" | "svg" | "pdf", dpi: number) => {
    if (panels.length === 0) return;
    setExportBusy(`${fmt}-${dpi}`);
    try {
      await downloadComposedFigure(panels, layout, journalStyle, fmt, dpi);
    } catch (err) {
      setError(err instanceof Error ? err.message : "拼图导出失败");
    } finally {
      setExportBusy(null);
    }
  };

  const handleCopy = async (lang: "zh" | "en") => {
    if (!methods) return;
    try {
      await navigator.clipboard.writeText(methods[lang]);
      setCopiedLang(lang);
      setTimeout(() => setCopiedLang(null), 1800);
    } catch {
      // ignore headless clipboard errors
    }
  };

  return (
    <div className="mx-auto grid max-w-[1600px] grid-cols-1 gap-4 p-4 lg:grid-cols-[380px_minmax(0,1fr)]">
      {/* Left: Panel Basket & Layout Controls */}
      <div className="flex flex-col gap-3 rounded-lg border border-[#E2E8F0] bg-white p-3.5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-sm font-semibold text-[#0F172A]">
            <LayoutGrid className="h-4 w-4 text-[#1D4ED8]" />
            <span>多表征论文拼图（{panels.length} 子图）</span>
          </div>
          {panels.length > 0 && (
            <button
              type="button"
              onClick={() => onPanelsChange([])}
              className="text-[11px] text-[#64748B] hover:text-[#DC2626]"
            >
              清空
            </button>
          )}
        </div>

        <button
          type="button"
          disabled={busy}
          onClick={() => void handleLoadDemo4Panels()}
          className="inline-flex w-full items-center justify-center gap-1.5 rounded-md border border-[#1D4ED8] bg-[#EFF6FF] py-1.5 text-xs font-semibold text-[#1D4ED8] hover:bg-[#DBEAFE] disabled:opacity-40"
        >
          <Sparkles className="h-3.5 w-3.5" />
          一键加载 4 表征拼图示例（XRD + UV-Vis + SEM + TGA）
        </button>

        <div className="grid grid-cols-2 gap-2 text-xs">
          <div>
            <label className="mb-1 block text-[11px] font-medium text-[#475569]">排版网格</label>
            <select
              value={layout}
              onChange={(e) => setLayout(e.target.value as typeof layout)}
              className="w-full rounded border border-[#CBD5E1] bg-white px-2 py-1.5 text-xs"
            >
              <option value="auto">自动网格 (Auto)</option>
              <option value="1x2">1 行 × 2 列 (a)(b)</option>
              <option value="1x3">1 行 × 3 列 (a)(b)(c)</option>
              <option value="2x1">2 行 × 1 列</option>
              <option value="2x2">2 行 × 2 列 (a)-(d)</option>
              <option value="2x3">2 行 × 3 列 (a)-(f)</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-medium text-[#475569]">样品名（用于方法段）</label>
            <input
              type="text"
              value={sampleName}
              onChange={(e) => setSampleName(e.target.value)}
              className="w-full rounded border border-[#CBD5E1] px-2 py-1.5 text-xs"
            />
          </div>
        </div>

        {panels.length === 0 ? (
          <div className="rounded-md border border-dashed border-[#CBD5E1] bg-[#F8FAFC] p-5 text-center text-xs text-[#64748B]">
            在「单样工作台」完成任意表征分析后，点击顶栏「加入拼图」即可收集到此处自动排版为 Figure 1(a)(b)(c)。
          </div>
        ) : (
          <div className="max-h-[420px] space-y-1.5 overflow-y-auto pr-1">
            {panels.map((p, idx) => (
              <div
                key={p.id}
                className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2 text-xs"
              >
                <div className="flex items-center justify-between gap-1.5">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <input
                      type="text"
                      value={p.label}
                      onChange={(e) =>
                        onPanelsChange((prev) =>
                          prev.map((x) => (x.id === p.id ? { ...x, label: e.target.value } : x))
                        )
                      }
                      className="font-mono-num w-11 rounded border border-[#CBD5E1] bg-white px-1 py-0.5 text-center text-[11px] font-bold text-[#0F172A]"
                    />
                    <div className="min-w-0">
                      <div className="truncate font-semibold text-[#0F172A]">{p.sourceTitle}</div>
                      <div className="text-[10px] uppercase text-[#64748B]">
                        {p.result.module}
                        {p.result.sub_type ? ` / ${p.result.sub_type}` : ""}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      disabled={idx === 0}
                      onClick={() => movePanel(idx, -1)}
                      className="rounded p-1 text-[#64748B] hover:bg-white disabled:opacity-30"
                    >
                      <ArrowUp className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      disabled={idx === panels.length - 1}
                      onClick={() => movePanel(idx, 1)}
                      className="rounded p-1 text-[#64748B] hover:bg-white disabled:opacity-30"
                    >
                      <ArrowDown className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        onPanelsChange((prev) =>
                          prev
                            .filter((x) => x.id !== p.id)
                            .map((it, i) => ({ ...it, label: `(${String.fromCharCode(97 + i)})` }))
                        )
                      }
                      className="rounded p-1 text-[#94A3B8] hover:text-[#DC2626]"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
                {p.result.annotated_image_base64 && (
                  <div className="mt-1.5 flex items-center gap-2 text-[11px]">
                    <span className="text-[#64748B]">显示内容：</span>
                    <button
                      type="button"
                      onClick={() =>
                        onPanelsChange((prev) =>
                          prev.map((x) => (x.id === p.id ? { ...x, view: "image" } : x))
                        )
                      }
                      className={`rounded px-1.5 py-0.5 ${
                        p.view === "image" ? "bg-[#1D4ED8] text-white" : "bg-white text-[#475569] ring-1 ring-[#CBD5E1]"
                      }`}
                    >
                      标注电镜/液滴图
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        onPanelsChange((prev) =>
                          prev.map((x) => (x.id === p.id ? { ...x, view: "curve" } : x))
                        )
                      }
                      className={`rounded px-1.5 py-0.5 ${
                        p.view === "curve" ? "bg-[#1D4ED8] text-white" : "bg-white text-[#475569] ring-1 ring-[#CBD5E1]"
                      }`}
                    >
                      统计分布曲线
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {error && (
          <div className="rounded border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-2 text-xs text-[#B91C1C]">
            {error}
          </div>
        )}
      </div>

      {/* Right: Rendered Pure-White Publication Figure Preview + Combined Bilingual Methods */}
      <div className="flex min-w-0 flex-col gap-3">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-[#0F172A]">
                论文组图预览（严格纯白底 · 统一字体字号 · 矢量级排版）
              </h2>
              <p className="text-[11px] text-[#64748B]">
                自动标注 (a)(b)(c)... 子图编号，直接导出高分辨率 PNG 300/600、SVG 或 PDF 投稿
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                disabled={panels.length === 0 || Boolean(exportBusy)}
                onClick={() => void handleExport("png", 300)}
                className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs font-medium text-[#334155] hover:bg-[#F8FAFC] disabled:opacity-40"
              >
                <Download className="h-3.5 w-3.5" />
                PNG 300
              </button>
              <button
                type="button"
                disabled={panels.length === 0 || Boolean(exportBusy)}
                onClick={() => void handleExport("png", 600)}
                className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs font-medium text-[#334155] hover:bg-[#F8FAFC] disabled:opacity-40"
              >
                PNG 600
              </button>
              <button
                type="button"
                disabled={panels.length === 0 || Boolean(exportBusy)}
                onClick={() => void handleExport("svg", 300)}
                className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1 text-xs font-medium text-[#334155] hover:bg-[#F8FAFC] disabled:opacity-40"
              >
                SVG
              </button>
              <button
                type="button"
                disabled={panels.length === 0 || Boolean(exportBusy)}
                onClick={() => void handleExport("pdf", 300)}
                className="rounded bg-[#1D4ED8] px-2.5 py-1 text-xs font-semibold text-white hover:bg-[#1E40AF] disabled:opacity-40"
              >
                PDF
              </button>
            </div>
          </div>

          {busy ? (
            <div className="flex min-h-[360px] items-center justify-center text-xs text-[#64748B]">
              正在按期刊规范排版渲染纯白底组图...
            </div>
          ) : previewB64 ? (
            <div className="flex justify-center rounded border border-[#E2E8F0] bg-white p-2">
              <img
                src={`data:image/png;base64,${previewB64}`}
                alt="Composed Multi-Panel Publication Figure"
                className="max-h-[620px] w-auto object-contain"
              />
            </div>
          ) : (
            <div className="flex min-h-[340px] flex-col items-center justify-center rounded border border-dashed border-[#CBD5E1] bg-[#F8FAFC] p-8 text-center text-xs text-[#64748B]">
              <LayoutGrid className="mb-2 h-8 w-8 text-[#94A3B8]" />
              <p>添加至少 1 个表征面板或点击左侧「一键加载 4 表征拼图示例」生成论文组图</p>
            </div>
          )}
        </div>

        {/* Combined Bilingual Methods Paragraphs for ALL composed panels */}
        {methods && (
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5 text-xs">
            <h3 className="mb-2 text-xs font-semibold text-[#0F172A]">
              自动生成综合「数据处理方法」段落（中 / 英 · 严格源自处理日志）
            </h3>
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                <div className="mb-1.5 flex items-center justify-between">
                  <span className="font-semibold text-[#0F172A]">中文方法段</span>
                  <button
                    type="button"
                    onClick={() => void handleCopy("zh")}
                    className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-0.5 text-[11px] font-medium text-[#1D4ED8] hover:bg-[#EFF6FF]"
                  >
                    <Copy className="h-3 w-3" />
                    {copiedLang === "zh" ? "已复制" : "复制中文"}
                  </button>
                </div>
                <p className="whitespace-pre-wrap leading-relaxed text-[#334155]">{methods.zh}</p>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-3">
                <div className="mb-1.5 flex items-center justify-between">
                  <span className="font-semibold text-[#0F172A]">English Methods Paragraph</span>
                  <button
                    type="button"
                    onClick={() => void handleCopy("en")}
                    className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-0.5 text-[11px] font-medium text-[#1D4ED8] hover:bg-[#EFF6FF]"
                  >
                    <Copy className="h-3 w-3" />
                    {copiedLang === "en" ? "Copied" : "Copy EN"}
                  </button>
                </div>
                <p className="whitespace-pre-wrap leading-relaxed text-[#334155]">{methods.en}</p>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
