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

function Require-Command($name) {
  if (-not (Get-Command $name -ErrorAction SilentlyContinue)) {
    throw "未找到命令：$name。请先安装后重试。"
  }
}

Require-Command python
Require-Command npm

$pyVersion = & python -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"
if ([version]$pyVersion -lt [version]"3.11") {
  throw "需要 Python 3.11 或更高，当前为 $pyVersion"
}

$dataDir = Join-Path $Root ".data"
New-Item -ItemType Directory -Force -Path $dataDir | Out-Null
$dbPath = (Join-Path $dataDir "print_platform.db").Replace("\", "/")

$venvPython = Join-Path $Root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $venvPython)) {
  Write-Host "创建 Python 虚拟环境..."
  Push-Location (Join-Path $Root "backend")
  python -m venv .venv
  Pop-Location
}

Write-Host "安装后端依赖..."
Push-Location (Join-Path $Root "backend")
& $venvPython -m pip install -q -e ".[dev]"
Pop-Location

if (-not (Test-Path (Join-Path $Root "node_modules"))) {
  Write-Host "安装前端依赖..."
  npm ci
}

$distIndex = Join-Path $Root "dist\index.html"
if ((-not $SkipBuild) -or (-not (Test-Path $distIndex))) {
  Write-Host "构建前端..."
  npm run build
}

$env:DATABASE_URL = "sqlite+pysqlite:///$dbPath"
$env:STATIC_DIR = Join-Path $Root "dist"
if (-not $env:BOOTSTRAP_ADMIN_USERNAME) { $env:BOOTSTRAP_ADMIN_USERNAME = "reviewer" }
if (-not $env:BOOTSTRAP_ADMIN_PASSWORD) { $env:BOOTSTRAP_ADMIN_PASSWORD = "reviewer-local" }

Write-Host ""
Write-Host "启动完成："
Write-Host "  打开 http://${HostAddress}:${Port}"
Write-Host "  登录账号 $($env:BOOTSTRAP_ADMIN_USERNAME) / $($env:BOOTSTRAP_ADMIN_PASSWORD)"
Write-Host "  数据文件 $dbPath"
Write-Host "  Ctrl+C 停止"
Write-Host ""

Push-Location (Join-Path $Root "backend")
& $venvPython -m uvicorn app.main:app --host $HostAddress --port $Port
Pop-Location
