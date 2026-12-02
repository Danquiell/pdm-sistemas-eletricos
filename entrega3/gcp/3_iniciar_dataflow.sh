#!/usr/bin/env bash
# Inicia o pipeline no Dataflow, com uma máquina. Ele cobra enquanto estiver ligado.
source "$(dirname "$0")/../comum.sh" || exit 1

if [ -n "$(job_ativo)" ]; then
  echo "O pipeline já está rodando."
  exit
fi
criar_ambiente pipeline
cd "$RAIZ/pipeline"
.venv/bin/python pipeline.py \
  --assinatura "projects/$PROJETO/subscriptions/$ASSINATURA" \
  --api "$URL_API" \
  --tabela "$PROJETO:$TABELA" \
  --runner DataflowRunner --project "$PROJETO" --region "$REGIAO" --job_name "$JOB" \
  --temp_location "$BUCKET/temp" --staging_location "$BUCKET/staging" \
  --num_workers 1 --max_num_workers 1 --worker_machine_type e2-standard-2 \
  --no_wait_until_finish
echo "PRONTO: pipeline enviado. Espere o job ficar em Running no console."
