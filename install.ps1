# Installs (or updates) Ivaren from a terminal. Open PowerShell and paste:
#   irm https://raw.githubusercontent.com/Tinylathe/ivaren/main/install.ps1 | iex
# It puts Ivaren in %LOCALAPPDATA%\Programs\Ivaren, for you only, then starts setup.ps1, which asks a few questions.
# Prefer clicking? Get IvarenSetup.exe: https://github.com/Tinylathe/ivaren/releases/latest
& {
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    # The IVAREN_INSTALL_ settings are only used by tests.
    $source = if ($env:IVAREN_INSTALL_ZIP) { $env:IVAREN_INSTALL_ZIP } else { "https://github.com/Tinylathe/ivaren/archive/refs/heads/main.zip" }

    function Test-Ivaren([string]$Folder) {   # the same files the installer looks for
        (Test-Path -LiteralPath "$Folder\src\ivaren\__init__.py") -and (Test-Path -LiteralPath "$Folder\setup.ps1")
    }
    $target = "$env:LOCALAPPDATA\Programs\Ivaren"
    # Until 0.3.1 it was called Jarvis: that copy gets the new folder name, with its downloads, chats and logs.
    $old = "$env:LOCALAPPDATA\Programs\Jarvis"
    $rename = (Test-Path "$old\src\jarvis\__init__.py") -and (Test-Path "$old\setup.ps1") -and
        -not (Test-Path "$old\.git") -and -not (Test-Path -LiteralPath $target) -and -not $env:IVAREN_INSTALL_DIR
    if ($rename -and (Test-Path "$old\unins000.exe")) {
        Write-Host "Your copy came from the installer. Update it with IvarenSetup.exe: https://github.com/Tinylathe/ivaren/releases/latest"
        return
    }
    if ($env:IVAREN_INSTALL_DIR) { $target = $env:IVAREN_INSTALL_DIR }

    # An update that was cut short leaves these two. The next one finishes it.
    $interrupted = (Test-Path -LiteralPath "$target\setup.ps1") -and (Test-Path -LiteralPath "$target\.venv\Scripts\pythonw.exe")
    if (Test-Path -LiteralPath "$target\.git") { Write-Host "$target is a git folder. Update it with git, then run setup.ps1."; return }
    if ((Test-Path -LiteralPath $target) -and (-not (Test-Ivaren $target)) -and (-not $interrupted) -and (Get-ChildItem -LiteralPath $target -Force -ErrorAction Stop | Where-Object Name -notin "data", "logs")) {   # the uninstaller leaves those two
        throw "$target contains something that isn't Ivaren, so nothing was changed. Move it away and try again."
    }
    $temp = Join-Path ([IO.Path]::GetTempPath()) "ivaren-install-$([guid]::NewGuid().ToString('N'))"
    New-Item -ItemType Directory $temp | Out-Null
    try {
        Write-Host "Downloading Ivaren..." -ForegroundColor Cyan
        Invoke-WebRequest $source -OutFile "$temp\ivaren.zip" -UseBasicParsing
        Expand-Archive "$temp\ivaren.zip" "$temp\files"
        $files = Get-ChildItem "$temp\files" -Directory | Select-Object -First 1
        if (-not $files -or -not (Test-Ivaren $files.FullName)) { throw "the download is incomplete, please try again" }

        if ($rename) {
            if (Test-Path "$old\scripts\stop-jarvis.ps1") { & powershell -NoProfile -ExecutionPolicy Bypass -File "$old\scripts\stop-jarvis.ps1" }
            try { Move-Item -LiteralPath $old $target }
            catch { throw "$old is in use, so nothing was changed. Close the windows that show it and the programs you opened by voice or chat, or restart the PC. Then try again." }
        }
        if (Test-Path -LiteralPath "$target\scripts\stop-ivaren.ps1") {
            & powershell -NoProfile -ExecutionPolicy Bypass -File "$target\scripts\stop-ivaren.ps1"
        }
        # Replace the program only: your data, logs, downloaded models and settings stay.
        # The old program is kept until the new one is in place.
        New-Item -ItemType Directory -Force "$target\src" | Out-Null
        $program, $before = "$target\src\ivaren", "$temp\before"
        if (Test-Path -LiteralPath $program) { Copy-Item -LiteralPath $program $before -Recurse; Remove-Item -LiteralPath $program -Recurse -Force }
        try { Copy-Item "$($files.FullName)\*" $target -Recurse -Force }
        catch {
            Remove-Item -LiteralPath $program -Recurse -Force -ErrorAction SilentlyContinue
            if (Test-Path $before) { Copy-Item $before $program -Recurse -Force }
            throw
        }
        foreach ($part in "src\jarvis", "src\jarvis.egg-info", "scripts\stop-jarvis.ps1", "assets\jarvis.ico", "installer\Jarvis.iss", "Install-Jarvis.bat") {
            Remove-Item -LiteralPath "$target\$part" -Recurse -Force -ErrorAction SilentlyContinue
        }
    } finally {
        Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
    Write-Host "Ivaren is in $target" -ForegroundColor Cyan
    $options = if ($env:IVAREN_INSTALL_OPTIONS) { $env:IVAREN_INSTALL_OPTIONS -split ' ' } else { @() }
    & powershell -NoProfile -ExecutionPolicy Bypass -File "$target\setup.ps1" @options
    if ($LASTEXITCODE) { throw "Ivaren is not set up completely yet. See the messages above, then paste the same line again." }
}
