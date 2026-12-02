#!/usr/bin/env bash
# Desliga o pipeline depois da apresentação. O Dataflow termina os eventos que já recebeu.
source "$(dirname "$0")/../comum.sh" || exit 1

JOB_ID=$(job_ativo)
if [ -z "$JOB_ID" ]; then
  echo "Nenhum pipeline ligado."
  exit
fi
gcloud dataflow jobs drain $JOB_ID --project "$PROJETO" --region "$REGIAO"
echo "Espere o job ficar em Drained no console. Até lá, ele ainda pode gerar custo."
