# Build FireDetection.exe (one-folder) with the project .venv.
# Run from anywhere:  powershell -NoProfile -ExecutionPolicy Bypass -File build_exe.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Project python not found: $python"
}

& $python -m PyInstaller --noconfirm --clean FireDetection.spec
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

$out = Join-Path $root "dist\FireDetectionApp"
Write-Host ""
Write-Host "Build OK: $out"
Write-Host "Ship: copy the whole folder to D:\Fire Detection\FireDetectionApp\"
