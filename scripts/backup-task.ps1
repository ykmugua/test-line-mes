# 管理 MES 每日备份的 Windows 任务计划；安装、启用、禁用和删除请由管理员执行。
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("install", "enable", "disable", "remove", "status")]
    [string]$Action,

    [string]$At = "02:00",

    [string]$TaskName = "MES 每日备份"
)

$ErrorActionPreference = "Stop"

$root = Split-Path $PSScriptRoot -Parent
$backupScript = Join-Path $root "scripts\backup.ps1"
$taskPath = "\"

function Get-BackupTask {
    $tasks = @(Get-ScheduledTask -TaskName $TaskName -TaskPath $taskPath -ErrorAction SilentlyContinue)
    if ($tasks.Count -eq 0) {
        return $null
    }
    return $tasks[0]
}

function Write-TaskNotFound {
    Write-Host "计划任务不存在: $TaskName。可使用 -Action install 创建。"
}

function Resolve-AtTime {
    param([string]$Text)

    $parsed = [datetime]::MinValue
    $ok = [datetime]::TryParseExact(
        $Text,
        "HH:mm",
        [System.Globalization.CultureInfo]::InvariantCulture,
        [System.Globalization.DateTimeStyles]::None,
        [ref]$parsed
    )
    if (-not $ok) {
        throw "参数 -At 格式无效: '$Text'。请使用 HH:mm，例如 02:00。"
    }
    return $parsed
}

try {
    switch ($Action.ToLowerInvariant()) {
        "install" {
            if (-not (Test-Path -LiteralPath $backupScript -PathType Leaf)) {
                throw "备份脚本不存在: $backupScript"
            }

            $atTime = Resolve-AtTime -Text $At
            $arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$backupScript`""
            $scheduledAction = New-ScheduledTaskAction `
                -Execute "powershell.exe" `
                -Argument $arguments `
                -WorkingDirectory $root
            $trigger = New-ScheduledTaskTrigger -Daily -At $atTime
            $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable

            Register-ScheduledTask `
                -TaskName $TaskName `
                -Action $scheduledAction `
                -Trigger $trigger `
                -Settings $settings `
                -Description "每日备份 MES SQLite 数据库及月度目录快照" `
                -Force | Out-Null

            Write-Host "已安装/更新计划任务: $TaskName"
            Write-Host "执行时间: 每天 $($atTime.ToString('HH:mm'))"
            Write-Host "执行脚本: $backupScript"
        }
        "enable" {
            $task = Get-BackupTask
            if ($null -eq $task) {
                Write-TaskNotFound
                exit 0
            }
            Enable-ScheduledTask -TaskName $TaskName -TaskPath $taskPath | Out-Null
            Write-Host "已启用计划任务: $TaskName"
        }
        "disable" {
            $task = Get-BackupTask
            if ($null -eq $task) {
                Write-TaskNotFound
                exit 0
            }
            Disable-ScheduledTask -TaskName $TaskName -TaskPath $taskPath | Out-Null
            Write-Host "已禁用计划任务: $TaskName"
        }
        "remove" {
            $task = Get-BackupTask
            if ($null -eq $task) {
                Write-TaskNotFound
                exit 0
            }
            Unregister-ScheduledTask -TaskName $TaskName -TaskPath $taskPath -Confirm:$false
            Write-Host "已删除计划任务: $TaskName"
        }
        "status" {
            $task = Get-BackupTask
            if ($null -eq $task) {
                Write-TaskNotFound
                exit 0
            }
            $info = Get-ScheduledTaskInfo -TaskName $TaskName -TaskPath $taskPath
            $nextRun = $info.NextRunTime
            $lastRun = $info.LastRunTime
            if ($null -eq $nextRun) {
                $nextRunText = "无"
            } else {
                $nextRunText = ([datetime]$nextRun).ToString("yyyy-MM-dd HH:mm:ss")
            }
            if ($null -eq $lastRun) {
                $lastRunText = "无"
            } else {
                $lastRunText = ([datetime]$lastRun).ToString("yyyy-MM-dd HH:mm:ss")
            }

            Write-Host "任务名称: $TaskName"
            Write-Host "任务状态: $($task.State)"
            Write-Host "下次运行: $nextRunText"
            Write-Host "上次运行: $lastRunText"
            Write-Host "上次结果: $($info.LastTaskResult)"
        }
    }
} catch {
    [Console]::Error.WriteLine("操作失败: $($_.Exception.Message)")
    exit 1
}