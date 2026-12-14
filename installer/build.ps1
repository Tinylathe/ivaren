# Builds installer\Output\JarvisSetup.exe from the files that are committed in git.
#   powershell -ExecutionPolicy Bypass -File installer\build.ps1 [-Compiler <path to ISCC.exe>]
# Needs Inno Setup 6.4 or newer (free): winget install JRSoftware.InnoSetup
param([string]$Compiler)
$ErrorActionPreference = "Stop"
$Root = Split-Path $PSScriptRoot -Parent
if (-not $Compiler) {
    $Compiler = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") |
        Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $Compiler) { throw "Inno Setup 6 is missing: winget install JRSoftware.InnoSetup" }
}
$version = [regex]::Match([IO.File]::ReadAllText("$Root\pyproject.toml"), '(?m)^version\s*=\s*"([^"]+)"').Groups[1].Value
$temp = Join-Path ([IO.Path]::GetTempPath()) "jarvis-build-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory $temp | Out-Null
try {
    # git archive: only committed files, so nothing private from this PC can end up in the installer
    git -C $Root archive --format=zip -o "$temp\files.zip" HEAD
    if ($LASTEXITCODE) { throw "git archive failed" }
    Expand-Archive "$temp\files.zip" "$temp\files"
    foreach ($d in "tests", "installer", ".github") { Remove-Item "$temp\files\$d" -Recurse -Force -ErrorAction SilentlyContinue }
    & $Compiler /Qp "/DVersion=$version" "/DFiles=$temp\files" "/O$PSScriptRoot\Output" "$PSScriptRoot\Jarvis.iss"
    if ($LASTEXITCODE) { throw "Inno Setup failed" }
} finally {
    Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue
}
Get-Item "$PSScriptRoot\Output\JarvisSetup.exe" | Select-Object FullName, Length
