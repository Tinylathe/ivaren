# Starts Jarvis when you log in (Task Scheduler, 30 s delay, restarts up to 3 times if it crashes).
# Disable:  powershell -ExecutionPolicy Bypass -File scripts\uninstall-startup.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot "common.ps1")
$other = Get-ScheduledTask -TaskName "Jarvis" -TaskPath "\" -ErrorAction SilentlyContinue
if ($other -and -not (Get-JarvisTask $Root | Where-Object TaskName -eq "Jarvis")) {
    Write-Host "Another program already starts at login under the name Jarvis: $($other.Actions[0].WorkingDirectory)"
    Write-Host "It was left as it is. If that is an old copy of Jarvis, run its scripts\uninstall-startup.ps1 first."
    exit 1
}
$Pyw = Join-Path $Root ".venv\Scripts\pythonw.exe"
if (-not (Test-Path $Pyw)) { Write-Host "Run setup.ps1 first."; exit 1 }
$action = New-ScheduledTaskAction -Execute $Pyw -Argument "-m jarvis" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$trigger.Delay = "PT30S"
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "Jarvis" -Action $action -Trigger $trigger -Settings $settings -Principal $principal `
    -Description "Jarvis voice assistant (personal use). Uses your own ChatGPT or Claude sign-in." -Force | Out-Null
Write-Host "Jarvis will start 30 s after you log in. Disable with scripts\uninstall-startup.ps1"
