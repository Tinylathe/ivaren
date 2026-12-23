# Registers "Ivaren Nightly": daily at 01:00, only on AC power, below-normal priority, max 6 h.
# It does nothing until you set [nightly] approved = true in config.toml (review: python -m jarvis.nightly --dry-run).
# Remove with:  Unregister-ScheduledTask -TaskName "Ivaren Nightly" -Confirm:$false
$Root = Split-Path $PSScriptRoot -Parent
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "common.ps1")
$other = Get-ScheduledTask -TaskName "Ivaren Nightly" -TaskPath "\" -ErrorAction SilentlyContinue
if ($other -and -not (Get-IvarenTask $Root | Where-Object TaskName -eq "Ivaren Nightly")) {
    throw "Another copy already has a nightly task. It was left alone."
}
$Pyw = Join-Path $Root ".venv\Scripts\pythonw.exe"
$action = New-ScheduledTaskAction -Execute $Pyw -Argument "-m jarvis.nightly" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -Daily -At 01:00
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries:$false -DontStopIfGoingOnBatteries:$false `
    -ExecutionTimeLimit (New-TimeSpan -Hours 6) -StartWhenAvailable:$false -Priority 7 -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "Ivaren Nightly" -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Description "Ivaren: index your files into local memory with Ollama (01:00-07:00)" -Force | Out-Null
Get-IvarenTask $Root | Where-Object TaskName -eq "Jarvis Nightly" | Unregister-ScheduledTask -Confirm:$false   # its name until 0.3.1
Write-Host "Registered scheduled task 'Ivaren Nightly' (daily 01:00, AC power only)."
