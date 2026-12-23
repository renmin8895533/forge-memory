param([Parameter(Mandatory)][string]$Target, [int]$Port=32)
$ErrorActionPreference='Stop'
if ($Target -notmatch '^[a-zA-Z0-9_]+@[a-zA-Z0-9.][a-zA-Z0-9.-]*$') {throw 'Expected user@host'}
$archive=Join-Path ([IO.Path]::GetTempPath()) ("forge-"+[guid]::NewGuid().ToString()+".tar")
Push-Location "$PSScriptRoot/.."
try {
    tar -cf $archive archive_pg.py memory.py vectors.py bge.py story.py service.py compose.yaml .dockerignore deploy/Dockerfile deploy/setup.sh deploy/verify.py
    if ($LASTEXITCODE) {throw 'Package failed'}
    ssh -p $Port $Target 'mkdir -p /opt/forge-memory'
    if ($LASTEXITCODE) {throw 'SSH unavailable'}
    scp -P $Port $archive "${Target}:/opt/forge-memory/update.tar"
    if ($LASTEXITCODE) {throw 'Transfer failed'}
    ssh -p $Port $Target 'cd /opt/forge-memory && tar xf update.tar && rm update.tar && sh deploy/setup.sh'
    if ($LASTEXITCODE) {throw 'Setup failed'}
} finally {
    Pop-Location
    Remove-Item -ErrorAction SilentlyContinue -LiteralPath $archive
}
