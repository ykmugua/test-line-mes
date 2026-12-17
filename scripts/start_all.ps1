# 一键启动本地接口服务与原生 Web 页面（FastAPI 同源托管）
param(
    [string]$BindAddress = "0.0.0.0",
    [int]$ApiPort = 8000
)

$ErrorActionPreference = "Stop"

$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root ".venv\Scripts\python.exe"
$apiScript = Join-Path $PSScriptRoot "run_api.ps1"

if (-not (Test-Path -LiteralPath $python)) {
    throw "Virtual environment not found: $python. Run 'uv sync' first."
}
if (-not (Test-Path -LiteralPath $apiScript)) {
    throw "API start script not found: $apiScript"
}

$logDir = Join-Path $root "logs"
New-Item -ItemType Directory -Path $logDir -Force | Out-Null

function Test-PortListening {
    param([int]$Port)
    $conn = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue |
        Where-Object { $_.LocalPort -eq $Port }
    return [bool]$conn
}

function Start-ServiceProcess {
    param(
        [string]$Label,
        [string]$ScriptPath,
        [string[]]$Arguments,
        [string]$OutLog,
        [string]$ErrLog
    )

    $powershellExe = "pwsh"
    $command = Get-Command $powershellExe -ErrorAction SilentlyContinue
    if (-not $command) {
        $powershellExe = "powershell"
    }

    Write-Host "Starting ${Label}..."
    Start-Process `
        -FilePath $powershellExe `
        -ArgumentList (@(
            "-NoProfile",
            "-ExecutionPolicy", "Bypass",
            "-File", $ScriptPath
        ) + $Arguments) `
        -WorkingDirectory $root `
        -WindowStyle Hidden `
        -RedirectStandardOutput $OutLog `
        -RedirectStandardError $ErrLog
}

function Wait-ForHttpOk {
    param(
        [string]$Label,
        [string]$Url,
        [int]$TimeoutSeconds = 20
    )

    for ($i = 0; $i -lt $TimeoutSeconds; $i++) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
            if ($response.StatusCode -eq 200) {
                Write-Host "$Label ready: $Url"
                return
            }
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    Write-Warning "$Label did not become ready within $TimeoutSeconds seconds: $Url"
}

if (Test-PortListening -Port $ApiPort) {
    Write-Warning "Port $ApiPort is already listening; skip API service."
} else {
    Start-ServiceProcess `
        -Label "API" `
        -ScriptPath $apiScript `
        -Arguments @("-BindAddress", $BindAddress, "-Port", "$ApiPort") `
        -OutLog (Join-Path $logDir "api.log") `
        -ErrLog (Join-Path $logDir "api.err.log")
}

Wait-ForHttpOk -Label "API" -Url "http://127.0.0.1:$ApiPort/health"
Wait-ForHttpOk -Label "Web UI" -Url "http://127.0.0.1:$ApiPort/dashboard/"

Write-Host "Web UI:  http://${BindAddress}:$ApiPort/dashboard/"
Write-Host "API:     http://${BindAddress}:$ApiPort"
Write-Host "Logs:    $logDir"
