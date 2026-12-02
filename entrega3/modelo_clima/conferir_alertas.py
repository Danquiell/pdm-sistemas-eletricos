"""Compara os alertas em dias reais com a geração de referência do ONS, que não é entrada do modelo.

Regra definida antes de ver os resultados: a referência apoia o alerta quando a energia gerada
mais a perdida fica pelo menos 20% abaixo dela. O 20% foi escolhido arbitrariamente, e os
resultados com 10% e 50% também são mostrados. Em cada período, todas as versões marcam 2% dos
dias. "todos os dias" mostra quanto a regra é atendida sem escolher os dias.

A referência também é uma estimativa, e o apoio dela não confirma um defeito. Ela entra no cálculo
da energia perdida nos horários com corte, então a comparação não é totalmente independente.
"""
import numpy as np
import pandas as pd

from geracao import pontuar
from treinar import PASTA, TESTE, com_treino, ler_base, montar_versoes, treinar
from validar import RODADAS

FALTAS = (10, 20, 50)


def apoio_da_referencia(dias):
    """% dos dias em que faltou pelo menos 10%, 20% ou 50% da energia de referência."""
    energia, referencia = dias["mwh_gerado"] + dias["mwh_perdido"], dias["mwh_referencia"]
    apoio = {f: (referencia > 0) & (energia <= (1 - f / 100) * referencia) for f in FALTAS}
    return {f"apoio_{f}": round(100 * float(a.mean()), 1) for f, a in apoio.items()}


def conferir(base, inicio, fim):
    linhas = {}
    for nome, (dados, entradas) in montar_versoes(base).items():
        modelo = treinar(dados[dados["dia"] < inicio], entradas)
        dias = com_treino(dados[dados["dia"].between(inicio, fim)], modelo["usinas"])
        _, pontos = pontuar(modelo, dias)
        alertas = dias[pontos >= np.quantile(pontos, 0.98)]
        linhas[nome] = {"dias": len(alertas), **apoio_da_referencia(alertas)}
    linhas["todos os dias"] = {"dias": len(dias), **apoio_da_referencia(dias)}
    return pd.DataFrame.from_dict(linhas, orient="index").rename_axis("versao")


if __name__ == "__main__":
    referencia = pd.read_parquet(PASTA / "base" / "referencia.parquet")
    base = ler_base().merge(referencia, on=["id_ons", "dia"], validate="1:1")
    tabela = pd.concat({inicio: conferir(base, inicio, fim) for inicio, fim in [*RODADAS, TESTE]}, names=["inicio"])
    tabela.to_csv(PASTA / "base" / "apoio_referencia.csv")
    print(tabela.to_string())
    print("\nMédia das 5 rodadas")
    print(tabela.drop(index=TESTE[0], level="inicio").groupby("versao", sort=False).mean().round(1).to_string())
