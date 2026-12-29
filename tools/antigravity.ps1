param(
    [ValidateSet('start','stop','status','models','install-mcp')]
    [string]$Action = 'start',
    [string]$Python
)
$ErrorActionPreference = 'Stop'
$entry = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\agy_link.py')).Path
if (!$Python) {
    $choices = @((Join-Path $PSScriptRoot '..\.venv\Scripts\python.exe'),
                 (Join-Path $PSScriptRoot '..\..\.venv\Scripts\python.exe'))
    foreach ($file in $choices) {
        if (Test-Path -LiteralPath $file -PathType Leaf) { $Python = $file; break }
    }
}
if (!$Python) { $Python = (Get-Command python.exe -CommandType Application).Source }
$exe = (Resolve-Path -LiteralPath $Python).Path
$state = Join-Path $HOME '.forge-memory\antigravity\status.json'
if ($Action -eq 'start') {
    if (!(Test-Path -LiteralPath (Join-Path $HOME '.forge-memory\connection.json'))) {
        throw 'Configure the Forge SSH connection first.'
    }
    $gui = Join-Path (Split-Path -Parent $exe) 'pythonw.exe'
    if (Test-Path -LiteralPath $gui) { $exe = $gui }
    Start-Process -FilePath $exe -ArgumentList @('-I','-B','-X','utf8',('"'+$entry+'"'),'connect') -WindowStyle Hidden
    Write-Output 'Connector started. Refresh Models in Forge Memory in 15 seconds.'
} elseif ($Action -eq 'status') {
    if (!(Test-Path -LiteralPath $state)) { Write-Output 'Not started'; exit 0 }
    $data = Get-Content -LiteralPath $state -Raw -Encoding UTF8 | ConvertFrom-Json
    $age = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - $data.time
    if ($age -gt $(if ($data.state -eq 'busy') {245} else {60})) { Write-Output 'Not connected' }
    else { Write-Output ($data.state + ' (' + $data.models + ' models)') }
} else {
    & $exe -I -B -X utf8 $entry $Action
    exit $LASTEXITCODE
}
