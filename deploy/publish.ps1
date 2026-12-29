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
    $files=@('archive_pg.py','speed.py','textcore.py','native/textcore.rs','memory.py','vectors.py','bge.py','story.py','service.py',
        'deploy/codex.yaml','usage_rollup.py','agy_link.py','readviews.py','narrative.py','meter.py','citations.py','autowrite.py','craft.py','entity.py','identity_review.py','evolution.py','rolling.py','passages.py','canon.py','cn_calendar.py','chapter_work.py','studio_policy.py','provider_store.py','codex_native.py','holdout.py','restore.py','hub.py','novel.py','roster.py','lens.py','vault.py','model_router.py','jobs.py','manuscript.py','lore.py','writing.py','batch.py','continuity.py',
        'agent_rpc.py','atelier.py','hosted.py','reading.py','dsh/setup_profile.py','dsh/install.py','dsh/connection.js',
        'dsh/forge-memory.js','dsh/forge-routes.js','dsh/memory-panel.js','dsh/memory-panel.css','dsh/runner.mjs',
        'skills/forge-launch/SKILL.md','skills/forge-scene/SKILL.md','skills/forge-dialogue/SKILL.md','skills/forge-lineedit/SKILL.md','skills/forge-continuity/SKILL.md','skills/forge-review/SKILL.md',
        'skills/forge-deconstruct/SKILL.md',
        'skills/forge-style/SKILL.md',
        'skills/forge-character/SKILL.md',
        'skills/forge-world/SKILL.md',
        'skills/forge-plot/SKILL.md',
        'skills/forge-suspense/SKILL.md',
        'skills/forge-combat/SKILL.md',
        'skills/forge-rewrite/SKILL.md',
        'skills/forge-humanize/SKILL.md',
        'skills/forge-reader/SKILL.md',
        'skills/forge-evaluate/SKILL.md',
        'skills/forge-learn/SKILL.md',
        'compose.yaml','.dockerignore','deploy/Dockerfile','deploy/setup.sh','deploy/backup.sh','deploy/halfvec.sql',
        'deploy/verify.py','deploy/panel.yaml','deploy/nginx.conf','panel/server.py','panel/index.html',
        'panel/production.js','panel/rolling.js','panel/insights.js','panel/providers.js','panel/antigravity.js','panel/workspace.js','panel/workspace.css','panel/app.js','panel/studio.js','panel/studio.css','panel/style.css','panel/river.svg','panel/mark.svg')
    tar.exe -cf $archive @files
    if ($LASTEXITCODE) {throw 'Package failed'}
    $sha=(Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant()
    ssh.exe @common -p $Port $Target 'umask 077; mkdir -p /opt/forge-memory'
    if ($LASTEXITCODE) {throw 'SSH unavailable'}
    scp.exe @common -P $Port $archive "$($Target):/opt/forge-memory/$name"
    if ($LASTEXITCODE) {throw 'Transfer failed'}
    $remote=@"
set -eu
cd -P /opt/forge-memory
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
