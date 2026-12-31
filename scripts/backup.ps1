# 手动执行一次 MES 数据库备份；不包含任何定时任务配置。
$ErrorActionPreference = "Stop"

$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    Write-Error "Virtual environment not found: $python. Run 'uv sync' first."
    exit 1
}

Set-Location -LiteralPath $root
$env:PYTHONPATH = Join-Path $root "src"

& $python -m py_server.backup
exit $LASTEXITCODE