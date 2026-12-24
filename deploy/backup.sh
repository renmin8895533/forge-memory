#!/bin/sh
set -eu
umask 077
cd -P "$(dirname "$0")/.."
dir="${FORGE_BACKUPS:-$(dirname "$(pwd)")/forge-backups}/snapshot-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$(dirname "$dir")"
mkdir "$dir"
# Backup the volume through PostgreSQL. Do not copy live data files.
docker exec forge-memory-db-1 pg_dump -U forge -Fc forge >"$dir/archive.dump"
docker exec -i forge-memory-db-1 pg_restore --list <"$dir/archive.dump" >"$dir/contents.list"
grep -q 'TABLE DATA public fm_chapter ' "$dir/contents.list"
set -- .env compose.yaml deploy .dockerignore ./*.py
for file in model.env panel.env panel; do
  if [ -e "$file" ]; then set -- "$@" "$file"; fi
done
tar -czf "$dir/service.tgz" "$@"
if docker image inspect forge-memory-api:latest >/dev/null 2>&1; then
  docker tag forge-memory-api:latest "forge-memory-api:${dir##*/}"
fi
(cd "$dir" && sha256sum service.tgz archive.dump >SHA256SUMS && sha256sum -c SHA256SUMS)
echo "Backup $dir"
