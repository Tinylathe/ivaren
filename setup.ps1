# Jarvis setup for Windows 10/11. Safe to re-run. JarvisSetup.exe, install.ps1 and Install-Jarvis.bat all run this.
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1 [-NoQuestions] [-WithNightly] [-WithObsidian]
# Python packages are checked against the checksums in requirements.lock. Programs must be signed by their maker.
param(
    [switch]$NoQuestions,   # ask nothing: keep the current choices, except those given below
    [string]$City,          # your city, for the weather panel
    [switch]$Autostart,     # start Jarvis at login
    [switch]$NoAutostart,   # don't, and remove the setting if it was there
    [switch]$WithNightly,   # optional: local Qwen models + nightly memory indexer (needs Ollama, ~8 GB)
    [switch]$WithObsidian,  # optional: install Obsidian and show Jarvis's notes in it
    [switch]$NoShortcut     # no Desktop shortcut, and remove this Jarvis's one
)
$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root
$script:Failed = @()
$script:Skipped = @()
. (Join-Path $Root "scripts\common.ps1")

function Invoke-Step([string]$Name, [scriptblock]$Body, [switch]$Optional) {
    Write-Host ""
    Write-Host "-> $Name" -ForegroundColor Cyan
    try {
        & $Body
        if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) { throw "exit code $LASTEXITCODE" }
        Write-Host "   [OK] $Name" -ForegroundColor Green
    } catch {
        if ($Optional) {   # Jarvis works without it
            Write-Host "   [SKIPPED] $Name : $_" -ForegroundColor Yellow
            $script:Skipped += "${Name}: $_"
        } else {
            Write-Host "   [FAILED] $Name : $_" -ForegroundColor Red
            $script:Failed += $Name
        }
    }
    $global:LASTEXITCODE = 0
}

function Ask([string]$Question, [string]$Default = "") {
    $a = Read-Host "$Question$(if ($Default) { " [$Default]" })"
    if ([string]::IsNullOrWhiteSpace($a)) { $Default } else { $a.Trim() }
}

function Read-Secret([string]$Prompt) {
    $s = Read-Host $Prompt -AsSecureString
    $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
    try { [Runtime.InteropServices.Marshal]::PtrToStringBSTR($b) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }
}

Write-Host "==============================================" -ForegroundColor Cyan
Write-Host "  Jarvis setup  (takes 5 to 15 minutes)" -ForegroundColor Cyan
Write-Host "==============================================" -ForegroundColor Cyan

# Never let a stray API key leak into this setup or into Jarvis.
Remove-Item Env:ANTHROPIC_API_KEY -ErrorAction SilentlyContinue
Remove-Item Env:ANTHROPIC_AUTH_TOKEN -ErrorAction SilentlyContinue

# --- Python 3.11 ---------------------------------------------------------------
$BasePy = $null
Invoke-Step "Python 3.11" {
    $candidates = @("$env:LOCALAPPDATA\Programs\Python\Python311\python.exe", "$env:ProgramFiles\Python311\python.exe")
    $script:BasePy = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if (-not $script:BasePy -and (Get-Command py -ErrorAction SilentlyContinue)) {
        $ErrorActionPreference = "Continue"   # without a 3.11, py writes an error, which must not stop the setup
        $p = & py -3.11 -c "import sys; print(sys.executable if sys.maxsize > 2**32 else '')" 2>$null
        # Not the Microsoft Store's Python: Windows hides what it writes under AppData, where Jarvis is installed.
        if ($LASTEXITCODE -eq 0 -and $p -and "$p" -notlike "*\WindowsApps\*") { $script:BasePy = "$p".Trim() }
        $ErrorActionPreference = "Stop"
        $global:LASTEXITCODE = 0
    }
    if (-not $script:BasePy) {
        Write-Host "   Downloading Python 3.11 from python.org..."
        $file = Get-SignedDownload "https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe" "python-setup.exe" "Python Software Foundation"
        Start-Process $file -ArgumentList "/quiet InstallAllUsers=0 PrependPath=0 Include_launcher=0 Include_test=0 Shortcuts=0" -Wait
        Remove-Item (Split-Path $file) -Recurse -Force -ErrorAction SilentlyContinue
        $script:BasePy = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
        if (-not $script:BasePy) { throw "Python 3.11 install failed. Install it from python.org, then run this again." }
    }
    Write-Host "   $script:BasePy"
}
if (-not $BasePy) { Write-Host "Can't continue without Python." -ForegroundColor Red; exit 1 }

Invoke-Step "Windows components" {
    # Jarvis's window needs Microsoft Edge WebView2. Most PCs have it.
    function Test-WebView2 {
        $key = "Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
        $versions = @("HKLM:\SOFTWARE\WOW6432Node\$key", "HKLM:\SOFTWARE\$key", "HKCU:\Software\$key") |
            ForEach-Object { (Get-ItemProperty $_ -Name pv -ErrorAction SilentlyContinue).pv } | Where-Object { $_ -and $_ -ne "0.0.0.0" }
        [bool]$versions
    }
    if (-not (Test-WebView2)) {
        Write-Host "   Downloading Microsoft Edge WebView2..."
        $file = Get-SignedDownload "https://go.microsoft.com/fwlink/p/?LinkId=2124703" "webview2.exe" "Microsoft Corporation"
        $p = Start-Process $file -ArgumentList "/silent /install" -Wait -PassThru
        Remove-Item (Split-Path $file) -Recurse -Force -ErrorAction SilentlyContinue
        if (-not (Test-WebView2)) { throw "WebView2 could not be installed (code $($p.ExitCode)). Check your internet connection and run setup again." }
    }
}

Invoke-Step "Jarvis's own Python environment (.venv)" {
    # Keep it only if it works: an earlier setup can have been interrupted, its Python can be gone, and one made from
    # the Microsoft Store's Python can't see this folder.
    $base = ""
    if (Test-Path ".venv\Scripts\python.exe") {
        $ErrorActionPreference = "Continue"
        $base = "$(& .venv\Scripts\python.exe -c "import sys, pip; print('%d.%d|%s' % (*sys.version_info[:2], sys.base_prefix))" 2>$null)"
        $ErrorActionPreference = "Stop"
        $global:LASTEXITCODE = 0
    }
    if ($base -notlike "3.11|*" -or $base -like "*\WindowsApps\*" -or $base -like "*PythonSoftwareFoundation*") {
        & $BasePy -m venv --clear .venv
    }
}
$Py = Join-Path $Root ".venv\Scripts\python.exe"

Invoke-Step "Python packages (a few minutes)" {
    # First the tools that build packages, then the rest with those tools: nothing is downloaded without a checksum.
    foreach ($list in @("requirements-build.lock"), @("requirements.lock", "--no-build-isolation")) {
        & $Py -m pip install --require-hashes -r @list --quiet --disable-pip-version-check
        if ($LASTEXITCODE) { throw "a download failed. Check your internet connection and run setup again." }
    }
    & $Py -m pip install -e . --no-deps --no-build-isolation --quiet --disable-pip-version-check
}

Invoke-Step "Microsoft's C++ libraries" {
    # Speech recognition needs them. Where Windows lacks them, Jarvis gets its own copy: no administrator needed.
    function Test-Speech {   # what really matters: do the parts that need them load?
        $ErrorActionPreference = "Continue"
        & $Py -c "import jarvis, onnxruntime, ctranslate2, av, piper.espeakbridge" 2>&1 | Select-Object -Last 1 | Out-Host
        $ok = $LASTEXITCODE -eq 0
        $global:LASTEXITCODE = 0
        $ok
    }
    $dll = Get-Item "$env:SystemRoot\System32\msvcp140.dll" -ErrorAction SilentlyContinue
    if (-not $dll -or [version]($dll.VersionInfo.FileVersion -replace '[^\d.].*') -lt [version]"14.40" -or -not (Test-Speech)) {
        & $Py -m pip install --require-hashes -r requirements-cpp.lock --quiet --disable-pip-version-check
        if ($LASTEXITCODE) { throw "a download failed. Check your internet connection and run setup again." }
        $files = @(Get-Item ".venv\msvcp140*.dll", ".venv\concrt140.dll", ".venv\Scripts\*140*.dll")
        foreach ($f in $files) {
            $s = Get-AuthenticodeSignature $f
            if ($s.Status -ne "Valid" -or $s.SignerCertificate.Subject -notmatch "O=Microsoft Corporation") {
                $files | Remove-Item -Force
                throw "$($f.Name) is not signed by Microsoft, so it was not used"
            }
        }
        Write-Host "   Added Jarvis's own copy."
        if (-not (Test-Speech)) { throw "speech recognition can't start on this PC (see the line above)" }
    }
}

Invoke-Step "Voice models (wake word, speech recognition, voice)" {
    & $Py -m jarvis.setup_models
}

# --- Questions -----------------------------------------------------------------
if (-not $NoQuestions) {
    Write-Host ""
    Write-Host "Which AI should Jarvis use? (You can connect both and switch later, in Jarvis's window.)" -ForegroundColor Yellow
    Write-Host "  1) ChatGPT: Free, Go, Plus or Pro plan  (Free has a small limit)"
    Write-Host "  2) Claude: Pro or Max plan"
    Write-Host "  3) An Anthropic API key (pay per use)"
    Write-Host "  4) Decide later (or keep the current one)"
    $modes = @{ "1" = "chatgpt-account"; "2" = "claude-account"; "3" = "anthropic-key" }
    $mode = $modes[(Ask "Choose 1, 2, 3 or 4" "4")]

    if ($mode -eq "anthropic-key") {
        $key = Read-Secret "Paste your Anthropic API key (starts with sk-ant-; it stays hidden)"
        if ($key -like "sk-ant-*") {
            [Environment]::SetEnvironmentVariable("JARVIS_ANTHROPIC_API_KEY", $key, "User")
            $env:JARVIS_ANTHROPIC_API_KEY = $key
            Write-Host "   Key saved to your Windows user environment (not to any file)." -ForegroundColor Green
        } else {
            Write-Host "   That doesn't look like an Anthropic key; run setup again to enter it." -ForegroundColor Yellow
        }
        Remove-Variable key
    }

    Write-Host ""
    Write-Host "Better speech recognition (optional): a free Groq API key from https://console.groq.com/keys" -ForegroundColor Yellow
    Write-Host "  Your voice clips are then transcribed by Groq. Leave empty to keep everything on this PC."
    $groq = Read-Secret "Groq key (or just press Enter)"
    if ($groq -like "gsk_*") {
        [Environment]::SetEnvironmentVariable("GROQ_API_KEY", $groq, "User")
        Invoke-Step "Use Groq for speech recognition" { & $Py -m jarvis.setup_user --cloud-speech groq }
    } elseif ([Environment]::GetEnvironmentVariable("GROQ_API_KEY", "User")) {
        # A key that is already on this PC may be there for another program: it is never used without a yes.
        $use = (Ask "There is already a Groq key on this PC. Let Jarvis send your voice clips to Groq with it? (y/n)" "n") -match "^(y|yes|o|oui)$"
        Invoke-Step "Save your speech setting" { & $Py -m jarvis.setup_user --cloud-speech $(if ($use) { "groq" } else { "off" }) }
    }
    Remove-Variable groq

    Write-Host ""
    if (-not $City) { $City = Ask "Your city, for the weather panel (or Enter to skip)" }
    if ($mode) { Invoke-Step "Save your settings" { & $Py -m jarvis.setup_user --mode $mode } }

    if ($mode -in "chatgpt-account", "claude-account") {
        Invoke-Step "Sign in" { & $Py -m jarvis.connections $mode }
    }

    $yes = "^(y|yes|o|oui)$"
    $Autostart = (Ask "Start Jarvis automatically when you log in? (y/n)" "y") -match $yes
    $NoAutostart = -not $Autostart

    if (-not $WithObsidian) {
        Write-Host ""
        Write-Host "Jarvis writes what it remembers as plain notes on this PC. Obsidian is a free app that shows them" -ForegroundColor Yellow
        Write-Host "  nicely, with links between them. Setup can install it and connect your notes. Jarvis works without it."
        $WithObsidian = (Ask "Install and set up Obsidian? (y/n)" "y") -match $yes
    }
}

if ($City) { Invoke-Step "Weather for $City" { & $Py -m jarvis.setup_user --city $City } -Optional }

Invoke-Step "Memory folder" {
    & $Py -c "from jarvis.config import load_config; from jarvis.memory.vault import Vault; Vault(load_config().paths.vault).ensure()"
}

if ($WithObsidian) {
    Invoke-Step "Obsidian, for your notes" { & (Join-Path $Root "scripts\setup-obsidian.ps1") } -Optional
}

if ($WithNightly) {
    Invoke-Step "Local models for the nightly indexer (Ollama)" {
        if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) { throw "Ollama not installed: winget install Ollama.Ollama" }
        foreach ($m in @("qwen3:4b", "qwen2.5vl:3b", "qwen3-embedding:0.6b")) { ollama pull $m }
    }
    Invoke-Step "Nightly indexer task" {
        & powershell -ExecutionPolicy Bypass -File (Join-Path $Root "scripts\install-nightly.ps1")
    }
}

if ($NoShortcut) { Remove-JarvisShortcut $Root }
else { Invoke-Step "Desktop shortcut" { & $Py scripts\make_shortcut.py } -Optional }

if ($Autostart) {
    Invoke-Step "Start Jarvis at login" {
        & powershell -ExecutionPolicy Bypass -File (Join-Path $Root "scripts\install-startup.ps1")
    } -Optional
} elseif ($NoAutostart) {
    Invoke-Step "Don't start Jarvis at login" { & (Join-Path $Root "scripts\uninstall-startup.ps1") } -Optional
}

Write-Host ""
if ($script:Failed.Count) {
    Write-Host "Setup finished with problems in: $($script:Failed -join ', ')" -ForegroundColor Yellow
    Write-Host "Fix them (see the messages above) and run setup again: it continues where it stopped."
    exit 1
}
foreach ($s in $script:Skipped) { Write-Host "Skipped (optional). $s" -ForegroundColor Yellow }
Write-Host "All done! Double-click 'Jarvis' on your Desktop, then say 'Hey Jarvis' or type in the chat." -ForegroundColor Green
Write-Host "To connect ChatGPT or Claude, or switch between them: the Connections panel in Jarvis's window."
Write-Host "If Jarvis can't hear you: Windows Settings > Privacy & security > Microphone > allow desktop apps."
