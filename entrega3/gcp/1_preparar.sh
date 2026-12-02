#!/usr/bin/env bash
# Cria o que o fluxo precisa: API do Dataflow ligada, tópico, assinatura, bucket e tabela.
# Pode rodar mais de uma vez: o que já existe é mantido.
source "$(dirname "$0")/../comum.sh" || exit 1

gcloud services enable dataflow.googleapis.com --project "$PROJETO"

gcloud pubsub topics describe "$TOPICO" --project "$PROJETO" > /dev/null 2>&1 ||
  gcloud pubsub topics create "$TOPICO" --project "$PROJETO"

gcloud pubsub subscriptions describe "$ASSINATURA" --project "$PROJETO" > /dev/null 2>&1 ||
  gcloud pubsub subscriptions create "$ASSINATURA" --topic "$TOPICO" --ack-deadline 60 \
    --project "$PROJETO"

gcloud storage buckets describe "$BUCKET" > /dev/null 2>&1 ||
  gcloud storage buckets create "$BUCKET" --location "$REGIAO" --project "$PROJETO" \
    --uniform-bucket-level-access

bq query --project_id "$PROJETO" --use_legacy_sql=false < "$RAIZ/pipeline/tabela.sql"
echo "PRONTO: GCP preparado."
