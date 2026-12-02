# ChemMat Studio Windows 安装包与便携版构建脚本
# 用法：在项目根目录 PowerShell 运行 .\packaging\build_windows_exe.ps1
# 产物：
#   1. dist\ChemMatStudio\ChemMatStudio.exe                  （便携目录）
#   2. dist\ChemMatStudio-v0.4.0-win64-portable.zip          （绿色免安装压缩包）
#   3. dist\ChemMatStudio-v0.4.0-win64-setup.exe             （图形化+静默安装向导）
#   4. dist\SHA256SUMS.txt                                   （校验和清单）
param(
    [switch]$SkipAppBuild
)
$ErrorActionPreference = "Stop"

if (-not $SkipAppBuild -or -not (Test-Path dist\ChemMatStudio\ChemMatStudio.exe)) {
    Write-Host "[1/6] Building production frontend bundle..."
    Push-Location frontend
    if (-not (Test-Path node_modules)) {
        npm ci --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
    }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "npm run build failed" }
    Pop-Location

    Write-Host "[2/6] Ensuring PyInstaller is installed in backend venv..."
    Push-Location backend
    uv pip install pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "uv pip install pyinstaller failed" }
    Pop-Location

    Write-Host "[3/6] Running PyInstaller (onedir standalone bundle)..."
    backend\.venv\Scripts\pyinstaller.exe --noconfirm --clean packaging\chemmat_studio.spec
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller app build failed" }

    Write-Host "[4/6] Copying open plugins/ and README beside ChemMatStudio.exe..."
    New-Item -ItemType Directory -Force -Path dist\ChemMatStudio\plugins | Out-Null
    Copy-Item -Path plugins\*.py -Destination dist\ChemMatStudio\plugins\ -Force
    Copy-Item -Path packaging\README.md -Destination dist\ChemMatStudio\README.txt -Force

    if (-not (Test-Path dist\ChemMatStudio\ChemMatStudio.exe)) {
        throw "Expected output binary dist\ChemMatStudio\ChemMatStudio.exe not found"
    }
} else {
    Write-Host "[1/6]-[4/6] Skipping app rebuild (-SkipAppBuild set and ChemMatStudio.exe exists)..."
}

Write-Host "[5/6] Creating portable ZIP archive (dist\ChemMatStudio-v0.4.0-win64-portable.zip)..."
backend\.venv\Scripts\python.exe -c "
from pathlib import Path
import zipfile

src_dir = Path(r'dist\ChemMatStudio').resolve()
out_zip = Path(r'dist\ChemMatStudio-v0.4.0-win64-portable.zip').resolve()
if out_zip.exists():
    out_zip.unlink()

with zipfile.ZipFile(out_zip, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for p in sorted(src_dir.rglob('*')):
        if not p.is_file():
            continue
        rel = p.relative_to(src_dir)
        if rel.parts[0].lower() == 'data':
            continue
        arcname = Path('ChemMatStudio') / rel
        zf.write(p, arcname.as_posix())
print(f'ZIP ready: {out_zip} ({out_zip.stat().st_size / (1024*1024):.2f} MB)')
"
if ($LASTEXITCODE -ne 0) { throw "Portable ZIP creation failed" }

Write-Host "[6/6] Building GUI + silent Windows installer (dist\ChemMatStudio-v0.4.0-win64-setup.exe)..."
backend\.venv\Scripts\pyinstaller.exe --noconfirm --clean packaging\chemmat_installer.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller setup installer build failed" }

if (-not (Test-Path dist\ChemMatStudio-v0.4.0-win64-setup.exe)) {
    throw "Expected installer dist\ChemMatStudio-v0.4.0-win64-setup.exe not found"
}

$setupHash = (Get-FileHash -Algorithm SHA256 -Path "dist\ChemMatStudio-v0.4.0-win64-setup.exe").Hash.ToLowerInvariant()
$zipHash = (Get-FileHash -Algorithm SHA256 -Path "dist\ChemMatStudio-v0.4.0-win64-portable.zip").Hash.ToLowerInvariant()
@(
    "$setupHash  ChemMatStudio-v0.4.0-win64-setup.exe"
    "$zipHash  ChemMatStudio-v0.4.0-win64-portable.zip"
) | Set-Content -Path "dist\SHA256SUMS.txt" -Encoding UTF8

Write-Host "DONE!"
Write-Host "  Setup EXE:    dist\ChemMatStudio-v0.4.0-win64-setup.exe"
Write-Host "  Portable ZIP: dist\ChemMatStudio-v0.4.0-win64-portable.zip"
Write-Host "  SHA-256 Sums: dist\SHA256SUMS.txt"
