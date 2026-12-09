# build.ps1 —— 构建单文件 EXE（图标 App.ico，内嵌前端与 Python 运行时）。
# 用法：powershell -ExecutionPolicy Bypass -File .\build.ps1

$ErrorActionPreference = "Continue"                                               # 原生程序 stderr 不视为终止错误
$root = Split-Path -Parent $MyInvocation.MyCommand.Path                           # 项目根
Set-Location $root                                                                # 切换目录

if (-not (Test-Path ".venv")) {                                                  # 创建虚拟环境
    Write-Host "[1/4] creating virtual environment..."
    python -m venv .venv                                                          # 标准 venv
    if ($LASTEXITCODE -ne 0) { throw "venv creation failed" }                   # 失败终止
}

$python = Join-Path $root ".venv\Scripts\python.exe"                            # venv 解释器
Write-Host "[2/4] installing dependencies..."
& $python -m pip install --quiet --upgrade pip                                    # 升级 pip
& $python -m pip install --quiet -r requirements.txt "pyinstaller==6.19.0"        # 安装依赖
if ($LASTEXITCODE -ne 0) { throw "dependency installation failed" }             # 失败终止

Write-Host "[3/4] cleaning previous build..."
if (Test-Path "build") { Remove-Item "build" -Recurse -Force }                  # 清理中间产物
if (Test-Path "dist") { Remove-Item "dist" -Recurse -Force }                    # 清理旧 EXE

Write-Host "[4/4] packaging single-file executable..."
# 单行传参，避免 Windows PowerShell 5.1 对多行参数的解析差异。
& $python -m PyInstaller --noconfirm --clean --onefile --noconsole --icon "App.ico" --name "ExerciseGenerator" --add-data "web;web" --add-data "App.ico;." --distpath "dist" --workpath "build" "app.py"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }  # 打包失败

if (-not (Test-Path "dist\ExerciseGenerator.exe")) {                                         # 产物校验
    throw "build failed: dist\ExerciseGenerator.exe not found"                               # 明确报错
}
$size = [math]::Round((Get-Item "dist\ExerciseGenerator.exe").Length / 1MB, 1)                # 体积
Write-Host "Done: dist\ExerciseGenerator.exe ($size MB)"                                     # 输出
