ARG FORGE_BASE=python:3.12-slim
ARG NODE_BASE=node:22-bookworm-slim
ARG RUST_BASE=rust:1-bookworm
FROM ${RUST_BASE} AS textbuilder
WORKDIR /src
COPY native/textcore.rs .
RUN rustc --edition=2021 -O -C strip=symbols -o /forge-text textcore.rs
FROM ${NODE_BASE} AS runtime
FROM ${FORGE_BASE}
USER root
WORKDIR /app
COPY --from=runtime /usr/local/bin/node /usr/local/bin/node
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN python -c "import fastapi,httpx,numpy,onnxruntime,psycopg,tokenizers,uvicorn" || pip install --no-cache-dir "psycopg[binary]>=3.2,<4" "fastapi>=0.115,<1" "uvicorn>=0.32,<1" "httpx>=0.27,<1" "onnxruntime>=1.20,<2" "tokenizers==0.22.2" "numpy>=1.26,<3"
COPY .forge-build/forge.tgz /tmp/forge.tgz
COPY skills/ ./skills/
COPY dsh/ ./dsh/
# Offline upgrades can reuse a previous API layer containing the old plugin.
RUN PYTHONPATH=dsh python -c "from pathlib import Path; import shutil; from setup_profile import fetch; plugin=Path('/app/forge-plugin'); plugin.exists() and shutil.rmtree(plugin); fetch(plugin, '/tmp/forge.tgz'); Path('/tmp/forge.tgz').unlink()" && node --check dsh/runner.mjs
COPY --from=textbuilder /forge-text /app/forge-text
COPY agy_link.py usage_rollup.py readviews.py narrative.py meter.py citations.py autowrite.py craft.py entity.py identity_review.py evolution.py rolling.py passages.py canon.py cn_calendar.py chapter_work.py studio_policy.py provider_store.py codex_native.py holdout.py restore.py roster.py novel.py lens.py hub.py vault.py speed.py textcore.py agent_rpc.py reading.py atelier.py hosted.py archive_pg.py memory.py vectors.py bge.py service.py story.py model_router.py jobs.py manuscript.py lore.py writing.py batch.py continuity.py deploy/verify.py ./
COPY panel/ ./panel/
USER 10001
CMD ["python","-m","uvicorn","service:app","--host","0.0.0.0","--port","8765","--no-access-log","--no-proxy-headers"]
