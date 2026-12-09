# run_dev.ps1 —— 开发模式启动（带控制台与调试日志）
# ↑ 打包前用这个脚本快速验证功能，不需要每次构建 EXE。

$ErrorActionPreference = "Stop"  # ↓ 出错立即停止。

$root = Split-Path -Parent $MyInvocation.MyCommand.Path  # ↓ 项目根目录。
Set-Location $root  # ↓ 切换到项目根。

$python = "C:\Users\Happy\py312\python.exe"  # ↓ 优先使用 Python 3.12。
if (-not (Test-Path $python)) {  # ↓ 回退。
    $python = "python"  # ↓ PATH 中的 Python。
}

# ↓ 以调试模式启动：默认打开桌面窗口。
& $python main.py --debug
