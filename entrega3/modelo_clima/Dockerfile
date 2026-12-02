# API da entrega 3 (POST /v1/predict e /v2/predict) para o Cloud Run.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependências primeiro: esta camada fica em cache enquanto só o código mudar
COPY requirements.txt .
RUN pip install -r requirements.txt

# Só o que a API usa. Os dois modelos ficam na mesma pasta do código.
COPY app.py contexto.py detector.py geracao.py modelo_anomalia_perda.json modelo_geracao.joblib ./

# Não rodar como root dentro do contêiner
RUN useradd --system --no-create-home api
USER api

# O Cloud Run informa a porta em $PORT (8080 por padrão)
EXPOSE 8080
CMD exec uvicorn app:app --host 0.0.0.0 --port ${PORT:-8080}
