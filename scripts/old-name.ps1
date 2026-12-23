# Until version 0.3.1 this app was called Jarvis. Whoever used it then keeps everything, under the new name.
# Loaded by setup.ps1, after common.ps1, with: . old-name.ps1

function Test-OldCopy([string]$Folder) { Test-Path -LiteralPath "$Folder\src\jarvis\__init__.py" }

function Get-OldPlaces([string]$Root) {
    # Where this copy is, and where it was before it got its new folder name.
    $Root.TrimEnd('\')
    if (-not (Test-OldCopy "$env:LOCALAPPDATA\Programs\Jarvis")) { "$env:LOCALAPPDATA\Programs\Jarvis" }
}

function Get-OldTask([string]$Root) {
    # Its scheduled tasks, but only the ones that start this copy.
    $places = @(Get-OldPlaces $Root)
    Get-ScheduledTask -TaskPath "\" -TaskName "Jarvis", "Jarvis Nightly" -ErrorAction SilentlyContinue | Where-Object {
        @($_.Actions | Where-Object { "$($_.WorkingDirectory)".TrimEnd('\') -in $places }).Count
    }
}

function Get-OtherCopy([string]$Root) {
    # A copy under the old name that lives somewhere else, for example one that its owner updates with git.
    $folders = @("$env:LOCALAPPDATA\Programs\Jarvis")
    if ($link = Get-DesktopLink "Jarvis") { $folders += (New-Object -ComObject WScript.Shell).CreateShortcut($link).WorkingDirectory }
    $folders += Get-ScheduledTask -TaskPath "\" -TaskName "Jarvis", "Jarvis Nightly" -ErrorAction SilentlyContinue |
        ForEach-Object { $_.Actions } | ForEach-Object { "$($_.WorkingDirectory)" }
    $folders += Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" -ErrorAction SilentlyContinue |   # it is running
        Where-Object { $_.CommandLine -match '-m\s+jarvis' -and $_.ExecutablePath -like "*\.venv\Scripts\*" } |
        ForEach-Object { $_.ExecutablePath -replace '\\\.venv\\Scripts\\.*$' }
    $folders | Where-Object { $_ -and $_.TrimEnd('\') -ne $Root.TrimEnd('\') -and (Test-OldCopy $_) } | Select-Object -First 1
}

function Test-OldName([string]$Root) {
    $folders = "$env:APPDATA\Jarvis", "$env:USERPROFILE\.jarvis", "$env:USERPROFILE\JarvisWorkspace", "$env:USERPROFILE\JarvisVault",
        "$env:LOCALAPPDATA\Programs\Jarvis", "$Root\.move-unfinished"
    (@($folders | Where-Object { Test-Path -LiteralPath $_ }).Count -gt 0) -or
        [bool]@(Get-Item "$([Management.Automation.WildcardPattern]::Escape($Root))\.venv\Lib\site-packages\jarvis-*.dist-info" -ErrorAction SilentlyContinue).Count -or
        [bool][Environment]::GetEnvironmentVariable("JARVIS_ANTHROPIC_API_KEY", "User") -or [bool]@(Get-OldTask $Root).Count
}

function Update-OldName([string]$Root, [string]$Py) {
    if ($other = Get-OtherCopy $Root) {
        $script:Skipped += "You also have an older version in $other. It keeps its settings and notes, so this one starts " +
            "with its own. Add your private folders again (see the README)."
    } else {
        & $Py -m ivaren.old_name   # settings, sign-in, files and notes
        if ($LASTEXITCODE) { $script:InUse = $LASTEXITCODE -eq 3; throw "see the message above" }
        $key = [Environment]::GetEnvironmentVariable("JARVIS_ANTHROPIC_API_KEY", "User")
        if ($key) {
            if (-not [Environment]::GetEnvironmentVariable("IVAREN_ANTHROPIC_API_KEY", "User")) {
                [Environment]::SetEnvironmentVariable("IVAREN_ANTHROPIC_API_KEY", $key, "User")
            }
            [Environment]::SetEnvironmentVariable("JARVIS_ANTHROPIC_API_KEY", $null, "User")
        }
        Remove-Variable key
    }

    # What belongs to this copy alone.
    $packages = "$([Management.Automation.WildcardPattern]::Escape($Root))\.venv\Lib\site-packages"
    if (Test-Path "$packages\jarvis-*.dist-info") { & $Py -m pip uninstall -y jarvis --quiet --disable-pip-version-check }
    Remove-Item "$packages\openwakeword\resources\models\hey_jarvis*" -Force -ErrorAction SilentlyContinue
    Remove-IvarenShortcut @(Get-OldPlaces $Root) "Jarvis"
    foreach ($task in @(Get-OldTask $Root)) {
        $script = if ($task.TaskName -eq "Jarvis") { "install-startup.ps1" } else { "install-nightly.ps1" }
        & powershell -NoProfile -ExecutionPolicy Bypass -File "$Root\scripts\$script"
        if ($LASTEXITCODE) { throw "the task '$($task.TaskName)' could not be replaced" }
        $task | Unregister-ScheduledTask -Confirm:$false
    }
}
