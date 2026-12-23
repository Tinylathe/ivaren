# Connects Ivaren's notes to Obsidian (free, https://obsidian.md): installs it if it is missing, then adds the
# notes folder to Obsidian's list of vaults. Your other vaults and settings stay as they are. Safe to re-run.
#   powershell -ExecutionPolicy Bypass -File scripts\setup-obsidian.ps1 [-Vault <folder>]
# This runs in PowerShell because a Python from the Microsoft Store can't write to Obsidian's settings folder.
param(
    [string]$Vault,                                  # default: the folder from Ivaren's settings
    [string]$ConfigDir = "$env:APPDATA\obsidian",    # where Obsidian keeps its list of vaults
    [switch]$NoInstall                               # only connect the folder (testing)
)
$ErrorActionPreference = "Stop"
. (Join-Path $PSScriptRoot "common.ps1")
$Root = Split-Path $PSScriptRoot -Parent

if (-not $Vault) {
    $Vault = & (Join-Path $Root ".venv\Scripts\python.exe") -c "from jarvis.config import load_config; print(load_config().paths.vault)"
}
$Vault = [IO.Path]::GetFullPath($Vault)

function Find-Obsidian {
    @("$env:LOCALAPPDATA\Programs\Obsidian\Obsidian.exe", "$env:LOCALAPPDATA\Obsidian\Obsidian.exe",
      "$env:ProgramFiles\Obsidian\Obsidian.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}

function Install-Obsidian {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        winget install --id Obsidian.Obsidian -e --silent --accept-package-agreements --accept-source-agreements | Out-Host
        $global:LASTEXITCODE = 0
        if (Find-Obsidian) { return }
    }
    Write-Host "   Downloading Obsidian from its official page on GitHub..."
    $release = Invoke-RestMethod "https://api.github.com/repos/obsidianmd/obsidian-releases/releases/latest" -UseBasicParsing
    $asset = $release.assets | Where-Object { $_.name -match '^Obsidian-[\d.]+\.exe$' } | Select-Object -First 1
    if (-not $asset) { throw "couldn't find the Obsidian installer. Get it from https://obsidian.md/download, then run this again." }
    $file = Get-SignedDownload $asset.browser_download_url "Obsidian-setup.exe" "Dynalist"
    Start-Process $file -ArgumentList "/S" -Wait
    Remove-Item (Split-Path $file) -Recurse -Force -ErrorAction SilentlyContinue
}

if (-not $NoInstall) {
    if (Find-Obsidian) { Write-Host "   Obsidian is already installed." }
    else {
        Install-Obsidian
        if (-not (Find-Obsidian)) { throw "Obsidian could not be installed. Get it from https://obsidian.md/download, then run this again." }
        Write-Host "   Obsidian installed."
    }
}

# --- The notes folder -----------------------------------------------------------
New-Item -ItemType Directory -Force $Vault | Out-Null
$utf8 = New-Object Text.UTF8Encoding $false
$settings = Join-Path $Vault ".obsidian"
if (-not (Test-Path $settings)) {
    # Obsidian's own "daily note" button then opens the page where Ivaren lists the day's conversations.
    New-Item -ItemType Directory $settings | Out-Null
    [IO.File]::WriteAllText((Join-Path $settings "daily-notes.json"), '{ "folder": "Daily" }', $utf8)
}

# --- Obsidian's list of vaults ----------------------------------------------------
$file = Join-Path $ConfigDir "obsidian.json"
$config = New-Object PSObject
if (Test-Path $file) {
    try { $config = [IO.File]::ReadAllText($file) | ConvertFrom-Json } catch { $config = $null }
    if ($config -isnot [PSCustomObject]) {
        throw "Obsidian's list of vaults can't be read. In Obsidian, choose 'Open folder as vault' and pick $Vault"
    }
}
if (-not $config.vaults) { $config | Add-Member vaults (New-Object PSObject) -Force }
$known = @($config.vaults.PSObject.Properties | ForEach-Object { $_.Value.path } |
    Where-Object { $_ -and $_.TrimEnd('\', '/') -ieq $Vault.TrimEnd('\') })
if ($known) {
    Write-Host "   Obsidian already knows your notes: $Vault"
    return
}
if ((-not $NoInstall) -and (Get-Process Obsidian -ErrorAction SilentlyContinue)) {
    # It would write its own list over ours when it closes.
    throw "Obsidian is open. Close it and run setup again, or in Obsidian choose 'Open folder as vault' and pick $Vault"
}
$first = -not @($config.vaults.PSObject.Properties).Count
$entry = [ordered]@{ path = $Vault; ts = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() }
if ($first) { $entry.open = $true }   # with other vaults, Obsidian keeps opening the one you used last
$id = -join ((1..16) | ForEach-Object { '{0:x}' -f (Get-Random -Maximum 16) })
$config.vaults | Add-Member $id ([PSCustomObject]$entry)

New-Item -ItemType Directory -Force $ConfigDir | Out-Null
$new = "$file.ivaren-new"
[IO.File]::WriteAllText($new, ($config | ConvertTo-Json -Depth 50 -Compress), $utf8)
if (Test-Path $file) { [IO.File]::Replace($new, $file, "$file.before-ivaren") } else { Move-Item $new $file }
Write-Host "   Obsidian now shows your Ivaren notes: $Vault"
