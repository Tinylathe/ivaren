# Stops this copy of Ivaren from starting at login (and optionally removes the nightly indexer task).
param([switch]$AlsoNightly)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "common.ps1")
$names = @("Ivaren") + $(if ($AlsoNightly) { "Ivaren Nightly" })
$tasks = @(Get-IvarenTask (Split-Path $PSScriptRoot -Parent) | Where-Object TaskName -in $names)
$tasks | Unregister-ScheduledTask -Confirm:$false
if ($tasks) { Write-Host "Removed: $($tasks.TaskName -join ', ')" } else { Write-Host "This Ivaren doesn't start at login." }
