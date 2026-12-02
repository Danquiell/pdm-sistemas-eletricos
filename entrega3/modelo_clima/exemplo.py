"""Envia à API a mesma usina em dois dias e mostra as respostas.

    python3 exemplo.py                  API neste computador (porta 8080)
    python3 exemplo.py https://...      API no Cloud Run

Usa só a biblioteca padrão. Termina com erro se a resposta não for a esperada.
"""
import json
import sys
import urllib.request
from pathlib import Path

EVENTOS = Path(__file__).resolve().parent / "eventos.jsonl"
USINA = "CJU_BACAN"
ESPERADO = {"2026-08-08": False, "2026-08-16": True}  # dia: deve ter alerta?


def enviar(url, evento):
    pedido = urllib.request.Request(url + "/v2/predict", data=json.dumps(evento).encode(),
                                    headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(pedido, timeout=30) as r:
        return json.load(r)


def main():
    url = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8080"
    eventos = map(json.loads, EVENTOS.open(encoding="utf-8"))
    for evento in (e for e in eventos if e["id_ons"] == USINA and e["dia"] in ESPERADO):
        resposta = enviar(url, evento)
        geracao = resposta["geracao"]
        print(f"{USINA} em {evento['dia']}: vento de {evento['clima']['vento_ms']:.1f} m/s")
        print(f"  aproveitamento de {geracao['aproveitamento_real_pct']}%, "
              f"esperado {geracao['aproveitamento_esperado_pct']}%")
        print("  geração:", "ALERTA" if geracao["alerta"] else "normal",
              "| K-Means:", "ANOMALIA" if resposta["predicao"]["is_anomaly"] else "normal")
        if geracao["alerta"] != ESPERADO[evento["dia"]]:
            sys.exit("Resposta diferente da esperada.")


if __name__ == "__main__":
    main()
