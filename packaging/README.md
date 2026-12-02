# ChemMat Studio Windows 免安装打包说明

## 一键构建（生成免安装便携目录）

在项目根目录的 PowerShell 中执行：

```powershell
.\packaging\build_windows_exe.ps1
```

构建完成后，会在 `dist\ChemMatStudio\` 生成免安装目录：
- `ChemMatStudio.exe`：双击即可在本机随机空闲端口（默认 `127.0.0.1:8000`）启动服务并自动打开默认浏览器；
- `data\`：运行后自动创建，存放本地 SQLite 样品库（`chemmat_library.db`）与关联实验文件，绝不上传云端；
- `plugins\`：开放插件目录，直接放入自定义 `.py` 分析插件即可被工作台自动识别。

## 编写自定义插件规范

在 `plugins/` 目录下新建任意 `my_analysis.py`，导出：
1. `PLUGIN_META = {"id": "...", "name": "...", "version": "1.0.0", "description": "...", "parameters": [...]}`
2. `def process(files: list[tuple[str, bytes]], params: dict) -> ModuleProcessResponse`
3. （可选）`def generate_synthetic() -> dict` 用于一键加载合成真值验证数据。

参考官方示例：[plugins/example_bet_isotherm.py](../plugins/example_bet_isotherm.py)。
