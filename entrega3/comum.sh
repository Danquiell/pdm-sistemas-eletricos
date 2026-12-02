# Nomes e funções usados pelos scripts. Muda aqui, muda em todos.
set -euo pipefail
RAIZ=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)

PROJETO=pdm-sistema-eletrico-2026
REGIAO=us-central1
TOPICO=usina-dia
ASSINATURA=usina-dia-dataflow
BUCKET=gs://$PROJETO-dataflow
TABELA=sistema_eletrico_gold.alertas_tempo_real
JOB=alertas-usinas
API=api-anomalia-perda
URL_API=https://api-anomalia-perda-ag2ve5rgla-uc.a.run.app

# Cria o ambiente Python da pasta na primeira vez.
criar_ambiente() {
  local pasta=$RAIZ/$1
  [ -f "$pasta/.venv/pronto" ] && return
  echo "Instalando as bibliotecas de $1 (só na primeira vez)..."
  if command -v uv > /dev/null; then
    uv venv -q --clear --python 3.12 "$pasta/.venv"
    uv pip install -q --python "$pasta/.venv/bin/python" -r "$pasta/requirements-teste.txt"
  else
    python3 -m venv "$pasta/.venv"
    "$pasta/.venv/bin/pip" install -q -r "$pasta/requirements-teste.txt"
  fi
  touch "$pasta/.venv/pronto"
}

job_ativo() {
  gcloud dataflow jobs list --project "$PROJETO" --region "$REGIAO" --status active \
    --filter "name=$JOB" --format "value(id)"
}
