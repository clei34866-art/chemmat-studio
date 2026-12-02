# ChemMat Studio (`chemmat-studio` v0.4)

一站式化材实验数据处理与纯白底论文出图工作台（FastAPI + NumPy / SciPy / OpenCV / Matplotlib 科学计算后端 + React / Vite / Tailwind / Plotly 工作台界面）。

---

## 核心原则与设计红线

1. **严禁编造标准数据**：绝不内置虚构的 XPS 灵敏度因子库（RSF）、XRD 标准峰位 / PDF 卡片或物性常数库；所有初始默认值（如 C 1s `284.8 eV`、Scherrer `K = 0.89`、`λ = 1.5406 Å`、RSF `1.00`、SEM 标尺 `nm/px`）均显式标注 **「经验默认值 · 可编辑」**，XRD 参考棒仅支持用户上传自己的 `.cif` 晶体文件由数学公式现场算得。
2. **拟合必带误差与残差图**：一切线性 / 非线性 / 复数阻抗 / 热分析拟合均通过协方差矩阵输出 **1-σ 标准误差（`± SE`）**，并在主图下方同步渲染零参考线残差图（$R^2$、RMSE 同步显示）。
3. **双误差汇报（选区敏感性）**：核心模块自动在可行拟合区间与基线参数周围进行微扰扫描，并排报告 **拟合不确定度 + 选区敏感性**（`值 ± σ_fit（拟合）± σ_sel（选区）`），附带区间抖动条形图。
4. **全参数透明可控（零黑箱）**：平滑、扣背底（AsLS / SNIP / 多项式 / Rubberband / Shirley）、寻峰、图像分割与基线检测参数全部在右侧面板外露可改，支持完整溯源日志与 `chemmat-recipe/1.0` 配方 JSON 导出复现。
5. **合成真值与顶刊真数据双自检**：八大模块及示例插件均配备已知真值合成数据生成器，并纳入 **10 份 *Nature Communications*（2024–2025, CC-BY 4.0）Source Data** 实测回归（共 `47 passed` 自动化测试）。
6. **纯白底多期刊模板与科研工作流导出**：一键切换 **Nature**、**Advanced Materials**、**中文核心期刊**，导出 **300/600 DPI PNG**（四角严格纯白 `(255, 255, 255)`）、**SVG**、**PDF**、**Origin 三行科学表头 TSV**、**Excel 数据+日志**、**多面板 `Figure 1(a)-(d)` 论文拼图** 与 **中英文双语方法段**。

---

## 八大核心模块与合成真值实测精度

| 模块 | 核心分析能力 | 合成真值实测误差 | 验收标准 | 实操截图 |
|---|---|---|---|---|
| **1. 万能 XY** | 自动识别文件类型、多文件归一化/垂直偏移叠加、区间可选线性拟合、选区敏感性 | 斜率误差 `0.0069%`、截距误差 `0.1558%` | `< 2.0%` | [01-xy.png](qa-screenshots/01-xy.png) |
| **2. XRD 衍射** | 平滑/AsLS/SNIP/Poly 背底、解析雅可比 Multi-PV + Scherrer、Williamson–Hall + Si/LaB₆ 标定、本地 `.cif` 布拉格叠加、漏峰雷达 | 峰位 `0.0001°`、Scherrer `0.338%`；W–H $D < 6\%$、$\varepsilon < 12\%$；CIF `< 0.03°` | 峰位 `< 0.05°`，尺寸 `< 5.0%` | [02-xrd.png](qa-screenshots/02-xrd.png) |
| **3. XPS 能谱** | 自动/手动荷电校正（非 C 1s 自动跳过防误偏）、Shirley 迭代背底、Multi-PV 分峰、可编辑 RSF 原子比、漏峰雷达 | 校正误差 `0.000 eV`、峰位 `≤ 0.004 eV`、原子比 `0.00%` | 校正 `< 0.05 eV`，峰位 `< 0.08 eV` | [03-xps.png](qa-screenshots/03-xps.png) |
| **4. 接触角** | Otsu/手动阈值、高斯滤波、亚像素基线、椭圆/圆弧/多项式切线拟合、原图叠加标注 | `90°` 合成图误差 `L 0.14° / R 0.22°`（`60°–120°` 均 `≤ 0.22°`） | `≤ 2.0°` | [04-contact-angle.png](qa-screenshots/04-contact-angle.png) |
| **5. 电化学** | CV 氧化还原寻峰积分、GCD 分段比电容、1:1 Nyquist + `R(CR)/R(QR)/R(Q(RW))/R(QR)(QR)` CNLS 拟合、感抗点质检、长循环双 Y 轴 | EIS 元件最大误差 `0.6438%`、GCD 误差 `0.6208%`、CV `< 0.003 V` | EIS `< 3.0%`、GCD `< 1.0%` | [05-electrochem.png](qa-screenshots/05-electrochem.png) |
| **6. 光谱分析** | UV-Vis / FTIR（`%T ↔ A` 与波数高到低）/ Raman 扣背底寻峰与漏峰雷达；Tauc 吸收边定位、直接/间接并排对比 + Urbach 尾能 + KM 转换 | Tauc 带隙误差 `0.0082 eV`、Raman `0.05 cm⁻¹`、FTIR `0.06 cm⁻¹` | $E_g < 0.05\text{ eV}$、Raman `< 2.0 cm⁻¹` | [06-spectroscopy.png](qa-screenshots/06-spectroscopy.png) |
| **7. 热分析 TGA / DSC** | TGA/DTG 双 Y 轴失重台阶 + DTG 多峰拟合；DSC 吸/放热积分焓变 $\Delta H$ + 选区敏感性与残差 | TGA `T_peak` `0.037 °C`、总失重 `0.086%`；DSC `T_peak` `0.002 °C`、ΔH `0.93%` | 峰温 `< 2.0 °C`、失重 `< 1%`、ΔH `< 3%` | [stage3-tga-dsc-methods.png](qa-screenshots/stage3-tga-dsc-methods.png) |
| **8. SEM 粒径统计** | 显式标尺 `nm/px`（经验默认可改）、Otsu/手动阈值、非侵蚀距离变换分水岭拆分粘连颗粒、轮廓标注与对数正态直方图拟合 | `55/55` 颗粒 100% 检出，`49.51 nm` vs `49.55 nm`（相对误差 `0.07%`） | 粒径 `< 5.0%` | [stage3-sem-particles.png](qa-screenshots/stage3-sem-particles.png) |

---

## v0.4 科研级核心能力（Stage 1–4）

- **选区敏感性与双误差汇报**：同步给出 `值 ± σ_fit（拟合）± σ_sel（选区）`、合成总误差、IQR 与扰动分布带图，防止人为微调窗口「挑结果」。
- **10 份 *Nature Communications* 真数据回归**：覆盖 TiO₂/Pd-TiO₂ UV-Vis、钙钛矿 XRD（漏峰雷达一键将 $R^2$ 从 `0.5123` 提升至 `0.9820`）、XPS、电化学、FTIR/Raman（见 [`backend/tests/journal_benchmark/`](backend/tests/journal_benchmark)）。
- **处理配方 JSON（`chemmat-recipe/1.0`）+ 批量双误差趋势**：单次参数、手补峰与文件 SHA-256 指纹一键导出复现；多样品批量套用同一配方并绘制 `参数 vs 实验变量` 双误差棒线性趋势与残差。
- **本地优先 SQLite 样品库**：`backend/data/chemmat_library.db`（已加入 `.gitignore` 绝不上云），支持样品元数据、关联文件、历史分析记录回载与送入批量趋势。
- **多表征论文拼图（`Figure 1(a)-(d)`）+ 中英文方法段生成**：任意 1–6 张工作台分析结果一键排版为纯白底 300/600 DPI / SVG / PDF，并依据真实处理日志自动生成中英文双语方法段（零编造仪器型号）。
- **XRD 进阶与 Origin / 开放插件扩展**：Williamson–Hall 晶粒尺寸与微应变联合解耦、Si/LaB₆ 仪器展宽标定、用户本地 `.cif` 布拉格理论峰叠加；Origin 三行头 TSV 导出（`fmt="origin"`）；`plugins/*.py` 开放插件接口（内置 [`plugins/example_bet_isotherm.py`](plugins/example_bet_isotherm.py) BET 多点比表面积插件，合成真值 `250.0 m²/g` 实测误差 `< 1.5%`）。

---

## Windows 安装包直接下载（免 Python / Node 环境）

前往 [GitHub Releases v0.4.0](https://github.com/clei34866-art/chemmat-studio/releases/tag/v0.4.0) 获取 Windows 64 位已打包发行版：

- **图形化安装向导（推荐，免管理员权限）**：[`ChemMatStudio-v0.4.0-win64-setup.exe`](https://github.com/clei34866-art/chemmat-studio/releases/download/v0.4.0/ChemMatStudio-v0.4.0-win64-setup.exe)（支持选择目录、创建桌面/开始菜单快捷方式、「设置 → 应用」标准卸载与静默参数 `--silent`）
- **免安装绿色压缩包**：[`ChemMatStudio-v0.4.0-win64-portable.zip`](https://github.com/clei34866-art/chemmat-studio/releases/download/v0.4.0/ChemMatStudio-v0.4.0-win64-portable.zip)（解压即用，双击 `ChemMatStudio.exe`）

---

## 快速安装、本地启动与源码构建 Windows 安装包

> **源码运行环境要求**：Python `3.12+`（推荐 [`uv`](https://docs.astral.sh/uv/) 包管理器）、Node.js `20+`（如需重新构建前端）。

### 1. 一键启动源码工作台（Windows PowerShell）

```powershell
.\start.ps1
```

脚本将自动检查并构建前端生产包（如缺失）、同步后端 `uv` 虚拟环境、打开浏览器访问 `http://127.0.0.1:8000`。

### 2. 构建 Windows 安装包与便携版（`setup.exe` + `portable.zip`）

```powershell
.\packaging\build_windows_exe.ps1
```

构建完成后会在 `dist\` 生成全部安装包产物（详情见 [`packaging/README.md`](packaging/README.md)）：
- `ChemMatStudio-v0.4.0-win64-setup.exe`：单文件图形化安装包（内嵌完整便携包与卸载器）；
- `ChemMatStudio-v0.4.0-win64-portable.zip` 与 `dist\ChemMatStudio\ChemMatStudio.exe`：免安装绿色版，自动寻找空闲本机端口（默认 `127.0.0.1:8000`，支持 `CHEMMAT_PORT` / `--no-browser`）并开放本地 `data\` 与 `plugins\` 目录。

### 3. 手动启动与运行全量回归测试

```powershell
# 1. 构建前端
cd frontend
npm install
npm run build
cd ..

# 2. 同步后端依赖并运行全量精度、真数据与打包测试（47 passed）
cd backend
uv sync --dev
uv run pytest -v

# 3. 启动本地科学计算服务
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

---

## 界面实操截图一览

| 1. 万能 XY | 2. XRD 漏峰雷达与质检 |
|---|---|
| ![万能 XY 实操截图](qa-screenshots/01-xy.png) | ![XRD 漏峰雷达实操截图](qa-screenshots/stage1-xrd-radar-qc.png) |

| 3. XPS 分峰与荷电校正 | 4. 接触角液滴拟合标注 |
|---|---|
| ![XPS 能谱实操截图](qa-screenshots/03-xps.png) | ![接触角液滴实操截图](qa-screenshots/04-contact-angle.png) |

| 5. 电化学 EIS CNLS 拟合 | 6. UV-Vis Tauc 直接/间接对比 |
|---|---|
| ![电化学实操截图](qa-screenshots/05-electrochem.png) | ![Tauc 对比实操截图](qa-screenshots/stage1-uvvis-tauc-compare.png) |

| 7. 热分析 TGA/DSC 与方法段 | 8. SEM 非侵蚀分水岭粒径统计 |
|---|---|
| ![TGA/DSC 实操截图](qa-screenshots/stage3-tga-dsc-methods.png) | ![SEM 粒径实操截图](qa-screenshots/stage3-sem-particles.png) |

| 9. 选区敏感性与配方 JSON | 10. 批量双误差棒趋势图 |
|---|---|
| ![选区敏感性实操截图](qa-screenshots/stage2-sensitivity-recipe.png) | ![批量趋势实操截图](qa-screenshots/stage2-batch-trend.png) |

| 11. 多面板论文拼图 `(a)-(d)` | 12. XRD Williamson-Hall & 本地 CIF / BET 插件 |
|---|---|
| ![论文拼图实操截图](qa-screenshots/stage3-composer-figure.png) | ![XRD W-H 与 CIF 实操截图](qa-screenshots/stage4-xrd-wh-cif.png) |

---

## 设计系统与路线文档

- 设计系统规范：[`DESIGN.md`](DESIGN.md)
- 全阶段项目路线图与验收记录：[`ROADMAP.md`](ROADMAP.md)
- Windows 免安装打包与插件开发说明：[`packaging/README.md`](packaging/README.md)
- 静态项目展示页（GitHub Pages `/docs`）：[`docs/index.html`](docs/index.html)（注：科学计算引擎需在本地运行 Python 后端或便携 `.exe`，Pages 页仅用于项目文档与实测展示）

## License

[MIT License](LICENSE)
