# verify.ps1 —— 单项目标准化验证：语法 → 源码接口 → 浏览器渲染 → EXE → 单实例。
# 用法：powershell -NoProfile -ExecutionPolicy Bypass -File _shared\verify.ps1 -Dir 02_paper_reader -ExeName PaperReader -Port 17832 -Project 02
param(
    [Parameter(Mandatory = $true)][string]$Dir,                                   # 项目目录名
    [Parameter(Mandatory = $true)][string]$ExeName,                               # EXE 名称（不含扩展名）
    [Parameter(Mandatory = $true)][int]$Port,                                     # 端口
    [Parameter(Mandatory = $true)][string]$Project,                               # 项目编号
    [switch]$SkipBuild                                                            # 只测源码时跳过 EXE 阶段
)

$ErrorActionPreference = "Continue"                                               # 原生 stderr 不算终止错误
$root = Split-Path -Parent $PSScriptRoot                                          # 仓库根目录
$proj = Join-Path $root $Dir                                                      # 项目路径
Set-Location $proj                                                                # 进入项目

Write-Host "=== [1/6] syntax checks: $Dir ==="
node --check "web\app.js"                                                         # JS 语法检查
if ($LASTEXITCODE -ne 0) { throw "web/app.js syntax error" }                      # 失败终止
python -c "import ast; ast.parse(open('domain/engine.py',encoding='utf-8').read()); print('engine.py ok')"  # 引擎语法
if ($LASTEXITCODE -ne 0) { throw "domain/engine.py syntax error" }                # 失败终止
python -c "import ast; ast.parse(open('app.py',encoding='utf-8').read()); print('app.py ok')"                # 入口语法

Write-Host "=== [2/6] start source server on port $Port ==="
$py = Join-Path $proj ".venv\Scripts\python.exe"                                  # venv 解释器
if (-not (Test-Path $py)) { $py = "python" }                                      # 回退系统 Python
$src = Start-Process -FilePath $py -ArgumentList "app.py", "--web" -WorkingDirectory $proj -PassThru -WindowStyle Hidden  # 后台启动
$ready = $false                                                                   # 就绪标记
for ($i = 0; $i -lt 60; $i++) {                                                   # 最多 30 秒
    Start-Sleep -Milliseconds 500                                                 # 探测间隔
    try {                                                                         # 健康检查
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 2  # 请求
        if ($resp.StatusCode -eq 200) { $ready = $true; break }                    # 成功
    } catch { }                                                                   # 忽略失败
}
if (-not $ready) {                                                                # 启动失败
    try { Stop-Process -Id $src.Id -Force } catch { }                             # 清理
    throw "source server failed to start on port $Port"                           # 报错
}

try {
    Write-Host "=== [3/6] API smoke test ==="
    python (Join-Path $root "_shared\smoke.py") $Port $Project                     # 通用冒烟
    if ($LASTEXITCODE -ne 0) { throw "smoke test failed" }                        # 失败终止

    Write-Host "=== [4/6] headless render check ==="
    $edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"         # Edge 路径
    if (Test-Path $edge) {                                                        # 存在才检查
        $profile = Join-Path $env:TEMP ("edge_verify_" + $Port)                    # 独立配置目录
        $dom = & $edge --headless=new --disable-gpu --no-first-run "--user-data-dir=$profile" --virtual-time-budget=6000 --dump-dom "http://127.0.0.1:$Port/" 2>$null  # 渲染 DOM
        if ($dom -notmatch "data-v-app") { throw "Vue app did not mount (no data-v-app)" }  # 校验挂载
        Write-Host "render ok (Vue mounted)"                                       # 通过
    } else {                                                                      # 没有 Edge
        Write-Host "Edge not found, skip render check"                             # 跳过
    }
} finally {
    try { Stop-Process -Id $src.Id -Force } catch { }                             # 关闭源码服务器
    Start-Sleep -Seconds 1                                                        # 等端口释放
}

if ($SkipBuild) {                                                                 # 跳过 EXE
    Write-Host "=== verification complete (source only) ==="                      # 完成
    exit 0                                                                        # 成功
}

$exe = Join-Path $proj ("dist\" + $ExeName + ".exe")                              # EXE 路径
if (-not (Test-Path $exe)) { throw "EXE not found: $exe (run build.ps1 first)" }    # 必须已构建

Write-Host "=== [5/6] run packaged EXE ==="
Start-Process -FilePath $exe -ArgumentList "--web" -WorkingDirectory (Split-Path $exe) -WindowStyle Hidden  # 启动 EXE
$ready = $false                                                                   # 就绪标记
for ($i = 0; $i -lt 60; $i++) {                                                   # 最多 30 秒
    Start-Sleep -Milliseconds 500                                                 # 间隔
    try {                                                                         # 健康检查
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 2  # 请求
        if ($resp.StatusCode -eq 200) { $ready = $true; break }                    # 成功
    } catch { }                                                                   # 忽略
}
if (-not $ready) {                                                                # 启动失败
    Get-Process $ExeName -ErrorAction SilentlyContinue | Stop-Process -Force       # 清理
    throw "packaged EXE failed to start"                                          # 报错
}

try {
    python (Join-Path $root "_shared\smoke.py") $Port $Project                     # EXE 冒烟
    if ($LASTEXITCODE -ne 0) { throw "packaged smoke test failed" }                # 校验

    Write-Host "=== [6/6] single-instance check ==="
    $elapsed = (Measure-Command { Start-Process -FilePath $exe -ArgumentList "--web" -Wait }).TotalSeconds  # 第二次启动耗时
    Write-Host ("second instance exited in {0:N2}s" -f $elapsed)                  # 输出
    if ($elapsed -gt 8) { throw "single-instance check failed" }                  # 校验

    $edge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"         # Edge
    if (Test-Path $edge) {                                                        # 渲染复核
        $profile = Join-Path $env:TEMP ("edge_verify_exe_" + $Port)                # 独立配置
        $dom = & $edge --headless=new --disable-gpu --no-first-run "--user-data-dir=$profile" --virtual-time-budget=6000 --dump-dom "http://127.0.0.1:$Port/" 2>$null  # 渲染
        if ($dom -notmatch "data-v-app") { throw "packaged Vue app did not mount" }  # 校验
        Write-Host "packaged render ok"                                           # 通过
    }
} finally {
    Get-Process $ExeName -ErrorAction SilentlyContinue | Stop-Process -Force       # 清理 EXE
    Write-Host "=== verification complete: $Dir ==="                              # 完成
}
