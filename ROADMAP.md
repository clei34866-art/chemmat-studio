# ChemMat Studio 项目总路线图（ROADMAP）

> **项目定位**：面向化学与材料科学科研人员及学生的本地一站式实验数据处理与科研工作台。  
> **红线约束**：严禁编造任何标准数据（内置值须标注「经验默认值 · 可编辑」）；一切拟合必须输出参数误差（`± 1σ SE`）与残差图；所有处理参数全透明可调；每个模块必须用合成真值自检；子任务在独立 Git 工作树完成；每完成一个模块立即浏览器实操自测并截图存档。

---

## 一期（Phase 1）：一站式化材实验数据处理网站

### 里程碑与验收标准

| 里程碑 | 核心功能范围 | 量化验收标准 | 当前状态 |
|---|---|---|---|
| **M0 公共核心与设计系统** | Git 初始化、`.agent/rules/red-lines.md`、Stitch `DESIGN.md`、通用表格解析 (`parser`)、自动类型识别 (`detector`)、多算法基线 (`AsLS/SNIP/Poly/Rubberband/Shirley`)、NLLS/CNLS 协方差误差拟合、三套期刊模板白底导出 (`Nature`/`Adv. Mater.`/`中文核心`) | 自动识别 6 大模块准确率 100%；导出 PNG 四角像素严格纯白 `(255, 255, 255)`；核心单测 100% 通过 | **已完成** (`a3c0d38`, `7a3d46a`) |
| **M1 万能 XY** | 任意两列绘图、多文件叠加（归一化/垂直偏移）、区间可选线性拟合、同步残差图与误差表 | 线性拟合斜率/截距相对误差 `< 2.0%`，残差与 `±1σ SE` 输出完整；浏览器自测 + `DESIGN.md` 核对 + 截图与报告存档 | **已完成**（斜率误差 `0.0069%`，截距 `0.1558%`，见 `docs/qa/01-xy-qa-report.md`） |
| **M2 XRD 衍射** | Savitzky-Golay 平滑、多种扣背底、自动寻峰与峰表（$2\theta, d, I/I_0$）、堆叠/3D 瀑布图、Pseudo-Voigt 拟合与 Scherrer 晶粒尺寸（$K, \lambda, \beta_{\text{inst}}$ 可编辑且标注经验默认值；不内置编造 PDF 卡片） | 寻峰位置误差 `< 0.05°`，Scherrer 晶粒尺寸误差 `< 5.0%`；浏览器自测 + `DESIGN.md` 核对 + 截图与报告存档 | **已完成**（峰位误差 `0.0001°`，晶粒尺寸误差 `0.338%`，见 `docs/qa/02-xrd-qa-report.md`） |
| **M3 XPS 能谱** | C 1s 荷电校正（`284.8 eV` 经验默认可改）、Shirley 迭代背底、Pseudo-Voigt 多峰分峰、同步残差图、可编辑 RSF 元素原子百分比计算 | 荷电校正误差 `< 0.05 eV`，峰位误差 `< 0.08 eV`，FWHM 误差 `< 5.0%`，原子比误差 `< 2.0%`；浏览器自测 + 截图与报告存档 | **已完成**（校正误差 `0.000 eV`，峰位 `0.004 eV`，原子比 `0.00%`，见 `docs/qa/03-xps-qa-report.md`） |
| **M4 接触角** | 液滴图片二值化/滤波透明参数、亚像素基线自动检测与微调、椭圆/圆弧/多项式切线拟合、原图叠加基线/轮廓/左右切线角度标注、径向残差图 | `90.0°`（及 `60°/120°`）合成液滴图测角误差 `≤ 2.0°`；浏览器自测 + `DESIGN.md` 核对 + 截图与报告存档 | **已完成**（冒烟通过，90° 合成图误差 L 0.14° / R 0.22° ≤ 2.0°） |
| **M5 电化学** | CV 氧化还原寻峰与积分；GCD 充放电分段与比容量/比电容；EIS 1:1 Nyquist + CNLS 等效电路拟合（`R(CR)/R(QR)/R(Q(RW))/R(QR)(QR)`）与实虚部残差；长循环双 Y 轴 | CV 峰位 `< 0.015 V`；GCD 比电容 `< 1.0%`；EIS 元件拟合 `< 3.0%`；循环保持率 `< 0.5%`；浏览器自测 + 截图与报告存档 | **已完成**（冒烟通过，EIS 元件最大误差 0.64% < 3.0%，GCD 误差 0.62% < 1.0%） |
| **M6 光谱分析** | UV-Vis / FTIR（`%T ↔ A`、波数高到低）/ Raman 基线校正与自动寻峰；UV-Vis Tauc 图线性区外推求带隙 $E_g \pm \sigma_{E_g}$ 与残差图 | Tauc 带隙误差 `< 0.05 eV`；Raman 寻峰 `< 2.0 cm⁻¹`；FTIR `< 4.0 cm⁻¹`；浏览器自测 + 截图与报告存档 | **已完成**（冒烟通过，Tauc 带隙误差 0.0082 eV < 0.05 eV，Raman 0.05 cm⁻¹，FTIR 0.06 cm⁻¹） |
| **M7 开源首次发布** | 完整 `README.md`（功能/安装启动/截图展示）、`MIT LICENSE`、`docs/index.html` 纯静态 GitHub Pages 项目介绍页、公开仓库创建与推送 | 仓库内文档完整、Pages 不伪造后端、推送全部提交并汇报仓库链接/Pages 链接/提交数 | **已完成**（仓库 https://github.com/clei34866-art/chemmat-studio · Pages https://clei34866-art.github.io/chemmat-studio/） |

---

## 一期修订（v0.1 第一阶段）：安全收口、现有 6 模块修错与顶刊真数据回归

| 任务项 | 核心交付 | 验收与实测结果 | 当前状态 |
|---|---|---|---|
| **S1 安全与仓库清理** | `backend/app/main.py` CORS 收口至本地白名单（`127.0.0.1`/`localhost`，可通过 `CHEMMAT_CORS_ORIGINS` 扩展）；`.agent/` 移出 Git 追踪（本地保留）并加入 `.gitignore`；`backend/tests/real_data/` 忽略未发表实验数据 | `git ls-files .agent` 为 `0`；恶意跨域 Origin 被拒，本地白名单放行（`test_cors_restricted_to_local_origins` 通过） | **已完成** |
| **P1-1 Tauc 自动找吸收边 + KM + 坐标修正** | 导数定位吸收边、避开高能饱和平台（`A > 2.0`）与高能次级跃迁带、拟合窗偏离吸收边黄灯告警、坐标标签修正为 `(αhν)²` / `(αhν)^(1/2)` / `(F(R)hν)²`、前端开放漫反射 Kubelka-Munk `F(R)` 开关 | ZnO 饱和平台 & TiO₂ 间接带隙合成真值测试全部通过；Nature Comm. Pd/TiO₂-{101} UV-Vis 实测吸收边 `3.388 eV`（`R² = 0.9988`） | **已完成** |
| **P1-2 直接/间接跃迁并排对比 + Urbach 尾能** | 一次出图同步展示直接允许（`γ=0.5`）与间接允许（`γ=2.0`）两张 Tauc 图并支持「设为主图」一键切换，同步输出 Urbach 尾能 $E_u \pm \sigma_{E_u}$ 及残差 | 两图独立自动定位吸收边、独立显示 `Eg ± SE` 与拟合窗口 | **已完成** |
| **P1-3 漏峰雷达（残差 `>3σ_MAD`）** | XRD / XPS / Raman / FTIR 拟合后自动扫描残差中超过 `3σ_MAD` 的未拟合尖峰，界面提供单峰点击与「全部一键加入拟合」并支持撤销；Multi-Pseudo-Voigt 接入解析雅可比加速 ~75× | Nature Comm. 2025 钙钛矿 XRD 实测 2467 点：补峰前 `R² = 0.5123`，一键补峰后 `R² = 0.9820`（耗时 `0.40s`） | **已完成** |
| **P1-4 全模块质检警告栏 + XRD 标注防叠** | 全 6 模块统一输出 `quality_warnings`（负净强度、吸光度饱和、残差系统形状 DW/游程/二次拱形、重叠峰、未扣 `β_inst`、EIS 感抗点、GCD 异常 CE、非 C 1s 跳过误荷电偏移）；XRD 与 Matplotlib 导出自动防叠错层标注 | 全部 10 份 *Nature Communications*（2024–2025, CC-BY 4.0）Source Data 实测通过（`34 passed, 1 skipped`）；浏览器实操自测截图存档至 `qa-screenshots/stage1-*.png` | **已完成** |

---

## 一期修订（v0.1 第二阶段）：选区敏感性分析、处理配方、批量趋势与本地样品库

| 任务项 | 核心交付 | 验收与实测结果 | 当前状态 |
|---|---|---|---|
| **S2-1 选区敏感性分析（P1 亮点）** | `backend/app/core/sensitivity.py` 真实扫描可行拟合窗与背底参数（UV-Vis Tauc / XRD / XPS / XY / EIS），报告 `值 ± σ_拟合（拟合）± σ_选区（选区）`、合成总误差、IQR 与 Plotly 分布带图 | *Nature Comm.* 5 类真数据实测均在 `0.00–0.12s` 完成（如 TiO₂ UV-Vis `2.686 ± 0.036（拟合）± 0.061（选区）eV`）；支持界面开关 `enable_sensitivity` | **已完成** |
| **S2-2 处理配方 JSON（P2）** | `chemmat-recipe/1.0` 导出/校验/导入一键复现（完整记录模块、期刊风格、全量参数、手动补峰与文件 SHA-256 指纹） | `/api/recipe/validate` + XRD 复现单测实测 $R^2$、峰表与敏感性报告逐位一致 | **已完成** |
| **S2-3 批量处理与双误差棒趋势图（P2）** | `backend/app/modules/batch.py` + `BatchTrendView.tsx` 同一配方批量处理多样品，自动提取指标与双误差棒（拟合+选区），输出线性趋势拟合、残差与纯白底 PNG/SVG/PDF/CSV | 合成掺杂 ZnO $E_g(x)=3.30-0.08x$ 趋势斜率实测误差 `< 0.015`，纯白导出通过 | **已完成** |
| **S2-4 本地优先样品库（P2）** | `backend/app/core/library.py`（SQLite `backend/data/chemmat_library.db`，`.gitignore` 忽略绝不上云）+ `SampleLibraryView.tsx`：元数据 CRUD、关联原始文件、保存分析记录与配方、一键回载工作台与送入批量趋势 | 全量 `38 passed, 1 skipped`；浏览器实操自测截图存档至 `qa-screenshots/stage2-*.png` | **已完成** |

---

## 一期修订（v0.1 第三阶段）：TGA/DSC、SEM 粒径统计、多表征论文拼图与自动方法段

| 任务项 | 核心交付 | 验收与实测结果 | 当前状态 |
|---|---|---|---|
| **S3-1 热分析 TGA/DSC 模块（新模块 7）** | `backend/app/modules/thermal.py` + `gen_thermal.py`：TGA/DTG 双 Y 轴失重台阶 + DTG Multi-Pseudo-Voigt 拟合 + DSC 吸/放热热焓积分 $\Delta H$ + 选区敏感性与残差 | 合成真值：TGA 主峰误差 `0.037 °C`（`<2°C`）、总失重误差 `0.086%`（`<1%`）；DSC 峰温误差 `0.002 °C`、热焓相对误差 `0.93%`（`<3%`） | **已完成** |
| **S3-2 SEM 粒径统计模块（新模块 8）** | `backend/app/modules/sem.py` + `gen_sem.py`：显式比例尺标定（`nm/px` 标注经验默认可改）、Otsu/手动阈值、非侵蚀距离分水岭拆分粘连颗粒、轮廓标注图 + 对数正态/高斯直方图拟合与残差 + 选区敏感性 | 合成真值：`55/55` 颗粒 100% 检出，平均粒径 `49.51 nm` vs 真值 `49.55 nm`（相对误差 **`0.07%`** `< 5%`） | **已完成** |
| **S3-3 多表征论文拼图（P3）** | `backend/app/core/composer.py` + `FigureComposerView.tsx`：支持 1–6 子图 `auto`/`1×2`/`1×3`/`2×2`/`2×3` 网格纯白底矢量排版，自动标注 `(a)(b)(c)(d)` 并导出 PNG 300/600、SVG、PDF | 4 表征混合组图（XRD + UV-Vis + SEM + TGA）四角严格纯白 `(255,255,255)`，PNG/SVG 导出通过 | **已完成** |
| **S3-4 自动生成中英文「数据处理方法」段落（P3）** | `backend/app/core/methods_writer.py`（覆盖全部 8 大模块）：严格提取处理日志与拟合/选区敏感性真实数值，绝不编造仪器型号；集成于单样工作台与论文拼图一键复制 | 全量 `41 passed, 1 skipped`；浏览器实操自测截图存档至 `qa-screenshots/stage3-*.png` | **已完成** |

---

## 一期修订（v0.1 第四阶段及剩余科研项）：Williamson–Hall、自建 CIF 峰位、Origin 导出、开放插件与免安装打包

| 任务项 | 核心交付 | 验收与实测结果 | 当前状态 |
|---|---|---|---|
| **S4-1 Williamson–Hall 联合分析 + Si/LaB₆ 标样校准** | `backend/app/core/williamson_hall.py` + XRD 面板集成：多峰联合解耦 $D_{\text{WH}} \pm \sigma$ 与晶格微应变 $\varepsilon \pm \sigma$；支持上传 Si/LaB₆ 标样自动提取 $\beta_{\text{inst}}$ 及 Caglioti $(U, V, W)$ | 合成含微应变 XRD 验证：$D_{\text{WH}}$ 误差 `< 6%`、$\varepsilon$ 误差 `< 12%`；Si 标样还原 $\beta_{\text{inst}} = 0.080^\circ$（误差 `< 0.005°`） | **已完成** |
| **S4-2 用户自建 CIF 理论峰位叠加（零内置卡片）** | `backend/app/core/cif_calc.py` + `/api/xrd/cif-peaks`：纯数学 CIF 晶胞/对称操作解析，按布拉格公式与结构因子算得理论 $(hkl)$ 峰位并叠加为参考棒 | 金刚石结构 Si CIF 精确算得 `(111)=28.44°`、`(220)=47.30°`、`(311)=56.12°`、`(400)=69.13°`（误差 `< 0.03°`）并正确消光 `(200)` | **已完成** |
| **S4-3 Origin 兼容导出（P3）** | `backend/app/core/exporter.py` 新增 `fmt="origin"`：UTF-8 BOM + 三行头（`Long Name` / `Units` / `Comments`）TSV，直接拖入 OriginPro 识别列名与单位 | 单测 + API 端到端导出验证通过 | **已完成** |
| **S4-4 开放插件接口 + BET 官方示例插件** | `backend/app/core/plugins.py` + `plugins/example_bet_isotherm.py` + `PluginsView.tsx`：`plugins/*.py` 自动发现挂载，提供 BET 多点比表面积（含选区敏感性）示例 | BET 合成等温线 $S_{\text{BET}} = 250.0\text{ m}^2/\text{g}$ 实测误差 `< 1.5%` | **已完成** |
| **S4-5 Windows 免安装 `.exe` 打包套件** | `packaging/launcher.py` + `chemmat_studio.spec` + `build_windows_exe.ps1` + `packaging/README.md`：自动找空闲本机端口启动并拉起浏览器，保留本地可写 `data/` 与 `plugins/` | 路径解析与空闲端口分配单测通过；全量 `46 passed, 1 skipped`；截图存档至 `qa-screenshots/stage4-*.png` | **已完成** |

---

## 二期（Phase 2）：科研工作台升级（已取消排期，以后再议）

> **范围变更说明**：按用户 2026-11-24 16:18 决定，本项目做到一期全部完成并开源发布即止；二期排期全部取消并作废，后续等用户明确指示后再议。

| 板块 | 功能规划 | 验收标准与红线延续 | 状态 |
|---|---|---|---|
| **P2-B1 做实验** | 电子实验记录本（参数/现象/结论与原始数据挂链、防无痕篡改留痕）、样品管理（自动编号/合成条件/批次/位置/表征关联）、实验室台账（库存低量提醒/危化品/仪器预约） | 记录修改可审计追踪、样品链条完整检索 | **已取消排期（以后再议）** |
| **P2-B2 数据补强** | XRD 接入真实开源 COD（Crystallography Open Database）+ RIR 半定量；XPS Tougaard 背景与仪器 RSF 表导入；SEM/TEM 粒径统计、BET、TGA/DSC、AFM 新模块；仪器原始格式直读（`.raw/.brml/.vms`/电化学工作站）；批处理模板 | 仅用真实开源数据库，新模块全部先过合成真值精度检验，不写假实现 | **已取消排期（以后再议）** |
| **P2-B3 写论文** | 多图自动拼版（a/b/c 统一字体字号）、一键分析报告（PDF/Word）、投稿前检查（分辨率/GB-T 7714/图表编号一致性）、数据挂载参考文献条目 | 拼版输出纯白底达刊要求、编号与引用零错漏 | **已取消排期（以后再议）** |
| **P2-B4 课题组协作** | 组会模式（按时间段汇成 PPT 草稿）、项目看板、协同部署方式预留（本地优先，远程部署待用户指令） | 组会摘要可直接导出展示 | **已取消排期（以后再议）** |
| **P2-B5 日常计算工具** | 溶液配制与稀释、称量换算、单位换算、误差传递与显著性检验（t 检验 / ANOVA） | 数值对照标准统计表校验准确 | **已取消排期（以后再议）** |
