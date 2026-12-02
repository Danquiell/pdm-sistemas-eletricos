"""Publica no Pub/Sub os eventos dos dias escolhidos (de 2026-08-01 a 2026-08-19).

    python publicar.py 2026-08-01                                 todas as usinas do dia
    python publicar.py 2026-08-08 2026-08-16 --usina CJU_BACAN    uma usina em dois dias
"""
import argparse
import json
from pathlib import Path

from google.cloud import pubsub_v1

EVENTOS = Path(__file__).resolve().parents[1] / "modelo_clima" / "eventos.jsonl"


def escolher(dias, usina=None):
    for linha in EVENTOS.read_text(encoding="utf-8").splitlines():
        evento = json.loads(linha)
        if evento["dia"] in dias and usina in (None, evento["id_ons"]):
            yield linha


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("dias", nargs="+")
    parser.add_argument("--usina")
    parser.add_argument("--topico", default="projects/pdm-sistema-eletrico-2026/topics/usina-dia")
    args = parser.parse_args()

    linhas = list(escolher(args.dias, args.usina))
    if not linhas:
        parser.error("nenhum evento encontrado para esses dias e essa usina")
    cliente = pubsub_v1.PublisherClient()
    for envio in [cliente.publish(args.topico, linha.encode()) for linha in linhas]:
        envio.result()
    print(f"Eventos publicados: {len(linhas)}")


if __name__ == "__main__":
    main()
