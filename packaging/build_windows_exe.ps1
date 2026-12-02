# ChemMat Studio Windows 免安装打包脚本
# 用法：在项目根目录 PowerShell 运行 .\packaging\build_windows_exe.ps1
$ErrorActionPreference = "Stop"

Write-Host "[1/4] Building production frontend bundle..."
Push-Location frontend
npm ci --no-audit --no-fund
npm run build
Pop-Location

Write-Host "[2/4] Ensuring PyInstaller is installed in backend venv..."
Push-Location backend
uv pip install pyinstaller
Pop-Location

Write-Host "[3/4] Running PyInstaller (onedir standalone bundle)..."
backend\.venv\Scripts\pyinstaller.exe --noconfirm --clean packaging\chemmat_studio.spec

Write-Host "[4/4] Copying open plugins/ directory beside ChemMatStudio.exe..."
New-Item -ItemType Directory -Force -Path dist\ChemMatStudio\plugins | Out-Null
Copy-Item -Path plugins\*.py -Destination dist\ChemMatStudio\plugins\ -Force

Write-Host "DONE! Portable folder ready at: dist\ChemMatStudio\ChemMatStudio.exe"
