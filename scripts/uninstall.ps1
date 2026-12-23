# Removes Ivaren: closes it, removes its startup tasks and its Desktop shortcut, and deletes what setup downloaded.
#   powershell -ExecutionPolicy Bypass -File scripts\uninstall.ps1 [-AlsoData]
# Your notes (the IvarenVault folder), Obsidian, Python and your ChatGPT or Claude accounts are never touched.
param(
    [switch]$AlsoData,    # also delete settings, the ChatGPT sign-in, the chat index and the logs
    [switch]$KeepFolder   # the Windows uninstaller deletes the program files itself
)
$Root = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot "common.ps1")
if (-not (Test-Path (Join-Path $Root "src\ivaren\assistant.py"))) { Write-Host "This is not an Ivaren folder: $Root"; exit 1 }

& (Join-Path $PSScriptRoot "stop-ivaren.ps1")
Get-IvarenTask $Root | Unregister-ScheduledTask -Confirm:$false -ErrorAction SilentlyContinue

Remove-IvarenShortcut $Root

foreach ($d in ".venv", "models") { Remove-Item (Join-Path $Root $d) -Recurse -Force -ErrorAction SilentlyContinue }
if ($AlsoData) {
    foreach ($d in "data", "logs") { Remove-Item (Join-Path $Root $d) -Recurse -Force -ErrorAction SilentlyContinue }
    foreach ($d in "$env:APPDATA\Ivaren", "$env:APPDATA\Ivaren.unfinished", "$env:USERPROFILE\.ivaren") { Remove-Item $d -Recurse -Force -ErrorAction SilentlyContinue }
    [Environment]::SetEnvironmentVariable("IVAREN_ANTHROPIC_API_KEY", $null, "User")
}
if (-not $KeepFolder) { Write-Host "Done. You can now delete this folder: $Root" }
