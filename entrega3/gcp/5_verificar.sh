#!/usr/bin/env bash
# Mostra se a API e o pipeline estão no ar e quantos eventos chegaram na última hora. Só lê.
source "$(dirname "$0")/../comum.sh" || exit 1

echo "API: $(curl -s -o /dev/null -w '%{http_code}' "$URL_API/health" || true) (esperado: 200)"
gcloud dataflow jobs list --project "$PROJETO" --region "$REGIAO" --status active \
  --filter "name=$JOB" --format "table(name, state, creationTime)"
bq query --project_id "$PROJETO" --use_legacy_sql=false --format pretty "
  SELECT COUNT(*) AS eventos, COUNTIF(erro IS NOT NULL) AS erros,
         COUNTIF(geracao_alerta) AS alertas_geracao, COUNTIF(kmeans_anomalia) AS anomalias_kmeans
  FROM $TABELA
  WHERE processado_em > TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR)"
