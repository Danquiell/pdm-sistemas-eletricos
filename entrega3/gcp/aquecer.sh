#!/usr/bin/env bash
# Envia um evento e espera ele aparecer no BigQuery. Use depois de ligar o Dataflow.
# Só comece a demonstração depois que aparecer PRONTO.
source "$(dirname "$0")/../comum.sh" || exit 1

INICIO=$(date -u +%FT%TZ)
"$RAIZ/gcp/4_publicar_eventos.sh" 2026-08-12 --usina CJU_BACAN

for _ in {1..40}; do
  CHEGARAM=$(bq query --quiet --project_id "$PROJETO" --use_legacy_sql=false --format csv \
    "SELECT COUNT(*) FROM $TABELA WHERE publicado_em >= '$INICIO'" | tail -1)
  if [ "$CHEGARAM" -gt 0 ]; then
    echo "PRONTO: o evento chegou ao BigQuery."
    exit
  fi
  echo "Esperando o evento chegar..."
  sleep 10
done
echo "O evento ainda não chegou. Veja o job no Dataflow."
exit 1
