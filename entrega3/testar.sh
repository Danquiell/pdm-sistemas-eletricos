#!/usr/bin/env bash
# Roda os testes da API e do pipeline e mostra o exemplo. Não acessa o GCP.
source "$(dirname "$0")/comum.sh" || exit 1
PORTA=${PORTA:-8080}

for pasta in modelo_clima pipeline; do
  criar_ambiente $pasta
  (cd "$RAIZ/$pasta" && .venv/bin/python -m pytest -q -W ignore tests)
done

cd "$RAIZ/modelo_clima"
.venv/bin/python -m uvicorn app:app --port "$PORTA" --log-level warning &
trap 'kill $!' EXIT
curl -s --retry 20 --retry-delay 1 --retry-connrefused -o /dev/null "http://localhost:$PORTA/health"
python3 exemplo.py "http://localhost:$PORTA"
