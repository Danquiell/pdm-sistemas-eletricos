#!/usr/bin/env bash
# Publica a API com os dois modelos e liga o serviço.
# A revisão nova só recebe tráfego se passar no exemplo. Se falhar, o script para, e a revisão
# anterior continua recebendo os pedidos.
source "$(dirname "$0")/../comum.sh" || exit 1

gcloud run deploy "$API" --source "$RAIZ/modelo_clima" --project "$PROJETO" --region "$REGIAO" \
  --service-account "api-inferencia@$PROJETO.iam.gserviceaccount.com" --allow-unauthenticated \
  --cpu 1 --memory 512Mi --concurrency 40 --timeout 30 --cpu-boost \
  --scaling auto --max 2 --min-instances 0 --max-instances 2 \
  --no-traffic --tag entrega3

URL_TESTE=$(gcloud run services describe "$API" --project "$PROJETO" --region "$REGIAO" \
  --format 'value(status.traffic[].url)' | tr ';' '\n' | grep '//entrega3---')
python3 "$RAIZ/modelo_clima/exemplo.py" "$URL_TESTE"

gcloud run services update-traffic "$API" --project "$PROJETO" --region "$REGIAO" --to-latest
python3 "$RAIZ/modelo_clima/exemplo.py" "$URL_API"
echo "PRONTO: API publicada em $URL_API"
