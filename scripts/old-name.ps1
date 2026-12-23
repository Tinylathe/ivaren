# Until version 0.3.1 this app was called Jarvis. Whoever used it then keeps everything, under the new name.
# Loaded by setup.ps1 with: . old-name.ps1

function Get-OldTask([string]$Root) {
    # Its scheduled tasks, but only the ones that start this copy.
    $places = $Root, "$env:LOCALAPPDATA\Programs\Jarvis"
    Get-ScheduledTask -TaskPath "\" -TaskName "Jarvis", "Jarvis Nightly" -ErrorAction SilentlyContinue | Where-Object {
        @($_.Actions | Where-Object { "$($_.WorkingDirectory)".TrimEnd('\') -in $places }).Count
    }
}

function Get-OtherCopy([string]$Root) {
    # A copy under the old name that lives somewhere else, for example one that its owner updates with git.
    $link = Join-Path ([Environment]::GetFolderPath("Desktop")) "Jarvis.lnk"
    $folders = @("$env:LOCALAPPDATA\Programs\Jarvis")
    if (Test-Path $link) { $folders += (New-Object -ComObject WScript.Shell).CreateShortcut($link).WorkingDirectory }
    $folders += Get-ScheduledTask -TaskPath "\" -TaskName "Jarvis", "Jarvis Nightly" -ErrorAction SilentlyContinue |
        ForEach-Object { $_.Actions } | ForEach-Object { "$($_.WorkingDirectory)" }
    $folders | Where-Object { $_ -and $_.TrimEnd('\') -ne $Root -and (Test-Path "$_\src\jarvis\__init__.py") } | Select-Object -First 1
}

function Test-OldName([string]$Root) {
    if ($other = Get-OtherCopy $Root) {
        Write-Host "   There is a copy under the old name in $other. It keeps its settings and notes: nothing of it was changed." -ForegroundColor Yellow
        return $false
    }
    $folders = "$env:APPDATA\Jarvis", "$env:USERPROFILE\.jarvis", "$env:USERPROFILE\JarvisWorkspace", "$env:USERPROFILE\JarvisVault",
        "$Root\.venv\Lib\site-packages\jarvis-*.dist-info"
    ((Test-Path $folders) -contains $true) -or [Environment]::GetEnvironmentVariable("JARVIS_ANTHROPIC_API_KEY", "User") -or @(Get-OldTask $Root).Count
}

function Update-OldName([string]$Root, [string]$Py) {
    $key = [Environment]::GetEnvironmentVariable("JARVIS_ANTHROPIC_API_KEY", "User")
    if ($key) {
        if (-not [Environment]::GetEnvironmentVariable("IVAREN_ANTHROPIC_API_KEY", "User")) {
            [Environment]::SetEnvironmentVariable("IVAREN_ANTHROPIC_API_KEY", $key, "User")
        }
        [Environment]::SetEnvironmentVariable("JARVIS_ANTHROPIC_API_KEY", $null, "User")
    }
    Remove-Variable key

    & $Py -m ivaren.old_name   # the folders
    if ($LASTEXITCODE) { throw "a folder is in use" }
    if (Test-Path "$Root\.venv\Lib\site-packages\jarvis-*.dist-info") { & $Py -m pip uninstall -y jarvis --quiet --disable-pip-version-check }

    Remove-IvarenShortcut $Root, "$env:LOCALAPPDATA\Programs\Jarvis" "Jarvis"
    foreach ($task in @(Get-OldTask $Root)) {
        $script = if ($task.TaskName -eq "Jarvis") { "install-startup.ps1" } else { "install-nightly.ps1" }
        & powershell -NoProfile -ExecutionPolicy Bypass -File "$Root\scripts\$script"
        if ($LASTEXITCODE) { throw "the task '$($task.TaskName)' could not be replaced" }
        $task | Unregister-ScheduledTask -Confirm:$false
    }
}
