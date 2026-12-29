param(
    [ValidateSet('start','stop','status','models','install-mcp','install-editor','enable-startup','disable-startup')]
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
$startup = Join-Path ([Environment]::GetFolderPath('Startup')) 'Forge Memory Antigravity.lnk'
if ($Action -eq 'disable-startup') {
    if (Test-Path -LiteralPath $startup) { Remove-Item -LiteralPath $startup }
} elseif ($Action -eq 'start' -or $Action -eq 'enable-startup') {
    if (!(Test-Path -LiteralPath (Join-Path $HOME '.forge-memory\connection.json'))) {
        throw 'Configure the Forge SSH connection first.'
    }
    $gui = Join-Path (Split-Path -Parent $exe) 'pythonw.exe'
    if (!(Test-Path -LiteralPath $gui -PathType Leaf)) { throw 'A windowless pythonw.exe is required.' }
    $arguments = '-I -B -X utf8 "' + $entry + '" connect'
    if ($Action -eq 'enable-startup') {
        & $exe -I -B -X utf8 $entry install-editor
        if ($LASTEXITCODE) { throw 'Check the Forge editor configuration.' }
        $link = (New-Object -ComObject WScript.Shell).CreateShortcut($startup)
        $link.TargetPath = $gui
        $link.Arguments = $arguments
        $link.WorkingDirectory = Split-Path -Parent $entry
        $link.Description = 'Forge Memory Antigravity'
        $link.Save()
    } else {
        Start-Process -FilePath $gui -ArgumentList $arguments -WindowStyle Hidden
    }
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
