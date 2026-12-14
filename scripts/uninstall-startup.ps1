# Stops this copy of Jarvis from starting at login (and optionally removes the nightly indexer task).
param([switch]$AlsoNightly)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "common.ps1")
$names = @("Jarvis") + $(if ($AlsoNightly) { "Jarvis Nightly" })
$tasks = @(Get-JarvisTask (Split-Path $PSScriptRoot -Parent) | Where-Object TaskName -in $names)
$tasks | Unregister-ScheduledTask -Confirm:$false
if ($tasks) { Write-Host "Removed: $($tasks.TaskName -join ', ')" } else { Write-Host "This Jarvis doesn't start at login." }
