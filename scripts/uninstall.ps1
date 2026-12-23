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

# An update from a version before 0.4.0 that never finished: some things still have the old name.
. (Join-Path $PSScriptRoot "old-name.ps1")
if ((Test-Path -LiteralPath $Unfinished) -and -not (Get-OtherCopy $Root)) {
    Get-OldTask $Root | Unregister-ScheduledTask -Confirm:$false -ErrorAction SilentlyContinue
    Remove-IvarenShortcut @(Get-OldPlaces $Root) "Jarvis"
    if ($AlsoData) {
        $settings = "$env:APPDATA\Jarvis\config.toml"
        $mine = (Test-Path -LiteralPath "$env:USERPROFILE\.jarvis\codex", "$env:USERPROFILE\JarvisWorkspace", "$env:USERPROFILE\JarvisVault") -contains $true
        if ((Test-Path -LiteralPath $settings) -and ($mine -or (Select-String -LiteralPath $settings "# Your own Jarvis settings" -SimpleMatch -Quiet))) {
            Remove-Item -LiteralPath $settings -Force -ErrorAction SilentlyContinue
        }
        Remove-Item -LiteralPath "$env:USERPROFILE\.jarvis\codex" -Recurse -Force -ErrorAction SilentlyContinue
        foreach ($d in "$env:APPDATA\Jarvis", "$env:USERPROFILE\.jarvis") {   # other programs may use these too
            if ((Test-Path -LiteralPath $d) -and -not (Get-ChildItem -LiteralPath $d -Force)) { Remove-Item -LiteralPath $d -Force }
        }
        [Environment]::SetEnvironmentVariable("JARVIS_ANTHROPIC_API_KEY", $null, "User")
    }
}

foreach ($d in ".venv", "models") { Remove-Item (Join-Path $Root $d) -Recurse -Force -ErrorAction SilentlyContinue }
if ($AlsoData) {
    foreach ($d in "data", "logs") { Remove-Item (Join-Path $Root $d) -Recurse -Force -ErrorAction SilentlyContinue }
    foreach ($d in "$env:APPDATA\Ivaren", "$env:APPDATA\Ivaren.unfinished", "$env:USERPROFILE\.ivaren") { Remove-Item $d -Recurse -Force -ErrorAction SilentlyContinue }
    [Environment]::SetEnvironmentVariable("IVAREN_ANTHROPIC_API_KEY", $null, "User")
}
if (-not $KeepFolder) { Write-Host "Done. You can now delete this folder: $Root" }
