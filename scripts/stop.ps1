# 停止唯一的 FastAPI 服务；UI 与 API 共用此进程。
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
$servicePort = $serviceConfig.Port
$targetName = $Target.ToLowerInvariant()

$connections = @(Get-NetTCPConnection -State Listen -LocalPort $servicePort -ErrorAction SilentlyContinue)
$processes = @($connections | Select-Object -ExpandProperty OwningProcess -Unique)

if (-not $processes) {
    Write-Host "No service is listening on port $servicePort."
    exit 0
}

if ($targetName -ne "all") {
    Write-Host "UI and API share one FastAPI service; stopping target '$targetName' stops the shared service."
}

foreach ($processId in $processes) {
    $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
    if ($process) {
        Write-Host "Stopping PID $processId ($($process.ProcessName))..."
    } else {
        Write-Host "Stopping PID $processId..."
    }
    Stop-Process -Id $processId -Force -ErrorAction SilentlyContinue
}

for ($i = 0; $i -lt 10; $i++) {
    Start-Sleep -Milliseconds 200
    $remaining = @(Get-NetTCPConnection -State Listen -LocalPort $servicePort -ErrorAction SilentlyContinue)
    if (-not $remaining) {
        Write-Host "Service stopped."
        exit 0
    }
}

Write-Warning "Port $servicePort is still listening."
Get-NetTCPConnection -State Listen -LocalPort $servicePort -ErrorAction SilentlyContinue |
    Select-Object LocalPort, OwningProcess |
    Format-Table -AutoSize
exit 1
