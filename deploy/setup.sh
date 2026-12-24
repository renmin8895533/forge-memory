#!/bin/sh
set -eu
cd -P "$(dirname "$0")/.."
compose(){
  if docker compose version >/dev/null 2>&1; then docker compose "$@"; else docker-compose "$@"; fi
}
compose version
mkdir -p models books
if [ ! -f .env ]; then
  (umask 077; printf 'DB_PASSWORD=%s\nFORGE_TOKEN=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" >.env)
fi
if [ ! -f model.env ]; then (umask 077; touch model.env); fi
fetch_model(){
  dest="models/${1##*/}"
  if [ ! -f "$dest" ]; then
    curl -fSL --retry 3 "https://huggingface.co/Xenova/bge-m3/resolve/main/$1" -o "$dest.part"
    printf '%s  %s\n' "$2" "$dest.part" | sha256sum -c -
    mv "$dest.part" "$dest"
  fi
  printf '%s  %s\n' "$2" "$dest" | sha256sum -c -
  chmod 644 "$dest"
}
fetch_model tokenizer.json 6710678b12670bc442b99edc952c4d996ae309a7020c1fa0096dd245c2faf790
fetch_model onnx/model_int8.onnx a206e10e995aa2a833924bcd725ba5dd6c3425cd34bac3cf2b5677cd2a1c51d6
compose config --quiet
if [ -n "${FORGE_BASE:-}" ]; then
  docker image inspect "$FORGE_BASE" >/dev/null
  docker build --pull=false --network none --build-arg "FORGE_BASE=$FORGE_BASE" -f deploy/Dockerfile -t forge-memory-api:latest .
else
  compose build api
fi
if [ "$(docker inspect -f '{{.State.Running}}' forge-memory-db-1 2>/dev/null || true)" = true ]; then
  compose up -d --no-deps --no-build api
else
  compose up -d --no-build db api
fi
compose exec -T api python verify.py
if [ -s panel.env ]; then
  compose -f compose.yaml -f deploy/panel.yaml up -d --no-build --no-deps panel
fi
