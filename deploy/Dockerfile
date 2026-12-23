FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "psycopg[binary]>=3.2,<4" "fastapi>=0.115,<1" "uvicorn>=0.32,<1" "onnxruntime>=1.20,<2" "tokenizers==0.22.2" "numpy>=1.26,<3"
COPY archive_pg.py memory.py vectors.py bge.py service.py story.py deploy/verify.py ./
USER 10001
CMD ["python","-m","uvicorn","service:app","--host","0.0.0.0","--port","8765","--no-access-log"]
