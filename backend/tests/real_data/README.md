# 本地未发表真实实验数据目录（已加入 .gitignore，严禁上传云端）

将您的真实实验数据（如 `242-1.txt`、`ZnO-1.txt`、`TiO2-1.txt` 等）放入本目录并可选配置 `manifest.json`（格式见 `manifest.example.json`），然后运行：

```powershell
cd backend
uv run pytest tests/test_real_data_regression.py -v
```

- 本目录中除 `README.md` 与 `manifest.example.json` 外的全部文件均被 `.gitignore` 严格忽略，不会随 `git add` / `git push` 上传到 GitHub。
- 公开仓库已内置来自开放获取 *Nature Communications* 论文（CC-BY 4.0）的真实实测 Source Data 回归基准（见 `backend/tests/journal_benchmark/`）。
