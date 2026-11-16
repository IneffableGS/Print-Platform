# 一键启动：无需 Docker / 无需独立数据库。
# 依赖：Python 3.11+、Node.js 22+
param(
  [switch]$SkipBuild,
  [string]$HostAddress = "127.0.0.1",
  [int]$Port = 8001
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Write-Step($message) {
  Write-Host ""
  Write-Host "==> $message" -ForegroundColor Cyan
}

function Fail($message) {
  Write-Host ""
  Write-Host "启动失败：$message" -ForegroundColor Red
  Write-Host "常见原因：" -ForegroundColor Yellow
  Write-Host "  1) 未安装 Python 3.11+，或命令行里只有 Microsoft Store 占位 python"
  Write-Host "  2) 未安装 Node.js 22+（需要 npm）"
  Write-Host "  3) 从别的电脑整包拷贝了 backend\.venv，路径失效"
  Write-Host "  4) 公司网络拦截 pip / npm 下载"
  Write-Host "  5) 端口 $Port 已被占用"
  throw $message
}

function Require-Command($name) {
  if (-not (Get-Command $name -ErrorAction SilentlyContinue)) {
    Fail "未找到命令：$name"
  }
}

function Resolve-Python {
  $candidates = @(
    @{ Cmd = "py"; Args = @("-3.12") },
    @{ Cmd = "py"; Args = @("-3.11") },
    @{ Cmd = "py"; Args = @("-3") },
    @{ Cmd = "python"; Args = @() },
    @{ Cmd = "python3"; Args = @() }
  )
  foreach ($item in $candidates) {
    $cmd = Get-Command $item.Cmd -ErrorAction SilentlyContinue
    if (-not $cmd) { continue }
    try {
      $versionText = & $item.Cmd @($item.Args + @("-c", "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')")) 2>$null
      if (-not $versionText) { continue }
      $versionText = ($versionText | Select-Object -Last 1).ToString().Trim()
      if ([version]$versionText -lt [version]"3.11") { continue }
      # 排除 Windows Store 空壳（常指向 WindowsApps 且无法真正运行 pip）
      $probe = & $item.Cmd @($item.Args + @("-c", "import ensurepip, venv; print('ok')")) 2>$null
      if (($probe | Out-String) -notmatch "ok") { continue }
      return @{ Cmd = $item.Cmd; Args = $item.Args; Version = $versionText }
    } catch {
      continue
    }
  }
  return $null
}

Write-Step "检查运行环境"
Require-Command npm

$nodeVersionRaw = (& npm -v 2>$null)
$nodeMajor = 0
try {
  $nodeVersion = (& node -v).TrimStart("v")
  $nodeMajor = [int]($nodeVersion.Split(".")[0])
} catch {
  Fail "已找到 npm，但 node 不可用。请安装 Node.js 22 或更高。"
}
if ($nodeMajor -lt 22) {
  Fail "需要 Node.js 22+，当前为 v$nodeVersion"
}

$python = Resolve-Python
if (-not $python) {
  Fail "需要可用的 Python 3.11+（建议从 python.org 安装，并勾选 Add to PATH）。"
}
Write-Host "Python $($python.Version) / Node v$nodeVersion / npm $nodeVersionRaw"

$dataDir = Join-Path $Root ".data"
New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
$dbPath = (Join-Path $dataDir "print_platform.db").Replace("\", "/")

$venvDir = Join-Path $Root "backend\.venv"
$venvPython = Join-Path $venvDir "Scripts\python.exe"

function Test-Venv {
  param([string]$PythonExe)
  if (-not (Test-Path $PythonExe)) { return $false }
  try {
    $out = & $PythonExe -c "import sys; print(sys.prefix)" 2>$null
    return [bool]$out
  } catch {
    return $false
  }
}

if (-not (Test-Venv $venvPython)) {
  Write-Step "创建/重建 Python 虚拟环境"
  if (Test-Path $venvDir) {
    Write-Host "检测到失效的 backend\.venv（常见于从别的电脑拷贝），将删除后重建..."
    Remove-Item -Recurse -Force $venvDir
  }
  Push-Location (Join-Path $Root "backend")
  & $python.Cmd @($python.Args + @("-m", "venv", ".venv"))
  if ($LASTEXITCODE -ne 0) { Pop-Location; Fail "创建虚拟环境失败" }
  Pop-Location
  if (-not (Test-Venv $venvPython)) {
    Fail "虚拟环境创建后仍不可用：$venvPython"
  }
}

Write-Step "安装后端依赖"
Push-Location (Join-Path $Root "backend")
& $venvPython -m pip install -U pip
if ($LASTEXITCODE -ne 0) { Pop-Location; Fail "升级 pip 失败（请检查网络/代理）" }
& $venvPython -m pip install -e ".[dev]"
if ($LASTEXITCODE -ne 0) { Pop-Location; Fail "安装后端依赖失败（请检查网络/代理，或删除 backend\.venv 后重试）" }
Pop-Location

if (-not (Test-Path (Join-Path $Root "node_modules"))) {
  Write-Step "安装前端依赖 (npm ci)"
  npm ci
  if ($LASTEXITCODE -ne 0) { Fail "npm ci 失败（请检查网络，或改用 npm install）" }
}

$distIndex = Join-Path $Root "dist\index.html"
if ((-not $SkipBuild) -or (-not (Test-Path $distIndex))) {
  Write-Step "构建前端"
  npm run build
  if ($LASTEXITCODE -ne 0) { Fail "前端构建失败" }
}
if (-not (Test-Path $distIndex)) {
  Fail "未找到 dist\index.html，前端未构建成功"
}

$env:DATABASE_URL = "sqlite+pysqlite:///$dbPath"
$env:STATIC_DIR = Join-Path $Root "dist"
if (-not $env:BOOTSTRAP_ADMIN_USERNAME) { $env:BOOTSTRAP_ADMIN_USERNAME = "reviewer" }
if (-not $env:BOOTSTRAP_ADMIN_PASSWORD) { $env:BOOTSTRAP_ADMIN_PASSWORD = "reviewer-local" }

Write-Host ""
Write-Host "准备启动：" -ForegroundColor Green
Write-Host "  打开 http://${HostAddress}:${Port}"
Write-Host "  登录账号 $($env:BOOTSTRAP_ADMIN_USERNAME) / $($env:BOOTSTRAP_ADMIN_PASSWORD)"
Write-Host "  数据文件 $dbPath"
Write-Host "  Ctrl+C 停止"
Write-Host ""

Push-Location (Join-Path $Root "backend")
try {
  & $venvPython -m uvicorn app.main:app --host $HostAddress --port $Port
  if ($LASTEXITCODE -ne 0) {
    Fail "uvicorn 退出码 $LASTEXITCODE（端口占用时可换：powershell -File .\start.ps1 -Port 8010）"
  }
} finally {
  Pop-Location
}
