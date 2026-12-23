# Closes the Ivaren that runs from this folder (before an update or when uninstalling). Other programs are not touched.
$Root = Split-Path $PSScriptRoot -Parent
$venv = (Join-Path $Root ".venv") + "\"
$all = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
$mine = @($all | Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($venv, [StringComparison]::OrdinalIgnoreCase) })
# .venv\Scripts\pythonw.exe only starts the real Python, which lives elsewhere: follow it there. Only that one:
# a program you opened by asking Ivaren is also its child, and it must stay open.
for ($i = 0; $i -lt $mine.Count; $i++) {
    $p = $mine[$i]
    $mine += @($all | Where-Object { $_.ParentProcessId -eq $p.ProcessId -and $_.Name -like 'python*' -and
        $_.CommandLine -match '-m\s+(ivaren|jarvis)' -and $_.CreationDate -ge $p.CreationDate -and $mine.ProcessId -notcontains $_.ProcessId })
}
foreach ($p in $mine) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
if ($mine.Count) { Start-Sleep -Milliseconds 800; Write-Host "Ivaren was closed." }
