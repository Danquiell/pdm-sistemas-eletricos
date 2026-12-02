#!/usr/bin/env bash
# Publica eventos no Pub/Sub. Exemplo: ./4_publicar_eventos.sh 2026-08-01
source "$(dirname "$0")/../comum.sh" || exit 1
criar_ambiente pipeline
"$RAIZ/pipeline/.venv/bin/python" "$RAIZ/pipeline/publicar.py" "$@"
