# Stops this copy of Ivaren from starting at login (and optionally removes the nightly indexer task).
param([switch]$AlsoNightly)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "common.ps1")
$names = @("Ivaren", "Jarvis") + $(if ($AlsoNightly) { "Ivaren Nightly", "Jarvis Nightly" })   # Jarvis: its name until 0.3.1
$tasks = @(Get-IvarenTask (Split-Path $PSScriptRoot -Parent) | Where-Object TaskName -in $names)
$tasks | Unregister-ScheduledTask -Confirm:$false
if ($tasks) { Write-Host "Removed: $($tasks.TaskName -join ', ')" } else { Write-Host "This Ivaren doesn't start at login." }
