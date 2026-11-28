# uninstall-windows.ps1 — 移除 Trae CN 自动签到的两个计划任务
#
# 用法：powershell -ExecutionPolicy Bypass -File .\uninstall-windows.ps1

$ErrorActionPreference = "Stop"

$tasks = @("TraeAutoCheckin", "TraeCheckinPoll")
$removed = @()
$missing = @()

Write-Host ""
Write-Host "Trae CN 自动签到 · 卸载" -ForegroundColor Cyan
Write-Host ("-" * 40) -ForegroundColor DarkGray

foreach ($name in $tasks) {
    $existing = Get-ScheduledTask -TaskName $name -TaskPath "\" -ErrorAction SilentlyContinue
    if ($existing) {
        Unregister-ScheduledTask -TaskName $name -TaskPath "\" -Confirm:$false -ErrorAction Stop
        $removed += $name
        Write-Host "已删除：$name" -ForegroundColor Green
    } else {
        $missing += $name
        Write-Host "未安装（跳过）：$name" -ForegroundColor DarkGray
    }
}

Write-Host ""
if ($removed.Count -gt 0) {
    Write-Host "卸载完成。" -ForegroundColor Green
}
Write-Host "checkin.py 和 checkin.log 未删除，可手动移除。" -ForegroundColor DarkGray
Write-Host ""
