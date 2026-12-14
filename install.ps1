# Installs (or updates) Jarvis from a terminal. Open PowerShell and paste:
#   irm https://raw.githubusercontent.com/Tinylathe/jarvis/main/install.ps1 | iex
# It puts Jarvis in %LOCALAPPDATA%\Programs\Jarvis, for you only, then starts setup.ps1, which asks a few questions.
# Prefer clicking? Get JarvisSetup.exe: https://github.com/Tinylathe/jarvis/releases/latest
& {
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    # The JARVIS_INSTALL_ settings are only used by tests.
    $source = if ($env:JARVIS_INSTALL_ZIP) { $env:JARVIS_INSTALL_ZIP } else { "https://github.com/Tinylathe/jarvis/archive/refs/heads/main.zip" }
    $target = if ($env:JARVIS_INSTALL_DIR) { $env:JARVIS_INSTALL_DIR } else { "$env:LOCALAPPDATA\Programs\Jarvis" }

    function Test-Jarvis([string]$Folder) {   # the same files the installer looks for
        (Test-Path "$Folder\src\jarvis\__init__.py") -and (Test-Path "$Folder\setup.ps1")
    }
    if (Test-Path "$target\.git") { Write-Host "$target is a git folder. Update it with git, then run setup.ps1."; return }
    $leftovers = "data", "logs", "models", ".venv", "src"   # what an uninstalled or interrupted Jarvis can leave
    $foreign = @(Get-ChildItem $target -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -notin $leftovers })
    if (-not (Test-Jarvis $target) -and ($foreign -or (Get-ChildItem "$target\src" -ErrorAction SilentlyContinue))) {
        throw "$target contains something that isn't Jarvis, so nothing was changed. Move it away and try again."
    }
    $temp = Join-Path ([IO.Path]::GetTempPath()) "jarvis-install-$([guid]::NewGuid().ToString('N'))"
    New-Item -ItemType Directory $temp | Out-Null
    try {
        Write-Host "Downloading Jarvis..." -ForegroundColor Cyan
        Invoke-WebRequest $source -OutFile "$temp\jarvis.zip" -UseBasicParsing
        Expand-Archive "$temp\jarvis.zip" "$temp\files"
        $files = Get-ChildItem "$temp\files" -Directory | Select-Object -First 1
        if (-not $files -or -not (Test-Jarvis $files.FullName)) { throw "the download is incomplete, please try again" }

        if (Test-Path "$target\scripts\stop-jarvis.ps1") {
            & powershell -NoProfile -ExecutionPolicy Bypass -File "$target\scripts\stop-jarvis.ps1"
        }
        # Replace the program only: your data, logs, downloaded models and settings stay.
        # The old program is kept until the new one is in place.
        New-Item -ItemType Directory -Force "$target\src" | Out-Null
        $program, $before = "$target\src\jarvis", "$temp\before"
        if (Test-Path $program) { Copy-Item $program $before -Recurse; Remove-Item $program -Recurse -Force }
        try { Copy-Item "$($files.FullName)\*" $target -Recurse -Force }
        catch {
            Remove-Item $program -Recurse -Force -ErrorAction SilentlyContinue
            if (Test-Path $before) { Copy-Item $before $program -Recurse -Force }
            throw
        }
    } finally {
        Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
    Write-Host "Jarvis is in $target" -ForegroundColor Cyan
    $options = if ($env:JARVIS_INSTALL_OPTIONS) { $env:JARVIS_INSTALL_OPTIONS -split ' ' } else { @() }
    & powershell -NoProfile -ExecutionPolicy Bypass -File "$target\setup.ps1" @options
    if ($LASTEXITCODE) { throw "Jarvis is not set up completely yet. See the messages above, then paste the same line again." }
}
