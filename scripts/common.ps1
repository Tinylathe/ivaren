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
    # Ivaren's scheduled tasks, but only the ones that start the copy in this folder.
    Get-ScheduledTask -TaskPath "\" -TaskName "Ivaren", "Ivaren Nightly" -ErrorAction SilentlyContinue | Where-Object {
        @($_.Actions | Where-Object { "$($_.WorkingDirectory)".TrimEnd('\') -ieq $Root.TrimEnd('\') }).Count
    }
}

function Remove-IvarenShortcut([string[]]$Root, [string]$Name = "Ivaren") {
    # The Desktop shortcut, but only if it opens the copy in this folder.
    if (-not ($link = Get-DesktopLink $Name)) { return }
    $opens = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
    if ($opens.WorkingDirectory -in $Root -and $opens.Arguments -match '^-m (ivaren|jarvis)\b') { Remove-Item -LiteralPath $link }
}

function Get-DesktopLink([string]$Name) {
    $desktop = [Environment]::GetFolderPath("Desktop")   # empty when Windows can't find it, for example after OneDrive was removed
    if ($desktop -and (Test-Path -LiteralPath "$desktop\$Name.lnk")) { "$desktop\$Name.lnk" }
}
