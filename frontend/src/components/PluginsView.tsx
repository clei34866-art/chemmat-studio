import React, { useEffect, useRef, useState } from "react";
import { Download, Play, Puzzle, Sparkles, Upload } from "lucide-react";
import {
  downloadData,
  downloadFigure,
  fetchPluginSyntheticData,
  listLocalPlugins,
  runLocalPlugin,
  type PluginDescriptor,
} from "../api";
import type { JournalStyle, ModuleProcessResponse } from "../types";
import { PlotWorkspace } from "./PlotWorkspace";

interface PluginsViewProps {
  journalStyle: JournalStyle;
}

export const PluginsView: React.FC<PluginsViewProps> = ({ journalStyle }) => {
  const [plugins, setPlugins] = useState<PluginDescriptor[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [files, setFiles] = useState<File[]>([]);
  const [params, setParams] = useState<Record<string, unknown>>({});
  const [result, setResult] = useState<ModuleProcessResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    listLocalPlugins()
      .then((list) => {
        setPlugins(list);
        if (list.length > 0) {
          setSelectedId(list[0].id);
          const initP: Record<string, unknown> = {};
          for (const p of list[0].parameters) initP[p.name] = p.default;
          setParams(initP);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : "加载插件列表失败"));
  }, []);

  const activePlugin = plugins.find((p) => p.id === selectedId) ?? null;

  const handleSelectPlugin = (pl: PluginDescriptor) => {
    setSelectedId(pl.id);
    const initP: Record<string, unknown> = {};
    for (const p of pl.parameters) initP[p.name] = p.default;
    setParams(initP);
    setFiles([]);
    setResult(null);
    setError(null);
  };

  const handleLoadSynthetic = async () => {
    if (!activePlugin) return;
    setLoading(true);
    setError(null);
    try {
      const syn = await fetchPluginSyntheticData(activePlugin.id);
      setFiles(syn.files);
      setParams((prev) => ({ ...prev, ...syn.defaultParams }));
      const res = await runLocalPlugin(activePlugin.id, syn.files, { ...params, ...syn.defaultParams });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "运行插件合成数据失败");
    } finally {
      setLoading(false);
    }
  };

  const handleRun = async () => {
    if (!activePlugin || files.length === 0) return;
    setLoading(true);
    setError(null);
    try {
      const res = await runLocalPlugin(activePlugin.id, files, params);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "插件运行失败");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mx-auto grid max-w-[1600px] grid-cols-1 gap-4 p-4 lg:grid-cols-[360px_minmax(0,1fr)]">
      <div className="flex flex-col gap-3 rounded-lg border border-[#E2E8F0] bg-white p-3.5 text-xs">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-sm font-semibold text-[#0F172A]">
            <Puzzle className="h-4 w-4 text-[#1D4ED8]" />
            <span>开放分析插件（{plugins.length}）</span>
          </div>
          <span className="font-mono-num rounded bg-[#F1F5F9] px-1.5 py-0.5 text-[10px] text-[#475569]">
            plugins/*.py
          </span>
        </div>

        <p className="text-[11px] leading-snug text-[#64748B]">
          将任意自定义 Python 插件放入项目根目录 <code className="font-mono-num">plugins/</code>（声明{" "}
          <code className="font-mono-num">PLUGIN_META</code> 与 <code className="font-mono-num">process()</code>）即可自动挂载，无需修改核心代码。
        </p>

        <div className="space-y-1.5">
          {plugins.map((pl) => {
            const active = pl.id === selectedId;
            return (
              <button
                key={pl.id}
                type="button"
                onClick={() => handleSelectPlugin(pl)}
                className={`w-full rounded-md border p-2.5 text-left transition ${
                  active
                    ? "border-[#1D4ED8] bg-[#EFF6FF]/70"
                    : "border-[#E2E8F0] bg-white hover:bg-[#F8FAFC]"
                }`}
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-[#0F172A]">{pl.name}</span>
                  <span className="font-mono-num text-[10px] text-[#64748B]">v{pl.version}</span>
                </div>
                <p className="mt-1 text-[11px] leading-snug text-[#475569]">{pl.description}</p>
              </button>
            );
          })}
        </div>

        {activePlugin && (
          <div className="space-y-2.5 border-t border-[#E2E8F0] pt-3">
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => fileRef.current?.click()}
                className="inline-flex flex-1 items-center justify-center gap-1 rounded border border-[#CBD5E1] bg-white py-1.5 font-medium text-[#334155] hover:bg-[#F8FAFC]"
              >
                <Upload className="h-3.5 w-3.5" />
                上传数据
              </button>
              {activePlugin.has_synthetic && (
                <button
                  type="button"
                  disabled={loading}
                  onClick={() => void handleLoadSynthetic()}
                  className="inline-flex flex-1 items-center justify-center gap-1 rounded border border-[#1D4ED8] bg-[#EFF6FF] py-1.5 font-semibold text-[#1D4ED8] hover:bg-[#DBEAFE]"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  合成验证数据
                </button>
              )}
              <input
                ref={fileRef}
                type="file"
                multiple
                className="hidden"
                onChange={(e) => {
                  if (e.target.files) setFiles(Array.from(e.target.files));
                }}
              />
            </div>

            {files.length > 0 && (
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1.5 text-[11px] text-[#334155]">
                已加载：{files.map((f) => f.name).join(", ")}
              </div>
            )}

            <div className="space-y-2 rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
              <div className="font-semibold text-[#0F172A]">插件透明参数</div>
              {activePlugin.parameters.map((pDef) => (
                <div key={pDef.name}>
                  <label className="mb-0.5 block text-[11px] text-[#475569]">{pDef.label}</label>
                  <input
                    type={pDef.type === "number" ? "number" : "text"}
                    step={pDef.step ?? "any"}
                    value={String(params[pDef.name] ?? pDef.default ?? "")}
                    onChange={(e) =>
                      setParams((prev) => ({
                        ...prev,
                        [pDef.name]: pDef.type === "number" ? Number(e.target.value) : e.target.value,
                      }))
                    }
                    className="font-mono-num w-full rounded border border-[#CBD5E1] bg-white px-2 py-1 text-xs"
                  />
                </div>
              ))}
            </div>

            <button
              type="button"
              disabled={loading || files.length === 0}
              onClick={() => void handleRun()}
              className="inline-flex w-full items-center justify-center gap-1.5 rounded-md bg-[#1D4ED8] py-2 text-xs font-semibold text-white hover:bg-[#1E40AF] disabled:opacity-40"
            >
              <Play className="h-3.5 w-3.5" />
              运行插件分析
            </button>

            {result && (
              <div className="flex flex-wrap gap-1.5 border-t border-[#E2E8F0] pt-2">
                <button
                  type="button"
                  onClick={() => void downloadFigure(result, journalStyle, "png", 300)}
                  className="inline-flex items-center gap-1 rounded border border-[#CBD5E1] bg-white px-2 py-1 text-[11px] hover:bg-[#F8FAFC]"
                >
                  <Download className="h-3 w-3" />
                  PNG 300
                </button>
                <button
                  type="button"
                  onClick={() => void downloadData(result, "origin")}
                  className="rounded border border-[#CBD5E1] bg-white px-2 py-1 text-[11px] hover:bg-[#F8FAFC]"
                >
                  Origin TSV
                </button>
              </div>
            )}
          </div>
        )}

        {error && (
          <div className="rounded border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-2 text-xs text-[#B91C1C]">
            {error}
          </div>
        )}
      </div>

      <div className="min-w-0">
        <PlotWorkspace result={result} journalStyle={journalStyle} loading={loading} />
      </div>
    </div>
  );
};
