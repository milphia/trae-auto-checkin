# install-windows.ps1 — Trae CN 自动签到一键安装（Windows）
#
# 用法：在脚本所在目录运行
#   powershell -ExecutionPolicy Bypass -File .\install-windows.ps1
#
# 会创建两个计划任务：
#   1) TraeAutoCheckin    每天 00:05   查询状态，未签则领取
#   2) TraeCheckinPoll   每天 09:05 / 15:05 / 21:05   补签（已签则静默）
#
# 两者都静默运行、无窗口、开机错过自动补跑；以当前 Windows 账号的普通权限执行。

$ErrorActionPreference = "Stop"

$TaskMain = "TraeAutoCheckin"
$TaskPoll = "TraeCheckinPoll"
$LegacyTasks = @("TraeAutoSignin")

function Find-Pythonw {
    if ($env:TRAE_PYTHONW -and (Test-Path -LiteralPath $env:TRAE_PYTHONW)) {
        return (Resolve-Path -LiteralPath $env:TRAE_PYTHONW).Path
    }
    $candidates = @()
    $cmd = Get-Command pythonw -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source) { $candidates += $cmd.Source }

    $py = Get-Command python -ErrorAction SilentlyContinue
    if ($py) {
        $candidates += Join-Path (Split-Path -Parent $py.Source) "pythonw.exe"
    }

    $patterns = @(
        "C:\Python3*\pythonw.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python3*\pythonw.exe",
        "C:\Program Files\Python3*\pythonw.exe"
    )
    foreach ($pattern in $patterns) {
        $hit = Get-ChildItem -Path $pattern -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending | Select-Object -First 1
        if ($hit) { $candidates += $hit.FullName }
    }

    foreach ($candidate in $candidates) {
        if (-not $candidate -or -not (Test-Path -LiteralPath $candidate)) { continue }
        $full = (Resolve-Path -LiteralPath $candidate).Path
        if ($full.StartsWith($env:TEMP, [System.StringComparison]::OrdinalIgnoreCase)) { continue }
        return $full
    }
    return $null
}

function Find-Python {
    if ($env:TRAE_PYTHON -and (Test-Path -LiteralPath $env:TRAE_PYTHON)) {
        return (Resolve-Path -LiteralPath $env:TRAE_PYTHON).Path
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -and (Test-Path -LiteralPath $cmd.Source)) {
        $full = (Resolve-Path -LiteralPath $cmd.Source).Path
        if (-not $full.StartsWith($env:TEMP, [System.StringComparison]::OrdinalIgnoreCase)) {
            return $full
        }
    }
    return $null
}

Write-Host ""
Write-Host "Trae CN 自动签到 · 一键安装" -ForegroundColor Cyan
Write-Host ("-" * 40) -ForegroundColor DarkGray

Write-Host "[1/4] 定位 pythonw.exe ..." -NoNewline
$pythonw = Find-Pythonw
if (-not $pythonw) {
    Write-Host " 失败" -ForegroundColor Red
    Write-Host "没找到 pythonw.exe。请先安装 Python 3（https://www.python.org/downloads/）。" -ForegroundColor Yellow
    exit 1
}
Write-Host " $pythonw" -ForegroundColor Green

Write-Host "[2/4] 定位 checkin.py ..." -NoNewline
$checkin = Join-Path $PSScriptRoot "checkin.py"
if (-not (Test-Path -LiteralPath $checkin)) {
    Write-Host " 失败" -ForegroundColor Red
    Write-Host "没找到 checkin.py，请把本脚本和 checkin.py 放在同一目录后重跑。" -ForegroundColor Yellow
    exit 1
}
$checkin = (Resolve-Path -LiteralPath $checkin).Path
Write-Host " $checkin" -ForegroundColor Green

Write-Host "[3/4] 检查 Trae 登录态 ..." -NoNewline
$python = Find-Python
if (-not $python) {
    Write-Host " 失败" -ForegroundColor Red
    Write-Host "没找到 python.exe，无法执行登录态检查。请先安装 Python 3。" -ForegroundColor Yellow
    exit 1
}
$env:PYTHONIOENCODING = "utf-8"
if ($env:TRAE_LOGIN_CHECK_SCRIPT) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $env:TRAE_LOGIN_CHECK_SCRIPT
} else {
    & $python $checkin doctor --dry-run
}
$loginExit = $LASTEXITCODE
if ($loginExit -ne 0) {
    Write-Host " 失败" -ForegroundColor Red
    Write-Host "未检测到可用的 Trae CN 登录态。请先打开 Trae CN 登录，再重新运行安装器。" -ForegroundColor Yellow
    Write-Host "本次未创建任何计划任务。" -ForegroundColor Yellow
    exit $loginExit
}
Write-Host " 通过" -ForegroundColor Green

Write-Host "[4/5] 清理旧版本任务 ..." -NoNewline
foreach ($legacy in $LegacyTasks) {
    $existing = Get-ScheduledTask -TaskName $legacy -TaskPath "\" -ErrorAction SilentlyContinue
    if ($existing) {
        try {
            Unregister-ScheduledTask -TaskName $legacy -TaskPath "\" -Confirm:$false -ErrorAction Stop
            Write-Host " 已删除 $legacy" -ForegroundColor DarkGray
        }
        catch {
            Write-Host " 跳过 $legacy（$($_.Exception.Message)）" -ForegroundColor Yellow
        }
    }
}
Write-Host " 完成" -ForegroundColor Green

Write-Host "[5/5] 创建计划任务 ..." -NoNewline
$currentTask = $TaskMain
$registered = @()
try {
    $identity = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
    if (-not $identity) { $identity = "$env:USERDOMAIN\$env:USERNAME" }
    $principal = New-ScheduledTaskPrincipal -UserId $identity -LogonType Interactive -RunLevel Limited -ErrorAction Stop

    $actionMain = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$checkin`" silent" -ErrorAction Stop
    $triggerMain = New-ScheduledTaskTrigger -Daily -At "00:05" -ErrorAction Stop
    $settingsMain = New-ScheduledTaskSettingsSet -StartWhenAvailable -Hidden `
        -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -ErrorAction Stop
    Register-ScheduledTask -TaskName $TaskMain -TaskPath "\" `
        -Action $actionMain -Trigger $triggerMain -Settings $settingsMain -Principal $principal `
        -Description "Trae CN daily auto check-in (silent, no client window)" -Force -ErrorAction Stop | Out-Null
    $registered += $TaskMain

    $currentTask = $TaskPoll
    $triggersPoll = @()
    foreach ($at in @("09:05", "15:05", "21:05")) {
        $triggersPoll += New-ScheduledTaskTrigger -Daily -At $at -ErrorAction Stop
    }
    $actionPoll = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$checkin`" silent-poll" -ErrorAction Stop
    $settingsPoll = New-ScheduledTaskSettingsSet -StartWhenAvailable -Hidden `
        -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -ErrorAction Stop
    Register-ScheduledTask -TaskName $TaskPoll -TaskPath "\" `
        -Action $actionPoll -Trigger $triggersPoll -Settings $settingsPoll -Principal $principal `
        -Description "Trae CN poll check-in (catch-up, silent)" -Force -ErrorAction Stop | Out-Null
    $registered += $TaskPoll

    foreach ($name in @($TaskMain, $TaskPoll)) {
        $task = @(Get-ScheduledTask -TaskName $name -TaskPath "\" -ErrorAction Stop)
        if ($task.Count -ne 1) { throw "未找到唯一的计划任务：\$name" }
        $info = Get-ScheduledTaskInfo -TaskName $name -TaskPath "\" -ErrorAction Stop
        if ($null -eq $info) { throw "未读取到计划任务运行信息：\$name" }
    }
}
catch {
    Write-Host " 失败" -ForegroundColor Red
    Write-Host ""
    Write-Host "$currentTask 注册失败：$($_.Exception.Message)" -ForegroundColor Red
    if ($registered.Count -gt 0) {
        Write-Host ("已注册：" + ($registered -join "、") + "；重跑本脚本可更新。") -ForegroundColor Yellow
    }
    $message = $_.Exception.Message
    if ($message -match "0x80070005|拒绝访问|Access is denied|AccessDenied") {
        Write-Host "需要管理员权限才能注册计划任务。" -ForegroundColor Yellow
        Write-Host "请关闭此窗口，右键 install.bat 选择“以管理员身份运行”。" -ForegroundColor Yellow
        exit 3
    }
    exit 1
}
Write-Host " 完成" -ForegroundColor Green

Write-Host ""
Write-Host "两个计划任务已就位：" -ForegroundColor Green
foreach ($name in @($TaskMain, $TaskPoll)) {
    $task = Get-ScheduledTask -TaskName $name -TaskPath "\"
    $info = Get-ScheduledTaskInfo -TaskName $name -TaskPath "\"
    Write-Host ("  {0,-18} {1}" -f $name, $task.State)
    Write-Host ("  {0,-18} 下次运行 {1}" -f "", $info.NextRunTime) -ForegroundColor DarkGray
}

$logFile = Join-Path (Split-Path -Parent $checkin) "checkin.log"
Write-Host ""
Write-Host "日志：$logFile" -ForegroundColor Cyan
Write-Host "手动验证：python `"$checkin`" status" -ForegroundColor DarkGray
Write-Host "卸载：双击 uninstall.bat" -ForegroundColor DarkGray
Write-Host ""
