# Helpers shared by the setup scripts. Loaded with: . common.ps1
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
# Python and PowerShell must agree on accents: a user folder can have them in its name.
$env:PYTHONUTF8 = "1"
try { [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false } catch { }   # no console: nothing to set

function Get-SignedDownload([string]$Url, [string]$Name, [string]$Publisher) {
    # Downloads a program and refuses it unless Windows confirms that this publisher signed it.
    $folder = Join-Path ([IO.Path]::GetTempPath()) "ivaren-setup-$([guid]::NewGuid().ToString('N'))"
    New-Item -ItemType Directory $folder | Out-Null
    $file = Join-Path $folder $Name
    $ProgressPreference = "SilentlyContinue"   # the progress bar makes downloads many times slower
    Invoke-WebRequest $Url -OutFile $file -UseBasicParsing
    $signature = Get-AuthenticodeSignature $file
    if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notmatch [regex]::Escape($Publisher)) {
        Remove-Item $folder -Recurse -Force
        throw "the download from $Url is not signed by $Publisher, so it was not used"
    }
    $file
}

function Get-IvarenTask([string]$Root) {
    # Ivaren's scheduled tasks, but only the ones that start the copy in this folder. Until 0.3.1 its name was Jarvis.
    Get-ScheduledTask -TaskPath "\" -TaskName "Ivaren", "Ivaren Nightly", "Jarvis", "Jarvis Nightly" -ErrorAction SilentlyContinue | Where-Object {
        @($_.Actions | Where-Object { "$($_.WorkingDirectory)".TrimEnd('\') -ieq $Root.TrimEnd('\') }).Count
    }
}

function Remove-IvarenShortcut([string]$Root, [string[]]$Names = @("Ivaren", "Jarvis")) {
    # The Desktop shortcut, but only if it opens the copy in this folder.
    foreach ($name in $Names) {
        $link = Join-Path ([Environment]::GetFolderPath("Desktop")) "$name.lnk"
        if ((Test-Path $link) -and (New-Object -ComObject WScript.Shell).CreateShortcut($link).WorkingDirectory -ieq $Root) {
            Remove-Item $link
        }
    }
}
