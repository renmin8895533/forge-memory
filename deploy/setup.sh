#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
docker compose version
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
docker compose config --quiet
docker compose up -d --build
docker compose exec -T api python verify.py
