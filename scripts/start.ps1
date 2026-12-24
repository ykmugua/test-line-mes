# 启动唯一的 FastAPI 服务；UI 与 API 共用此进程。
param(
    [ValidateSet("all", "api", "ui")]
    [Alias("T")]
    [string]$Target = "all"
)

$ErrorActionPreference = "Stop"

function Read-ServiceConfig {
    $configPath = Join-Path $PSScriptRoot "service.json"
    if (-not (Test-Path -LiteralPath $configPath)) {
        throw "Service config not found: $configPath"
    }

    try {
        $config = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        throw "Invalid service config JSON: $configPath. $($_.Exception.Message)"
    }

    if (-not $config.PSObject.Properties["bindAddress"]) {
        throw "Service config is missing required field 'bindAddress': $configPath"
    }
    if (-not $config.PSObject.Properties["port"]) {
        throw "Service config is missing required field 'port': $configPath"
    }

    $addressText = ([string]$config.bindAddress).Trim()
    $address = $null
    if (-not [System.Net.IPAddress]::TryParse($addressText, [ref]$address) -or
        $address.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
        throw "Service config 'bindAddress' must be an IPv4 address, for example 0.0.0.0 or 127.0.0.1."
    }

    $portValue = 0
    if (-not [int]::TryParse(([string]$config.port).Trim(), [ref]$portValue) -or
        $portValue -lt 1 -or $portValue -gt 65535) {
        throw "Service config 'port' must be an integer from 1 to 65535."
    }

    return [PSCustomObject]@{
        BindAddress = $addressText
        Port = $portValue
    }
}

$serviceConfig = Read-ServiceConfig
$bindAddress = $serviceConfig.BindAddress
$servicePort = $serviceConfig.Port

$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root ".venv\Scripts\python.exe"
$logDir = Join-Path $root "logs"
$logConfig = Join-Path $PSScriptRoot "logging.json"
$logDate = Get-Date -Format "yyyy-MM-dd"
$dailyLogDir = Join-Path $logDir $logDate
$stdoutLog = Join-Path $dailyLogDir "api.console.log"
$stderrLog = Join-Path $dailyLogDir "api.console.err.log"
$targetName = $Target.ToLowerInvariant()

if (-not (Test-Path -LiteralPath $python)) {
    throw "Virtual environment not found: $python. Run 'uv sync' first."
}
if (-not (Test-Path -LiteralPath $logConfig)) {
    throw "Logging config not found: $logConfig"
}

New-Item -ItemType Directory -Path $dailyLogDir -Force | Out-Null

function Test-ServiceListening {
    $connection = Get-NetTCPConnection -State Listen -LocalPort $servicePort -ErrorAction SilentlyContinue |
        Select-Object -First 1
    return [bool]$connection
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
                return $true
            }
        } catch {
            # 服务仍在启动，继续等待。
        }

        if ($script:startedProcess -and $script:startedProcess.HasExited) {
            return $false
        }
        Start-Sleep -Seconds 1
    }

    Write-Warning "$Label did not become ready within $TimeoutSeconds seconds: $Url"
    return $false
}

$script:startedProcess = $null

if (Test-ServiceListening) {
    Write-Warning "A service is already listening on port $servicePort; skip starting another instance."
} else {
    $env:MES_API_PORT = "$servicePort"
    $env:PYTHONPATH = Join-Path $root "src"
    Write-Host "Starting FastAPI service (UI + API) on port $servicePort..."

    $script:startedProcess = Start-Process `
        -FilePath $python `
        -ArgumentList @("-m", "uvicorn", "py_server.api:app", "--host", $bindAddress, "--port", "$servicePort", "--log-config", "`"$logConfig`"") `
        -WorkingDirectory $root `
        -WindowStyle Hidden `
        -RedirectStandardOutput $stdoutLog `
        -RedirectStandardError $stderrLog `
        -PassThru
}

$ready = $true
switch ($targetName) {
    "api" {
        $ready = Wait-ForHttpOk -Label "API" -Url "http://127.0.0.1:$servicePort/api/health"
    }
    "ui" {
        $ready = Wait-ForHttpOk -Label "Web UI" -Url "http://127.0.0.1:$servicePort/ui/dashboard/"
    }
    default {
        $apiReady = Wait-ForHttpOk -Label "API" -Url "http://127.0.0.1:$servicePort/api/health"
        $uiReady = Wait-ForHttpOk -Label "Web UI" -Url "http://127.0.0.1:$servicePort/ui/dashboard/"
        $ready = $apiReady -and $uiReady
    }
}

if (-not $ready) {
    if ($script:startedProcess -and -not $script:startedProcess.HasExited) {
        Stop-Process -Id $script:startedProcess.Id -Force -ErrorAction SilentlyContinue
    }
    throw "FastAPI service failed to become ready. Check $stderrLog."
}

switch ($targetName) {
    "api" {
        Write-Host "API:     http://127.0.0.1:$servicePort"
    }
    "ui" {
        Write-Host "Web UI:  http://127.0.0.1:$servicePort/ui/dashboard/"
    }
    default {
        Write-Host "Web UI:  http://127.0.0.1:$servicePort/ui/dashboard/"
        Write-Host "API:     http://127.0.0.1:$servicePort"
    }
}
Write-Host "Service: one shared FastAPI process"
Write-Host "Logs:    $dailyLogDir"
