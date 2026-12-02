"""Validação cruzada por tempo: cada rodada treina com o passado e testa nos 3 meses seguintes.

Usa as mesmas funções do treino e grava base/validacao.csv.
"""
import pandas as pd

from treinar import PASTA, comparar, ler_base

RODADAS = [
    ("2024-12-01", "2025-02-28"),
    ("2025-03-01", "2025-05-31"),
    ("2025-06-01", "2025-08-31"),
    ("2025-09-01", "2025-11-30"),
    ("2025-12-01", "2026-02-28"),
]

if __name__ == "__main__":
    base = ler_base()
    rodadas = pd.concat({inicio: comparar(base, inicio, fim)[0] for inicio, fim in RODADAS}, names=["inicio"])
    rodadas.to_csv(PASTA / "base" / "validacao.csv")
    print(rodadas.to_string())
    print("\nMédia das 5 rodadas")
    print(rodadas.groupby("versao", sort=False).mean().round(2).to_string())
