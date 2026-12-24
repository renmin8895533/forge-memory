ARG FORGE_BASE=python:3.12-slim
FROM ${FORGE_BASE}
USER root
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN python -c "import fastapi,httpx,numpy,onnxruntime,psycopg,tokenizers,uvicorn" || pip install --no-cache-dir "psycopg[binary]>=3.2,<4" "fastapi>=0.115,<1" "uvicorn>=0.32,<1" "httpx>=0.27,<1" "onnxruntime>=1.20,<2" "tokenizers==0.22.2" "numpy>=1.26,<3"
COPY archive_pg.py memory.py vectors.py bge.py service.py story.py model_router.py jobs.py manuscript.py lore.py writing.py batch.py continuity.py deploy/verify.py ./
COPY panel/ ./panel/
USER 10001
CMD ["python","-m","uvicorn","service:app","--host","0.0.0.0","--port","8765","--no-access-log","--no-proxy-headers"]
