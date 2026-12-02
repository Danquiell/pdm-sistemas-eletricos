"""Pipeline do Dataflow: lê eventos do Pub/Sub, chama a API e grava a resposta no BigQuery.

Cada evento traz a energia e o clima de uma usina em um dia. A linha gravada tem o evento
original e o resultado dos dois modelos. Se a API recusar o evento ou falhar depois de 3
novas tentativas, a linha é gravada com a coluna "erro" preenchida, e o pipeline continua.
"""
import argparse
import json
import time

import apache_beam as beam
import requests
from apache_beam.options.pipeline_options import PipelineOptions
from requests.adapters import HTTPAdapter
from urllib3.util import Retry


def montar_linha(evento, resposta):
    geracao, kmeans = resposta["geracao"], resposta["predicao"]
    return {
        "id_ons": evento["id_ons"],
        "dia": evento["dia"],
        "vento_ms": (evento.get("clima") or {}).get("vento_ms"),
        "kmeans_anomalia": kmeans["is_anomaly"],
        "kmeans_distancia": kmeans["normalized_distance"],
        "geracao_status": geracao["status"],
        "geracao_alerta": geracao.get("alerta"),
        "aproveitamento_real_pct": geracao.get("aproveitamento_real_pct"),
        "aproveitamento_esperado_pct": geracao.get("aproveitamento_esperado_pct"),
        "pontuacao": geracao.get("pontuacao"),
    }


class ChamarApi(beam.DoFn):
    def __init__(self, url):
        self.url = url.rstrip("/") + "/v2/predict"

    def setup(self):
        tentativas = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504],
                           allowed_methods=["POST"])
        self.sessao = requests.Session()
        for prefixo in ("http://", "https://"):
            self.sessao.mount(prefixo, HTTPAdapter(max_retries=tentativas))

    def process(self, mensagem, publicado_em=beam.DoFn.TimestampParam):
        texto = mensagem.decode("utf-8", errors="replace")
        linha = {"evento": texto, "publicado_em": publicado_em.to_rfc3339()}
        inicio = time.time()
        try:
            evento = json.loads(texto)
            resposta = self.sessao.post(self.url, json=evento, timeout=15)
            resposta.raise_for_status()
            linha.update(montar_linha(evento, resposta.json()))
        except (ValueError, KeyError, TypeError, requests.RequestException) as e:
            linha["erro"] = str(e)[:500]
        linha["tempo_api_ms"] = round(1000 * (time.time() - inicio), 1)
        linha["processado_em"] = beam.utils.timestamp.Timestamp.now().to_rfc3339()
        yield linha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assinatura", required=True, help="projects/PROJETO/subscriptions/NOME")
    parser.add_argument("--api", required=True, help="endereço da API no Cloud Run")
    parser.add_argument("--tabela", required=True, help="PROJETO:DATASET.TABELA")
    args, opcoes = parser.parse_known_args()

    opcoes = PipelineOptions(opcoes, streaming=True, save_main_session=True)
    with beam.Pipeline(options=opcoes) as p:
        (p
         | "Ler do Pub/Sub" >> beam.io.ReadFromPubSub(subscription=args.assinatura)
         | "Chamar a API" >> beam.ParDo(ChamarApi(args.api))
         | "Gravar no BigQuery" >> beam.io.WriteToBigQuery(
             args.tabela,
             method=beam.io.WriteToBigQuery.Method.STREAMING_INSERTS,
             create_disposition=beam.io.BigQueryDisposition.CREATE_NEVER))


if __name__ == "__main__":
    main()
