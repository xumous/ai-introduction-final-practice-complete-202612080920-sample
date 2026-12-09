# build.ps1 —— 一键构建单文件 EXE
# ↑ 以 PowerShell 脚本形式提供，Windows 用户只需右键“使用 PowerShell 运行”。

$ErrorActionPreference = "Stop"  # ↓ 任何命令失败都立即停止，避免打包出半成品。

# ↓ 项目根目录：脚本所在目录，保证从任意位置调用都能正确工作。
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

# ↓ 优先使用本机已验证的 Python 3.12（PyInstaller 兼容性最好）。
$python = "C:\Users\Happy\py312\python.exe"
if (-not (Test-Path $python)) {
    # ↓ 找不到则退回 PATH 中的 python。
    $python = "python"
}

Write-Host "[1/3] Checking PyInstaller..." -ForegroundColor Cyan
# ↓ 确认 PyInstaller 可用；缺失时给出明确指令而不是让构建莫名失败。
& $python -c "import PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
    # ↓ 自动安装，避免把环境问题推给用户。
    Write-Host "PyInstaller not found. Installing..." -ForegroundColor Yellow
    & $python -m pip install pyinstaller
}

Write-Host "[2/3] Building single-file executable..." -ForegroundColor Cyan
# ↓ --clean 清理旧缓存，--noconfirm 覆盖输出，build.spec 描述所有资源。
& $python -m PyInstaller --clean --noconfirm build.spec
if ($LASTEXITCODE -ne 0) {
    # ↓ 构建失败直接报错。
    throw "PyInstaller build failed."
}

Write-Host "[3/3] Copying executable to project root..." -ForegroundColor Cyan
# ↓ 把 dist 目录中的 EXE 复制到项目根，符合“每个项目一个最终 EXE”的交付结构。
Copy-Item "dist\HangzhouPlanner.exe" ".\HangzhouPlanner.exe" -Force

# ↓ 输出结果与大小，便于确认。
$exe = Get-Item ".\HangzhouPlanner.exe"
Write-Host ("Done: " + $exe.FullName + " (" + [math]::Round($exe.Length / 1MB, 1) + " MB)") -ForegroundColor Green
Write-Host "Double-click the EXE to launch the desktop window; run with --web for headless web mode." -ForegroundColor Gray
