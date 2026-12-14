# Helpers shared by the setup scripts. Loaded with: . common.ps1
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

function Get-SignedDownload([string]$Url, [string]$Name, [string]$Publisher) {
    # Downloads a program and refuses it unless Windows confirms that this publisher signed it.
    $folder = Join-Path ([IO.Path]::GetTempPath()) "jarvis-setup-$([guid]::NewGuid().ToString('N'))"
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

function Get-JarvisTask([string]$Root) {
    # Jarvis's scheduled tasks, but only the ones that start the copy in this folder.
    Get-ScheduledTask -TaskName "Jarvis", "Jarvis Nightly" -ErrorAction SilentlyContinue | Where-Object {
        @($_.Actions | Where-Object { "$($_.WorkingDirectory)".TrimEnd('\') -ieq $Root.TrimEnd('\') }).Count
    }
}
