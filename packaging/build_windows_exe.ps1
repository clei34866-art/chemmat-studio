# ChemMat Studio Windows 免安装打包脚本
# 用法：在项目根目录 PowerShell 运行 .\packaging\build_windows_exe.ps1
$ErrorActionPreference = "Stop"

Write-Host "[1/4] Building production frontend bundle..."
Push-Location frontend
if (-not (Test-Path node_modules)) {
    npm ci --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
}
npm run build
if ($LASTEXITCODE -ne 0) { throw "npm run build failed" }
Pop-Location

Write-Host "[2/4] Ensuring PyInstaller is installed in backend venv..."
Push-Location backend
uv pip install pyinstaller
if ($LASTEXITCODE -ne 0) { throw "uv pip install pyinstaller failed" }
Pop-Location

Write-Host "[3/4] Running PyInstaller (onedir standalone bundle)..."
backend\.venv\Scripts\pyinstaller.exe --noconfirm --clean packaging\chemmat_studio.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }

Write-Host "[4/4] Copying open plugins/ and README beside ChemMatStudio.exe..."
New-Item -ItemType Directory -Force -Path dist\ChemMatStudio\plugins | Out-Null
Copy-Item -Path plugins\*.py -Destination dist\ChemMatStudio\plugins\ -Force
Copy-Item -Path packaging\README.md -Destination dist\ChemMatStudio\README.txt -Force

if (-not (Test-Path dist\ChemMatStudio\ChemMatStudio.exe)) {
    throw "Expected output binary dist\ChemMatStudio\ChemMatStudio.exe not found"
}

Write-Host "DONE! Portable folder ready at: dist\ChemMatStudio\ChemMatStudio.exe"
