param(
    [Parameter(Mandatory)][string]$Target,
    [ValidateRange(1,65535)][int]$Port=32,
    [string]$IdentityFile,
    [string]$BaseImage
)
$ErrorActionPreference='Stop'
if ($Target -notmatch '^[a-zA-Z0-9_]+@[a-zA-Z0-9.][a-zA-Z0-9.-]*$') {throw 'Expected user@host'}
if ($BaseImage -and $BaseImage -notmatch '^forge-memory-api:[a-zA-Z0-9_.-]+$') {throw 'Invalid local base image'}
$common=@('-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10')
if ($IdentityFile) {$common+=@('-i',(Resolve-Path -LiteralPath $IdentityFile).Path)}
$name="forge-"+[guid]::NewGuid().ToString('N')+".tar"
$archive=Join-Path ([IO.Path]::GetTempPath()) $name
Push-Location "$PSScriptRoot/.."
try {
    $files=@('archive_pg.py','memory.py','vectors.py','bge.py','story.py','service.py',
        'model_router.py','jobs.py','manuscript.py','lore.py','writing.py','batch.py','continuity.py',
        'compose.yaml','.dockerignore','deploy/Dockerfile','deploy/setup.sh','deploy/backup.sh',
        'deploy/verify.py','deploy/panel.yaml','deploy/nginx.conf','panel/server.py','panel/index.html',
        'panel/app.js','panel/style.css','panel/river.svg','panel/mark.svg')
    tar.exe -cf $archive @files
    if ($LASTEXITCODE) {throw 'Package failed'}
    $sha=(Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
    ssh.exe @common -p $Port $Target 'umask 077; mkdir -p /opt/forge-memory'
    if ($LASTEXITCODE) {throw 'SSH unavailable'}
    scp.exe @common -P $Port $archive "$($Target):/opt/forge-memory/$name"
    if ($LASTEXITCODE) {throw 'Transfer failed'}
    $remote=@"
set -eu
cd /opt/forge-memory
printf '%s  %s\n' $sha $name | sha256sum -c -
if docker exec forge-memory-db-1 pg_isready -U forge -d forge >/dev/null 2>&1; then
    mkdir -p deploy
    tar -xf $name deploy/backup.sh
    sh deploy/backup.sh
fi
tar -xf $name
rm $name
FORGE_BASE='$BaseImage' sh deploy/setup.sh
"@
    ssh.exe @common -p $Port $Target $remote.Replace([string][char]13,'')
    if ($LASTEXITCODE) {throw 'Setup failed. Keep the printed snapshot for rollback.'}
} finally {
    Pop-Location
    Remove-Item -ErrorAction SilentlyContinue -LiteralPath $archive
}
